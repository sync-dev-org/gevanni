"""Recorded MIME, provider format hints and continuation recovery use common task operations."""

import asyncio
from dataclasses import replace

import httpx
import pytest
from test_task_queue import TaskProvider, response, service, settled, submit


@pytest.mark.req("SP-GEVANNI-51")
@pytest.mark.req("SP-GEVANNI-70")
@pytest.mark.parametrize(
    ("mime,hint,suffix"),
    [
        (("audio/wav"), None, (".wav")),
        (("audio/mpeg"), None, (".mp3")),
        (("video/mp4"), None, (".mp4")),
        (("application/json"), None, (".json")),
        (("application/x-provider-binary"), ("glb"), (".glb")),
    ],
)
def test_recorded_format_is_delivered_from_a_store_outside_root(
    tmp_path, monkeypatch, mime, hint, suffix
):
    """Audio, video, JSON and opaque artifacts retain bytes, MIME and download extensions."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")

    class FormatProvider(TaskProvider):
        def interpret(self, payload):
            result = super().interpret(payload)
            return replace(
                result,
                media=tuple(
                    replace(item, mime_type=mime, extension_hint=hint) for item in result.media
                ),
            )

    async def exercise():
        async with service(
            tmp_path / ("root"),
            lambda r: response(count=1),
            provider=FormatProvider,
            store_dir=tmp_path / ("outside"),
        ) as (client, app):
            url = await submit(client)
            task = (await settled(client, app, url))["tasks"][0]
            artifact = task["artifacts"][0]
            delivered = await client.get(artifact["url"])
            assert delivered.content == b"generation 1 image 1"
            assert delivered.headers["content-type"].split(";")[0] == mime
            assert artifact["filename"].endswith(suffix)
            assert artifact["filename"] in delivered.headers["content-disposition"]
            assert not list((tmp_path / "outside/tmp").glob("lend-*"))

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-109")
@pytest.mark.req("SP-GEVANNI-110")
def test_recovery_cancels_an_upload_continuation_before_new_submission(tmp_path, monkeypatch):
    """An accepted task still awaiting upload is cancelled, then resent with its fixed seed."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    monkeypatch.setattr(
        TaskProvider,
        ("status_map"),
        {**TaskProvider.status_map, ("upload"): ("requires_continuation")},
    )
    calls = []

    def respond(request):
        calls.append((request.method, request.url.path))
        if request.method == "GET":
            return httpx.Response(200, json={"id": "7", "state": "upload"})
        if request.url.path.endswith("/cancel"):
            return httpx.Response(200, json={"id": "7", "state": "stopped"})
        return response(8, reference=True)

    async def exercise():
        async with service(tmp_path, lambda r: response(7, reference=True)) as (client, app):
            url = await submit(client)
            await settled(client, app, url)
            record = app.state.jobs.record(url.rsplit("/", 1)[1])
            task = record["tasks"][0]
            fixed = task["parameters"].copy()
            task.update(status="running", artifacts=[], completed_at=None)
            task["provider_result"]["status"] = "in_progress"
            task["attempts"][-1]["submitted_at"] = None
            app.state.jobs.store.write(record)
        async with service(tmp_path, respond) as (client, app):
            task = (await settled(client, app, url))["tasks"][0]
            assert task["status"] == "completed"
            assert task["parameters"] == fixed
            assert len(task["attempts"]) == 2
            assert task["attempts"][0]["cancellation"]["result"]["status"] == "cancelled"
            assert (await client.get(task[("artifacts")][0][("url")])).content == (
                b"generation 8 image 1"
            )

    asyncio.run(exercise())
    assert calls == [
        (("GET"), ("/generations/7")),
        (("POST"), ("/generations/7/cancel")),
        (("POST"), ("/generate")),
    ]
