import asyncio
import json
from contextlib import asynccontextmanager

import httpx
import pytest
from test_iterations import image_payload
from test_server_jobs import ServiceProvider, job, until

from gevanni.core.providers import ProviderRegistry
from gevanni.server import create_app


@asynccontextmanager
async def service(root, respond, limit):
    registry = ProviderRegistry()
    registry.register(ServiceProvider)

    class OtherProvider(ServiceProvider):
        name = "other"

    registry.register(OtherProvider)
    app = create_app(
        root, registry=registry, transport=httpx.MockTransport(respond), max_concurrency=limit
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://service.test"
        ) as client,
    ):
        yield client, app


async def submit(client, payload, provider="example"):
    r = await client.post(f"/api/providers/{provider}/jobs", json=payload)
    assert r.status_code == 202, r.text
    return r.json()["status_url"]


@pytest.mark.req("SP-GEVANNI-103")
@pytest.mark.parametrize("stage", ["poll", "download"])
def test_service_capacity_is_shared_across_providers_and_includes_downloads(
    tmp_path, monkeypatch, stage
):
    """Waiting and saving units from different submissions share two service slots."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")

    async def exercise():
        sent = []
        downloads = []
        release = asyncio.Event()

        async def respond(request):
            if request.method == "POST":
                sent.append(json.loads(request.content))
                n = len(sent)
                return httpx.Response(
                    200,
                    json={
                        "id": str(n),
                        "state": "waiting" if stage == "poll" else "ready",
                        "images": [{"url": f"https://cdn.test/{n}"}],
                    },
                )
            if request.url.path.startswith("/generations/"):
                downloads.append(request)
                await release.wait()
                n = request.url.path.rsplit("/", 1)[1]
                return httpx.Response(
                    200,
                    json={"id": n, "state": "ready", "images": [{"url": f"https://cdn.test/{n}"}]},
                )
            if stage == "download":
                downloads.append(request)
                await release.wait()
            return httpx.Response(200, content=b"image")

        async with service(tmp_path, respond, 2) as (client, app):
            a = await submit(client, job(iterations=3))
            b = await submit(client, job(iterations=3), "other")
            async with asyncio.timeout(2):
                while len(downloads) < 2:
                    await asyncio.sleep(0.001)
            assert len(sent) == 2
            assert (await client.get(a)).json()["status"] == "running"
            assert (await client.get(b)).json()["status"] == "running"
            assert (await client.delete(b)).status_code == 409
            assert len((await client.get("/api/jobs")).json()["jobs"]) == 2
            release.set()
            for url in (a, b):
                assert (await until(client, url, lambda b: b["status"] != "running"))[
                    "status"
                ] == "completed"
            assert len(sent) == 6

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-103")
def test_job_limit_does_not_reserve_unused_service_slots_and_waiting_cancel_stops_sends(
    tmp_path, monkeypatch
):
    """A serial job leaves spare slots for another job, including cancellation while queued."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")

    async def exercise():
        sent = []
        release = asyncio.Event()

        async def respond(request):
            if request.method == "POST" and request.url.path.endswith("generate"):
                prompt = json.loads(request.content)["prompt"]
                sent.append(prompt)
                await release.wait()
                return httpx.Response(200, json=image_payload(len(sent)))
            return httpx.Response(200, json={"id": "cancel", "state": "stopped"})

        async with service(tmp_path, respond, 8) as (client, app):
            a = await submit(
                client, job(iterations=10, max_concurrency=1, parameters={"prompt": "A"})
            )
            b = await submit(client, job(iterations=1, parameters={"prompt": "B"}))
            async with asyncio.timeout(2):
                while "B" not in sent:
                    await asyncio.sleep(0.001)
            assert sent.count("A") == 1
            await client.post(a + "/cancel")
            release.set()
            body = await until(client, a, lambda b: b["status"] != "running")
            assert sent.count("A") == 1
            assert all(g["result"]["status"] == "not_submitted" for g in body["generations"][1:])
            await until(client, b, lambda b: b["status"] != "running")

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-103")
@pytest.mark.parametrize("value", [0, -1, True, 1.5, "2"])
def test_service_rejects_non_positive_integer_capacity(tmp_path, value):
    """Programmatic app construction rejects invalid global limits before startup."""
    with pytest.raises(ValueError):
        create_app(tmp_path, max_concurrency=value)


@pytest.mark.req("SP-GEVANNI-103")
@pytest.mark.parametrize("outcome", ["ready", "failed", "exception", "timeout"])
def test_every_unit_outcome_releases_the_service_slot(tmp_path, monkeypatch, outcome):
    """Completion, provider failure, an exception and timeout all let a following unit run."""
    from test_server_jobs import ServiceModel

    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")

    class ShortModel(ServiceModel):
        poll_timeout = 0.005

    class ShortProvider(ServiceProvider):
        models = {ShortModel.app_id: ShortModel}

    async def exercise():
        sent = []

        async def respond(request):
            if request.method == "POST":
                sent.append(request)
                if len(sent) == 2:
                    return httpx.Response(200, json=image_payload(2))
                if outcome == "exception":
                    return httpx.Response(400, json={"error": {"message": "create failed"}})
                if outcome == "ready":
                    return httpx.Response(200, json=image_payload(1))
                return httpx.Response(
                    200,
                    json={"id": "first", "state": "waiting" if outcome == "timeout" else "failed"},
                )
            return httpx.Response(200, json={"id": "first", "state": "waiting"})

        registry = ProviderRegistry()
        registry.register(ShortProvider)
        app = create_app(
            tmp_path, registry=registry, transport=httpx.MockTransport(respond), max_concurrency=1
        )
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://service.test"
            ) as client,
        ):
            url = await submit(client, job(iterations=2))
            body = await until(client, url, lambda b: b["status"] != "running")
            assert len(sent) == 2
            assert body["generations"][1]["result"]["status"] == "completed"
            if outcome in {"exception", "timeout"}:
                assert body["generations"][0]["error"]
            else:
                assert body["generations"][0]["result"]["status"] == (
                    "completed" if outcome == "ready" else "failed"
                )

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-103")
@pytest.mark.req("SP-GEVANNI-104")
def test_explicit_fetch_waits_for_service_capacity_and_uses_integrity_finalization(
    tmp_path, monkeypatch
):
    """Recovery waits for a live unit and then records the saved output integrity."""
    import hashlib

    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")

    async def exercise():
        release = asyncio.Event()
        downloading = asyncio.Event()
        recovering = False
        requests = []

        async def respond(request):
            requests.append(request.url.path)
            if request.method == "POST":
                p = json.loads(request.content)["prompt"]
                return httpx.Response(
                    200,
                    json={"id": p, "state": "ready", "images": [{"url": f"https://cdn.test/{p}"}]},
                )
            if request.url.path == "/A" and not recovering:
                return httpx.Response(400, json={"error": {"message": "first save failed"}})
            if request.url.path == "/B":
                downloading.set()
                await release.wait()
                return httpx.Response(200, content=b"B")
            if request.url.path == "/generations/A":
                return httpx.Response(
                    200,
                    json={"id": "A", "state": "ready", "images": [{"url": "https://cdn.test/A"}]},
                )
            return httpx.Response(200, content=b"recovered")

        async with service(tmp_path, respond, 1) as (client, app):
            a = await submit(client, job(parameters={"prompt": "A"}))
            first = await until(client, a, lambda b: b["status"] != "running")
            assert first["generations"][0]["error"]
            b = await submit(client, job(parameters={"prompt": "B"}))
            await asyncio.wait_for(downloading.wait(), 2)
            recovering = True
            fetch = asyncio.create_task(client.post(a + "/fetch"))
            await asyncio.sleep(0)
            assert not fetch.done()
            assert "/generations/A" not in requests
            assert (await client.get(a)).json()["status"] == "running"
            assert (await client.delete(a)).status_code == 409
            release.set()
            result = await asyncio.wait_for(fetch, 3)
            assert result.status_code == 200, result.text
            generation = result.json()["generations"][0]
            artifact = generation["result"]["artifacts"][0]
            assert artifact["sha256"] == hashlib.sha256(b"recovered").hexdigest()
            assert artifact["size_bytes"] == 9
            assert generation["error"] is None
            after = (await client.post(a + "/cancel")).json()
            assert after["generations"][0]["result"]["artifacts"] == [artifact]
            await until(client, b, lambda b: b["status"] != "running")

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-103")
@pytest.mark.parametrize(
    "options,limit,success",
    [
        ([], 8, True),
        (["--max-concurrency", "2"], 2, True),
        (["--max-concurrency", "0"], None, False),
        (["--max-concurrency", "-1"], None, False),
        (["--max-concurrency", "1.5"], None, False),
    ],
)
def test_serve_accepts_positive_capacity_and_defaults_to_eight(
    tmp_path, monkeypatch, options, limit, success
):
    """The CLI passes an integer service limit and rejects nonpositive or fractional values."""
    import uvicorn
    from typer.testing import CliRunner

    from gevanni.cli import create_app as cli_app

    apps = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: apps.append(app))
    result = CliRunner().invoke(cli_app(), ["serve", "--root", str(tmp_path), *options])
    assert (result.exit_code == 0) is success, result.output
    if success:
        assert apps[0].state.max_concurrency == limit
    else:
        assert apps == []


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-103")
def test_fetch_still_in_progress_does_not_mark_generation_finished(tmp_path, monkeypatch):
    """An explicit fetch that still reports in progress leaves the generation unfinished."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    recovering = False

    def respond(request):
        if request.method == "POST":
            return httpx.Response(200, json={"id": "first", "state": "waiting"})
        if not recovering:
            return httpx.Response(400, json={"error": {"message": "poll failed"}})
        return httpx.Response(200, json={"id": "first", "state": "waiting"})

    async def exercise():
        nonlocal recovering
        async with service(tmp_path, respond, 1) as (client, app):
            url = await submit(client, job())
            await until(client, url, lambda b: b["status"] != "running")
            recovering = True
            fetched = await client.post(url + "/fetch")
            assert fetched.status_code == 200
            generation = fetched.json()["generations"][0]
            assert generation["result"]["status"] == "in_progress"
            assert generation["finished"] is False
            assert generation["error"] is None

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-68")
@pytest.mark.req("SP-GEVANNI-86")
@pytest.mark.req("SP-GEVANNI-103")
@pytest.mark.parametrize("restart", [False, True])
def test_cancel_interrupts_fetch_waiting_for_capacity_without_retrieving_or_saving(
    tmp_path, monkeypatch, restart
):
    """Cancel a queued fetch before another job releases capacity, including restored records."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")

    async def exercise():
        release = asyncio.Event()
        downloading = asyncio.Event()
        requests = []

        async def respond(request):
            requests.append((request.method, request.url.path))
            if request.url.path == "/generate":
                prompt = json.loads(request.content)["prompt"]
                return httpx.Response(
                    200,
                    json={
                        "id": prompt,
                        "state": "ready",
                        "images": [{"url": f"https://cdn.test/{prompt}"}],
                    },
                )
            if request.url.path == "/A":
                return httpx.Response(400, json={"error": {"message": "first save failed"}})
            if request.url.path == "/B":
                downloading.set()
                await release.wait()
                return httpx.Response(200, content=b"B")
            if request.url.path == "/generations/A/cancel":
                return httpx.Response(200, json={"id": "A", "state": "stopped"})
            assert request.url.path == "/generations/A"
            return httpx.Response(200, json=image_payload(1))

        async def cancel_queued_fetch(client, a):
            b = await submit(client, job(parameters={"prompt": "B"}))
            await asyncio.wait_for(downloading.wait(), 2)
            fetch = asyncio.create_task(client.post(a + "/fetch"))
            await until(client, a, lambda body: body["status"] == "running")
            assert (await client.get("/api/jobs")).status_code == 200
            assert (await client.delete(a)).status_code == 409
            cancel = asyncio.create_task(client.post(a + "/cancel"))
            try:
                response = await asyncio.wait_for(asyncio.shield(cancel), 0.2)
                assert response.status_code == 200, response.text
                assert (
                    response.json()["generations"][0]["cancellation"]["result"]["status"]
                    == "cancelled"
                )
                assert ("POST", "/generations/A/cancel") in requests
                assert (await client.get(b)).json()["status"] == "running"
                assert not release.is_set()
            finally:
                release.set()
                fetched, cancelled = await asyncio.wait_for(asyncio.gather(fetch, cancel), 3)
            assert fetched.status_code == cancelled.status_code == 200
            assert ("GET", "/generations/A") not in requests
            assert requests.count(("GET", "/A")) == 1
            generation = (await client.get(a)).json()["generations"][0]
            assert generation["result"]["artifacts"] == []
            await until(client, b, lambda body: body["status"] != "running")

        async with service(tmp_path, respond, 1) as (client, app):
            a = await submit(client, job(parameters={"prompt": "A"}))
            initial = await until(client, a, lambda body: body["status"] != "running")
            assert initial["generations"][0]["error"]["type"] == "accepted_interaction"
            if not restart:
                await cancel_queued_fetch(client, a)
        if restart:
            async with service(tmp_path, respond, 1) as (client, app):
                await cancel_queued_fetch(client, a)

    asyncio.run(exercise())
