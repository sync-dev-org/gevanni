"""Runway retry and multipart behavior at the shared HTTP boundary."""

import asyncio
import json

import httpx
import pytest

from gevanni.core import (
    AcceptedInteractionError,
    APIError,
    InteractionReference,
    Job,
    Media,
    RunwayConfig,
    Session,
)

CONFIG = RunwayConfig(api_key="test-runway-api-key", base_url="https://runway.test")


@pytest.mark.req("SP-GEVANNI-36")
@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-47")
@pytest.mark.req("SP-GEVANNI-216")
@pytest.mark.parametrize("operation", ["run", "fetch_wait", "fetch_once"])
@pytest.mark.parametrize("outcome", ["timeout", "retry_then_404", "png"])
def test_runway_retains_task_when_resolving_output_format(monkeypatch, operation, outcome):
    """Keep the completed task and its costs even if the output headers never arrive or fail."""
    job = Job(
        app_id="text_to_image/gen4_image", parameters={"promptText": "Boat", "ratio": "1280:720"}
    )
    reference = InteractionReference("task", model=job.app_id)
    estimate = {"estimatedCost": {"credits": 5}}
    final = {"cost": {"credits": 4}, "layers": [{"name": "background"}]}
    events, paths, waits, streams = [], [], [], []

    async def sleep(delay):
        waits.append(delay)

    monkeypatch.setattr(asyncio, "sleep", sleep)

    class Output(httpx.AsyncByteStream):
        reads = 0
        closed = False

        async def __aiter__(self):
            self.reads += 1
            yield b"image"

        async def aclose(self):
            self.closed = True

    async def respond(request):
        paths.append(request.url.path)
        if request.url.path == "/v1/text_to_image":
            assert request.method == "POST"
            return httpx.Response(200, json={"id": "task", **estimate})
        assert request.method == "GET"
        if request.url.path == "/v1/tasks/task":
            if operation == "fetch_wait" and len(paths) == 1:
                return httpx.Response(200, json={"status": "RUNNING", **estimate})
            payload = {"status": "SUCCEEDED", "output": ["https://runway.test/opaque"], **final}
            if operation == "fetch_once":
                payload.update(estimate)
            return httpx.Response(200, json=payload)
        assert request.url.path == "/opaque"
        assert "Authorization" not in request.headers
        assert "X-Runway-Version" not in request.headers
        if outcome == "timeout":
            await asyncio.Event().wait()
        if outcome == "retry_then_404":
            if paths.count("/opaque") == 1:
                return httpx.Response(503, headers={"Retry-After": "7"})
            return httpx.Response(404, json={"error": "Output expired"})
        streams.append(Output())
        return httpx.Response(
            200, headers={"Content-Type": "Image/PNG; extra=example"}, stream=streams[-1]
        )

    async def exercise():
        async with (
            asyncio.timeout(2),
            Session(
                "runway",
                config=CONFIG,
                transport=httpx.MockTransport(respond),
                poll_timeout=0.05 if outcome == "timeout" else 30,
            ) as session,
        ):
            if operation == "run":
                request = session.run(job, on_event=events.append)
            else:
                request = session.fetch(reference, wait=operation == "fetch_wait")
            if outcome == "png":
                result = await request
                (artifact,) = result.artifacts
                assert artifact.mime_type == "image/png"
                assert Media(artifact.mime_type, data=b"").extension == ".png"
                (probe,) = streams
                assert probe.closed and probe.reads == 0
                async with artifact.open() as chunks:
                    assert b"".join([chunk async for chunk in chunks]) == b"image"
                assert [stream.reads for stream in streams] == [0, 1]
                return result
            with pytest.raises(AcceptedInteractionError) as caught:
                await request
            error = caught.value
            assert error.reference == reference
            assert (error.request_id, error.status) == ("task", "completed")
            if outcome == "timeout":
                assert "Timed out" in str(error.cause)
            else:
                assert isinstance(error.cause, APIError)
                assert error.cause.status_code == 404
                assert waits[-1] >= 7
            return error.result

    result = asyncio.run(exercise())
    assert result.reference == reference
    assert (result.request_id, result.status, result.provider_status) == (
        "task",
        "completed",
        "SUCCEEDED",
    )
    assert result.metadata["estimatedCost"] == estimate["estimatedCost"]
    assert result.metadata["cost"] == final["cost"]
    assert result.metadata["layers"] == final["layers"]
    assert paths.count("/v1/text_to_image") == (1 if operation == "run" else 0)
    assert paths.count("/v1/tasks/task") == (2 if operation == "fetch_wait" else 1)
    assert paths.count("/opaque") == (1 if outcome == "timeout" else 2)
    if operation == "run":
        assert [event.kind for event in events] == ["accepted", "submitted", "finished"]
        assert events[-1].result == result
        if outcome == "png":
            assert events[-1].error is None
        else:
            assert isinstance(events[-1].error, AcceptedInteractionError)
            assert events[-1].error.result == result


@pytest.mark.req("SP-GEVANNI-124")
@pytest.mark.req("SP-GEVANNI-216")
def test_runway_uses_artifact_content_type_when_url_has_no_extension():
    """Deliver the MIME from HTTP with the streamed content of an extensionless output."""
    artifact_reads = []

    class MediaStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            artifact_reads.append("read")
            yield b"media"

    def respond(request):
        if request.url.path == "/v1/tasks/task":
            return httpx.Response(
                200,
                json={
                    "status": "SUCCEEDED",
                    "output": [
                        "https://cdn.test/opaque?download=1",
                        "https://cdn.test/named.glb",
                    ],
                },
            )
        assert request.method == "GET"
        assert request.url.path == "/opaque"
        assert "Authorization" not in request.headers
        assert "X-Runway-Version" not in request.headers
        return httpx.Response(
            200, headers={"Content-Type": "Image/PNG; extra=example"}, stream=MediaStream()
        )

    async def run():
        async with Session(
            "runway", config=CONFIG, transport=httpx.MockTransport(respond)
        ) as session:
            completed = await session.fetch("task")
            opaque, named = completed.artifacts
            assert opaque.mime_type == "image/png"
            assert named.mime_type == "model/gltf-binary"
            assert named.extension_hint == ".glb"
            assert artifact_reads == []
            async with opaque.open() as chunks:
                assert b"".join([chunk async for chunk in chunks]) == b"media"

    asyncio.run(run())
    assert artifact_reads == ["read"]


@pytest.mark.req("SP-GEVANNI-216")
@pytest.mark.parametrize("status", [429, 502, 503, 504])
def test_runway_retries_task_and_output_respecting_retry_after(monkeypatch, status):
    """Retry task GET and artifact GET while honoring Retry-After on both."""
    sleeps = []

    async def sleep(delay):
        sleeps.append(delay)

    monkeypatch.setattr("gevanni.core.http.asyncio.sleep", sleep)
    attempts = {}

    def respond(request):
        path = request.url.path
        attempts[path] = attempts.get(path, 0) + 1
        if attempts[path] == 1:
            retry_after = "7" if path.startswith("/v1/") else "9"
            return httpx.Response(status, headers={"Retry-After": retry_after})
        if path.startswith("/v1/"):
            return httpx.Response(
                200,
                json={
                    "status": "SUCCEEDED",
                    "output": ["https://cdn.test/clip.mp4"],
                },
            )
        return httpx.Response(200, content=b"video")

    async def run():
        async with Session(
            "runway", config=CONFIG, transport=httpx.MockTransport(respond)
        ) as session:
            completed = await session.fetch("task")
            async with completed.artifacts[0].open() as chunks:
                assert b"".join([chunk async for chunk in chunks]) == b"video"

    asyncio.run(run())
    assert attempts == {"/v1/tasks/task": 2, "/clip.mp4": 2}
    assert len(sleeps) == 2
    assert sleeps[0] >= 7
    assert sleeps[1] >= 9


@pytest.mark.req("SP-GEVANNI-217")
def test_runway_streams_a_200_mb_form_without_buffering_before_send(tmp_path, monkeypatch):
    """A 200 MB input reaches the HTTP transport as bounded multipart chunks."""
    source = tmp_path / "image.png"
    length = 200_000_000
    with source.open("wb") as file:
        file.truncate(length)

    async def skip_poll(delay):
        pass

    monkeypatch.setattr("gevanni.core.runner.asyncio.sleep", skip_poll)

    class PartialTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request):
            if request.url.path == "/form":
                assert int(request.headers["Content-Length"]) > length
                with pytest.raises(httpx.RequestNotRead):
                    _ = request.content
                chunks = request.stream.__aiter__()
                try:
                    sample = [await anext(chunks) for _ in range(8)]
                    assert max(map(len, sample)) <= 64 * 1024
                    assert any(len(chunk) == 64 * 1024 for chunk in sample)
                finally:
                    await chunks.aclose()
                return httpx.Response(204)
            if request.url.path == "/v1/uploads":
                return httpx.Response(
                    200,
                    json={
                        "uploadUrl": "https://upload.test/form",
                        "fields": {"key": "asset"},
                        "runwayUri": "runway://uploaded",
                    },
                )
            if request.url.path == "/v1/image_to_video":
                assert json.loads(request.content)["promptImage"] == "runway://uploaded"
                return httpx.Response(200, json={"id": "task"})
            return httpx.Response(200, json={"status": "FAILED"})

    async def run():
        async with Session("runway", config=CONFIG, transport=PartialTransport()) as session:
            return await session.run(
                Job(
                    app_id="image_to_video/gen4_turbo",
                    parameters={
                        "ratio": "1280:720",
                        "promptImage": source,
                    },
                )
            )

    assert asyncio.run(run()).status == "failed"
