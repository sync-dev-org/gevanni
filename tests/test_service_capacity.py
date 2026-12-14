import asyncio
import json
from contextlib import asynccontextmanager

import httpx
import pytest
from server_fixtures import standard_app
from test_iterations import image_payload
from test_server_jobs import ServiceProvider, job, until

from gevanni.core import ProviderRegistry


@asynccontextmanager
async def service(root, respond, limit):
    registry = ProviderRegistry()
    registry.register(ServiceProvider)

    class OtherProvider(ServiceProvider):
        name = "other"

    registry.register(OtherProvider)
    app = standard_app(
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
        release, started = asyncio.Event(), asyncio.Event()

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
                if len(downloads) == 2:
                    started.set()
                await release.wait()
                n = request.url.path.rsplit("/", 1)[1]
                return httpx.Response(
                    200,
                    json={"id": n, "state": "ready", "images": [{"url": f"https://cdn.test/{n}"}]},
                )
            if stage == "download":
                downloads.append(request)
                if len(downloads) == 2:
                    started.set()
                await release.wait()
            return httpx.Response(200, content=b"image")

        async with service(tmp_path, respond, 2) as (client, app):
            a = await submit(client, job(iterations=3))
            b = await submit(client, job(iterations=3), "other")
            await asyncio.wait_for(started.wait(), 30)
            assert len(sent) == 2
            assert (await client.get(a)).json()["status"] in {"queued", "in_progress"}
            assert (await client.get(b)).json()["status"] in {"queued", "in_progress"}
            release.set()
            for url in (a, b):
                assert (
                    await until(client, url, lambda b: b["status"] not in {"queued", "in_progress"})
                )["status"] == "completed"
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
        release, other_started = asyncio.Event(), asyncio.Event()

        async def respond(request):
            if request.method == "POST" and request.url.path.endswith("generate"):
                prompt = json.loads(request.content)["prompt"]
                sent.append(prompt)
                if prompt == "B":
                    other_started.set()
                await release.wait()
                return httpx.Response(200, json=image_payload(len(sent)))
            return httpx.Response(200, json={"id": "cancel", "state": "stopped"})

        async with service(tmp_path, respond, 8) as (client, app):
            a = await submit(
                client, job(iterations=10, max_concurrency=1, parameters={"prompt": "A"})
            )
            b = await submit(client, job(iterations=1, parameters={"prompt": "B"}))
            await asyncio.wait_for(other_started.wait(), 30)
            assert sent.count("A") == 1
            cancelling = asyncio.create_task(client.post(a + "/cancel"))
            try:
                await until(
                    client,
                    a,
                    lambda state: all(
                        task["status"] == "not_submitted" for task in state["tasks"][1:]
                    ),
                )
                assert sent.count("A") == 1
            finally:
                release.set()
            assert (await cancelling).status_code == 200
            body = await until(client, a, lambda b: b["status"] not in {"queued", "in_progress"})
            assert sent.count("A") == 1
            assert all(g["status"] == "not_submitted" for g in body["tasks"][1:])
            await until(client, b, lambda b: b["status"] not in {"queued", "in_progress"})

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-103")
@pytest.mark.parametrize("value", [0, -1, True, 1.5, "2"])
def test_service_rejects_non_positive_integer_capacity(tmp_path, value):
    """Programmatic app construction rejects invalid global limits before startup."""
    with pytest.raises(ValueError):
        standard_app(tmp_path, max_concurrency=value)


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
        app = standard_app(
            tmp_path, registry=registry, transport=httpx.MockTransport(respond), max_concurrency=1
        )
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://service.test"
            ) as client,
        ):
            url = await submit(client, job(iterations=2))
            body = await until(client, url, lambda b: b["status"] not in {"queued", "in_progress"})
            assert len(sent) == 2
            assert body["tasks"][1]["provider_result"]["status"] == "completed"
            if outcome in {"exception", "timeout"}:
                assert body["tasks"][0]["error"]
            else:
                assert body["tasks"][0]["provider_result"]["status"] == (
                    "completed" if outcome == "ready" else "failed"
                )

    asyncio.run(exercise())
