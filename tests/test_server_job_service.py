"""Exercise the public job library with real core operations and fake HTTP."""

import asyncio
import json
import subprocess
import sys

import httpx
import pytest
from server_fixtures import use_job_providers

from gevanni.core import (
    FalConfig,
    GeminiConfig,
    InteractionReference,
    JobValidationError,
    default_registry,
)

MODEL = "alibaba/qwen-image-3/text-to-image"
EDIT_MODEL = "alibaba/qwen-image-3/edit"
CONFIG = FalConfig(api_key="synthetic-key", base_url="https://provider.test")
UPLOAD_CONFIG = FalConfig(
    api_key="synthetic-key",
    base_url="https://provider.test",
    upload_base_url="https://provider.test",
)


def upload_token():
    return httpx.Response(
        200,
        json={
            "token": "fake-upload-token",
            "token_type": "Bearer",
            "base_url": "https://files.test",
            "expires_at": "2099-01-01T00:00:00+00:00",
        },
    )


def job(**fields):
    return {"app_id": MODEL, "parameters": {"prompt": "Bird"}, **fields}


@pytest.fixture
def http_boundary(monkeypatch):
    def install(handler):
        async def handle(_transport, request):
            assert request.url.host in {"provider.test", "new.test", "files.test", "v3.fal.media"}
            response = handler(request)
            if asyncio.iscoroutine(response):
                response = await response
            return response

        monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", handle)

    return install


class MediaBody(httpx.AsyncByteStream):
    def __init__(self):
        self.closed = False

    async def __aiter__(self):
        yield b"first"
        yield b"second"

    async def aclose(self):
        self.closed = True


def fal_response(request, *, body=None):
    if request.url.host == "files.test":
        if body is not None:
            return httpx.Response(200, stream=body)
        return httpx.Response(200, content=b"generated")
    if request.method == "POST" and not request.url.path.endswith("/cancel"):
        return httpx.Response(200, json={"request_id": "r1", "status": "IN_QUEUE"})
    if request.url.path.endswith("/cancel"):
        return httpx.Response(200, json={"status": "CANCELLED"})
    if request.url.path.endswith("/status"):
        return httpx.Response(200, json={"status": "COMPLETED"})
    return httpx.Response(
        200,
        json={
            "images": [
                {
                    "url": "https://files.test/output",
                    "file_name": "generated.pdf",
                    "content_type": "application/pdf",
                },
                {
                    "url": "https://files.test/second-output",
                    "file_name": "generated.pdf",
                    "content_type": "application/pdf",
                },
            ]
        },
    )


async def discard(delivery):
    from gevanni.server import ResultAcknowledgement

    for artifact in delivery.artifacts:
        async for _ in artifact.chunks:
            pass
    return ResultAcknowledgement()


@pytest.mark.req("SP-GEVANNI-165")
def test_job_validation_rejects_infinite_frame_rates(topaz_express_job):
    """The Python job service rejects an infinite frame rate before returning a task."""
    from gevanni.server import JobService

    topaz_express_job["parameters"]["output_frame_rate"] = float("inf")
    with pytest.raises(JobValidationError) as caught:
        JobService(result_sink=discard).validate_job("topaz", topaz_express_job)
    (issue,) = caught.value.issues
    assert issue.location == ("parameters", "output_frame_rate")


@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.req("SP-GEVANNI-191")
@pytest.mark.req("SP-GEVANNI-200")
@pytest.mark.parametrize("case", ["single", "group", "shared", "mapping"])
def test_matrix_labels_and_jobs_omit_signed_urls_for_python_values(
    monkeypatch, renamed_topaz_provider, case
):
    """Validated values and shared mappings retain the same public fields as separate dicts."""
    from collections import UserDict
    from copy import deepcopy

    from gevanni.core import Job
    from gevanni.server import JobService

    provider = renamed_topaz_provider
    use_job_providers(monkeypatch, provider)
    app_id = "topaz/proteus/express"
    url = "https://files.test/video?signature=example"
    signed = {"provider": "s3", "presigned_url": url}
    parameters = {
        "source_external": signed,
        "destination_external": dict(signed),
        "source_container": "mp4",
        "output_width": 64,
        "output_height": 48,
    }

    def no_config(_):
        raise ValueError("Stop before sending the request")

    service = JobService(result_sink=discard, provider_config=no_config)

    async def exercise(source, destination):
        if case == "single":
            axis = {"field": "source_external", "values": [source]}
        else:
            axis = {
                "fields": ["source_external", "destination_external"],
                "value_set": [[source, destination]],
            }
        payload = {
            "app_id": app_id,
            "parameters": parameters,
            "matrix_axes": {"mode": "cartesian", "axes": [axis]},
        }
        (spec,) = service.validate_job(provider.name, payload)
        accepted = await service.submit(provider.name, payload)
        await asyncio.sleep(0)
        latest = service.get_job(accepted.job_id)
        expected_label = {"source_external": {"provider": "s3"}}
        if case != "single":
            expected_label["destination_external"] = {"provider": "s3"}
        for task in (spec, accepted.tasks[0], latest.tasks[0]):
            assert task.label == expected_label
            assert task.parameters == spec.parameters
            for name in ("source_external", "destination_external"):
                assert "presigned_url" not in task.parameters[name]
        assert accepted.job == latest.job
        assert url not in json.dumps(latest.job)
        return spec, latest.job

    async def compare():
        expected = await exercise(dict(signed), dict(signed))
        if case in ("single", "group"):
            value = provider.validate(Job(app_id=app_id, parameters=parameters)).source_external
        elif case == "mapping":
            value = UserDict(signed)
        else:
            value = signed
        original = deepcopy(value)
        assert await exercise(value, signed) == expected
        assert value == original
        assert signed["presigned_url"] == url

    asyncio.run(compare())


@pytest.mark.req("SP-GEVANNI-56")
@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.req("SP-GEVANNI-192")
@pytest.mark.req("SP-GEVANNI-200")
@pytest.mark.parametrize("operation", ["generate", "recover"])
@pytest.mark.parametrize("source_kind", ["signed_url", "assume_role"])
def test_generation_records_use_the_standard_models_declarations(
    http_boundary, monkeypatch, operation, source_kind
):
    """The standard model controls omissions in delivered records and embedded images."""
    from test_image_metadata import image_bytes, read_record

    from gevanni.core import TopazConfig
    from gevanni.server import AttemptIdentity, JobService, RecoveryOrigin, ResultAcknowledgement

    topaz = next(provider for provider in default_registry().all() if provider.name == "topaz")
    app_id = "topaz/proteus/express"
    monkeypatch.setattr(topaz.model_for(app_id), "poll_interval", 0)
    source = {"provider": "s3"}
    if source_kind == "signed_url":
        source["presigned_url"] = "https://files.test/input?signature=synthetic"
        written = embedded = {"provider": "s3"}
    else:
        source.update(
            bucket_name="inputs",
            key="clip.mp4",
            aws_credentials={"role_arn": "arn:example", "external_id": "example", "duration": 60},
        )
        written = source
        embedded = {**source, "aws_credentials": {"duration": 60}}
    parameters = {
        "source_external": source,
        "source_container": "mp4",
        "output_width": 64,
        "output_height": 48,
    }
    payload = {"app_id": app_id, "parameters": parameters}
    png = image_bytes()

    def respond(request):
        if request.url.host == "files.test":
            assert request.url.path == "/artifact.png"
            return httpx.Response(200, content=png)
        if request.method == "POST":
            assert request.url.path == "/video/express"
            return httpx.Response(200, json={"requestId": "accepted", "status": "processing"})
        assert request.url.path == "/video/accepted/status"
        return httpx.Response(
            200, json={"status": "complete", "download": {"url": "https://files.test/artifact.png"}}
        )

    http_boundary(respond)

    async def exercise():
        done = asyncio.Event()
        received = []

        async def sink(delivery):
            (artifact,) = delivery.artifacts
            received.append((delivery, b"".join([chunk async for chunk in artifact.chunks])))
            return ResultAcknowledgement()

        service = JobService(
            result_sink=sink,
            provider_config=lambda _: TopazConfig(
                api_key="synthetic-key", base_url="https://provider.test"
            ),
            on_attempt=lambda event: done.set() if event.phase == "finished" else None,
        )
        provider = topaz.name
        (spec,) = service.validate_job(provider, payload)
        assert "presigned_url" not in spec.parameters["source_external"]
        if operation == "generate":
            accepted = await service.submit(provider, payload)
            await asyncio.wait_for(done.wait(), 6)
            snapshot = service.get_job(accepted.job_id)
            assert snapshot.status == "completed", snapshot.tasks[0].failure
            for state in (accepted, snapshot):
                assert state.job["parameters"]["source_external"] == written
                assert state.tasks[0].parameters == spec.parameters
        else:
            reference = InteractionReference("accepted", model=app_id)
            origin = RecoveryOrigin(
                AttemptIdentity("original", 1, "attempt"),
                {
                    **payload,
                    "generator": {"provider": provider, "model": app_id},
                    "input_files": [],
                    "results": [{"request_id": "accepted", "submitted_at": "2026-12-15T00:00:00Z"}],
                },
            )
            recovered = await service.recover_result(
                provider,
                reference,
                origin=origin,
                input_resolver=lambda _: pytest.fail("The source requires no local input"),
            )
            assert recovered.result.status == "completed"

        ((delivery, data),) = received
        assert not delivery.warnings
        assert delivery.record["parameters"]["source_external"] == written
        assert read_record(data)["parameters"]["source_external"] == embedded

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.req("SP-GEVANNI-102")
@pytest.mark.req("SP-GEVANNI-192")
@pytest.mark.parametrize("cancel_delivery", [False, True])
def test_incomplete_generation_stays_pending_until_delivery_finishes(
    http_boundary, cancel_delivery
):
    """The sink sees the partial output and its timestamps before confirmation or cancellation."""
    requests = []

    def respond(request):
        requests.append(request.method)
        return httpx.Response(
            200,
            json={
                "id": "partial-answer",
                "status": "incomplete",
                "steps": [
                    {"type": "model_output", "content": [{"type": "text", "text": "Partial"}]}
                ],
            },
        )

    http_boundary(respond)

    async def exercise():
        from gevanni.server import JobService, ResultAcknowledgement

        reached = asyncio.Event()
        release = asyncio.Event()
        finished = asyncio.Event()
        received = []

        def observe(event):
            if event.phase == "finished":
                finished.set()
                reached.set()

        async def sink(delivery):
            (artifact,) = delivery.artifacts
            received.append(
                (delivery, json.loads(b"".join([part async for part in artifact.chunks])))
            )
            reached.set()
            await release.wait()
            return ResultAcknowledgement(("partial",))

        config = GeminiConfig(api_key="example", base_url="https://provider.test")
        service = JobService(result_sink=sink, provider_config=lambda _: config, on_attempt=observe)
        accepted = await service.submit(
            "gemini", {"app_id": "gemini-nano-banana-2.1", "parameters": {"prompt": "Bird"}}
        )
        await asyncio.wait_for(reached.wait(), 5)
        assert len(received) == 1
        delivery, value = received[0]
        assert delivery.result.status == "incomplete"
        assert value["steps"][0]["content"][0]["text"] == "Partial"
        (record,) = delivery.record["results"]
        assert record["status"] == "incomplete"
        assert record["submitted_at"] and record["completed_at"] >= record["submitted_at"]
        assert not finished.is_set()
        if cancel_delivery:
            await asyncio.wait_for(service.cancel_job(accepted.job_id), 5)
        else:
            release.set()
        await asyncio.wait_for(finished.wait(), 5)
        (task,) = service.get_job(accepted.job_id).tasks
        if cancel_delivery:
            assert (task.status, task.result.status, task.cancellation.status) == (
                "cancelled",
                "incomplete",
                "incomplete",
            )
            assert task.acknowledgement is None
        else:
            assert task.status == "incomplete"
            assert task.acknowledgement.artifact_refs == ("partial",)
        assert requests == ["POST"]

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-192")
@pytest.mark.req("SP-GEVANNI-200")
def test_external_delivery_keeps_role_fields_in_generation_record(http_boundary, monkeypatch):
    """An external receipt delivers a record without the signed input URL or configured key."""
    from gevanni.core import TopazConfig, default_registry
    from gevanni.server import JobService, ResultAcknowledgement

    topaz = next(provider for provider in default_registry().all() if provider.name == "topaz")
    monkeypatch.setattr(topaz.model_for("topaz/proteus/express"), "poll_interval", 0)
    config = TopazConfig(api_key="synthetic-topaz-key", base_url="https://provider.test")
    source = {"presigned_url": "https://files.test/input?signature=input", "provider": "s3"}
    destination = {
        "provider": "s3",
        "bucket_name": "outputs",
        "key": "movie.mp4",
        "aws_credentials": {"role_arn": "arn:example", "external_id": "a", "duration": 60},
    }

    def respond(request):
        assert request.headers["X-API-Key"] == "synthetic-topaz-key"
        if request.method == "POST":
            assert (
                json.loads(request.content)["source"]["external"]["presignedUrl"]
                == source["presigned_url"]
            )
            return httpx.Response(200, json={"requestId": "accepted", "status": "processing"})
        return httpx.Response(200, json={"status": "complete"})

    http_boundary(respond)

    async def exercise():
        done = asyncio.Event()
        deliveries = []

        async def sink(delivery):
            deliveries.append(delivery)
            return ResultAcknowledgement()

        service = JobService(
            result_sink=sink,
            provider_config=lambda _: config,
            on_attempt=lambda event: done.set() if event.phase == "finished" else None,
        )
        await service.submit(
            "topaz",
            {
                "app_id": "topaz/proteus/express",
                "parameters": {
                    "source_external": source,
                    "source_container": "mp4",
                    "destination_external": destination,
                    "output_width": 64,
                    "output_height": 48,
                },
            },
        )
        await asyncio.wait_for(done.wait(), 6)
        (delivery,) = deliveries
        assert delivery.result.receipt.destination == "s3://outputs/movie.mp4"
        assert delivery.record["parameters"]["source_external"] == {"provider": "s3"}
        assert delivery.record["parameters"]["destination_external"] == destination
        assert delivery.record["results"][0]["reference"]["request_id"] == "accepted"
        assert "synthetic-topaz-key" not in json.dumps(delivery.record)

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-191")
@pytest.mark.req("SP-GEVANNI-125")
def test_public_job_runs_without_rest_database_or_digestore():
    """The public job library can deliver a result with only the core dependencies."""
    script = """
import asyncio
import importlib.abc
import sys

class Unavailable(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, *args):
        if fullname.partition(".")[0] in {
            "fastapi", "uvicorn", "starlette", "sqlite3", "_sqlite3", "digestore"
        } or fullname in {"gevanni.server.store", "gevanni.server.records"}:
            raise ImportError(fullname)

sys.meta_path.insert(0, Unavailable())
import httpx
from gevanni.core import FalConfig
from gevanni.server import JobService, ResultAcknowledgement

async def transport(self, request):
    if request.method == "POST":
        return httpx.Response(200, json={"request_id": "r1", "status": "IN_QUEUE"})
    if request.url.path.endswith("/status"):
        return httpx.Response(200, json={"status": "COMPLETED"})
    return httpx.Response(200, json={"text": "generated"})

httpx.AsyncHTTPTransport.handle_async_request = transport

async def main():
    done = asyncio.Event()

    async def sink(delivery):
        artifact, = delivery.artifacts
        assert artifact.mime_type == "application/json"
        assert b"generated" in b"".join([chunk async for chunk in artifact.chunks])
        return ResultAcknowledgement()

    def observe(event):
        if event.phase == "finished":
            done.set()

    service = JobService(
        result_sink=sink,
        on_attempt=observe,
        provider_config=lambda _: FalConfig(api_key="example", base_url="https://provider.test"),
    )
    accepted = await service.submit("fal", {
        "app_id": "alibaba/qwen-image-3/text-to-image",
        "parameters": {"prompt": "bird"},
    })
    await asyncio.wait_for(done.wait(), 5)
    assert service.get_job(accepted.job_id).status == "completed"

asyncio.run(main())
"""
    outcome = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, timeout=15
    )
    assert outcome.returncode == 0, outcome.stderr


@pytest.mark.req("SP-GEVANNI-42")
@pytest.mark.req("SP-GEVANNI-43")
@pytest.mark.req("SP-GEVANNI-44")
def test_last_invalid_cell_sends_nothing_and_valid_tasks_keep_fixed_seeds(http_boundary):
    """All cells pass validation before any send and each task retains its assigned seed."""
    sent = []

    def respond(request):
        if request.method == "POST":
            sent.append(json.loads(request.content))
        return fal_response(request)

    http_boundary(respond)

    async def exercise():
        from gevanni.server import JobService

        finished = asyncio.Queue()
        service = JobService(
            result_sink=discard,
            provider_config=lambda _: CONFIG,
            on_attempt=lambda event: (
                finished.put_nowait(event) if event.phase == "finished" else None
            ),
        )
        matrix = {"mode": "cartesian", "axes": [{"field": "prompt", "values": ["A", "B", 7]}]}
        with pytest.raises(JobValidationError) as error:
            await service.submit("fal", job(matrix_axes=matrix))
        assert error.value.issues[0].location[:2] == ("cells", 3)
        assert sent == []

        matrix["axes"][0]["values"][-1] = None
        accepted = await service.submit("fal", job(matrix_axes=matrix, iterations=20))
        for _ in range(3):
            await asyncio.wait_for(finished.get(), 5)
        tasks = service.get_job(accepted.job_id).tasks
        assert [task.number for task in tasks] == [1, 2, 3]
        assert [task.label for task in tasks] == [
            {"prompt": "A"},
            {"prompt": "B"},
            {"prompt": None},
        ]
        assert len({task.seed for task in tasks}) == 3
        assert {item["prompt"]: item["seed"] for item in sent} == {
            task.parameters["prompt"]: task.seed for task in tasks
        }

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-102")
@pytest.mark.req("SP-GEVANNI-186")
@pytest.mark.req("SP-GEVANNI-192")
@pytest.mark.req("SP-GEVANNI-197")
@pytest.mark.parametrize("outcome", ["success", "partial", "lost", "cancel", "provider_failure"])
def test_delivery_controls_completion_and_closes_each_stream(http_boundary, outcome):
    """Acknowledged delivery is the completion boundary, and every exit closes the stream."""
    bodies = []
    provider_payloads = []

    def respond(request):
        if request.url.host == "files.test":
            if outcome == "provider_failure" and bodies:
                return httpx.Response(403, text="download denied")
            bodies.append(MediaBody())
            return fal_response(request, body=bodies[-1])
        if request.method == "POST" and not request.url.path.endswith("/cancel"):
            provider_payloads.append(json.loads(request.content))
        return fal_response(request)

    http_boundary(respond)

    async def exercise():
        from gevanni.server import JobService, ResultAcknowledgement

        received = asyncio.Event()
        release = asyncio.Event()
        done = asyncio.Event()
        events = []

        def observe(event):
            events.append(event)
            if event.phase == "finished":
                done.set()

        async def sink(delivery):
            assert delivery.client_metadata == {"application": {"item": 17}}
            assert "client_metadata" not in json.dumps(delivery.record)
            assert [item.number for item in delivery.artifacts] == [1, 2]
            assert delivery.identity.job_id == accepted.job_id
            first, second = delivery.artifacts
            assert first.mime_type == "application/pdf" and first.extension_hint == ".pdf"
            assert await anext(first.chunks) == b"first"
            received.set()
            await release.wait()
            if outcome == "partial":
                raise OSError("destination unavailable")
            assert b"".join([chunk async for chunk in first.chunks]) == b"second"
            assert b"".join([chunk async for chunk in second.chunks]) == b"firstsecond"
            if outcome == "lost":
                return None
            return ResultAcknowledgement(("one", "two"))

        service = JobService(result_sink=sink, provider_config=lambda _: CONFIG, on_attempt=observe)
        accepted = await service.submit("fal", job(client_metadata={"application": {"item": 17}}))
        await asyncio.wait_for(received.wait(), 5)
        pending = service.get_job(accepted.job_id)
        assert pending.status != "completed"
        assert [event.phase for event in events] == ["started", "accepted", "submitted"]
        assert events[1].reference.request_id == "r1"
        assert pending.tasks[0].events == tuple(events)
        assert "client_metadata" not in provider_payloads[0]
        if outcome == "cancel":
            await service.cancel_job(accepted.job_id)
        else:
            release.set()
        await asyncio.wait_for(done.wait(), 5)
        final = service.get_job(accepted.job_id).tasks[0]
        assert bodies and all(body.closed for body in bodies)
        if outcome == "success":
            assert final.status == "completed"
            assert final.acknowledgement.artifact_refs == ("one", "two")
        elif outcome == "cancel":
            assert final.status == "cancelled"
        else:
            assert final.status == "failed"
            assert final.failure.kind == (
                "provider" if outcome == "provider_failure" else "storage"
            )
            assert final.acknowledgement is None
        assert final.events[-1].identity == final.events[0].identity

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-103")
@pytest.mark.req("SP-GEVANNI-176")
@pytest.mark.req("SP-GEVANNI-192")
@pytest.mark.req("SP-GEVANNI-194")
def test_recovery_shares_capacity_and_receives_current_settings_and_optional_origin(http_boundary):
    """Recovery only retrieves, counts against the service cap, and uses operation-time settings."""
    requests = []
    configurations = []
    config = CONFIG

    async def respond(request):
        requests.append((request.method, request.url.host, request.headers.get("authorization")))
        return fal_response(request)

    http_boundary(respond)

    async def exercise():
        nonlocal config
        from gevanni.server import (
            AttemptIdentity,
            JobService,
            RecoveryOrigin,
            ResultAcknowledgement,
        )

        entered = asyncio.Event()
        release = asyncio.Event()
        delivered = []

        def supply(request):
            configurations.append(request)
            return config

        async def sink(delivery):
            if delivery.identity and delivery.identity.job_id != "original":
                entered.set()
                await release.wait()
            delivered.append(delivery)
            for artifact in delivery.artifacts:
                async for _ in artifact.chunks:
                    pass
            return ResultAcknowledgement(("first", "second"))

        service = JobService(max_concurrency=1, result_sink=sink, provider_config=supply)
        await service.submit("fal", job())
        await asyncio.wait_for(entered.wait(), 5)
        config = FalConfig(api_key="updated", base_url="https://new.test")
        reference = InteractionReference("r1", model=MODEL)
        origin = RecoveryOrigin(AttemptIdentity("original", 7, "attempt"))
        recovery = asyncio.create_task(
            service.recover_result("fal", reference, principal="owner", origin=origin)
        )
        await asyncio.sleep(0)
        assert not recovery.done()
        assert all(host != "new.test" for _, host, _ in requests)
        release.set()
        recovered = await asyncio.wait_for(recovery, 5)
        anonymous = await service.recover_result("fal", reference, principal="other")
        assert recovered.result.status == anonymous.result.status == "completed"
        assert recovered.acknowledgement.artifact_refs == ("first", "second")
        assert delivered[-2].identity == origin.identity
        assert delivered[-1].identity is None and delivered[-1].record is None
        assert [item.principal for item in configurations[-2:]] == ["owner", "other"]
        assert all(method == "GET" for method, host, _ in requests if host == "new.test")
        assert {auth for _, host, auth in requests if host == "new.test"} == {"Key updated"}

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-102")
@pytest.mark.req("SP-GEVANNI-103")
@pytest.mark.req("SP-GEVANNI-194")
def test_queued_task_sends_nothing_and_live_poll_and_cancel_keep_original_settings(http_boundary):
    """An in-flight trial keeps its settings while cancellation releases its queued tasks."""
    active_poll = None
    requests = []
    configurations = []
    config = CONFIG

    async def respond(request):
        requests.append((request.method, request.url.host, request.headers.get("authorization")))
        if request.url.host == "provider.test" and request.url.path.endswith("/status"):
            active_poll.set()
            await asyncio.Future()
        return fal_response(request)

    http_boundary(respond)

    async def exercise():
        nonlocal active_poll, config
        from gevanni.server import JobService

        def supply(request):
            configurations.append(request)
            return config

        active_poll = asyncio.Event()
        provider_accepted = asyncio.Event()

        def observe(event):
            if event.phase == "accepted":
                provider_accepted.set()

        service = JobService(
            max_concurrency=2, result_sink=discard, provider_config=supply, on_attempt=observe
        )
        accepted = await service.submit(
            "fal", job(iterations=3, max_concurrency=1), principal="web"
        )
        await asyncio.wait_for(provider_accepted.wait(), 5)
        config = FalConfig(api_key="current", base_url="https://new.test")
        await asyncio.wait_for(active_poll.wait(), 6)
        assert await service.credentials_configured("fal", principal="other")
        result = await asyncio.wait_for(service.cancel_job(accepted.job_id), 5)
        assert [task.status for task in result.tasks] == [
            "cancelled",
            "not_submitted",
            "not_submitted",
        ]
        assert result.tasks[0].cancellation.status == "cancelled"
        assert result.tasks[0].result.reference.request_id == "r1"
        assert all(task.cancellation.status == "not_submitted" for task in result.tasks[1:])
        assert result.tasks[0].events[1].phase == "accepted"
        assert all(task.events[0].phase == "finished" for task in result.tasks[1:])
        assert requests == [
            ("POST", "provider.test", "Key synthetic-key"),
            ("GET", "provider.test", "Key synthetic-key"),
            ("PUT", "provider.test", "Key synthetic-key"),
        ]

        reference = InteractionReference("r1", model=MODEL)
        cancelled = await service.cancel_request("fal", reference, principal="current")
        assert cancelled.status == "cancelled"
        assert requests[-1] == ("PUT", "new.test", "Key current")
        assert [(req.principal, req.job_id, req.task_number) for req in configurations] == [
            ("web", accepted.job_id, 1),
            ("other", None, None),
            ("current", None, None),
        ]

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-137")
@pytest.mark.req("SP-GEVANNI-194")
def test_missing_and_failed_configuration_are_distinct_and_do_not_send(http_boundary, monkeypatch):
    """Missing credentials and a settings service failure are distinguishable before any send."""
    from gevanni.server import JobService, ProviderConfigurationError

    monkeypatch.delenv("FAL_KEY", raising=False)

    def respond(request):
        pytest.fail(f"Unexpected HTTP request to {request.url.host}")

    http_boundary(respond)

    def supply(request):
        if request.principal == "failed":
            raise OSError("a secret error from the adapter")
        return None

    async def exercise():
        finished = asyncio.Queue()
        service = JobService(
            result_sink=discard,
            provider_config=supply,
            on_attempt=lambda event: (
                finished.put_nowait(event) if event.phase == "finished" else None
            ),
        )
        assert not await service.credentials_configured("fal", principal="missing")
        with pytest.raises(ProviderConfigurationError) as failed:
            await service.credentials_configured("fal", principal="failed")
        assert failed.value.reason == "source_failed"
        assert "secret" not in str(failed.value)

        first = await service.submit("fal", job(), principal="missing")
        second = await service.submit("fal", job(), principal="failed")
        await asyncio.wait_for(finished.get(), 5)
        await asyncio.wait_for(finished.get(), 5)
        failure_1 = service.get_job(first.job_id).tasks[0].failure
        failure_2 = service.get_job(second.job_id).tasks[0].failure
        assert failure_1.kind == failure_2.kind == "configuration"
        assert failure_1.details["reason"] == "unconfigured"
        assert failure_2.details["reason"] == "source_failed"

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-57")
@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.req("SP-GEVANNI-178")
@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.req("SP-GEVANNI-192")
@pytest.mark.parametrize(
    ("image_is_valid", "same_filename"),
    [(True, False), (False, False), (True, True)],
    ids=["image", "unsupported-image", "same-filename"],
)
def test_delivery_uses_permanent_input_identifiers_and_embeds_before_sink(
    http_boundary, tmp_path, image_is_valid, same_filename
):
    """The sink sees embedded replay records or the original bytes with a helper warning."""
    import hashlib
    import io

    from gevanni.core import InputFile

    image = pytest.importorskip("PIL.Image")
    original = io.BytesIO()
    image.new("RGB", (2, 2)).save(original, format="PNG")
    output = original.getvalue() if image_is_valid else b"incomplete image"
    input_bytes = original.getvalue()
    source = tmp_path / "internal-cache-path"
    source.write_bytes(input_bytes)
    permanent = {
        "digest": f"sha256:{hashlib.sha256(input_bytes).hexdigest()}",
        "filename": "source.png",
        "mime_type": "image/png",
    }
    resolutions = []
    uploads = []
    inputs = [permanent]
    expected = [permanent]
    if same_filename:
        second = tmp_path / "second-cache-path"
        second.write_bytes(b"different input")
        inputs = [InputFile(path, "source.png", "image/png") for path in (source, second)]
        expected.append(
            {**permanent, "digest": f"sha256:{hashlib.sha256(second.read_bytes()).hexdigest()}"}
        )

    def resolve(descriptor):
        resolutions.append(descriptor)
        return InputFile(source, descriptor["filename"], descriptor["mime_type"])

    def respond(request):
        if request.url.path.endswith("/storage/auth/token"):
            return upload_token()
        if request.url.host == "v3.fal.media":
            uploads.append(request.content)
            assert request.headers["Content-Type"] == "image/png"
            assert request.headers["X-Fal-File-Name"] == "source.png"
            return httpx.Response(200, json={"access_url": "https://files.test/uploaded"})
        if request.url.host == "files.test":
            return httpx.Response(200, content=output)
        if request.method == "GET" and not request.url.path.endswith("/status"):
            return httpx.Response(
                200,
                json={
                    "images": [{"url": "https://files.test/out.png", "content_type": "image/png"}]
                },
            )
        return fal_response(request)

    http_boundary(respond)

    async def exercise():
        from gevanni.server import JobService, ResultAcknowledgement

        done = asyncio.Event()
        received = []

        async def sink(delivery):
            (generated,) = delivery.artifacts
            received.append((delivery, b"".join([chunk async for chunk in generated.chunks])))
            return ResultAcknowledgement()

        service = JobService(
            result_sink=sink,
            provider_config=lambda _: UPLOAD_CONFIG,
            on_attempt=lambda event: done.set() if event.phase == "finished" else None,
        )
        accepted = await service.submit(
            "fal",
            {
                "app_id": EDIT_MODEL,
                "parameters": {"prompt": "Bird", "image_urls": inputs},
                "client_metadata": {"opaque_id": "external-system"},
            },
            input_resolver=resolve,
        )
        await asyncio.wait_for(done.wait(), 6)
        snapshot = service.get_job(accepted.job_id)
        assert snapshot.status == "completed", snapshot.tasks[0].failure
        assert resolutions == ([] if same_filename else [permanent])
        assert uploads == ([input_bytes, b"different input"] if same_filename else [input_bytes])
        ((delivery, data),) = received
        assert delivery.record["parameters"]["image_urls"] == expected
        assert [entry["input"] for entry in delivery.record["input_files"]] == expected
        assert str(source) not in json.dumps(delivery.record)
        assert "external-system" not in json.dumps(delivery.record)
        if image_is_valid:
            with image.open(io.BytesIO(data)) as encoded:
                embedded = json.loads(encoded.text["gevanni"])
            assert embedded["parameters"] == delivery.record["parameters"]
            assert embedded["schema_version"] == 4
            assert not delivery.warnings
        else:
            assert data == output and delivery.warnings

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-103")
def test_job_at_its_own_limit_leaves_a_process_slot_for_another_job(http_boundary):
    """A waiting task from one job does not occupy space needed by a different job."""
    entered = None
    release = None
    completed = None
    starts = []

    async def respond(request):
        if request.method == "POST":
            prompt = json.loads(request.content)["prompt"]
            starts.append(prompt)
            if len(starts) == 2:
                entered.set()
            await release.wait()
        return fal_response(request)

    http_boundary(respond)

    async def exercise():
        nonlocal entered, release, completed
        from gevanni.server import JobService

        entered, release, completed = asyncio.Event(), asyncio.Event(), asyncio.Queue()
        service = JobService(
            max_concurrency=2,
            result_sink=discard,
            provider_config=lambda _: CONFIG,
            on_attempt=lambda event: (
                completed.put_nowait(event) if event.phase == "finished" else None
            ),
        )
        first = await service.submit(
            "fal", job(iterations=2, max_concurrency=1, parameters={"prompt": "first", "seed": 71})
        )
        second = await service.submit("fal", job(parameters={"prompt": "second"}))
        third = await service.submit("fal", job(parameters={"prompt": "third"}))
        await asyncio.wait_for(entered.wait(), 5)
        assert set(starts) == {"first", "second"}
        assert [task.status for task in service.get_job(first.job_id).tasks] == [
            "in_progress",
            "queued",
        ]
        assert service.get_job(second.job_id).status == "in_progress"
        assert service.get_job(third.job_id).status == "queued"
        release.set()
        for _ in range(4):
            await asyncio.wait_for(completed.get(), 6)
        assert sorted(starts) == ["first", "first", "second", "third"]
        assert [task.seed for task in service.get_job(first.job_id).tasks] == [71, 71]

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.req("SP-GEVANNI-178")
@pytest.mark.req("SP-GEVANNI-192")
@pytest.mark.parametrize(
    "case", ["complete", "missing_record_fields", "missing_required_input", "no_resolver"]
)
def test_recovered_image_is_embedded_only_with_a_complete_record(http_boundary, tmp_path, case):
    """Recovery retains the attempt association and embeds only reconstructible records."""
    import hashlib
    import io

    from gevanni.core import InputFile

    image = pytest.importorskip("PIL.Image")
    original = io.BytesIO()
    image.new("RGB", (2, 2)).save(original, format="PNG")
    original = original.getvalue()
    source = tmp_path / "original"
    source.write_bytes(original)
    sha256 = hashlib.sha256(original).hexdigest()
    descriptor = {
        "digest": f"sha256:{sha256}",
        "filename": "original.png",
        "mime_type": "image/png",
    }

    def resolve(value):
        assert value == descriptor
        return InputFile(source, value["filename"], value["mime_type"])

    def respond(request):
        assert request.method == "GET"
        if request.url.host == "files.test":
            return httpx.Response(200, content=original)
        if not request.url.path.endswith("/status"):
            return httpx.Response(
                200,
                json={
                    "images": [
                        {"url": "https://files.test/result.png", "content_type": "image/png"}
                    ]
                },
            )
        return fal_response(request)

    http_boundary(respond)

    async def exercise():
        from gevanni.server import (
            AttemptIdentity,
            JobService,
            RecoveryOrigin,
            ResultAcknowledgement,
        )

        received = []

        async def sink(delivery):
            (generated,) = delivery.artifacts
            received.append((delivery, b"".join([chunk async for chunk in generated.chunks])))
            return ResultAcknowledgement()

        model = EDIT_MODEL
        record = {"app_id": model, "parameters": {"prompt": "Bird", "seed": 75}}
        if case != "missing_record_fields":
            record["input_files"] = []
            record["results"] = [{"submitted_at": "2026-12-14T00:00:00+00:00"}]
        if case in {"complete", "no_resolver"}:
            record["parameters"]["image_urls"] = [descriptor]
            record["input_files"] = [{"input": descriptor, "sha256": sha256}]
        origin = RecoveryOrigin(AttemptIdentity("original", 1, "attempt"), record)
        service = JobService(result_sink=sink, provider_config=lambda _: CONFIG)
        reference = InteractionReference("r1", model=model)
        await service.recover_result(
            "fal",
            reference,
            origin=origin,
            input_resolver=resolve if case != "no_resolver" else None,
        )
        ((delivery, data),) = received
        assert delivery.identity == origin.identity
        if case == "complete":
            with image.open(io.BytesIO(data)) as encoded:
                embedded = json.loads(encoded.text["gevanni"])
            assert embedded["parameters"]["seed"] == 75
            assert embedded["parameters"]["image_urls"] == [descriptor]
            assert embedded["results"][0]["reference"]["request_id"] == "r1"
            assert embedded["results"][0]["submitted_at"] == record["results"][0]["submitted_at"]
        else:
            assert delivery.record is None and data == original

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.req("SP-GEVANNI-178")
def test_recovered_runway_image_embeds_its_generation_record(http_boundary, tmp_path, monkeypatch):
    """The record delivered with a generated image is complete enough to embed on recovery."""
    import hashlib

    from test_image_metadata import image_bytes, read_record

    from gevanni.core import InputFile, RunwayConfig
    from gevanni.server import AttemptIdentity, JobService, RecoveryOrigin, ResultAcknowledgement

    model = "text_to_image/gen4_image"
    runway = next(provider for provider in default_registry().all() if provider.name == "runway")
    monkeypatch.setattr(runway, "minimum_poll_interval", 0)
    monkeypatch.setattr(runway.model_for(model), "poll_interval", 0)
    png = image_bytes()
    source = tmp_path / "internal-cache-path"
    source.write_bytes(png)
    sha256 = hashlib.sha256(png).hexdigest()
    descriptor = {"digest": f"sha256:{sha256}", "filename": "boat.png", "mime_type": "image/png"}
    generations = []

    def resolve(value):
        assert value == descriptor
        return InputFile(source, value["filename"], value["mime_type"])

    def respond(request):
        path = request.url.path
        if path == "/v1/uploads":
            upload = {"uploadUrl": "https://files.test/form", "fields": {"key": "a"}}
            return httpx.Response(200, json={**upload, "runwayUri": "runway://uploaded"})
        if path == "/form":
            return httpx.Response(204)
        if path == "/v1/text_to_image":
            generations.append(json.loads(request.content)["referenceImages"])
            return httpx.Response(200, json={"id": "task-1"})
        if path == "/v1/tasks/task-1":
            output = ["https://files.test/result.png"]
            return httpx.Response(200, json={"status": "SUCCEEDED", "output": output})
        assert path == "/result.png"
        return httpx.Response(200, headers={"Content-Type": "image/png"}, content=png)

    http_boundary(respond)

    async def exercise():
        done = asyncio.Event()
        received = []

        async def sink(delivery):
            (artifact,) = delivery.artifacts
            received.append((delivery, b"".join([chunk async for chunk in artifact.chunks])))
            return ResultAcknowledgement()

        service = JobService(
            result_sink=sink,
            provider_config=lambda _: RunwayConfig(
                api_key="synthetic-key", base_url="https://provider.test"
            ),
            on_attempt=lambda event: done.set() if event.phase == "finished" else None,
        )
        accepted = await service.submit(
            "runway",
            {
                "app_id": model,
                "parameters": {
                    "promptText": "A paper boat",
                    "ratio": "1280:720",
                    "referenceImages": [{"uri": descriptor}],
                },
            },
            input_resolver=resolve,
        )
        await asyncio.wait_for(done.wait(), 6)
        (task,) = service.get_job(accepted.job_id).tasks
        assert task.status == "completed", task.failure
        original = received[0][0].record
        await service.recover_result(
            "runway",
            task.result.reference,
            origin=RecoveryOrigin(AttemptIdentity(accepted.job_id, 1, "attempt"), original),
            input_resolver=resolve,
        )
        assert generations == [[{"uri": "runway://uploaded"}]]
        for delivery, data in received:
            assert delivery.record is not None and not delivery.warnings
            assert delivery.record["input_files"] == [{"input": descriptor, "sha256": sha256}]
            embedded = read_record(data)
            assert embedded["input_files"] == delivery.record["input_files"]
            assert embedded["parameters"] == original["parameters"]
        assert len(received) == 2

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.req("SP-GEVANNI-176")
@pytest.mark.req("SP-GEVANNI-178")
@pytest.mark.req("SP-GEVANNI-192")
@pytest.mark.parametrize(
    ("case", "embed"),
    [
        ("matching", True),
        ("unknown_model", True),
        ("model_from_response", True),
        ("app_id", False),
        ("generator_provider", False),
        ("generator_model", False),
        ("request_id", False),
        ("reference_id", False),
        ("reference_model", False),
        ("different_request_model", False),
        ("different_response_model", False),
    ],
)
def test_recovery_embeds_only_the_record_for_the_retrieved_generation(http_boundary, case, embed):
    """An unrelated record leaves the PNG, provider result and delivery destination intact."""
    import base64
    import io

    from gevanni.core import GeminiConfig
    from gevanni.server import AttemptIdentity, JobService, RecoveryOrigin, ResultAcknowledgement

    image = pytest.importorskip("PIL.Image")
    buffer = io.BytesIO()
    image.new("RGB", (2, 2)).save(buffer, format="PNG")
    original = buffer.getvalue()
    model = "gemini-3.1-flash-image"
    other = "gemini-2.5-flash-image"
    requested = reported = model
    generator = {"provider": "gemini", "model": model}
    reference = {"request_id": "r1", "model": model}
    prior = {
        "submitted_at": "2026-12-14T00:00:00+00:00",
        "request_id": "r1",
        "reference": reference,
        "metadata": {"request_id": "http-submit"},
    }
    record = job(app_id=model, generator=generator, input_files=[], results=[prior])
    if case == "unknown_model":
        requested = reported = None
    elif case == "model_from_response":
        requested = None
        del record["app_id"]
    elif case == "app_id":
        record["app_id"] = other
    elif case == "generator_provider":
        generator["provider"] = "fal"
    elif case == "generator_model":
        generator["model"] = other
    elif case == "request_id":
        prior["request_id"] = "r2"
    elif case == "reference_id":
        reference["request_id"] = "r2"
    elif case == "reference_model":
        reference["model"] = other
    elif case == "different_request_model":
        requested = other
    elif case == "different_response_model":
        requested, reported = None, other

    def respond(request):
        assert request.method == "GET" and request.url.path.endswith("/interactions/r1")
        part = {
            "type": "image",
            "mime_type": "image/png",
            "data": base64.b64encode(original).decode(),
        }
        return httpx.Response(
            200,
            json={
                "id": "r1",
                "model": reported,
                "status": "completed",
                "request_id": "http-fetch",
                "steps": [{"type": "model_output", "content": [part]}],
            },
        )

    http_boundary(respond)
    received = []

    async def sink(delivery):
        (artifact,) = delivery.artifacts
        received.append((delivery, b"".join([chunk async for chunk in artifact.chunks])))
        return ResultAcknowledgement()

    config = GeminiConfig(api_key="synthetic-key", base_url="https://provider.test")
    service = JobService(result_sink=sink, provider_config=lambda _: config)
    origin = RecoveryOrigin(AttemptIdentity("original", 1, "attempt"), record, {"album": 7})
    recovered = asyncio.run(
        service.recover_result(
            "gemini",
            InteractionReference("r1", model=requested),
            origin=origin,
            input_resolver=lambda _: None,
        )
    )
    ((delivery, data),) = received
    assert recovered.acknowledgement is not None
    assert delivery.identity == origin.identity
    assert delivery.client_metadata == {"album": 7}
    assert delivery.result == recovered.result
    assert delivery.result.request_id == "r1"
    assert delivery.result.reference.model == reported
    assert delivery.result.metadata["request_id"] == "http-fetch"
    if embed:
        with image.open(io.BytesIO(data)) as encoded:
            embedded = json.loads(encoded.text["gevanni"])
        assert embedded["app_id"] == delivery.record["app_id"] == model
        assert embedded["results"][0]["request_id"] == "r1"
    else:
        assert delivery.record is None
        assert data == original


@pytest.mark.req("SP-GEVANNI-50")
@pytest.mark.req("SP-GEVANNI-176")
@pytest.mark.req("SP-GEVANNI-192")
@pytest.mark.parametrize("completed", [True, False])
def test_recovery_delivers_external_receipts_without_downloading(completed, http_boundary):
    """A pending request leaves the sink untouched; external completion delivers its receipt."""
    from gevanni.core import TopazConfig

    calls = []

    def respond(request):
        calls.append((request.method, request.url.path))
        status = "complete" if completed else "processing"
        return httpx.Response(200, json={"status": status})

    http_boundary(respond)

    async def exercise():
        from gevanni.server import JobService, ResultAcknowledgement

        received = []

        async def sink(delivery):
            received.append(delivery)
            assert not delivery.artifacts
            return ResultAcknowledgement()

        service = JobService(
            result_sink=sink,
            provider_config=lambda _: TopazConfig(
                api_key="fake-key", base_url="https://provider.test"
            ),
        )
        reference = InteractionReference(
            "recovered", model="topaz/proteus", external_destination="s3://output/result.mp4"
        )
        result = await service.recover_result("topaz", reference)
        assert calls == [("GET", "/video/recovered/status")]
        if completed:
            (delivery,) = received
            assert result.result.status == "completed"
            assert result.acknowledgement is not None
            assert delivery.receipt == result.receipt == result.result.receipt
            assert result.receipt.destination == "s3://output/result.mp4"
        else:
            assert not received and result.acknowledgement is None
            assert result.result.status == "in_progress"

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.req("SP-GEVANNI-176")
@pytest.mark.req("SP-GEVANNI-191")
@pytest.mark.req("SP-GEVANNI-194")
def test_public_operations_share_the_job_providers(http_boundary, monkeypatch):
    """One provider declaration serves every public job operation using that name."""
    fal = next(provider for provider in default_registry().all() if provider.name == "fal")

    class RegisteredProvider(fal):
        name = "additional-provider"

    use_job_providers(monkeypatch, RegisteredProvider)
    http_boundary(fal_response)

    async def exercise():
        from gevanni.server import JobService

        done = asyncio.Event()
        settings = []

        def config(request):
            settings.append(request.provider)
            return CONFIG

        service = JobService(
            result_sink=discard,
            provider_config=config,
            on_attempt=lambda event: done.set() if event.phase == "finished" else None,
        )
        assert service.validate_job("additional-provider", job())[0].number == 1
        with pytest.raises(JobValidationError):
            service.validate_job("fal", job())
        assert await service.credentials_configured("additional-provider")
        session = await service.provider_session("additional-provider", principal="operator")
        async with session:
            assert session.provider_type is RegisteredProvider
        accepted = await service.submit("additional-provider", job())
        await asyncio.wait_for(done.wait(), 6)
        finished = service.get_job(accepted.job_id)
        assert finished.provider == "additional-provider" and finished.status == "completed"
        reference = finished.tasks[0].result.reference
        recovered = await service.recover_result("additional-provider", reference)
        assert recovered.result.status == "completed"
        cancelled = await service.cancel_request("additional-provider", reference)
        assert cancelled.status == "cancelled"
        assert settings == ["additional-provider"] * 5

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-102")
def test_cancellation_during_input_upload_prevents_the_generation_request(http_boundary, tmp_path):
    """An allocated task cancelled before generation sends no generation POST."""
    from gevanni.core import InputFile
    from gevanni.server import JobService

    source = tmp_path / "input"
    source.write_bytes(b"input")
    another = tmp_path / "second"
    another.write_bytes(b"second input")

    async def exercise():
        uploading = asyncio.Event()
        release_upload = asyncio.Event()
        sent = []
        uploads = []

        async def respond(request):
            if request.url.path.endswith("/storage/auth/token"):
                return upload_token()
            if request.url.host == "v3.fal.media":
                uploads.append(request.content)
                uploading.set()
                await release_upload.wait()
                return httpx.Response(200, json={"access_url": "https://files.test/uploaded"})
            if request.method == "POST":
                sent.append(request.url.path)
            return fal_response(request)

        http_boundary(respond)
        service = JobService(result_sink=discard, provider_config=lambda _: UPLOAD_CONFIG)
        accepted = await service.submit(
            "fal",
            {
                "app_id": EDIT_MODEL,
                "parameters": {
                    "prompt": "bird",
                    "image_urls": [
                        InputFile(source, "input.png", "image/png"),
                        InputFile(another, "second.png", "image/png"),
                    ],
                },
            },
        )
        await asyncio.wait_for(uploading.wait(), 5)
        cancellation = asyncio.create_task(service.cancel_job(accepted.job_id))
        for _ in range(5):
            await asyncio.sleep(0)
        release_upload.set()
        state = await asyncio.wait_for(cancellation, 5)
        assert sent == []
        assert uploads == [source.read_bytes()]
        assert state.tasks[0].status == state.tasks[0].cancellation.status == "not_submitted"

    asyncio.run(exercise())


@pytest.fixture
def pause_task():
    reached, release = asyncio.Event(), asyncio.Event()

    async def pause():
        reached.set()
        await release.wait()

    return pause, reached, release


@pytest.mark.req("SP-GEVANNI-102")
@pytest.mark.req("SP-GEVANNI-191")
@pytest.mark.parametrize("stage", ["configuration", "input_upload"])
def test_stop_submissions_prevents_generation_during_preparation(
    http_boundary, tmp_path, pause_task, stage
):
    """Stopping during configuration or input upload leaves the generation unsent."""
    from gevanni.core import InputFile
    from gevanni.server import JobService, JobSnapshot

    pause, reached, release = pause_task
    generation_requests = []
    payload = job()
    if stage == "input_upload":
        source = tmp_path / "input.png"
        source.write_bytes(b"input")
        payload = {
            "app_id": EDIT_MODEL,
            "parameters": {
                "prompt": "Bird",
                "image_urls": [InputFile(source, "input.png", "image/png")],
            },
        }

    async def config(_):
        if stage == "configuration":
            await pause()
        return UPLOAD_CONFIG

    async def respond(request):
        if request.url.path.endswith("/storage/auth/token"):
            return upload_token()
        if request.url.host == "v3.fal.media":
            await pause()
            return httpx.Response(200, json={"access_url": "https://files.test/input"})
        generation_requests.append(request)
        return fal_response(request)

    http_boundary(respond)

    async def exercise():
        done = asyncio.Event()
        service = JobService(
            result_sink=discard,
            provider_config=config,
            on_attempt=lambda event: done.set() if event.phase == "finished" else None,
        )
        async with asyncio.timeout(8):
            accepted = await service.submit("fal", payload)
            await reached.wait()
            pending = await service.stop_submissions(accepted.job_id)
            assert isinstance(pending, JobSnapshot) and pending.job_id == accepted.job_id
            release.set()
            await done.wait()
        (task,) = service.get_job(accepted.job_id).tasks
        assert generation_requests == []
        assert task.status == "not_submitted"
        assert task.result is None or task.result.request_id is None
        assert task.cancellation is None

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-102")
@pytest.mark.req("SP-GEVANNI-191")
def test_stop_submissions_ends_task_when_configuration_source_then_fails(http_boundary, pause_task):
    """A task stopped during configuration finishes unsent even if the configuration fails."""
    from gevanni.server import JobService

    pause, reached, release = pause_task
    requests = []

    async def config(_):
        await pause()
        raise RuntimeError("Configuration source unavailable")

    def respond(request):
        requests.append(request)
        return fal_response(request)

    http_boundary(respond)

    async def exercise():
        done = asyncio.Event()
        observed = []

        def observe(event):
            observed.append(event)
            if event.phase == "finished":
                done.set()

        service = JobService(result_sink=discard, provider_config=config, on_attempt=observe)
        async with asyncio.timeout(8):
            accepted = await service.submit("fal", job())
            await reached.wait()
            await service.stop_submissions(accepted.job_id)
            release.set()
            await done.wait()
        (task,) = service.get_job(accepted.job_id).tasks
        assert requests == []
        assert task.status == "not_submitted"
        assert task.failure is None
        assert task.cancellation is None
        assert task.events == tuple(observed)
        assert [event.phase for event in observed] == ["started", "finished"]

    asyncio.run(exercise())


async def stop_during_generation(provider, config, payload, pause_task, *, pause_sink=False):
    from gevanni.server import JobService, ResultAcknowledgement

    pause, reached, release = pause_task
    done = asyncio.Event()
    received = []

    async def sink(delivery):
        if pause_sink:
            await pause()
        for artifact in delivery.artifacts:
            received.append(b"".join([chunk async for chunk in artifact.chunks]))
        return ResultAcknowledgement()

    service = JobService(
        result_sink=sink,
        provider_config=lambda _: config,
        on_attempt=lambda event: done.set() if event.phase == "finished" else None,
    )
    async with asyncio.timeout(8):
        accepted = await service.submit(provider, payload)
        await reached.wait()
        await service.stop_submissions(accepted.job_id)
        assert not done.is_set()
        release.set()
        await done.wait()
    (task,) = service.get_job(accepted.job_id).tasks
    assert task.status == "completed"
    assert task.acknowledgement is not None
    assert task.cancellation is None
    return task, received


@pytest.mark.req("SP-GEVANNI-102")
@pytest.mark.req("SP-GEVANNI-191")
@pytest.mark.parametrize("stage", ["response", "polling", "delivery"])
def test_stop_submissions_lets_fal_finish_and_deliver(http_boundary, pause_task, stage):
    """Fal generation and delivery finish when the stop arrives after sending."""
    pause, reached, _ = pause_task
    requests = []

    async def respond(request):
        requests.append(request)
        if stage == "response" and request.method == "POST":
            await pause()
        if stage == "polling" and request.url.path.endswith("/status") and not reached.is_set():
            await pause()
            return httpx.Response(200, json={"status": "IN_PROGRESS"})
        return fal_response(request)

    http_boundary(respond)
    task, received = asyncio.run(
        stop_during_generation("fal", CONFIG, job(), pause_task, pause_sink=stage == "delivery")
    )
    assert [event.phase for event in task.events] == [
        "started",
        "accepted",
        "submitted",
        "finished",
    ]
    assert task.result.request_id == "r1"
    assert received == [b"generated", b"generated"]
    assert not any(request.url.path.endswith("/cancel") for request in requests)


@pytest.mark.req("SP-GEVANNI-102")
@pytest.mark.req("SP-GEVANNI-191")
def test_stop_submissions_lets_topaz_finish_accepted_upload(
    http_boundary, tmp_path, pause_task, monkeypatch
):
    """Once Topaz accepts a generation, its upload and delivery finish."""
    from test_topaz import video_parameters

    from gevanni.core import TopazConfig

    topaz = next(provider for provider in default_registry().all() if provider.name == "topaz")
    monkeypatch.setattr(topaz.model_for("topaz/proteus"), "poll_interval", 0)
    pause, _, _ = pause_task
    source = tmp_path / "source.mp4"
    source.write_bytes(b"video input")
    requests = []

    async def respond(request):
        requests.append((request.method, request.url.path))
        if request.url.path == "/video/":
            return httpx.Response(200, json={"requestId": "r1"})
        if request.url.path.endswith("/accept"):
            return httpx.Response(200, json={"urls": ["https://files.test/input"]})
        if request.method == "PUT":
            assert request.content == source.read_bytes()
            await pause()
            return httpx.Response(200, headers={"ETag": '"part"'})
        if request.url.path.endswith("/complete-upload/"):
            return httpx.Response(204)
        if request.url.path.endswith("/status"):
            return httpx.Response(
                200, json={"status": "complete", "download": {"url": "https://files.test/out.mp4"}}
            )
        assert request.url.path == "/out.mp4"
        return httpx.Response(200, content=b"video output")

    http_boundary(respond)
    task, received = asyncio.run(
        stop_during_generation(
            "topaz",
            TopazConfig(api_key="fake", base_url="https://provider.test"),
            {"app_id": "topaz/proteus", "parameters": video_parameters(source)},
            pause_task,
        )
    )
    assert [event.phase for event in task.events] == [
        "started",
        "accepted",
        "submitted",
        "finished",
    ]
    assert received == [b"video output"]
    assert requests == [
        ("POST", "/video/"),
        ("PATCH", "/video/r1/accept"),
        ("PUT", "/input"),
        ("PATCH", "/video/r1/complete-upload/"),
        ("GET", "/video/r1/status"),
        ("GET", "/out.mp4"),
    ]


@pytest.mark.req("SP-GEVANNI-102")
@pytest.mark.req("SP-GEVANNI-191")
def test_stop_submissions_leaves_synchronous_result_without_cancellation(http_boundary, pause_task):
    """A synchronous response reaches the sink without acquiring a cancellation result."""
    from gevanni.core import OpenAIConfig

    pause, _, _ = pause_task
    requests = []

    async def respond(request):
        requests.append((request.method, request.url.path))
        await pause()
        return httpx.Response(
            200, json={"data": [{"b64_json": "aW1hZ2U="}], "output_format": "png"}
        )

    http_boundary(respond)
    task, received = asyncio.run(
        stop_during_generation(
            "openai",
            OpenAIConfig(api_key="fake", base_url="https://provider.test"),
            job(app_id="gpt-image-2"),
            pause_task,
        )
    )
    assert task.result.request_id is None
    assert received == [b"image"]
    assert requests == [("POST", "/images/generations")]


@pytest.mark.req("SP-GEVANNI-102")
@pytest.mark.req("SP-GEVANNI-191")
def test_stop_submissions_returns_from_started_observer_before_sending(http_boundary):
    """The started observer can stop its own task without waiting for it to finish."""
    from gevanni.server import JobService

    requests = []

    def respond(request):
        requests.append(request)
        return fal_response(request)

    http_boundary(respond)

    async def exercise():
        done = asyncio.Event()
        stopped = []

        async def observe(event):
            if event.phase == "started":
                stopped.append(await service.stop_submissions(event.identity.job_id))
            elif event.phase == "finished":
                done.set()

        service = JobService(
            result_sink=discard, provider_config=lambda _: CONFIG, on_attempt=observe
        )
        async with asyncio.timeout(8):
            accepted = await service.submit("fal", job())
            await done.wait()
        assert stopped and stopped[0].job_id == accepted.job_id
        assert requests == []
        (task,) = service.get_job(accepted.job_id).tasks
        assert task.status == "not_submitted" and task.cancellation is None
        with pytest.raises(KeyError, match="missing"):
            await service.stop_submissions("missing")

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-102")
@pytest.mark.req("SP-GEVANNI-191")
def test_stop_submissions_releases_queued_tasks_and_allows_later_cancellation(http_boundary):
    """Stopping drains queued work and later cancellation reaches only the accepted generation."""
    from gevanni.server import JobService

    requests = []

    async def respond(request):
        requests.append(request)
        if request.url.path.endswith("/status"):
            await asyncio.Future()
        return fal_response(request)

    http_boundary(respond)

    async def exercise():
        submitted, queue_finished = asyncio.Event(), asyncio.Event()

        def observe(event):
            if event.phase == "submitted":
                submitted.set()
            if event.phase == "finished" and event.identity.task_number == 2:
                queue_finished.set()

        service = JobService(
            result_sink=discard,
            provider_config=lambda _: CONFIG,
            on_attempt=observe,
            max_concurrency=1,
        )
        async with asyncio.timeout(8):
            accepted = await service.submit("fal", job(iterations=2))
            await submitted.wait()
            await service.stop_submissions(accepted.job_id)
            await queue_finished.wait()
            running, queued = service.get_job(accepted.job_id).tasks
            assert running.status == "in_progress" and running.cancellation is None
            assert queued.status == "not_submitted" and queued.cancellation is None
            assert [request.method for request in requests if request.method != "GET"] == ["POST"]
            cancelled = await service.cancel_job(accepted.job_id)
        assert [task.status for task in cancelled.tasks] == ["cancelled", "not_submitted"]
        assert cancelled.tasks[0].cancellation.status == "cancelled"
        assert [request.method for request in requests if request.method != "GET"] == [
            "POST",
            "PUT",
        ]
        assert [request.url.path for request in requests if request.method == "PUT"] == [
            "/alibaba/qwen-image-3/requests/r1/cancel"
        ]

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-177")
@pytest.mark.req("SP-GEVANNI-192")
def test_store_capacity_reason_survives_without_the_sink_error_text(http_boundary):
    """A known capacity refusal is reported for submission and recovery with safe details."""
    from gevanni.server import JobService, ResultDeliveryError

    http_boundary(fal_response)

    async def exercise():
        done = asyncio.Event()

        async def refuse(delivery):
            raise ResultDeliveryError("private sink data", reason="capacity_exceeded")

        service = JobService(
            result_sink=refuse,
            provider_config=lambda _: CONFIG,
            on_attempt=lambda event: done.set() if event.phase == "finished" else None,
        )
        accepted = await service.submit("fal", job())
        await asyncio.wait_for(done.wait(), 5)
        (task,) = service.get_job(accepted.job_id).tasks
        assert task.failure.kind == "storage"
        assert task.failure.details["reason"] == "capacity_exceeded"
        assert "private sink data" not in task.failure.details["message"]

        with pytest.raises(ResultDeliveryError) as failure:
            await service.recover_result("fal", InteractionReference("r1", model=MODEL))
        assert failure.value.reason == "capacity_exceeded"
        assert "private sink data" not in str(failure.value)

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-97")
@pytest.mark.req("SP-GEVANNI-102")
@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.req("SP-GEVANNI-187")
@pytest.mark.req("SP-GEVANNI-191")
@pytest.mark.req("SP-GEVANNI-192")
@pytest.mark.req("SP-GEVANNI-200")
@pytest.mark.parametrize("case", ["path_then_file", "file_then_path", "prompt_matches_path"])
def test_python_job_preserves_image_order_and_prompt_through_delivery(
    tmp_path, http_boundary, case
):
    """Delivered and embedded records identify each image and preserve the prompt sent."""
    import base64
    import hashlib
    import io

    from test_helper_operations import image_bytes
    from test_library import image_response

    from gevanni.core import GeminiConfig, InputFile
    from gevanni.server import JobService, ResultAcknowledgement

    image = pytest.importorskip("PIL.Image")
    source = tmp_path / "camera.png"
    source.write_bytes(image_bytes())
    second = tmp_path / "borrowed"
    second.write_bytes(image_bytes(color=(110, 120, 130)))
    borrowed = InputFile(second, "two.png", "image/png")
    prompt = str(source) if case == "prompt_matches_path" else "Bird"
    rows = [(source.name, source.read_bytes())]
    if case != "prompt_matches_path":
        rows.append((borrowed, second.read_bytes()))
    if case == "file_then_path":
        rows.reverse()
    images = [
        {
            "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
            "filename": str(value),
            "mime_type": "image/png",
        }
        for value, data in rows
    ]
    payload = {
        "app_id": "gemini-nano-banana-2.1",
        "parameters": {"prompt": prompt, "images": [value for value, _ in rows]},
    }
    sent = []
    deliveries = []
    phases = []

    def respond(request):
        assert request.headers["x-goog-api-key"] == "a"
        content = json.loads(request.content)["input"][0]["content"]
        sent.append((content[0]["text"], [base64.b64decode(item["data"]) for item in content[1:]]))
        return httpx.Response(200, json=image_response(data=image_bytes()))

    async def receive(delivery):
        (artifact,) = delivery.artifacts
        data = b"".join([chunk async for chunk in artifact.chunks])
        deliveries.append((delivery.record, data))
        phases.append("acknowledged")
        return ResultAcknowledgement()

    async def exercise():
        done = asyncio.Event()

        def observe(event):
            phases.append(event.phase)
            if event.phase == "finished":
                done.set()

        http_boundary(respond)
        service = JobService(
            result_sink=receive,
            provider_config=lambda _: GeminiConfig(api_key="a", base_url="https://provider.test"),
            on_attempt=observe,
        )
        (spec,) = service.validate_job("gemini", payload, base_dir=tmp_path)
        accepted = await service.submit("gemini", payload, base_dir=tmp_path)
        await asyncio.wait_for(done.wait(), 5)
        snapshot = service.get_job(accepted.job_id)
        (task,) = snapshot.tasks
        assert sent == [(prompt, [data for _, data in rows])]
        assert task.status == "completed", task.failure
        assert phases[-2:] == ["acknowledged", "finished"]
        ((record, data),) = deliveries
        with image.open(io.BytesIO(data)) as generated:
            embedded = json.loads(generated.text["gevanni"])
        for parameters in (
            spec.parameters,
            accepted.job["parameters"],
            task.parameters,
            record["parameters"],
            embedded["parameters"],
        ):
            assert parameters["prompt"] == prompt
            assert parameters["images"] == images
        expected = [{"input": item, "sha256": item["digest"][7:]} for item in images]
        assert record["input_files"] == embedded["input_files"] == expected

    asyncio.run(exercise())
