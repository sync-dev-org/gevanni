import asyncio
import json
from contextlib import nullcontext

import httpx
import pytest
from test_server_job_service import CONFIG, MODEL, fal_response, job
from test_server_job_service import http_boundary as http_boundary

from gevanni.server import JobService, create_app

pytest.importorskip("fastapi")


def reference():
    return {
        "request_id": "r1",
        "model": MODEL,
        "status_url": "https://outside.test/status",
        "cancel_url": "https://outside.test/cancel",
    }


def sse_data(response):
    return [
        json.loads(line.removeprefix("data: "))
        for line in response.text.splitlines()
        if line.startswith("data: ")
    ]


@pytest.mark.req("SP-GEVANNI-74")
@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.parametrize("path_kind", ["missing", "outside", "symlink", "matrix"])
def test_rest_validation_rejects_local_paths_without_disclosing_provider_keys(
    cli_service, monkeypatch, tmp_path, path_kind
):
    """The standard REST service rejects local paths without returning provider credentials."""
    key = "synthetic-review-gemini-key"
    monkeypatch.setenv("GEMINI_API_KEY", key)

    def respond(request):
        pytest.fail("Job validation must not call the provider")

    root = tmp_path / "service"
    root.mkdir()
    source = tmp_path / f"outside-{key}.png"
    source.write_bytes(b"image")
    link = root / f"link-{key}.png"
    link.symlink_to(source)
    path = str(source) if path_kind == "outside" else link.name
    if path_kind == "missing":
        path = f"missing-{key}.png"
    payload = {
        "app_id": "gemini-nano-banana-2.1",
        "parameters": {"prompt": "A robot", "images": [path]},
    }
    if path_kind == "matrix":
        payload["parameters"]["images"] = []
        payload["matrix_axes"] = {
            "mode": "cartesian",
            "axes": [{"field": "images", "values": [[path]]}],
        }
    service = cli_service(root=root, transport=httpx.MockTransport(respond))
    response = service.client.post("/api/providers/gemini/jobs/validate", json=payload)
    assert response.status_code == 422
    assert "POST /api/uploads" in response.text
    assert key not in response.text


class RecordingOperations:
    def __init__(self, service):
        self.service = service
        self.calls = []

    def prepare_inputs(self, payload, *, principal):
        return nullcontext((payload, None))

    async def submit_job(self, provider, payload, *, principal):
        self.calls.append(("submit", principal))
        return await self.service.submit(provider, payload, principal=principal)

    async def get_job(self, job_id, *, principal):
        self.calls.append(("get_job", principal))
        return self.service.get_job(job_id)


@pytest.mark.req("SP-GEVANNI-176")
@pytest.mark.req("SP-GEVANNI-182")
@pytest.mark.req("SP-GEVANNI-185")
def test_recovery_uses_current_settings_and_cache_after_restart(tmp_path, http_boundary):
    """A restart loses job IDs but preserves known artifact URLs and permits safe recovery."""
    from gevanni.server import create_standard_app

    requests = []

    def respond(request):
        requests.append((request.method, request.url.host, request.url.path))
        return fal_response(request)

    http_boundary(respond)

    async def exercise():
        def standard():
            return create_standard_app(tmp_path, provider_config=lambda _: CONFIG)

        first = standard()
        async with (
            first.router.lifespan_context(first),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=first), base_url="http://service.test"
            ) as client,
        ):
            accepted = (await client.post("/api/providers/fal/jobs", json=job())).json()
            events = await client.get(f"{accepted['status_url']}/events")
            assert "id:" not in events.text
            before = (await client.get(accepted["status_url"])).json()
            assert sse_data(events)[-1] == before
            url = before["tasks"][0]["artifacts"][0]["url"]
            assert (await client.get(url)).content == b"generated"

        second = standard()
        async with (
            second.router.lifespan_context(second),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=second), base_url="http://service.test"
            ) as client,
        ):
            missing = await client.get(accepted["status_url"])
            assert missing.status_code == 404
            assert "request_id" in missing.text and "recover" in missing.text
            assert (await client.get(url)).content == b"generated"
            requests.clear()
            response = await client.post(
                "/api/providers/fal/recover", json={"reference": reference()}
            )
            assert response.status_code == 200, response.text
            recovered = response.json()
            assert recovered["result"]["status"] == "completed"
            assert recovered["result"]["reference"]["request_id"] == "r1"
            assert recovered["result"]["metadata"]["images"]
            assert [item["number"] for item in recovered["artifacts"]] == [1, 2]
            assert recovered["artifacts"][0]["url"] != url
            assert (await client.get(recovered["artifacts"][0]["url"])).content == b"generated"
            response = await client.post(
                "/api/providers/fal/cancel", json={"reference": reference()}
            )
            assert response.status_code == 200
            assert response.json()["result"]["status"] == "cancelled"
            assert {host for _, host, _ in requests} == {"provider.test", "files.test"}
            assert not any(method == "POST" for method, _, _ in requests)

    asyncio.run(exercise())
    assert not list(tmp_path.rglob("*.sqlite*"))
    assert not (tmp_path / "store").exists()


@pytest.mark.req("SP-GEVANNI-74")
@pytest.mark.req("SP-GEVANNI-120")
@pytest.mark.req("SP-GEVANNI-182")
@pytest.mark.req("SP-GEVANNI-195")
@pytest.mark.req("SP-GEVANNI-196")
def test_embedded_auth_precedes_operations_and_sse_reads_the_same_record(http_boundary):
    """Only the authenticated owner receives the common job JSON and SSE snapshots."""
    sent = []
    config_calls = []
    delivered = []
    target_calls = []
    created = None
    private_key = "fake-private-user-key"

    def respond(request):
        assert private_key not in str(request.headers)
        assert private_key.encode() not in request.content
        sent.append(request.method)
        return fal_response(request)

    http_boundary(respond)

    def supply(request):
        config_calls.append(request)
        return CONFIG

    async def receive(delivery):
        delivered.append(delivery)
        for artifact in delivery.artifacts:
            assert b"".join([piece async for piece in artifact.chunks]) == b"generated"
        raise OSError(f"private sink text {private_key}")

    def authenticate(request):
        return {
            f"Bearer {private_key}": "owner",
            "Bearer other-test-key": "other",
        }.get(request.headers.get("Authorization"))

    def authorize(principal, target):
        target_calls.append((principal, target))
        return principal == "owner"

    service = JobService(result_sink=receive, provider_config=supply)
    operations = RecordingOperations(service)
    application = create_app(
        job_service=service, operations=operations, authenticate=authenticate, authorize=authorize
    )

    async def exercise():
        nonlocal created
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=application), base_url="http://service.test"
        ) as client:
            route = "/api/providers/fal/jobs"
            owner = {"Authorization": f"Bearer {private_key}"}
            assert (await client.post(route, json=job())).status_code == 401
            assert (
                await client.post(route, json=job(), headers={**owner, "Origin": "null"})
            ).status_code == 403
            assert operations.calls == [] and config_calls == [] and sent == []

            accepted = await client.post(route, json=job(), headers=owner)
            assert accepted.status_code == 202
            created = accepted.json()
            other = {"Authorization": "Bearer other-test-key"}
            status_url = created["status_url"]
            assert (await client.get(status_url, headers=other)).status_code == 403
            assert (await client.get(f"{status_url}/events", headers=other)).status_code == 403
            assert ("get_job", "other") not in operations.calls
            events = await client.get(f"{status_url}/events", headers=owner)
            state = await client.get(status_url, headers=owner)
            assert state.json() == sse_data(events)[-1]
            assert state.json()["tasks"][0]["error"]["kind"] == "storage"
            assert "private sink text" not in events.text + state.text
            assert private_key not in events.text + state.text
            assert set(item.phase for item in service.get_job(created["id"]).tasks[0].events) == {
                "accepted",
                "started",
                "submitted",
                "finished",
            }

    asyncio.run(exercise())
    assert config_calls[0].principal == "owner"
    assert len(delivered) == 1
    assert private_key not in json.dumps(delivered[0].record)


@pytest.mark.req("SP-GEVANNI-177")
def test_standard_capacity_error_is_identical_in_rest_and_sse(tmp_path, http_boundary):
    """A result that does not fit becomes a storage failure with the same reason in both APIs."""
    from gevanni.server import create_standard_app

    http_boundary(fal_response)
    app = create_standard_app(tmp_path, cache_max_bytes=4, provider_config=lambda _: CONFIG)

    async def exercise():
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://service.test"
            ) as client,
        ):
            accepted = (await client.post("/api/providers/fal/jobs", json=job())).json()
            url = accepted["status_url"]
            events = await client.get(f"{url}/events")
            state = (await client.get(url)).json()
            assert state == sse_data(events)[-1]
            (task,) = state["tasks"]
            assert task["status"] == "failed"
            assert task["error"]["reason"] == "capacity_exceeded"
            assert task["artifacts"] == []
            delete = await client.delete(url)
            assert delete.status_code == 200 and delete.json() == {"deleted": False}

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-176")
def test_fal_recovery_requires_model_when_reference_contains_only_an_operation_url(
    tmp_path, http_boundary
):
    """A fal recovery request needs a model even if it contains an operation URL."""
    from gevanni.server import create_standard_app

    sent = []

    def respond(request):
        sent.append(request)
        return fal_response(request)

    http_boundary(respond)
    app = create_standard_app(tmp_path, provider_config=lambda _: CONFIG)

    async def exercise():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://service.test",
        ) as client:
            value = reference()
            del value["model"]
            response = await client.post("/api/providers/fal/recover", json={"reference": value})
            assert response.status_code == 422, response.text
            assert response.json()["error"]["type"] == "interaction_reference"
            assert "model" in response.json()["error"]["message"]
            assert sent == []

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-182")
@pytest.mark.req("SP-GEVANNI-186")
def test_sse_disconnect_leaves_authoritative_attempt_state_in_rest(cli_service, monkeypatch):
    """A client can reconnect after restoring the accepted attempt from the REST snapshot."""
    import threading

    monkeypatch.setenv("FAL_KEY", "test-only")
    monkeypatch.setenv("FAL_QUEUE_RUN_HOST", "https://provider.test")
    waiting_for_result = threading.Event()
    release_result = threading.Event()

    async def respond(request):
        if request.url.path.endswith("/status"):
            waiting_for_result.set()
            while not release_result.is_set():
                await asyncio.sleep(0.01)
        return fal_response(request)

    service = cli_service(transport=httpx.MockTransport(respond))
    accepted = service.client.post("/api/providers/fal/jobs", json=job())
    assert accepted.status_code == 202
    url = accepted.json()["status_url"]
    try:
        with service.client.stream("GET", f"{url}/events") as events:
            assert events.status_code == 200
            assert waiting_for_result.wait(timeout=5)
            for line in events.iter_lines():
                if line.startswith("data: "):
                    data = json.loads(line[6:])
                    if data["tasks"][0]["reference"]:
                        break
        recovered = service.client.get(url).json()
        assert recovered["tasks"][0]["reference"]["request_id"] == "r1"
        assert {event["phase"] for event in recovered["tasks"][0]["attempts"][0]["events"]} == {
            "started",
            "accepted",
            "submitted",
        }
    finally:
        release_result.set()
    reconnected = service.client.get(f"{url}/events", headers={"Last-Event-ID": "ignored"})
    final = service.client.get(url).json()
    assert final["status"] == "completed"
    assert sse_data(reconnected)[-1] == final
    assert "id:" not in reconnected.text


@pytest.mark.req("SP-GEVANNI-196")
@pytest.mark.parametrize("operation", ["invalid_job", "missing_file"])
def test_rejected_credentials_precede_body_read_and_validation(operation):
    """An unauthenticated request is rejected before reading JSON or multipart data."""
    events = []

    def authenticate(request):
        events.append("authenticate")
        return None

    def authorize(*args):
        pytest.fail("Authorization ran for an unauthenticated caller")

    async def sink(*args):
        pytest.fail("An unauthenticated request reached the result sink")

    app = create_app(
        job_service=JobService(result_sink=sink),
        operations=object(),
        authenticate=authenticate,
        authorize=authorize,
    )

    async def observed_app(scope, receive, send):
        async def observe_body():
            events.append("read body")
            return await receive()

        await app(scope, observe_body, send)

    async def exercise():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=observed_app), base_url="http://service.test"
        ) as client:
            if operation == "invalid_job":
                response = await client.post(
                    "/api/providers/fal/jobs",
                    content=b"{",
                    headers={"Content-Type": "application/json"},
                )
            else:
                response = await client.post("/api/uploads", files={"unexpected": (None, "value")})

            assert response.status_code == 401, response.text
            assert response.headers["WWW-Authenticate"] == "Bearer"
            assert events == ["authenticate"]

    asyncio.run(exercise())
