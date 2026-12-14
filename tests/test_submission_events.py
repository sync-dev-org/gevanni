import asyncio

import httpx
import pytest
from provider_example import ExampleConfig
from task_support import artifact_bytes
from test_iterations import image_payload
from test_provider_declarations import ExampleProvider
from test_topaz import video_parameters

from gevanni.core import AcceptedInteractionError, InteractionReference, Session, TopazConfig
from gevanni.core.providers.topaz import TopazProvider
from gevanni.server import Job


@pytest.mark.req("SP-GEVANNI-109")
@pytest.mark.req("SP-GEVANNI-61")
@pytest.mark.parametrize(
    "route,failure",
    [
        ("normal", None),
        ("express", None),
        ("external", None),
        ("normal", "put"),
        ("normal", "complete"),
        ("express", "put"),
    ],
)
def test_submitted_event_follows_all_video_requests(tmp_path, route, failure):
    """Submission is reported once after every required request, never after a failed upload."""
    source = tmp_path / "input.mp4"
    source.write_bytes(b"source")
    requests, events, checkpoints = [], [], []

    def respond(request):
        requests.append((request.method, request.url.path))
        if request.method == "POST":
            return httpx.Response(
                200, json={"requestId": "video", "uploadUrls": ["https://store.test/put"]}
            )
        if request.url.path.endswith("/accept"):
            return httpx.Response(202, json={"urls": ["https://store.test/put"]})
        if request.method == "PUT":
            return httpx.Response(400 if failure == "put" else 200, headers={"ETag": "part"})
        if request.url.path.endswith("/complete-upload/"):
            return httpx.Response(400 if failure == "complete" else 202)
        return httpx.Response(200, json={"status": "failed"})

    def observe(event):
        events.append(event)
        if event.kind == "submitted":
            checkpoints.append(list(requests))
            raise RuntimeError("Observer storage failed")

    async def exercise():
        app_id = "topaz/proteus" if route == "normal" else "topaz/proteus/express"
        parameters = video_parameters(source)
        if route == "external":
            parameters.pop("source_path")
            parameters["source_external"] = {"presigned_url": "https://store.test/source"}
        async with Session(
            TopazProvider,
            config=TopazConfig("key", "https://topaz.test"),
            transport=httpx.MockTransport(respond),
            poll_interval=0,
        ) as session:
            if failure and route != "external":
                with pytest.raises(AcceptedInteractionError) as caught:
                    await session.run(Job(app_id=app_id, parameters=parameters), on_event=observe)
                assert caught.value.request_id == "video"
            else:
                result = await session.run(
                    Job(app_id=app_id, parameters=parameters), on_event=observe
                )
                assert result.request_id == "video"
                assert result.status == "failed"
        submitted = [e for e in events if e.kind == "submitted"]
        expected = 0 if failure and route != "external" else 1
        assert len(submitted) == expected
        if expected:
            assert submitted[0].job.app_id == app_id
            assert submitted[0].result.reference.model == app_id
            assert (
                checkpoints[0][-1]
                == (
                    {
                        "normal": ("PATCH", "/video/video/complete-upload/"),
                        "express": ("PUT", "/put"),
                        "external": ("POST", "/video/express"),
                    }[route]
                )
            )
        assert events[0].kind == "accepted"
        assert events[-1].kind == "finished"

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-109")
@pytest.mark.parametrize("asynchronous", [False, True])
@pytest.mark.parametrize("failure", [RuntimeError, asyncio.CancelledError])
def test_synchronous_submission_event_preserves_result_when_observer_fails(asynchronous, failure):
    """A synchronous completed response reports submission before its final result."""
    events = []

    def observe(event):
        events.append(event)
        if event.kind == "submitted":
            raise failure("cannot persist")

    async def async_observe(event):
        observe(event)

    async def exercise():
        async with Session(
            ExampleProvider,
            config=ExampleConfig("key", "https://example.test"),
            transport=httpx.MockTransport(
                lambda r: httpx.Response(200, json={**image_payload(1), "id": None})
            ),
        ) as session:
            result = await session.run(
                Job(app_id="example-image", parameters={"prompt": "Bird"}),
                on_event=async_observe if asynchronous else observe,
            )
            assert [e.kind for e in events] == ["submitted", "finished"]
            assert events[0].result.request_id is None
            assert await artifact_bytes(result.artifacts[0]) == b"image 1"

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-110")
@pytest.mark.parametrize(
    "fields,status",
    [
        ({"uploadId": "u"}, "requires_continuation"),
        ({"urls": ["https://store.test/put"]}, "requires_continuation"),
        ({}, "in_progress"),
    ],
)
def test_topaz_fetch_distinguishes_source_upload_wait(fields, status):
    """Video upload attributes identify continuation and preserve the original provider word."""

    async def exercise():
        async with Session(
            TopazProvider,
            config=TopazConfig("key", "https://topaz.test"),
            transport=httpx.MockTransport(
                lambda r: httpx.Response(200, json={"status": "processing", **fields})
            ),
        ) as session:
            result = await session.fetch(InteractionReference("video", model="topaz/proteus"))
        assert result.status == status
        assert result.provider_status == "processing"

    asyncio.run(exercise())
