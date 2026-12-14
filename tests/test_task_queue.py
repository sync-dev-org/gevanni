"""Public job and artifact behavior with the standard file cache."""

import asyncio
import base64
from contextlib import asynccontextmanager

import httpx
import pytest
from provider_example import ExampleModel
from server_fixtures import standard_app
from test_provider_declarations import ExampleProvider

from gevanni.core import InteractionReference, ProviderRegistry


class TaskModel(ExampleModel):
    seed_field = "seed"
    seed: int | None = None
    poll_interval = 0


class TaskProvider(ExampleProvider):
    models = {TaskModel.app_id: TaskModel}

    def interpret(self, payload):
        from dataclasses import replace

        result = super().interpret(payload)
        return replace(
            result, reference=InteractionReference(result.request_id, model=TaskModel.app_id)
        )


def job(**changes):
    return {"app_id": TaskModel.app_id, "parameters": {"prompt": "Bird"}, **changes}


def response(number=1, *, count=2, duplicate=False, reference=False):
    return httpx.Response(
        200,
        json={
            "id": str(number) if reference else None,
            "state": "ready",
            "images": [
                {
                    "data": base64.b64encode(
                        f"generation {number} image {1 if duplicate else i}".encode()
                    ).decode()
                }
                for i in range(1, count + 1)
            ],
        },
    )


@asynccontextmanager
async def service(root, respond, *, cache_dir=None, limit=8, provider=TaskProvider):
    registry = ProviderRegistry()
    registry.register(provider)
    app = standard_app(
        root,
        registry=registry,
        transport=httpx.MockTransport(respond),
        cache_dir=cache_dir,
        max_concurrency=limit,
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://service.test"
        ) as client,
    ):
        yield client, app


async def submit(client, payload=None):
    result = await client.post("/api/providers/example/jobs", json=payload or job())
    assert result.status_code == 202, result.text
    return result.json()["status_url"]


async def settled(client, app, url):
    async with asyncio.timeout(30):
        while True:
            result = await client.get(url)
            assert result.status_code == 200, result.text
            state = result.json()
            if state["status"] not in {"queued", "in_progress", "running"}:
                return state
            await asyncio.sleep(0.01)


@pytest.fixture(autouse=True)
def credentials(monkeypatch):
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")


@pytest.mark.req("SP-GEVANNI-70")
def test_duplicate_bytes_keep_two_artifacts_and_stream_from_external_cache(tmp_path):
    """Matching bytes have distinct artifact positions, with MIME and range support."""

    async def exercise():
        async with service(
            tmp_path / "root", lambda r: response(duplicate=True), cache_dir=tmp_path / "outside"
        ) as (client, app):
            url = await submit(client)
            body = await settled(client, app, url)
            artifacts = body["tasks"][0]["artifacts"]
            assert [a["number"] for a in artifacts] == [1, 2]
            assert artifacts[0]["url"] != artifacts[1]["url"]
            result = await client.get(artifacts[0]["url"], headers={"Range": "bytes=0-9"})
            assert result.status_code == 206
            assert result.content == b"generation"
            assert result.headers["content-type"].startswith("image/png")
            rejected = await client.get(artifacts[0]["url"], headers={"Range": "bytes=9999-"})
            assert rejected.status_code == 416

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-70")
@pytest.mark.parametrize("failure", ["disconnect", "exception"])
def test_path_lease_spans_send_and_is_returned_when_send_fails(tmp_path, failure):
    """Even an aborted HTTP body keeps its borrowed path until send has unwound."""
    from contextlib import contextmanager

    from test_server_cache import DAY, cache_id, delivery

    from gevanni.server.cache import DiskCache
    from gevanni.server.responses import ArtifactResponse
    from gevanni.server.rest import ArtifactFile

    clock = [0]
    cache = DiskCache(
        tmp_path, max_bytes=100, artifact_url=lambda key: f"/files/{key}", clock=lambda: clock[0]
    )
    key = cache_id(asyncio.run(cache(delivery(b"bytes"))).artifact_refs[0])
    path = tmp_path / key / key

    @contextmanager
    def lease():
        with cache.open_artifact(key) as value:
            yield ArtifactFile(value.path, value.mime_type)

    response = ArtifactResponse(lease)
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/",
        "headers": [],
        "extensions": {},
        "asgi": {"spec_version": "2.4"},
    }

    async def exercise():
        async def receive():
            return {"type": "http.disconnect"}

        async def send(message):
            clock[0] = DAY
            cache.sweep()
            assert path.read_bytes() == b"bytes"
            if message["type"] == "http.response.body":
                if failure == "disconnect":
                    raise asyncio.CancelledError()
                raise OSError("disconnected")

        with pytest.raises(asyncio.CancelledError if failure == "disconnect" else OSError):
            await response(scope, receive, send)

    asyncio.run(exercise())
    assert not path.exists()
