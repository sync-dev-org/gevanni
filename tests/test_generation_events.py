import asyncio
import json

import httpx
import pytest
from test_iterations import SeedProvider, example_session, image_payload
from test_matrix import matrix_job
from test_topaz import video_parameters

from gevanni.core import AcceptedInteractionError, APIError, OperationNotSupportedError, TopazConfig
from gevanni.server import GenerationBatchError, Job, Output, Session


@pytest.mark.req("SP-GEVANNI-67")
@pytest.mark.req("SP-GEVANNI-42")
@pytest.mark.req("SP-GEVANNI-43")
def test_completed_and_failed_iterations_are_notified_while_a_sibling_is_running():
    """Accepted references and individual outcomes arrive before the batch finishes."""

    async def exercise():
        release = asyncio.Event()
        first_two_finished = asyncio.Event()
        events = []
        sent = []

        def observe(event):
            events.append(event)
            if sum(item.kind == "finished" for item in events) == 2:
                first_two_finished.set()

        async def respond(request):
            if request.method == "POST":
                sent.append(json.loads(request.content))
                return httpx.Response(200, json={"id": f"image-{len(sent)}", "state": "waiting"})
            if request.url.path.endswith("image-2"):
                return httpx.Response(
                    400, json={"error": {"code": "BAD", "message": "synthetic-key"}}
                )
            if request.url.path.endswith("image-3"):
                await release.wait()
            return httpx.Response(200, json=image_payload(int(request.url.path.rsplit("-", 1)[1])))

        async with example_session(respond, SeedProvider) as session:
            task = asyncio.create_task(
                session.run_all(
                    Job(app_id="example-image", parameters={"prompt": "image"}, iterations=3),
                    on_event=observe,
                )
            )
            try:
                await asyncio.wait_for(first_two_finished.wait(), 2)
                assert not task.done()
                accepted = [event for event in events if event.kind == "accepted"]
                assert [event.iteration for event in accepted] == [1, 2, 3]
                assert all(event.cell is None and event.error is None for event in accepted)
                assert [event.result.reference.model for event in accepted] == ["example-image"] * 3
                assert [event.result.request_id for event in accepted] == [
                    "image-1",
                    "image-2",
                    "image-3",
                ]
                assert len({event.result.metadata["seed"] for event in accepted}) == 3
                for event, payload in zip(accepted, sent, strict=True):
                    assert event.job.parameters["noise_seed"] == payload["noise_seed"]
                    assert event.result.metadata["seed"] == payload["noise_seed"]
                    assert event.result.metadata["submitted_at"]
                    assert event.job.iterations == 1
                finished = {event.iteration: event for event in events if event.kind == "finished"}
                assert finished[1].result.artifacts[0].data == b"image 1"
                assert isinstance(finished[2].error, AcceptedInteractionError)
                assert finished[2].error.reference == accepted[1].result.reference
                assert isinstance(finished[2].error.cause, APIError)
                assert finished[2].error.cause.message == "[REDACTED]"
                release.set()
                with pytest.raises(GenerationBatchError) as caught:
                    await asyncio.wait_for(task, 2)
                assert [
                    result.request_id if result else None for result in caught.value.results
                ] == ["image-1", None, "image-3"]
                assert isinstance(caught.value.errors[1], AcceptedInteractionError)
            finally:
                release.set()
                if not task.done():
                    task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-67")
@pytest.mark.parametrize("asynchronous", [False, True])
@pytest.mark.parametrize("observer_error", [RuntimeError, asyncio.CancelledError])
def test_synchronous_completion_and_observer_failure_preserve_the_result(
    asynchronous, observer_error
):
    """A synchronous result has a finished event only, even if its observer fails."""
    events = []

    def observe(event):
        events.append(event)
        raise observer_error("observer unavailable")

    async def async_observe(event):
        await asyncio.sleep(0)
        observe(event)

    def respond(request):
        return httpx.Response(200, json={**image_payload(1), "id": None})

    async def exercise():
        async with example_session(respond) as session:
            result = await session.run(
                Job(app_id="example-image", parameters={"prompt": "image"}),
                on_event=async_observe if asynchronous else observe,
            )
        from gevanni.server import GenerationEvent

        assert isinstance(events[0], GenerationEvent)
        assert [(event.kind, event.iteration, event.cell) for event in events] == [
            ("submitted", 1, None),
            ("finished", 1, None),
        ]
        assert events[-1].result == result
        assert result.status == "completed"
        assert result.request_id is None
        assert result.artifacts[0].data == b"image 1"

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-67")
@pytest.mark.parametrize("express", [False, True])
@pytest.mark.parametrize("failure", [None, "upload"])
def test_topaz_notifies_before_followup_requests_and_retains_reference_on_failure(
    tmp_path, express, failure
):
    """Topaz reports its ID before accept/upload and keeps it through observer/upload failures."""
    source = tmp_path / "source.mp4"
    source.write_bytes(b"video")

    async def exercise():
        events = []
        uploading = asyncio.Event()
        release = asyncio.Event()

        async def observe(event):
            await asyncio.sleep(0)
            events.append(event)
            raise RuntimeError("failed to persist notification")

        async def respond(request):
            if request.method == "POST":
                return httpx.Response(
                    200,
                    json={
                        "requestId": "known-video",
                        "uploadUrls": ["https://storage.test/upload"],
                        "estimates": {"credits": 2},
                    },
                )
            if request.url.path.endswith("/accept"):
                assert events[0].kind == "accepted"
                return httpx.Response(200, json={"urls": ["https://storage.test/upload"]})
            if request.method == "PUT":
                uploading.set()
                await release.wait()
                return httpx.Response(400 if failure else 200, headers={"etag": "part-1"})
            if request.url.path.endswith("/complete-upload/"):
                return httpx.Response(200, json={})
            assert request.url.path == "/video/known-video/status"
            return httpx.Response(200, json={"status": "failed"})

        async with Session(
            "topaz",
            config=TopazConfig(api_key="synthetic-key", base_url="https://topaz.test/"),
            transport=httpx.MockTransport(respond),
            poll_interval=0,
        ) as session:
            task = asyncio.create_task(
                session.run(
                    Job(
                        app_id="topaz/proteus",
                        parameters=video_parameters(source, express=express),
                    ),
                    on_event=observe,
                )
            )
            try:
                await asyncio.wait_for(uploading.wait(), 2)
                assert not task.done()
                assert len(events) == 1
                accepted = events[0]
                assert (accepted.kind, accepted.iteration, accepted.cell) == ("accepted", 1, None)
                assert accepted.result.reference.request_id == "known-video"
                assert accepted.result.reference.model == "topaz/proteus"
                assert accepted.result.metadata["estimates"] == {"credits": 2}
                release.set()
                if failure:
                    with pytest.raises(AcceptedInteractionError) as caught:
                        await asyncio.wait_for(task, 2)
                    assert caught.value.reference == accepted.result.reference
                    assert isinstance(caught.value.cause, APIError)
                    assert events[1].error.reference == accepted.result.reference
                else:
                    result = await asyncio.wait_for(task, 2)
                    assert result.status == "failed"
                    assert result.reference == accepted.result.reference
                    assert events[-1].result == result
                    assert events[-1].error is None
                assert [event.kind for event in events] == (
                    ["accepted", "finished"] if failure else ["accepted", "submitted", "finished"]
                )
            finally:
                release.set()
                if not task.done():
                    task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-68")
@pytest.mark.req("SP-GEVANNI-67")
@pytest.mark.req("SP-GEVANNI-46")
@pytest.mark.parametrize("matrix", [False, True])
@pytest.mark.parametrize("provider_state", ["waiting", "stopped", "ready"])
def test_stop_leaves_accepted_generation_running_and_never_sends_pending_siblings(
    matrix, provider_state
):
    """Stopping submission preserves confirmed provider states and ordered omissions."""

    async def exercise():
        stop = asyncio.Event()
        accepted = asyncio.Event()
        release = asyncio.Event()
        events = []
        requests = []

        def observe(event):
            events.append(event)
            if event.kind == "accepted":
                accepted.set()

        async def respond(request):
            requests.append(request)
            if request.url.path.endswith("/cancel"):
                return httpx.Response(200, json={"id": "image-1", "state": provider_state})
            if request.method == "POST":
                return httpx.Response(200, json={"id": "image-1", "state": "waiting"})
            await release.wait()
            return httpx.Response(200, json=image_payload(1))

        job = (
            matrix_job(
                {"field": "prompt", "values": ["A", "B", "C"]},
                parameters={"prompt": "base"},
                max_concurrency=1,
            )
            if matrix
            else Job(
                app_id="example-image",
                parameters={"prompt": "image"},
                iterations=3,
                max_concurrency=1,
            )
        )
        async with example_session(respond) as session:
            operation = session.run_matrix if matrix else session.run_all
            task = asyncio.create_task(operation(job, stop=stop, on_event=observe))
            try:
                await asyncio.wait_for(accepted.wait(), 2)
                stop.set()
                cancelled = await session.cancel(events[0].result.reference)
                assert (
                    cancelled.status
                    == {"waiting": "in_progress", "stopped": "cancelled", "ready": "completed"}[
                        provider_state
                    ]
                )
                assert not task.done()
                release.set()
                outcome = await asyncio.wait_for(task, 2)
                results = [cell.result for cell in outcome.cells] if matrix else outcome
                for operation in (session.fetch, session.cancel):
                    with pytest.raises(OperationNotSupportedError):
                        await operation(results[1].reference)
            finally:
                release.set()
                if not task.done():
                    task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        results = [cell.result for cell in outcome.cells] if matrix else outcome
        assert [result.status for result in results] == [
            "completed",
            "not_submitted",
            "not_submitted",
        ]
        assert [result.request_id for result in results] == ["image-1", None, None]
        assert not results[1].reference.can_cancel
        finished = [event for event in events if event.kind == "finished"]
        positions = [event.cell if matrix else event.iteration for event in finished]
        assert positions == [1, 2, 3]
        assert all((event.iteration is None) == matrix for event in finished)
        assert sum(request.url.path == "/generate" for request in requests) == 1
        assert sum(request.url.path.endswith("/cancel") for request in requests) == 1

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-67")
@pytest.mark.req("SP-GEVANNI-44")
def test_matrix_notifications_keep_cell_numbers_jobs_and_saved_results_when_resuming(tmp_path):
    """A resumed cell retains its original number and its saved result is notified immediately."""
    output = Output(output_dir=tmp_path / "output", slug="image", version=1)
    first = output.output_dir / "c1-v1-1"
    first.mkdir(parents=True)
    (first / "image_c1_v1-1-1.png").write_bytes(b"existing")
    events = []

    async def exercise():
        async with example_session(
            lambda request: httpx.Response(200, json=image_payload(2))
        ) as session:
            result = await session.run_matrix(
                matrix_job(
                    {"field": "prompt", "values": ["A", "B"]},
                    parameters={"prompt": "base"},
                ),
                output=output,
                on_event=events.append,
            )
        assert [event.cell for event in events] == [2, 2, 2]
        assert all(event.iteration is None for event in events)
        assert events[0].job.parameters["prompt"] == "B"
        assert events[0].job.matrix_axes is None
        assert events[0].job.output_dir == output.output_dir / "c2-v1-1"
        assert events[-1].result == result.cells[0].result
        assert events[-1].result.take == 1
        assert events[-1].result.artifacts[0].file_path.read_bytes() == b"image 2"
        assert result.skipped_cells[0].cell == 1

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-68")
def test_cancelling_the_python_task_does_not_claim_provider_cancellation():
    """Cancelling the caller task does not cancel the provider or invent a cancelled state."""

    async def exercise():
        accepted = asyncio.Event()
        never = asyncio.Event()
        events = []
        requests = []

        def observe(event):
            events.append(event)
            accepted.set()

        async def respond(request):
            requests.append(request)
            if request.method == "POST":
                return httpx.Response(200, json={"id": "image-1", "state": "waiting"})
            await never.wait()

        async with example_session(respond) as session:
            task = asyncio.create_task(
                session.run(
                    Job(app_id="example-image", parameters={"prompt": "image"}), on_event=observe
                )
            )
            await asyncio.wait_for(accepted.wait(), 2)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        assert events[0].result.reference.request_id == "image-1"
        assert not any(event.result and event.result.status == "cancelled" for event in events)
        assert not any(request.url.path.endswith("/cancel") for request in requests)

    asyncio.run(exercise())
