import asyncio
import json
from contextlib import nullcontext
from dataclasses import asdict, replace
from threading import Event

import httpx
import pytest
from test_server_job_service import CONFIG, MODEL, discard, fal_response, job
from test_server_job_service import http_boundary as http_boundary

from gevanni.core import InteractionReference
from gevanni.server import (
    AttemptEvent,
    AttemptIdentity,
    JobService,
    JobSnapshot,
    ProviderResult,
    RecoveryResult,
    TaskSnapshot,
    create_app,
    standard_authenticate,
    standard_authorize,
)

TestClient = pytest.importorskip("fastapi.testclient").TestClient

RECORDED_REFERENCE = InteractionReference(
    "recorded-request", model="gemini-2.5-flash", deployment_id="recorded-deployment"
)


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


@pytest.mark.req("SP-GEVANNI-66")
@pytest.mark.req("SP-GEVANNI-68")
@pytest.mark.req("SP-GEVANNI-182")
def test_standard_queued_job_keeps_its_acceptance_time(cli_service, monkeypatch):
    """Lookup, live events and cancellation report when the queued job was accepted."""
    from gevanni.server import jobs

    provider_started = Event()
    release_provider = Event()
    accepted_at = "2030-01-02T03:04:05+00:00"
    clock = "2030-01-01T03:04:05+00:00"
    monkeypatch.setattr(jobs, "now", lambda: clock)

    async def respond(request):
        if request.method == "POST":
            assert json.loads(request.content)["prompt"] == "Occupy the only slot"
            provider_started.set()
            while not release_provider.is_set():
                await asyncio.sleep(0.01)
        return fal_response(request)

    service = cli_service(
        max_concurrency=1, provider_config=lambda _: CONFIG, transport=httpx.MockTransport(respond)
    )
    route = "/api/providers/fal/jobs"
    try:
        service.client.post(
            route, json=job(parameters={"prompt": "Occupy the only slot"})
        ).raise_for_status()
        assert provider_started.wait(timeout=5)
        clock = accepted_at
        response = service.client.post(route, json=job())
        assert response.status_code == 202
        url = response.json()["status_url"]
        clock = "2030-01-03T03:04:05+00:00"

        queued = service.client.get(url).raise_for_status().json()
        assert queued["status"] == "queued"
        assert queued["accepted_at"] == accepted_at
        with service.client.stream("GET", f"{url}/events") as events:
            assert events.status_code == 200
            data = (
                json.loads(line[6:]) for line in events.iter_lines() if line.startswith("data: ")
            )
            assert next(data) == queued
            cancelled = service.client.post(f"{url}/cancel").raise_for_status().json()
            assert cancelled["tasks"][0]["status"] == "not_submitted"
            assert cancelled["accepted_at"] == accepted_at
            assert list(data)[-1] == cancelled
    finally:
        release_provider.set()


@pytest.mark.req("SP-GEVANNI-66")
@pytest.mark.req("SP-GEVANNI-195")
@pytest.mark.parametrize(
    "accepted_at",
    [pytest.param("2001-02-03T04:05:06+00:00", id="recorded"), pytest.param(None, id="legacy")],
)
def test_embedded_job_responses_use_the_backend_acceptance_time(accepted_at):
    """The shared routes return the backend's recorded time or null for a legacy job."""

    async def exercise():
        read = asyncio.Event()
        fields = {} if accepted_at is None else {"accepted_at": accepted_at}
        snapshot = JobSnapshot("external-job", "fal", MODEL, "queued", (), **fields)

        class BackendOperations:
            async def get_job(self, job_id, *, principal):
                assert job_id == snapshot.job_id
                read.set()
                return snapshot

            async def cancel_job(self, job_id, *, principal):
                nonlocal snapshot
                assert job_id == snapshot.job_id
                snapshot = replace(snapshot, status="cancelled")
                return snapshot

        app = create_app(
            job_service=JobService(result_sink=discard),
            operations=BackendOperations(),
            authenticate=standard_authenticate,
            authorize=standard_authorize,
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://service.test"
        ) as client:
            url = "/api/jobs/external-job"
            queued = (await client.get(url)).raise_for_status().json()
            assert queued["status"] == "queued"
            assert queued["accepted_at"] == accepted_at
            read.clear()
            async with asyncio.timeout(5), asyncio.TaskGroup() as group:
                events = group.create_task(client.get(f"{url}/events"))
                await read.wait()
                cancelled = (await client.post(f"{url}/cancel")).raise_for_status().json()
            assert cancelled["status"] == "cancelled"
            assert cancelled["accepted_at"] == accepted_at
            assert sse_data(events.result().raise_for_status()) == [queued, cancelled]

    asyncio.run(exercise())


def recorded_job_client(*, events=(), result=None):
    task = TaskSnapshot(
        1, {}, None, None, "failed", events=events, result=result, reference=RECORDED_REFERENCE
    )
    snapshot = JobSnapshot("recorded-job", "litellm", RECORDED_REFERENCE.model, "failed", (task,))

    class BackendOperations:
        async def get_job(self, job_id, *, principal):
            assert job_id == snapshot.job_id
            return snapshot

        async def recover_result(self, provider, reference, *, principal, origin):
            assert provider == snapshot.provider
            assert reference == RECORDED_REFERENCE
            return RecoveryResult(
                ProviderResult("completed", reference.request_id, reference, None, {})
            )

    return TestClient(
        create_app(
            job_service=JobService(result_sink=discard),
            operations=BackendOperations(),
            authenticate=standard_authenticate,
            authorize=standard_authorize,
        )
    )


@pytest.mark.req("SP-GEVANNI-186")
@pytest.mark.req("SP-GEVANNI-195")
def test_embedded_job_status_exposes_a_reference_from_its_record():
    """A recorded reference is visible when the backend has no attempt events or result."""
    with recorded_job_client() as client:
        (task,) = client.get("/api/jobs/recorded-job").raise_for_status().json()["tasks"]

    assert task["reference"] == asdict(RECORDED_REFERENCE)
    assert task["request_id"] == RECORDED_REFERENCE.request_id
    assert task["attempts"] == []
    assert task["provider_result"] is None


@pytest.mark.req("SP-GEVANNI-186")
@pytest.mark.parametrize("has_result_reference", [True, False], ids=["result", "latest-event"])
def test_embedded_job_status_prefers_result_and_event_references(has_result_reference):
    """A result reference or the last event reference takes precedence over the record."""
    identity = AttemptIdentity("recorded-job", 1, "attempt-1")
    at = "2001-02-03T04:05:06+00:00"
    accepted = replace(RECORDED_REFERENCE, request_id="accepted-request")
    submitted = replace(RECORDED_REFERENCE, request_id="submitted-request")
    events = (
        AttemptEvent(identity, "accepted", at, "running", accepted),
        AttemptEvent(identity, "submitted", at, "running", submitted),
        AttemptEvent(identity, "finished", at, "failed"),
    )
    result_reference = (
        replace(RECORDED_REFERENCE, request_id="result-request") if has_result_reference else None
    )
    result = ProviderResult("failed", None, result_reference, None, {})
    expected = result_reference if result_reference is not None else submitted

    with recorded_job_client(events=events, result=result) as client:
        (task,) = client.get("/api/jobs/recorded-job").raise_for_status().json()["tasks"]

    assert task["reference"] == asdict(expected)
    assert task["request_id"] == expected.request_id


@pytest.mark.req("SP-GEVANNI-182")
@pytest.mark.req("SP-GEVANNI-186")
@pytest.mark.req("SP-GEVANNI-195")
@pytest.mark.parametrize(
    ("attempt_ids", "event_groups"),
    [
        pytest.param(("1", "2"), ((0,), (1,)), id="one-event-per-attempt"),
        pytest.param(("1", "1", "2", "2"), ((0, 1), (2, 3)), id="consecutive-events"),
        pytest.param(("2", "1", "2"), ((0, 2), (1,)), id="interleaved-events"),
    ],
)
def test_embedded_job_responses_keep_events_in_their_attempts(attempt_ids, event_groups):
    """REST and SSE return attempts by first appearance and every event in its original order."""
    events = tuple(
        AttemptEvent(
            AttemptIdentity("recorded-job", 1, attempt_id),
            "accepted",
            f"2001-02-03T04:05:0{index}+00:00",
            "running",
            replace(RECORDED_REFERENCE, request_id=f"r{attempt_id}"),
        )
        for index, attempt_id in enumerate(attempt_ids)
    )
    url = "/api/jobs/recorded-job"
    with recorded_job_client(events=events) as client:
        status = client.get(url).raise_for_status().json()
        stream = client.get(f"{url}/events").raise_for_status()

    assert sse_data(stream)[-1] == status
    (task,) = status["tasks"]
    assert task["attempts"] == [
        {"id": attempt_ids[group[0]], "events": [asdict(events[index]) for index in group]}
        for group in event_groups
    ]
    assert task["request_id"] == f"r{attempt_ids[-1]}"
    assert task["reference"] == asdict(events[-1].reference)


@pytest.mark.req("SP-GEVANNI-176")
def test_recovery_accepts_the_reference_from_embedded_job_status():
    """A client can submit the recorded reference directly to the recovery route."""
    with recorded_job_client() as client:
        status = client.get("/api/jobs/recorded-job").raise_for_status().json()
        (task,) = status["tasks"]
        response = client.post(
            f"/api/providers/{status['provider']}/recover", json={"reference": task["reference"]}
        )

    result = response.raise_for_status().json()["result"]
    assert result["status"] == "completed"
    assert result["reference"] == asdict(RECORDED_REFERENCE)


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


def _assert_job_rejected(tmp_path, provider, config, payload, location):
    from server_fixtures import standard_app

    sent = []

    def respond(request):
        sent.append(request.method)
        return httpx.Response(400, json={"message": "invalid job"})

    app = standard_app(
        tmp_path, provider_config=lambda _: config, transport=httpx.MockTransport(respond)
    )
    # Send an overflowing JSON number without converting it to a quoted string.
    body = json.dumps(payload).replace("Infinity", "1e999")
    route = f"/api/providers/{provider}/jobs"
    with TestClient(app, raise_server_exceptions=False) as client:
        responses = [
            client.post(url, content=body, headers={"content-type": "application/json"})
            for url in (f"{route}/validate", route)
        ]
    assert [response.status_code for response in responses] == [422, 422]
    for response in responses:
        error = response.json()["error"]
        assert error["type"] == "job_validation"
        (issue,) = error["issues"]
        assert issue["location"] == location
        assert issue["message"] and "input" not in issue
    assert sent == []


def _assert_topaz_job_rejected(tmp_path, payload, location):
    from gevanni.core import TopazConfig

    config = TopazConfig(api_key="a", base_url="https://provider.test")
    _assert_job_rejected(tmp_path, "topaz", config, payload, location)


@pytest.mark.req("SP-GEVANNI-66")
@pytest.mark.req("SP-GEVANNI-74")
@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("rate", ["inf", "1e999", "-inf", "NaN"])
def test_nonfinite_frame_rates_are_rejected_before_acceptance(tmp_path, topaz_express_job, rate):
    """Validation and submission reject a rate that would make job status unreadable."""
    topaz_express_job["parameters"]["output_frame_rate"] = rate
    _assert_topaz_job_rejected(tmp_path, topaz_express_job, ["output_frame_rate"])


@pytest.mark.req("SP-GEVANNI-66")
@pytest.mark.req("SP-GEVANNI-74")
@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("rate", [float("inf"), float("nan")])
def test_overridden_nonfinite_parameter_is_rejected(tmp_path, topaz_express_job, rate):
    """The submitted job must remain readable even if every cell replaces the original rate."""
    topaz_express_job["parameters"]["output_frame_rate"] = rate
    topaz_express_job["matrix_axes"] = {
        "mode": "cartesian",
        "axes": [{"field": "output_frame_rate", "values": [24]}],
    }
    _assert_topaz_job_rejected(tmp_path, topaz_express_job, ["parameters", "output_frame_rate"])


@pytest.mark.req("SP-GEVANNI-66")
@pytest.mark.req("SP-GEVANNI-74")
@pytest.mark.req("SP-GEVANNI-165")
def test_overridden_nonfinite_matrix_column_is_rejected(tmp_path, topaz_express_job):
    """A later column cannot hide a non-finite number in the submitted matrix."""
    topaz_express_job["matrix_axes"] = {
        "mode": "cartesian",
        "axes": [
            {
                "fields": ["output_frame_rate", "output_frame_rate"],
                "value_set": [[float("-inf"), 24]],
            }
        ],
    }
    _assert_topaz_job_rejected(
        tmp_path, topaz_express_job, ["matrix_axes", "axes", 0, "value_set", 0, 0]
    )


@pytest.mark.req("SP-GEVANNI-66")
@pytest.mark.req("SP-GEVANNI-74")
@pytest.mark.req("SP-GEVANNI-165")
def test_overridden_nonfinite_nested_axis_number_is_rejected(tmp_path, topaz_express_job):
    """A non-finite number in an unused axis value is located within the original object."""
    topaz_express_job["matrix_axes"] = {
        "mode": "cartesian",
        "axes": [
            {
                "field": "source_external",
                "values": [{"aws_credentials": {"duration": float("inf")}}],
            },
            {
                "field": "source_external",
                "values": [topaz_express_job["parameters"]["source_external"]],
            },
        ],
    }
    _assert_topaz_job_rejected(
        tmp_path,
        topaz_express_job,
        ["matrix_axes", "axes", 0, "values", 0, "aws_credentials", "duration"],
    )


CUT_EMOJI = "bird \ud83d"


@pytest.mark.req("SP-GEVANNI-66")
@pytest.mark.req("SP-GEVANNI-74")
@pytest.mark.parametrize(
    ("changes", "location"),
    [
        ({"parameters": {"prompt": CUT_EMOJI}}, ["parameters", "prompt"]),
        (
            {
                "parameters": {
                    "speakers": [
                        {"speaker_id": "A", "voice": "Kore"},
                        {"speaker_id": "B", "voice": "Puck"},
                    ],
                    "turns": [
                        {"speaker_id": "A", "text": "hello"},
                        {"speaker_id": "B", "text": "hi", "style_instructions": CUT_EMOJI},
                    ],
                }
            },
            ["parameters", "turns", 1, "style_instructions"],
        ),
        (
            {"matrix_axes": [{"field": "prompt", "values": ["hello", CUT_EMOJI]}]},
            ["matrix_axes", "axes", 0, "values", 1],
        ),
        (
            {
                "matrix_axes": [
                    {
                        "fields": ["prompt", "style_instructions"],
                        "value_set": [["hello", None], ["hello", CUT_EMOJI]],
                    }
                ]
            },
            ["matrix_axes", "axes", 0, "value_set", 1, 1],
        ),
        ({"client_metadata": {"notes": [CUT_EMOJI]}}, ["client_metadata", "notes", 0]),
        ({"parameters": {"prompt": "hello", CUT_EMOJI: "a"}}, ["parameters"]),
    ],
    ids=["field", "nested", "matrix_value", "matrix_row", "client_metadata", "field_name"],
)
def test_unpaired_surrogates_are_rejected_at_their_location(tmp_path, changes, location):
    """Text that no response could return is refused before any cell reaches the provider."""
    payload = {
        "app_id": "google/gemini-3.8-flash-lite-tts",
        "parameters": {"prompt": "hello", "style_instructions": "calm"},
        **changes,
    }
    if axes := payload.get("matrix_axes"):
        payload["matrix_axes"] = {"mode": "cartesian", "axes": axes}
    _assert_job_rejected(tmp_path, "fal", CONFIG, payload, location)


@pytest.mark.req("SP-GEVANNI-66")
def test_an_emoji_written_as_a_surrogate_pair_reaches_the_provider(tmp_path):
    """The JSON escape of a complete emoji is ordinary text in the request and the job status."""
    from server_fixtures import standard_app

    prompts = []

    def respond(request):
        if request.method == "POST":
            prompts.append(json.loads(request.content)["prompt"])
        return fal_response(request)

    app = standard_app(
        tmp_path, provider_config=lambda _: CONFIG, transport=httpx.MockTransport(respond)
    )
    body = json.dumps(job(parameters={"prompt": "bird \N{BIRD}"}))
    assert "\\ud83d\\udc26" in body
    with TestClient(app) as client:
        headers = {"content-type": "application/json"}
        route = "/api/providers/fal/jobs"
        assert client.post(f"{route}/validate", content=body, headers=headers).status_code == 200
        accepted = client.post(route, content=body, headers=headers)
        assert accepted.status_code == 202
        events = sse_data(client.get(f"{accepted.json()['status_url']}/events"))
    assert events[-1]["status"] == "completed"
    assert events[-1]["tasks"][0]["parameters"]["prompt"] == "bird \N{BIRD}"
    assert prompts == ["bird \N{BIRD}"]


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


@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.req("SP-GEVANNI-188")
@pytest.mark.req("SP-GEVANNI-200")
@pytest.mark.parametrize(
    "duration", [{}, {"duration": None}, {"duration": 60}], ids=["omitted", "null", "seconds"]
)
def test_job_and_axis_keep_only_the_supplied_credential_fields(
    tmp_path, renamed_topaz_provider, http_boundary, monkeypatch, duration
):
    """GET and job.json preserve omitted and explicit fields. Only resolved tasks add defaults."""
    from collections import UserDict

    from gevanni_cli import Client
    from server_fixtures import use_rest_providers

    from gevanni.core import Job, TopazConfig

    provider = renamed_topaz_provider
    use_rest_providers(monkeypatch, provider)
    app_id = "topaz/proteus/express"
    monkeypatch.setattr(provider.model_for(app_id), "poll_interval", 0)
    credentials = {"role_arn": "arn:example", "external_id": "a", **duration}
    expected = {"bucket_name": "outputs", "key": "out.mp4", "aws_credentials": credentials}
    parameters = {
        "source_external": {"presigned_url": "https://files.test/clip?signature=sample"},
        "source_container": "mp4",
        "output_width": 64,
        "output_height": 48,
        "destination_external": expected,
    }
    validated = provider.validate(Job(app_id=app_id, parameters=parameters))
    sent = []

    def respond(request):
        if request.method == "POST":
            sent.append(json.loads(request.content))
            return httpx.Response(200, json={"requestId": "accepted", "status": "processing"})
        return httpx.Response(200, json={"status": "complete"})

    http_boundary(respond)

    done = asyncio.Event()
    service = JobService(
        result_sink=discard,
        provider_config=lambda _: TopazConfig(api_key="a", base_url="https://provider.test"),
        on_attempt=lambda event: done.set() if event.phase == "finished" else None,
    )

    async def exercise(operations):
        app = create_app(
            job_service=service,
            operations=operations,
            authenticate=standard_authenticate,
            authorize=standard_authorize,
        )
        async with Client("http://service.test", transport=httpx.ASGITransport(app=app)) as client:
            for mapping in (dict, UserDict):
                destination = mapping(
                    expected, aws_credentials=validated.destination_external.aws_credentials
                )
                axis = {"field": "destination_external", "values": [destination]}
                payload = {
                    "app_id": app_id,
                    "parameters": {**parameters, "destination_external": destination},
                    "matrix_axes": {"mode": "cartesian", "axes": [axis]},
                }
                done.clear()
                accepted = await service.submit(provider.name, payload)
                await asyncio.wait_for(done.wait(), 6)
                status = await client.get_job(accepted.job_id)
                assert status["status"] == "completed"
                await client.export_job(accepted.job_id, out=tmp_path)
                saved = json.loads((tmp_path / accepted.job_id / "job.json").read_text())
                assert saved["job"] == status["job"] == accepted.job
                assert saved["job"]["parameters"]["destination_external"] == expected
                assert saved["job"]["matrix_axes"]["axes"][0]["values"] == [expected]
                (task,) = saved["tasks"]
                assert task["label"] == {"destination_external": expected}
                assert task["parameters"]["destination_external"] == {
                    "provider": "s3",
                    **expected,
                    "aws_credentials": {"duration": None, **credentials},
                }
        assert sent[0] == sent[1]

    asyncio.run(exercise(RecordingOperations(service)))


@pytest.mark.req("SP-GEVANNI-176")
@pytest.mark.req("SP-GEVANNI-182")
@pytest.mark.req("SP-GEVANNI-185")
@pytest.mark.req("SP-GEVANNI-169")
@pytest.mark.req("SP-GEVANNI-170")
@pytest.mark.req("SP-GEVANNI-190")
@pytest.mark.req("SP-GEVANNI-228")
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
@pytest.mark.req("SP-GEVANNI-170")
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
