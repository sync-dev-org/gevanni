"""The standard server lends uploaded inputs for the full lifetime of accepted jobs."""

import asyncio
import base64
import json

import httpx
import pytest
from test_library import image_response
from test_server_cache import DAY
from test_server_job_service import http_boundary as http_boundary

from gevanni.server import JobService, create_app, standard_authenticate, standard_authorize
from gevanni.server.cache import DiskCache
from gevanni.server.standard import _StandardOperations

pytest.importorskip("fastapi")


def job(parameters, **extra):
    return {"app_id": "gemini-nano-banana-2.1", "parameters": parameters, **extra}


@pytest.mark.req("SP-GEVANNI-181")
@pytest.mark.req("SP-GEVANNI-187")
def test_standard_jobs_keep_inputs_across_waiting_and_running(tmp_path, http_boundary, monkeypatch):
    """Two accepted jobs keep an expiring input, while a later submission must upload again."""
    monkeypatch.setenv("GEMINI_API_KEY", "test-only")
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", "https://provider.test")
    clock = [0]
    root = tmp_path / "cache"
    cache = DiskCache(
        root,
        max_bytes=10000,
        artifact_url=lambda key: f"/api/artifacts/{key}",
        clock=lambda: clock[0],
    )
    operations = _StandardOperations(tmp_path, cache)
    operations.service = JobService(
        result_sink=cache, max_concurrency=1, on_attempt=operations.attempt
    )
    app = create_app(
        job_service=operations.service,
        operations=operations,
        authenticate=standard_authenticate,
        authorize=standard_authorize,
    )

    async def exercise():
        reached = asyncio.Event()
        release = asyncio.Event()
        sent = []

        async def respond(request):
            sent.append(json.loads(request.content))
            reached.set()
            await release.wait()
            return httpx.Response(200, json=image_response(data=b"generated"))

        http_boundary(respond)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://service.test",
        ) as client:
            upload = await client.post(
                "/api/uploads", files={"file": ("original.png", b"input", "image/png")}
            )
            assert upload.status_code == 201
            reference = upload.json()["input"]
            key = reference["cache_id"]
            path = root / key / key
            payload = job({"prompt": "A bird", "images": [reference]})
            route = "/api/providers/gemini/jobs"
            first = await client.post(route, json=payload)
            assert first.status_code == 202
            await asyncio.wait_for(reached.wait(), timeout=5)
            second = await client.post(route, json=payload)
            assert second.status_code == 202
            try:
                clock[0] += DAY
                cache.sweep()
                expired = await client.post(route, json=payload)
                assert expired.status_code == 422, expired.text
                assert "expired" in expired.text
                assert len(sent) == 1
                assert path.read_bytes() == b"input"
            finally:
                release.set()
            for reply in (first, second):
                url = reply.json()["status_url"]
                await client.get(f"{url}/events")
                assert (await client.get(url)).json()["status"] == "completed"
            assert not path.exists()
        assert [base64.b64decode(data["input"][0]["content"][1]["data"]) for data in sent] == [
            b"input",
            b"input",
        ]

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-69")
@pytest.mark.req("SP-GEVANNI-187")
def test_mismatched_cache_identity_in_last_matrix_cell_does_not_submit(tmp_path, http_boundary):
    """A cache ID cannot be used as a reference to other bytes, even in a later matrix cell."""
    from gevanni.server import create_standard_app

    http_boundary(lambda request: pytest.fail("An invalid job was sent to the provider"))
    app = create_standard_app(tmp_path)

    async def exercise():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://service.test"
        ) as client:
            response = await client.post(
                "/api/uploads", files={"file": ("original.png", b"input", "image/png")}
            )
            reference = response.json()["input"]
            changed = {**reference, "filename": "other.png"}
            payload = job(
                {"prompt": "A bird", "images": [reference]},
                matrix_axes={
                    "mode": "cartesian",
                    "axes": [{"field": "images", "values": [None, [changed]]}],
                },
            )
            invalid = await client.post("/api/providers/gemini/jobs", json=payload)
            assert invalid.status_code == 422, invalid.text
            assert "cache_id" in invalid.text
            assert any(
                issue["location"][:2] == ["cells", 2] for issue in invalid.json()["error"]["issues"]
            )

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-181")
def test_expired_input_is_released_after_its_last_task_in_a_matrix(
    tmp_path, http_boundary, monkeypatch
):
    """Each cached input survives exactly the tasks that may still read its bytes."""
    monkeypatch.setenv("GEMINI_API_KEY", "test-only")
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", "https://provider.test")
    clock = [0]
    root = tmp_path / "cache"
    cache = DiskCache(
        root,
        max_bytes=10000,
        artifact_url=lambda key: f"/api/artifacts/{key}",
        clock=lambda: clock[0],
    )
    operations = _StandardOperations(tmp_path, cache)
    operations.service = JobService(
        result_sink=cache, max_concurrency=1, on_attempt=operations.attempt
    )
    app = create_app(
        job_service=operations.service,
        operations=operations,
        authenticate=standard_authenticate,
        authorize=standard_authorize,
    )

    async def exercise():
        arrived = asyncio.Queue()
        first, second, third = (asyncio.Event() for _ in range(3))
        stages = iter((first, second, third))

        async def respond(request):
            content = json.loads(request.content)["input"][0]["content"]
            value = base64.b64decode(content[1]["data"])
            arrived.put_nowait(value)
            await next(stages).wait()
            return httpx.Response(200, json=image_response(data=b"generated"))

        http_boundary(respond)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://service.test"
        ) as client:
            references = []
            paths = []
            for data in (b"first input", b"shared input"):
                response = await client.post(
                    "/api/uploads", files={"file": ("image.png", data, "image/png")}
                )
                references.append(response.json()["input"])
                key = references[-1]["cache_id"]
                paths.append(root / key / key)
            response = await client.post(
                "/api/providers/gemini/jobs",
                json=job(
                    {"prompt": "A bird", "images": [references[0]]},
                    matrix_axes={
                        "mode": "cartesian",
                        "axes": [
                            {
                                "field": "images",
                                "values": [[references[0]], [references[1]], [references[1]]],
                            }
                        ],
                    },
                ),
            )
            assert response.status_code == 202, response.text
            try:
                assert await asyncio.wait_for(arrived.get(), timeout=5) == b"first input"
                clock[0] = DAY
                cache.sweep()
                assert all(path.exists() for path in paths)

                first.set()
                assert await asyncio.wait_for(arrived.get(), timeout=5) == b"shared input"
                assert not paths[0].exists()
                assert paths[1].exists()

                second.set()
                assert await asyncio.wait_for(arrived.get(), timeout=5) == b"shared input"
                assert paths[1].exists()
            finally:
                first.set()
                second.set()
                third.set()
                await client.get(f"{response.json()['status_url']}/events")
            assert not paths[1].exists()

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-65")
@pytest.mark.req("SP-GEVANNI-69")
@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.parametrize(
    "case",
    ["second_image", "first_image", "matrix", "results", "input_files", "repeat", "overwritten"],
)
def test_each_image_uses_its_own_upload_id(tmp_path, http_boundary, case):
    """Only the upload ID supplied with each selected image can authorize reading its bytes."""
    from fastapi.testclient import TestClient
    from test_helper_operations import image_bytes

    from gevanni.core import GeminiConfig
    from gevanni.server import create_standard_app

    data = image_bytes()
    sent = []

    def respond(request):
        content = json.loads(request.content)["input"][0]["content"]
        sent.append([base64.b64decode(item["data"]) for item in content[1:]])
        return httpx.Response(200, json=image_response(data=data))

    http_boundary(respond)
    config = GeminiConfig(api_key="synthetic", base_url="https://provider.test")
    app = create_standard_app(tmp_path, provider_config=lambda _: config)
    route = "/api/providers/gemini/jobs"
    with TestClient(app) as client:
        uploaded = client.post("/api/uploads", files={"file": ("image.png", data, "image/png")})
        assert uploaded.status_code == 201
        complete = uploaded.json()["input"]
        permanent = {key: value for key, value in complete.items() if key != "cache_id"}
        parameters = {"prompt": "Bird", "images": [permanent]}
        payload = job(parameters)
        if case == "second_image":
            parameters["images"] = [complete, permanent]
        elif case == "first_image":
            parameters["images"] = [permanent, complete]
        elif case in {"matrix", "overwritten"}:
            parameters["images"] = [
                complete if case == "matrix" else {**complete, "cache_id": "expired"}
            ]
            replacement = permanent if case == "matrix" else complete
            payload["matrix_axes"] = {
                "mode": "cartesian",
                "axes": [{"field": "images", "values": [[replacement]]}],
            }
        elif case == "repeat":
            parameters["images"] = [complete, complete]
        else:
            payload[case] = [complete]

        validation = client.post(route + "/validate", json=payload)
        accepted = client.post(route, json=payload)
        if accepted.status_code == 202:
            url = accepted.json()["status_url"]
            client.get(url + "/events")
            assert client.get(url).json()["status"] == "completed"
        if case in {"repeat", "overwritten"}:
            assert (validation.status_code, accepted.status_code) == (200, 202)
            assert sent == [[data, data] if case == "repeat" else [data]]
        else:
            for response in (validation, accepted):
                assert response.status_code == 422, response.text
                assert "Upload the input" in response.text and "cache_id" in response.text
            assert sent == []
