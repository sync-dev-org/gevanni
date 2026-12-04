"""Preserve server storage warnings and cancellation ordering across the task API change."""

import asyncio
import base64
import hashlib
import io
from dataclasses import replace

import httpx
import pytest
from PIL import Image
from test_task_queue import TaskProvider, job, service, settled, submit
from test_task_update_order import assert_persisted

from gevanni.server.store import JobStore


@pytest.mark.req("SP-GEVANNI-57")
@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.req("SP-GEVANNI-104")
def test_oversized_jpeg_metadata_keeps_original_bytes_digest_and_warning(tmp_path, monkeypatch):
    """An oversized Exif record leaves unchanged JPEG bytes and a durable warning."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    image = io.BytesIO()
    Image.new("RGB", (2, 2), "blue").save(image, "JPEG")
    original = image.getvalue()

    class JpegProvider(TaskProvider):
        def interpret(self, payload):
            result = super().interpret(payload)
            return replace(
                result, media=tuple(replace(m, mime_type="image/jpeg") for m in result.media)
            )

    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(
            200,
            json={
                "id": "large",
                "state": "ready",
                "images": [{"data": base64.b64encode(original).decode()}],
            },
        )

    async def check(client, app, body):
        task = body["tasks"][0]
        assert task["status"] == "completed"
        assert task["provider_result"]["status"] == "completed"
        assert task["error"] is None
        assert task["helper_warnings"]
        saved = JobStore(tmp_path).records[body["id"]]["tasks"][0]
        assert task["helper_warnings"] == saved["helper_warnings"]
        artifact = task["artifacts"][0]
        assert artifact["digest"] == "sha256:" + hashlib.sha256(original).hexdigest()
        assert artifact["size_bytes"] == len(original)
        assert (await client.get(artifact["url"])).content == original
        assert_persisted(tmp_path, body)

    async def exercise():
        async with service(tmp_path, respond, provider=JpegProvider) as (client, app):
            url = await submit(client, job(parameters={"prompt": "x" * 70000}))
            await check(client, app, await settled(client, app, url))
        async with service(tmp_path, respond, provider=JpegProvider) as (client, app):
            await check(client, app, (await client.get(url)).json())
        assert len(calls) == 1

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-68")
@pytest.mark.req("SP-GEVANNI-67")
@pytest.mark.parametrize("cancel_status", [200, 400])
def test_cancellation_reaches_id_returned_after_request_and_never_sends_siblings(
    tmp_path, monkeypatch, cancel_status
):
    """Cancellation during POST reaches the later ID, including rejected cancellation requests."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")

    async def exercise():
        started, release = asyncio.Event(), asyncio.Event()
        calls = []

        async def respond(request):
            calls.append((request.method, request.url.path))
            if request.url.path.endswith("/cancel"):
                return httpx.Response(cancel_status, json={"id": "late", "state": "stopped"})
            if request.method == "POST":
                started.set()
                await release.wait()
                return httpx.Response(200, json={"id": "late", "state": "waiting"})
            return httpx.Response(200, json={"id": "late", "state": "attention"})

        from test_task_update_order import AttentionProvider

        async with service(tmp_path, respond, provider=AttentionProvider) as (client, app):
            url = await submit(client, job(iterations=3, max_concurrency=1))
            await asyncio.wait_for(started.wait(), 30)
            try:
                cancelled = await client.post(url + "/cancel")
                assert cancelled.status_code == 200
                assert JobStore(tmp_path).records[cancelled.json()["id"]]["cancel_requested"]
                assert calls == [("POST", "/generate")]
            finally:
                release.set()
            body = await settled(client, app, url)
            assert [t["status"] for t in body["tasks"]] == [
                "cancelled" if cancel_status == 200 else "requires_action",
                "not_submitted",
                "not_submitted",
            ]
            task = assert_persisted(tmp_path, body)
            assert calls.count(("POST", "/generate")) == 1
            assert calls.count(("POST", "/generations/late/cancel")) == 1
            assert task["attempts"][0]["reference"]["request_id"] == "late"
            assert bool(task["cancellation"]["error"]) is (cancel_status != 200)

    asyncio.run(exercise())
