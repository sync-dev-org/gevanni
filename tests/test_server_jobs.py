import asyncio
import hashlib
import json
import sqlite3
from contextlib import asynccontextmanager
from dataclasses import replace
from typing import ClassVar

import httpx
import pytest
from provider_example import ExampleProvider
from test_iterations import image_payload
from test_matrix import MatrixModel

from gevanni import ExternalReceipt, InteractionReference
from gevanni.providers import ProviderRegistry

pytest.importorskip("fastapi")
from gevanni.server import create_app


class ServiceModel(MatrixModel):
    poll_interval = 0
    seed_field: ClassVar[str | None] = "noise_seed"
    noise_seed: int | None = None
    destination: str | None = None

    def external_destination(self):
        return self.destination


class ServiceProvider(ExampleProvider):
    models = {ServiceModel.app_id: ServiceModel}
    status_map = {**ExampleProvider.status_map, "failed": "failed"}

    async def create(self, job, parameters):
        response = await self.client.request(
            "POST", "generate", json=parameters.model_dump(mode="json")
        )
        return self.interpret(response.json())

    def interpret(self, payload):
        interaction = super().interpret(payload)
        reference = InteractionReference(
            interaction.request_id,
            model=ServiceModel.app_id,
            status_url=payload.get("status_url"),
            cancel_url=payload.get("cancel_url"),
            can_fetch=payload.get("can_fetch", True),
            can_cancel=payload.get("can_cancel", True),
            external_destination=payload.get("destination"),
        )
        receipt = (
            ExternalReceipt(payload["destination"], {"delivered": True})
            if payload.get("destination") and interaction.status == "completed"
            else None
        )
        return replace(interaction, reference=reference, receipt=receipt)

    async def fetch(self, request_id):
        reference = self.operation_reference(request_id, "fetch")
        assert reference.model == ServiceModel.app_id
        response = await self.client.request(
            "GET", reference.status_url or f"generations/{reference.request_id}"
        )
        return self.interpret(response.json())

    async def cancel(self, request_id):
        reference = self.operation_reference(request_id, "cancel")
        assert reference.model == ServiceModel.app_id
        response = await self.client.request(
            "POST", reference.cancel_url or f"generations/{reference.request_id}/cancel"
        )
        return self.interpret(response.json()) if response.content else None


def job(**updates):
    return {
        "app_id": "example-image",
        "parameters": {"prompt": "Bird"},
        "output_dir": "output",
        "slug": "bird",
        **updates,
    }


@asynccontextmanager
async def service(root, respond, provider=ServiceProvider):
    registry = ProviderRegistry()
    registry.register(provider)
    app = create_app(root, registry=registry, transport=httpx.MockTransport(respond))
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://service.test"
        ) as client,
    ):
        yield client, app


async def submit(client, payload=None):
    response = await client.post("/api/providers/example/jobs", json=payload or job())
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["status_url"] == f"/api/jobs/{body['id']}"
    return body["status_url"]


async def until(client, url, predicate):
    async with asyncio.timeout(4):
        while True:
            response = await client.get(url)
            assert response.status_code == 200, response.text
            body = response.json()
            if predicate(body):
                return body
            await asyncio.sleep(0.001)


@pytest.fixture(autouse=True)
def credentials(monkeypatch):
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")


@pytest.mark.req("SP-GEVANNI-66")
@pytest.mark.req("SP-GEVANNI-74")
@pytest.mark.req("SP-GEVANNI-43")
def test_accepts_before_completion_and_exposes_individual_success_and_error(tmp_path):
    """A pending sibling does not hide saved output, an accepted failure, or their positions."""

    async def exercise():
        release = asyncio.Event()
        sent = []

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
            return httpx.Response(200, json=image_payload(int(request.url.path[-1])))

        async with service(tmp_path, respond) as (client, app):
            url = await submit(client, job(iterations=3))
            body = await until(
                client,
                url,
                lambda b: b["generations"][0]["finished"] and b["generations"][1]["error"],
            )
            assert body["status"] == "running"
            generations = body["generations"]
            assert [g["iteration"] for g in generations] == [1, 2, 3]
            assert all(g["cell"] is None for g in generations)
            assert body["id"] not in {g["result"]["request_id"] for g in generations}
            assert generations[0]["result"]["status"] == "completed"
            artifact = generations[0]["result"]["artifacts"][0]
            assert artifact == {
                "path": "output/v1-1/bird_v1-1-1.png",
                "mime_type": "image/png",
                "sha256": hashlib.sha256(b"image 1").hexdigest(),
                "size_bytes": 7,
            }
            download = await client.get(f"/api/files/{artifact['path']}")
            assert download.content == b"image 1"
            assert download.headers["content-type"] == "image/png"
            error = generations[1]["error"]
            assert error["type"] == "accepted_interaction"
            assert error["cause"]["type"] == "api_error"
            assert error["cause"]["status_code"] == 400
            assert error["cause"]["code"] == "BAD"
            assert error["cause"]["message"] == "[REDACTED]"
            assert generations[1]["result"]["reference"]["model"] == "example-image"
            assert len({g["result"]["metadata"]["seed"] for g in generations}) == 3
            assert "synthetic-key" not in json.dumps(body)
            assert "synthetic-key" not in "".join(
                json.dumps(record) for record in read_records(tmp_path).values()
            )
            release.set()
            body = await until(client, url, lambda b: b["status"] != "running")
            assert body["status"] == "partial_failure"
            assert [g["result"]["request_id"] for g in body["generations"]] == [
                "image-1",
                "image-2",
                "image-3",
            ]

    asyncio.run(exercise())


class CancellationProvider(ServiceProvider):
    status_map = {
        **ServiceProvider.status_map,
        "requires_action": "requires_action",
        "requires_continuation": "requires_continuation",
        "incomplete": "incomplete",
    }

    def interpret(self, payload):
        interaction = super().interpret(payload)
        return replace(interaction, metadata=payload.get("metadata", {}))


class ResponseGate:
    """Hold an external HTTP response while the real service handles another operation."""

    def __init__(self):
        self.started = asyncio.Event()
        self.release = asyncio.Event()

    async def hold(self):
        self.started.set()
        await self.release.wait()

    async def wait(self):
        await asyncio.wait_for(self.started.wait(), 2)


def read_records(root):
    with sqlite3.connect(root / ".gevanni/jobs.sqlite3") as connection:
        return {
            record["id"]: record
            for (content,) in connection.execute("SELECT record FROM jobs")
            for record in (json.loads(content),)
        }


def assert_record(root, body):
    """Compare a settled HTTP observation with its complete durable record."""
    stored = read_records(root)[body["id"]]
    assert stored == {k: v for k, v in body.items() if k not in {"status", "status_url"}}
    assert "synthetic-key" not in json.dumps(stored)


@asynccontextmanager
async def restarted_service(root, respond, calls, body, *, status=None):
    """Restart on the same root without provider work or rewriting existing records."""
    path = root / ".gevanni/jobs.sqlite3"
    content, modified = path.read_bytes(), path.stat().st_mtime_ns
    count = len(calls)
    async with service(root, respond, CancellationProvider) as (client, app):
        restored = (await client.get(body["status_url"])).json()
        await asyncio.sleep(0.01)
        assert restored == {**body, "status": status or body["status"]}
        assert_record(root, restored)
        assert path.read_bytes() == content
        assert path.stat().st_mtime_ns == modified
        assert len(calls) == count
        yield client


@pytest.mark.req("SP-GEVANNI-46")
@pytest.mark.req("SP-GEVANNI-47")
@pytest.mark.req("SP-GEVANNI-48")
@pytest.mark.req("SP-GEVANNI-49")
@pytest.mark.req("SP-GEVANNI-50")
@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-66")
@pytest.mark.req("SP-GEVANNI-68")
@pytest.mark.req("SP-GEVANNI-74")
@pytest.mark.parametrize(
    "poll_state,cancel_state,order",
    [
        (poll, cancel, order)
        for poll, cancel in [
            ("requires_action", "stopped"),
            ("requires_continuation", "stopped"),
            ("ready", "stopped"),
            ("failed", "stopped"),
            ("blocked", "stopped"),
            ("incomplete", "stopped"),
            ("error", "stopped"),
            ("error", "waiting"),
            ("error", "refused"),
            ("requires_action", "ready"),
            ("requires_action", "waiting"),
            ("requires_action", "refused"),
            ("receipt", "stopped"),
        ]
        for order in ("finished-during-cancel", "cancel-before-finished")
    ]
    + [
        (poll, cancel, "cancel-after-finished")
        for poll in ("requires_action", "error")
        for cancel in ("stopped", "waiting", "ready", "refused")
    ]
    + [
        ("requires_continuation", "stopped", "cancel-after-finished"),
        ("requires_action", "unavailable", "cancel-after-finished"),
    ],
)
def test_cancel_and_finished_preserve_provider_outcomes(tmp_path, poll_state, cancel_state, order):
    """Either response order preserves terminal observations, generation errors and saved output."""

    async def exercise():
        poll, cancel = ResponseGate(), ResponseGate()
        calls = []
        recovering = False
        destination = "https://storage.test/output.png" if poll_state == "receipt" else None
        reference = {
            "request_id": "image-1",
            "model": "example-image",
            "status_url": "https://example.test/generations/image-1",
            "cancel_url": "https://example.test/generations/image-1/cancel",
            "can_fetch": True,
            "can_cancel": cancel_state != "unavailable",
            "external_destination": destination,
        }

        async def respond(request):
            calls.append((request.method, request.url.path))
            if request.url.path.endswith("/cancel"):
                await cancel.hold()
                if cancel_state == "refused":
                    return httpx.Response(409, json={"error": {"code": "TOO_LATE"}})
                return httpx.Response(
                    200,
                    json={
                        "id": "image-1",
                        "state": cancel_state,
                        "metadata": {"from_cancel": True, "shared": "cancel"},
                    },
                )
            if request.method == "POST":
                return httpx.Response(
                    200,
                    json={
                        **reference,
                        "id": "image-1",
                        "state": "waiting",
                        "destination": destination,
                        "metadata": {"from_accept": True, "shared": "accept"},
                    },
                )
            if recovering:
                return httpx.Response(200, json=image_payload(1))
            await poll.hold()
            if poll_state == "error":
                return httpx.Response(
                    400, json={"error": {"code": "BAD", "message": "poll failed synthetic-key"}}
                )
            payload = (
                image_payload(1)
                if poll_state == "ready"
                else {
                    "id": "image-1",
                    "state": "ready" if destination else poll_state,
                    "destination": destination,
                }
            )
            return httpx.Response(
                200,
                json={
                    **payload,
                    "can_cancel": reference["can_cancel"],
                    "metadata": {"from_poll": True, "shared": "poll"},
                },
            )

        async with service(tmp_path, respond, CancellationProvider) as (client, app):
            url = await submit(
                client, job(parameters={"prompt": "Bird", "destination": destination})
            )
            await poll.wait()
            assert (await client.post(url + "/fetch")).status_code == 409
            if order == "cancel-after-finished":
                poll.release.set()
                await until(client, url, lambda b: b["status"] != "running")
                cancel.release.set()
                response = await client.post(url + "/cancel")
            else:
                pending = asyncio.create_task(client.post(url + "/cancel"))
                await cancel.wait()
                if order == "finished-during-cancel":
                    poll.release.set()
                    await until(client, url, lambda b: b["status"] != "running")
                cancel.release.set()
                response = await asyncio.wait_for(pending, 2)
                poll.release.set()
            assert response.status_code == 200
            body = await until(client, url, lambda b: b["status"] != "running")
            assert_record(tmp_path, body)
            generation = body["generations"][0]
            result = generation["result"]
            expected = {
                "ready": "completed",
                "receipt": "completed",
                "failed": "failed",
                "blocked": "rejected",
                "incomplete": "incomplete",
            }.get(poll_state)
            if expected is None:
                expected = {"stopped": "cancelled", "ready": "completed"}.get(
                    cancel_state, "in_progress" if poll_state == "error" else poll_state
                )
            assert result["status"] == expected
            assert result["reference"] == reference
            assert result["request_id"] == "image-1"
            assert generation["iteration"] == 1 and generation["cell"] is None
            assert generation["job"]["output_dir"] == "output"
            assert generation["job"]["parameters"]["noise_seed"] == result["metadata"]["seed"]
            assert generation["finished"]
            cancellation = generation["cancellation"]
            if cancel_state in {"refused", "unavailable"}:
                assert cancellation["result"] is None
                assert cancellation["error"]["type"] == (
                    "api_error" if cancel_state == "refused" else "operation_not_supported"
                )
                if cancel_state == "refused":
                    assert cancellation["error"]["status_code"] == 409
            else:
                assert cancellation["error"] is None
                assert (
                    cancellation["result"]["status"]
                    == {"stopped": "cancelled", "waiting": "in_progress", "ready": "completed"}[
                        cancel_state
                    ]
                )
                assert cancellation["result"]["reference"] == reference
                assert cancellation["result"]["artifacts"] == []
            if poll_state == "error":
                assert generation["error"]["type"] == "accepted_interaction"
                assert generation["error"]["status"] == "in_progress"
                assert generation["error"]["request_id"] == "image-1"
                assert generation["error"]["cause"]["status_code"] == 400
                assert generation["error"]["cause"]["code"] == "BAD"
                assert body["status"] == "failed"
            else:
                assert generation["error"] is None
                assert result["metadata"]["from_poll"] is True
            assert result["metadata"]["from_accept"] is True
            assert "submitted_at" in result["metadata"]
            cancel_adopted = cancel_state in {"stopped", "ready"} and (
                order == "cancel-before-finished"
                or poll_state in {"requires_action", "requires_continuation", "error"}
            )
            assert result["metadata"].get("from_cancel", False) == cancel_adopted
            shared = (
                "poll"
                if poll_state in {"ready", "receipt", "failed", "blocked", "incomplete"}
                else "cancel"
                if cancel_adopted
                else "accept"
                if poll_state == "error"
                else "poll"
            )
            assert result["metadata"]["shared"] == shared
            if poll_state == "ready":
                assert len(result["artifacts"]) == 1
                assert (tmp_path / result["artifacts"][0]["path"]).read_bytes() == b"image 1"
                assert result["receipt"] is None
                assert body["status"] == "completed"
            else:
                assert result["artifacts"] == []
                assert not list(tmp_path.rglob("*.png"))
            if destination:
                receipt = result["receipt"]
                assert receipt["destination"] == destination
                assert receipt["metadata"] == {"delivered": True}
                assert destination in (tmp_path / receipt["path"]).read_text()
                assert body["status"] == "completed"
            else:
                assert result["receipt"] is None

        recovering = True
        async with restarted_service(tmp_path, respond, calls, body) as client:
            if expected == "completed" and not result["artifacts"] and not result["receipt"]:
                before = len(calls)
                fetched = (await client.post(url + "/fetch")).json()
                recovered = fetched["generations"][0]
                assert fetched["status"] == "completed" and recovered["error"] is None
                assert recovered["cancellation"] == cancellation
                assert recovered["result"]["reference"] == reference
                assert (
                    tmp_path / recovered["result"]["artifacts"][0]["path"]
                ).read_bytes() == b"image 1"
                assert calls[before:] == [("GET", "/generations/image-1")]
                assert_record(tmp_path, fetched)
        assert calls.count(("POST", "/generate")) == 1

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-63")
def test_interrupted_record_commit_preserves_previously_recorded_siblings(tmp_path, monkeypatch):
    """A commit failure leaves both earlier references readable after the service restarts."""

    async def exercise():
        blocked = asyncio.Event()
        sent = []
        original_connect = sqlite3.connect

        class InterruptedConnection(sqlite3.Connection):
            def commit(self):
                for (content,) in self.execute("SELECT record FROM jobs"):
                    snapshot = json.loads(content)
                    if sum(g["result"] is not None for g in snapshot["generations"]) == 3:
                        raise OSError("Interrupted before committing the record")
                super().commit()

        def interrupted_connect(*args, **kwargs):
            return original_connect(*args, **kwargs, factory=InterruptedConnection)

        async def respond(request):
            if request.method == "POST":
                sent.append(request)
                return httpx.Response(200, json={"id": f"image-{len(sent)}", "state": "waiting"})
            await blocked.wait()

        with monkeypatch.context() as patch:
            patch.setattr(sqlite3, "connect", interrupted_connect)
            async with service(tmp_path, respond) as (client, app):
                url = await submit(client, job(iterations=3))
                await until(client, url, lambda b: all(g["result"] for g in b["generations"]))
        async with service(tmp_path, respond) as (client, app):
            body = (await client.get(url)).json()
            assert [
                g["result"]["request_id"] if g["result"] else None for g in body["generations"]
            ] == ["image-1", "image-2", None]
            assert [g["iteration"] for g in body["generations"]] == [1, 2, 3]
            assert len(sent) == 3

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-68")
def test_cancellation_also_reaches_references_reported_after_the_cancel_request(tmp_path):
    """A submission already in flight is cancelled as soon as its reference becomes known."""

    async def exercise():
        started = asyncio.Event()
        release = asyncio.Event()
        cancellations = []
        sends = []

        async def respond(request):
            if request.url.path.endswith("/cancel"):
                cancellations.append(request)
                return httpx.Response(200, json={"id": "image-1", "state": "stopped"})
            if request.method == "POST":
                sends.append(request)
                started.set()
                await release.wait()
                return httpx.Response(200, json={"id": "image-1", "state": "waiting"})
            return httpx.Response(200, json={"id": "image-1", "state": "stopped"})

        async with service(tmp_path, respond) as (client, app):
            url = await submit(client, job(iterations=3, max_concurrency=1))
            await asyncio.wait_for(started.wait(), 2)
            assert (await client.post(url + "/fetch")).status_code == 409
            assert (await client.post(url + "/cancel")).status_code == 200
            assert not cancellations
            release.set()
            body = await until(client, url, lambda b: b["status"] != "running")
            assert [g["result"]["status"] for g in body["generations"]] == [
                "cancelled",
                "not_submitted",
                "not_submitted",
            ]
            assert len(cancellations) == len(sends) == 1

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-65")
@pytest.mark.req("SP-GEVANNI-70")
@pytest.mark.req("SP-GEVANNI-74")
def test_submission_reuses_validation_and_unknown_jobs_return_not_found(tmp_path):
    """Invalid submissions create no receipt or provider request and return safe errors."""

    async def exercise():
        def respond(request):
            raise AssertionError("Invalid submission must not contact the provider")

        async with service(tmp_path, respond) as (client, app):
            payloads = [
                job(output_dir="../outside"),
                job(parameters={"prompt": "invalid:synthetic-key"}),
                job(
                    matrix_axes={
                        "mode": "cartesian",
                        "axes": [{"field": "prompt", "values": ["Bird", "invalid:synthetic-key"]}],
                    }
                ),
            ]
            for payload in payloads:
                response = await client.post("/api/providers/example/jobs", json=payload)
                assert response.status_code == 422
                assert response.json()["error"]["type"] == "job_validation"
                assert "synthetic-key" not in response.text
            assert read_records(tmp_path) == {}
            assert (await client.get("/api/jobs/missing")).status_code == 404
            for operation in ["cancel", "fetch"]:
                assert (await client.post(f"/api/jobs/missing/{operation}")).status_code == 404

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-72")
@pytest.mark.parametrize("matrix", [False, True])
@pytest.mark.parametrize("operation", ["fetch", "cancel"])
def test_restart_keeps_references_without_work_and_recovers_without_inputs(
    tmp_path, matrix, operation
):
    """Restart retains sibling routes and seeds; recovery needs no original input files."""

    async def exercise():
        source = tmp_path / "source.png"
        source.write_bytes(b"input")
        requests = []
        sent = []
        release = asyncio.Event()
        recovering = False

        async def respond(request):
            requests.append((request.method, str(request.url)))
            if request.url.path == "/generate":
                sent.append(json.loads(request.content))
                number = len(sent)
                return httpx.Response(
                    200,
                    json={
                        "id": f"image-{number}",
                        "state": "waiting",
                        "status_url": f"https://status.test/exact/{number}",
                        "cancel_url": f"https://cancel.test/exact/{number}",
                    },
                )
            number = int(request.url.path.rsplit("/", 1)[1])
            if request.url.host == "cancel.test":
                return httpx.Response(200, json={"id": f"image-{number}", "state": "stopped"})
            assert request.url.host == "status.test"
            if not recovering:
                await release.wait()
            return httpx.Response(200, json=image_payload(number))

        payload = job(parameters={"prompt": "Bird", "images": [source.name]}, max_concurrency=2)
        if matrix:
            payload["matrix_axes"] = {
                "mode": "cartesian",
                "axes": [{"field": "prompt", "values": ["A", "B", "C"]}],
            }
        else:
            payload["iterations"] = 3
        async with service(tmp_path, respond) as (client, app):
            url = await submit(client, payload)
            before = await until(
                client,
                url,
                lambda b: sum(g["result"] is not None for g in b["generations"]) == 2,
            )
        assert len(sent) == 2
        source.unlink()
        recovering = True
        count = len(requests)
        async with service(tmp_path, respond) as (client, app):
            body = (await client.get(url)).json()
            assert body["status"] == "interrupted"
            assert body["generations"] == before["generations"]
            await asyncio.sleep(0.01)
            assert len(requests) == count
            response = await client.post(url + "/" + operation)
            assert response.status_code == 200, response.text
            body = response.json()
            for number, generation in enumerate(body["generations"][:2], 1):
                assert generation["cell" if matrix else "iteration"] == number
                result = generation["result"]
                assert result["status"] == ("completed" if operation == "fetch" else "cancelled")
                assert result["metadata"]["seed"] == sent[number - 1]["noise_seed"]
                assert (
                    generation["job"]["parameters"]["noise_seed"] == sent[number - 1]["noise_seed"]
                )
                if operation == "fetch":
                    artifact = result["artifacts"][0]
                    assert (tmp_path / artifact["path"]).read_bytes() == f"image {number}".encode()
                    if matrix:
                        assert f"c{number}-v1-1/" in artifact["path"]
            expected_host = "status" if operation == "fetch" else "cancel"
            assert [u for _, u in requests[count:]] == [
                f"https://{expected_host}.test/exact/1",
                f"https://{expected_host}.test/exact/2",
            ]
            assert body["generations"][2]["result"] is None
            assert len(sent) == 2
            # Repeated recovery preserves completed files and does not repeat fetches.
            count = len(requests)
            assert (await client.post(url + "/fetch")).status_code == 200
            assert len(requests) == count
        count = len(requests)
        async with service(tmp_path, respond) as (client, app):
            assert (await client.get(url)).json()["generations"] == body["generations"]
            assert len(requests) == count

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-74")
def test_topaz_records_before_upload_and_keeps_reference_after_upload_failure(
    tmp_path, monkeypatch
):
    """Topaz's early reference survives a later upload error and is recoverable after restart."""
    from test_topaz import video_parameters

    from gevanni.providers.topaz import TopazProvider

    monkeypatch.setenv("TOPAZ_API_KEY", "synthetic-key")
    monkeypatch.setenv("TOPAZ_BASE_URL", "https://topaz.test")

    async def exercise():
        source = tmp_path / "video.mp4"
        source.write_bytes(b"video")
        uploading = asyncio.Event()
        release = asyncio.Event()
        requests = []

        async def respond(request):
            requests.append((request.method, str(request.url)))
            if request.method == "POST":
                return httpx.Response(
                    200,
                    json={
                        "requestId": "known-video",
                        "uploadUrls": ["https://storage.test/upload"],
                        "estimates": {"credits": 2},
                    },
                )
            if request.method == "PUT":
                uploading.set()
                await release.wait()
                return httpx.Response(400, json={"message": "synthetic-key"})
            assert request.url.path == "/video/known-video/status"
            return httpx.Response(200, json={"status": "failed"})

        async with service(tmp_path, respond, TopazProvider) as (client, app):
            response = await client.post(
                "/api/providers/topaz/jobs",
                json=job(app_id="topaz/proteus", parameters=video_parameters(source, express=True)),
            )
            assert response.status_code == 202
            url = response.json()["status_url"]
            await asyncio.wait_for(uploading.wait(), 2)
            body = (await client.get(url)).json()
            generation = body["generations"][0]
            assert not generation["finished"]
            assert generation["result"]["reference"]["request_id"] == "known-video"
            assert generation["result"]["metadata"]["estimates"] == {"credits": 2}
            record = read_records(tmp_path)[body["id"]]
            assert record["generations"][0] == generation
            submitted_at = generation["result"]["metadata"]["submitted_at"]
            release.set()
            body = await until(client, url, lambda b: b["status"] == "failed")
            generation = body["generations"][0]
            assert generation["error"]["type"] == "accepted_interaction"
            assert generation["error"]["cause"]["status_code"] == 400
            assert generation["result"]["metadata"]["submitted_at"] == submitted_at
        count = len(requests)
        source.unlink()
        async with service(tmp_path, respond, TopazProvider) as (client, app):
            assert (await client.get(url)).json()["generations"][0] == generation
            assert len(requests) == count
            response = await client.post(url + "/fetch")
            assert response.json()["generations"][0]["result"]["status"] == "failed"
            assert requests[count:] == [("GET", "https://topaz.test/video/known-video/status")]

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.req("SP-GEVANNI-45")
@pytest.mark.req("SP-GEVANNI-66")
def test_matrix_preserves_order_skips_saved_cells_and_advances_shared_take(tmp_path):
    """Partial matrix runs resume unfinished cells, report omissions and advance completed takes."""

    async def exercise():
        prompts = []

        def respond(request):
            assert request.method == "POST"
            prompts.append(json.loads(request.content)["prompt"])
            number = len(prompts)
            payload = {"id": "image-2", "state": "failed"} if number == 2 else image_payload(number)
            return httpx.Response(200, json=payload)

        payload = job(
            matrix_axes={"mode": "cartesian", "axes": [{"field": "prompt", "values": ["A", "B"]}]}
        )
        async with service(tmp_path, respond) as (client, app):
            first = await submit(client, payload)
            body = await until(client, first, lambda b: b["status"] == "partial_failure")
            assert [g["cell"] for g in body["generations"]] == [1, 2]
            second = await submit(client, payload)
            body = await until(client, second, lambda b: b["status"] == "completed")
            assert prompts == ["A", "B", "B"]
            assert body["generations"][0]["skipped"] is True
            assert body["generations"][0]["take"] == 1
            assert body["generations"][1]["result"]["artifacts"][0]["path"] == (
                "output/c2-v1-1/bird_c2_v1-1-1.png"
            )
            third = await submit(client, payload)
            body = await until(client, third, lambda b: b["status"] == "completed")
            assert prompts == ["A", "B", "B", "A", "B"]
            assert [g["result"]["take"] for g in body["generations"]] == [2, 2]
            assert all(not g["skipped"] for g in body["generations"])
            assert (tmp_path / "output/c1-v1-1/bird_c1_v1-1-1.png").read_bytes() == b"image 1"

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-71")
@pytest.mark.req("SP-GEVANNI-57")
@pytest.mark.parametrize("problem", ["media", "directory"])
def test_helper_warnings_are_separate_from_saved_generation(tmp_path, monkeypatch, problem):
    """Missing media and real helper file conflicts leave generation state and output intact."""
    if problem == "media":
        import sys

        monkeypatch.setitem(sys.modules, "cv2", None)

    async def exercise():
        def respond(request):
            if request.method == "POST":
                return httpx.Response(
                    200,
                    json={
                        "id": None,
                        "state": "ready",
                        "images": [
                            {"url": "https://media.test/1"},
                            {"url": "https://media.test/2"},
                        ],
                    },
                )
            if problem == "directory":
                (tmp_path / "output/v1-1/bird.json").mkdir(exist_ok=True)
            return httpx.Response(200, content=b"image")

        async with service(tmp_path, respond) as (client, app):
            url = await submit(client)
            body = await until(client, url, lambda b: b["status"] == "completed")
            generation = body["generations"][0]
            assert generation["result"]["status"] == "completed"
            assert len(generation["result"]["artifacts"]) == 2
            assert generation["error"] is None
            warnings = generation["helper_warnings"]
            assert warnings
            if problem == "media":
                assert any("gevanni[media]" in w["message"] for w in warnings)
                assert (tmp_path / "output/v1-1/bird.json").is_file()
            else:
                assert any(w["path"] == "output/v1-1/bird.json" for w in warnings)

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-70")
@pytest.mark.req("SP-GEVANNI-63")
def test_recovery_preserves_capabilities_and_external_delivery_receipt(tmp_path):
    """Restart keeps operation capabilities and the external destination and stores its receipt."""

    async def exercise():
        release = asyncio.Event()
        recovered = False
        requests = []
        destination = "https://delivery.test/output.png"

        async def respond(request):
            requests.append(request)
            if request.method == "POST":
                return httpx.Response(
                    200,
                    json={
                        "id": "external-1",
                        "state": "waiting",
                        "can_cancel": False,
                        "destination": destination,
                    },
                )
            if not recovered:
                await release.wait()
            return httpx.Response(
                200,
                json={
                    "id": "external-1",
                    "state": "ready",
                    "destination": destination,
                    "can_cancel": False,
                },
            )

        async with service(tmp_path, respond) as (client, app):
            url = await submit(
                client, job(parameters={"prompt": "Bird", "destination": destination})
            )
            body = await until(client, url, lambda b: b["generations"][0]["result"] is not None)
        recovered = True
        count = len(requests)
        async with service(tmp_path, respond) as (client, app):
            generation = (await client.get(url)).json()["generations"][0]
            reference = generation["result"]["reference"]
            assert reference["can_fetch"] and not reference["can_cancel"]
            assert reference["external_destination"] == destination
            body = (await client.post(url + "/cancel")).json()
            assert (
                body["generations"][0]["cancellation"]["error"]["type"] == "operation_not_supported"
            )
            assert len(requests) == count
            body = (await client.post(url + "/fetch")).json()
            result = body["generations"][0]["result"]
            assert result["status"] == "completed"
            assert result["artifacts"] == []
            assert result["receipt"]["destination"] == destination
            assert (tmp_path / result["receipt"]["path"]).is_file()
            assert result["receipt"]["metadata"] == {"delivered": True}
            assert len(requests) == count + 1

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-74")
@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.parametrize("state", ["http", "failed", "blocked", "stopped", "ready"])
def test_provider_states_stay_distinct_from_submission_http_failures(tmp_path, state):
    """Provider terminal states are results; HTTP failures retain status, code and safe messages."""

    async def exercise():
        def respond(request):
            if state == "http":
                return httpx.Response(
                    401, json={"error": {"code": "AUTH", "message": "invalid synthetic-key"}}
                )
            return httpx.Response(200, json={"id": "request-1", "state": state})

        async with service(tmp_path, respond) as (client, app):
            url = await submit(client)
            body = await until(client, url, lambda b: b["status"] != "running")
            generation = body["generations"][0]
            if state == "http":
                assert generation["result"] is None
                assert generation["error"]["type"] == "api_error"
                assert generation["error"]["status_code"] == 401
                assert generation["error"]["message"] == "invalid [REDACTED]"
            else:
                if state == "ready":
                    assert generation["error"]["type"] == "accepted_interaction"
                    assert generation["result"]["status"] == "completed"
                    assert body["status"] == "failed"
                    return
                assert generation["error"] is None
                assert (
                    generation["result"]["status"]
                    == {"failed": "failed", "blocked": "rejected", "stopped": "cancelled"}[state]
                )
                assert generation["result"]["provider_status"] == state
            assert "synthetic-key" not in json.dumps(body)

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-68")
@pytest.mark.req("SP-GEVANNI-48")
@pytest.mark.parametrize("state", ["stopped", "waiting", "ready", "refused"])
def test_cancel_stops_unsent_siblings_and_retains_provider_response(tmp_path, state):
    """Cancellation stops later submissions while preserving confirmation, refusal or completion."""

    async def exercise():
        release = asyncio.Event()
        sends = []
        cancellations = []

        async def respond(request):
            if request.url.path.endswith("/cancel"):
                cancellations.append(request)
                if state == "refused":
                    release.set()
                    return httpx.Response(409, json={"error": {"code": "TOO_LATE"}})
                if state == "waiting":
                    return httpx.Response(200)  # acknowledgement; library confirms via GET
                release.set()
                return httpx.Response(200, json={"id": "image-1", "state": state})
            if request.method == "POST":
                sends.append(request)
                return httpx.Response(200, json={"id": "image-1", "state": "waiting"})
            if state == "waiting":
                return httpx.Response(200, json={"id": "image-1", "state": "waiting"})
            await release.wait()
            return httpx.Response(
                200,
                json=(
                    {"id": "image-1", "state": "stopped"}
                    if state == "stopped"
                    else image_payload(1)
                ),
            )

        async with service(tmp_path, respond) as (client, app):
            url = await submit(client, job(iterations=3, max_concurrency=1))
            await until(client, url, lambda b: b["generations"][0]["result"] is not None)
            response = await client.post(url + "/cancel")
            assert response.status_code == 200, response.text
            body = response.json()
            cancellation = body["generations"][0]["cancellation"]
            if state == "refused":
                assert cancellation["error"]["status_code"] == 409
            else:
                expected = {"stopped": "cancelled", "waiting": "in_progress", "ready": "completed"}
                assert cancellation["result"]["status"] == expected[state]
            if state != "waiting":
                body = await until(client, url, lambda b: b["status"] != "running")
                assert [g["result"]["status"] for g in body["generations"]][1:] == [
                    "not_submitted",
                    "not_submitted",
                ]
                if state == "ready":
                    assert body["generations"][0]["result"]["artifacts"]
            assert len(sends) == len(cancellations) == 1

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-66")
@pytest.mark.req("SP-GEVANNI-48")
@pytest.mark.req("SP-GEVANNI-71")
def test_synchronous_completion_keeps_results_and_reports_unavailable_cancel(tmp_path):
    """An ID-less result stays saved through cancellation and restart without resubmission."""

    async def exercise():
        requests = []

        def respond(request):
            requests.append(request)
            return httpx.Response(200, json={**image_payload(1), "id": None})

        async with service(tmp_path, respond) as (client, app):
            url = await submit(client)
            body = await until(client, url, lambda b: b["status"] == "completed")
            result = body["generations"][0]["result"]
            assert result["request_id"] is None
            assert not result["reference"]["can_fetch"]
            body = (await client.post(url + "/cancel")).json()
            assert body["generations"][0]["result"] == result
            assert (
                body["generations"][0]["cancellation"]["error"]["type"] == "operation_not_supported"
            )
            assert (tmp_path / "output/v1-1/bird.json").exists()
        async with service(tmp_path, respond) as (client, app):
            assert (await client.post(url + "/fetch")).status_code == 200
            assert (await client.get(url)).json()["generations"][0]["result"] == result
            assert len(requests) == 1

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-68")
@pytest.mark.req("SP-GEVANNI-63")
def test_delayed_cancellation_preserves_output_saved_while_waiting(tmp_path):
    """A late cancellation response cannot replace an independently saved completion."""

    async def exercise():
        finish_generation = asyncio.Event()
        cancel_started = asyncio.Event()
        finish_cancel = asyncio.Event()

        async def respond(request):
            if request.url.path.endswith("/cancel"):
                cancel_started.set()
                await finish_cancel.wait()
                return httpx.Response(200, json={"id": "image-1", "state": "stopped"})
            if request.method == "POST":
                return httpx.Response(200, json={"id": "image-1", "state": "waiting"})
            await finish_generation.wait()
            return httpx.Response(200, json=image_payload(1))

        async with service(tmp_path, respond) as (client, app):
            url = await submit(client)
            await until(client, url, lambda b: b["generations"][0]["result"] is not None)
            cancel = asyncio.create_task(client.post(url + "/cancel"))
            await asyncio.wait_for(cancel_started.wait(), 2)
            finish_generation.set()
            completed = await until(client, url, lambda b: b["status"] == "completed")
            result = completed["generations"][0]["result"]
            finish_cancel.set()
            response = await asyncio.wait_for(cancel, 2)
            body = response.json()
            generation = body["generations"][0]
            assert generation["result"] == result
            assert generation["cancellation"]["result"]["status"] == "cancelled"
            artifact = result["artifacts"][0]
            assert (tmp_path / artifact["path"]).read_bytes() == b"image 1"
            stored = read_records(tmp_path)[body["id"]]
            assert stored["generations"][0] == generation
        async with service(tmp_path, respond) as (client, app):
            assert (await client.get(url)).json()["generations"][0] == generation

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-74")
@pytest.mark.parametrize("failed_operation", ["run", "fetch"])
def test_explicit_fetch_retries_completed_generation_after_download_failure(
    tmp_path, failed_operation
):
    """Unstored completed media remains recoverable after execution or a previous explicit fetch."""

    async def exercise():
        recovering = False
        blocked_poll = asyncio.Event()
        requests = []
        downloads = 0

        async def respond(request):
            nonlocal downloads
            requests.append((request.method, str(request.url)))
            if request.method == "POST":
                return httpx.Response(200, json={"id": "image-1", "state": "waiting"})
            if request.url.host == "media.test":
                downloads += 1
                if downloads == 1:
                    if failed_operation == "run":
                        return httpx.Response(400)
                    # The real save reserves v1-1 before requesting media. A
                    # directory at its output filename makes open('xb') fail.
                    (tmp_path / "output/v1-1/bird_v1-1-1.png").mkdir()
                return httpx.Response(200, content=b"recovered image")
            if failed_operation == "fetch" and not recovering:
                await blocked_poll.wait()
            return httpx.Response(
                200,
                json={
                    "id": "image-1",
                    "state": "ready",
                    "images": [{"url": "https://media.test/output"}],
                },
            )

        async with service(tmp_path, respond) as (client, app):
            url = await submit(client)
            if failed_operation == "run":
                body = await until(client, url, lambda b: b["generations"][0]["error"])
                assert body["generations"][0]["result"]["status"] == "completed"
            else:
                await until(client, url, lambda b: b["generations"][0]["result"] is not None)
        recovering = True
        count = len(requests)
        async with service(tmp_path, respond) as (client, app):
            await client.get(url)
            await asyncio.sleep(0.01)
            assert len(requests) == count
            if failed_operation == "fetch":
                body = (await client.post(url + "/fetch")).json()
                generation = body["generations"][0]
                assert generation["result"]["status"] == "completed"
                assert generation["result"]["artifacts"] == []
                assert generation["error"]["type"] == "accepted_interaction"
            body = (await client.post(url + "/fetch")).json()
            generation = body["generations"][0]
            assert generation["error"] is None
            assert body["status"] == "completed"
            path = generation["result"]["artifacts"][0]["path"]
            assert (tmp_path / path).read_bytes() == b"recovered image"
            assert sum(method == "POST" for method, _ in requests) == 1
            assert downloads == 2
            count = len(requests)
            await client.post(url + "/fetch")
            assert len(requests) == count

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-68")
@pytest.mark.req("SP-GEVANNI-46")
@pytest.mark.parametrize("state", ["requires_action", "requires_continuation"])
@pytest.mark.parametrize("can_cancel", [True, False])
def test_explicit_cancel_handles_generations_waiting_for_user_action(tmp_path, state, can_cancel):
    """Nonterminal action states permit explicit cancellation or report its unavailability."""

    class ActionProvider(ServiceProvider):
        status_map = {**ServiceProvider.status_map, state: state}

    async def exercise():
        cancellations = []

        def respond(request):
            if request.url.path.endswith("/cancel"):
                cancellations.append(request)
                return httpx.Response(200, json={"id": "image-1", "state": "stopped"})
            assert request.url.path == "/generate", "Action states must not poll automatically"
            return httpx.Response(
                200, json={"id": "image-1", "state": state, "can_cancel": can_cancel}
            )

        async with service(tmp_path, respond, ActionProvider) as (client, app):
            url = await submit(client)
            await until(client, url, lambda b: b["status"] != "running")
            body = (await client.post(url + "/cancel")).json()
            generation = body["generations"][0]
            cancellation = generation["cancellation"]
            assert cancellation is not None
            if can_cancel:
                assert len(cancellations) == 1
                assert cancellation["result"]["status"] == "cancelled"
                assert generation["result"]["status"] == "cancelled"
            else:
                assert not cancellations
                assert cancellation["error"]["type"] == "operation_not_supported"
                assert generation["result"]["status"] == state

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-68")
@pytest.mark.req("SP-GEVANNI-66")
@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.parametrize("state", ["requires_action", "requires_continuation"])
def test_cancel_updates_action_required_generation_while_sibling_is_running(tmp_path, state):
    """Provider confirmations update both results immediately while the submission still runs."""

    class ActionProvider(ServiceProvider):
        status_map = {**ServiceProvider.status_map, state: state}

    async def exercise():
        finish_sibling = asyncio.Event()
        requests = []
        sends = 0
        cancellations = []

        async def respond(request):
            nonlocal sends
            requests.append(request)
            if request.url.path == "/generate":
                sends += 1
                return httpx.Response(
                    200,
                    json={"id": f"image-{sends}", "state": state if sends == 1 else "waiting"},
                )
            if request.url.path.endswith("/cancel"):
                identifier = request.url.path.split("/")[-2]
                cancellations.append(identifier)
                return httpx.Response(200, json={"id": identifier, "state": "stopped"})
            assert request.url.path == "/generations/image-2", "Action states must not poll"
            await finish_sibling.wait()
            return httpx.Response(200, json={"id": "image-2", "state": "stopped"})

        async with service(tmp_path, respond, ActionProvider) as (client, app):
            url = await submit(client, job(iterations=2))
            before = await until(
                client,
                url,
                lambda b: (
                    b["generations"][0]["finished"] and b["generations"][1]["result"] is not None
                ),
            )
            assert before["status"] == "running"
            assert not before["generations"][1]["finished"]
            assert [g["result"]["status"] for g in before["generations"]] == [state, "in_progress"]

            response = await client.post(url + "/cancel")
            assert response.status_code == 200, response.text
            assert cancellations == ["image-1", "image-2"]
            body = (await client.get(url)).json()
            assert body["status"] == "running"
            assert [g["cancellation"]["result"]["status"] for g in body["generations"]] == [
                "cancelled",
                "cancelled",
            ]
            assert [g["result"]["status"] for g in body["generations"]] == [
                "cancelled",
                "cancelled",
            ]

            finish_sibling.set()
            body = await until(client, url, lambda b: b["status"] != "running")
            assert body["status"] == "cancelled"
            assert [g["result"]["status"] for g in body["generations"]] == [
                "cancelled",
                "cancelled",
            ]
            stored = read_records(tmp_path)[body["id"]]
            assert stored["generations"] == body["generations"]

        count = len(requests)
        async with service(tmp_path, respond, ActionProvider) as (client, app):
            restored = (await client.get(url)).json()
            assert restored["status"] == "cancelled"
            assert restored["generations"] == body["generations"]
            assert len(requests) == count

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-63")
def test_unreadable_record_does_not_block_other_jobs_and_warns_at_startup(tmp_path, caplog):
    """A broken record survives intact while healthy references remain available after startup."""

    async def exercise():
        blocked = asyncio.Event()
        requests = []
        recovering = False
        sends = 0

        async def respond(request):
            nonlocal sends
            requests.append(request)
            if request.url.path.endswith("/cancel"):
                return httpx.Response(200, json={"id": "image-2", "state": "stopped"})
            if request.method == "POST":
                sends += 1
                return httpx.Response(200, json={"id": f"image-{sends}", "state": "waiting"})
            if not recovering:
                await blocked.wait()
            return httpx.Response(200, json=image_payload(1))

        async with service(tmp_path, respond) as (client, app):
            url = await submit(client)
            await until(client, url, lambda b: b["generations"][0]["result"] is not None)
            cancel_url = await submit(client)
            await until(client, cancel_url, lambda b: b["generations"][0]["result"] is not None)
        folder = tmp_path / ".gevanni/jobs"
        folder.mkdir(parents=True)
        for identifier, record in read_records(tmp_path).items():
            record.pop("accepted_at")
            (folder / f"{identifier}.json").write_text(json.dumps(record))
        (tmp_path / ".gevanni/jobs.sqlite3").unlink()
        broken = folder / "broken.json"
        content = b'{"broken":"synthetic-key"'
        broken.write_bytes(content)
        count = len(requests)
        recovering = True
        with pytest.warns(RuntimeWarning, match="broken.json"):
            async with service(tmp_path, respond) as (client, app):
                body = (await client.get(url)).json()
                assert body["generations"][0]["result"]["request_id"] == "image-1"
                assert len(requests) == count
                body = (await client.post(url + "/fetch")).json()
                assert body["generations"][0]["result"]["status"] == "completed"
                body = (await client.post(cancel_url + "/cancel")).json()
                assert body["generations"][0]["result"]["status"] == "cancelled"
                assert sends == 2
                assert broken.read_bytes() == content
                assert str(broken) in caplog.text
                assert "synthetic-key" not in caplog.text

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-68")
@pytest.mark.req("SP-GEVANNI-49")
@pytest.mark.parametrize("first", ["stopped", "ready"])
@pytest.mark.parametrize("second", ["waiting", "refused"])
def test_repeated_cancel_preserves_confirmed_terminal_before_finished(tmp_path, first, second):
    """A later acknowledgement or refusal cannot erase an earlier terminal observation."""

    async def exercise():
        poll = ResponseGate()
        calls, cancels = [], []
        recovering = False

        async def respond(request):
            calls.append((request.method, request.url.path))
            if request.url.path.endswith("/cancel"):
                state = first if not cancels else second
                cancels.append(state)
                if state == "refused":
                    return httpx.Response(409, json={"error": {"code": "ALREADY_ENDED"}})
                return httpx.Response(
                    200,
                    json={
                        "id": "image-1",
                        "state": state,
                        "metadata": {"cancel_number": len(cancels)},
                    },
                )
            if request.method == "POST":
                return httpx.Response(200, json={"id": "image-1", "state": "waiting"})
            if recovering:
                return httpx.Response(200, json=image_payload(1))
            await poll.hold()
            return httpx.Response(
                200,
                json={"id": "image-1", "state": "requires_action", "metadata": {"from_poll": True}},
            )

        async with service(tmp_path, respond, CancellationProvider) as (client, app):
            url = await submit(client)
            await poll.wait()
            initial = (await client.post(url + "/cancel")).json()
            repeated = (await client.post(url + "/cancel")).json()
            poll.release.set()
            body = await until(client, url, lambda b: b["status"] != "running")
            generation = body["generations"][0]
            result = generation["result"]
            expected = "cancelled" if first == "stopped" else "completed"
            for observed in (initial, repeated, body):
                assert observed["generations"][0]["result"]["status"] == expected
            assert initial["status"] == repeated["status"] == "running"
            assert result["artifacts"] == [] and result["receipt"] is None
            assert not list(tmp_path.rglob("*.png"))
            assert generation["error"] is None
            assert result["reference"] == initial["generations"][0]["result"]["reference"]
            assert result["metadata"]["cancel_number"] == 1
            assert result["metadata"]["from_poll"] is True
            assert "submitted_at" in result["metadata"] and "seed" in result["metadata"]
            cancellation = generation["cancellation"]
            if first == "stopped":
                assert cancels == [first]
                assert cancellation == initial["generations"][0]["cancellation"]
                assert body["status"] == "cancelled"
            else:
                assert cancels == [first, second]
                assert body["status"] == "interrupted"
                if second == "waiting":
                    assert cancellation["error"] is None
                    assert cancellation["result"]["status"] == "in_progress"
                    assert cancellation["result"]["metadata"]["cancel_number"] == 2
                else:
                    assert cancellation["result"] is None
                    assert cancellation["error"]["status_code"] == 409
            assert_record(tmp_path, body)
        recovering = True
        async with restarted_service(tmp_path, respond, calls, body) as client:
            count = len(calls)
            fetched = (await client.post(url + "/fetch")).json()
            if first == "ready":
                assert fetched["status"] == "completed"
                assert fetched["generations"][0]["cancellation"] == cancellation
                path = fetched["generations"][0]["result"]["artifacts"][0]["path"]
                assert (tmp_path / path).read_bytes() == b"image 1"
                assert calls[count:] == [("GET", "/generations/image-1")]
            else:
                assert fetched == body and len(calls) == count
            assert_record(tmp_path, fetched)
        assert calls.count(("POST", "/generate")) == 1

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-68")
def test_restart_before_finished_keeps_confirmed_cancellation(tmp_path):
    """Stopping the service before its poll returns retains the already confirmed cancellation."""

    async def exercise():
        poll = ResponseGate()
        calls = []

        async def respond(request):
            calls.append((request.method, request.url.path))
            if request.url.path.endswith("/cancel"):
                return httpx.Response(200, json={"id": "image-1", "state": "stopped"})
            if request.method == "POST":
                return httpx.Response(200, json={"id": "image-1", "state": "waiting"})
            await poll.hold()
            raise AssertionError("The original poll must be interrupted by shutdown")

        async with service(tmp_path, respond, CancellationProvider) as (client, app):
            url = await submit(client)
            await poll.wait()
            body = (await client.post(url + "/cancel")).json()
            assert body["status"] == "running"
            generation = body["generations"][0]
            assert generation["result"]["status"] == "cancelled"
            assert generation["result"]["reference"]["request_id"] == "image-1"
            assert generation["error"] is None
            assert generation["cancellation"]["result"]["status"] == "cancelled"
            assert "submitted_at" in generation["result"]["metadata"]
            assert generation["result"]["artifacts"] == []
            assert generation["result"]["receipt"] is None
            assert not list(tmp_path.rglob("*.png"))
            assert_record(tmp_path, body)
        assert_record(tmp_path, body)
        async with restarted_service(tmp_path, respond, calls, body, status="cancelled") as client:
            count = len(calls)
            assert (await client.post(url + "/cancel")).json()["status"] == "cancelled"
            assert len(calls) == count

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-66")
@pytest.mark.req("SP-GEVANNI-68")
@pytest.mark.parametrize("state", ["requires_action", "requires_continuation"])
@pytest.mark.parametrize("order", ["finished-during-cancel", "cancel-before-finished"])
def test_cancel_and_action_notification_are_visible_while_sibling_polls(tmp_path, state, order):
    """Confirmed cancellation survives either notification order without waiting for a sibling."""

    async def exercise():
        polls = [ResponseGate(), ResponseGate()]
        cancel = ResponseGate()
        calls = []
        sends = 0

        async def respond(request):
            nonlocal sends
            calls.append((request.method, request.url.path))
            if request.url.path == "/generate":
                sends += 1
                return httpx.Response(200, json={"id": f"image-{sends}", "state": "waiting"})
            if request.url.path.endswith("/cancel"):
                identifier = request.url.path.split("/")[-2]
                if identifier == "image-1":
                    await cancel.hold()
                return httpx.Response(200, json={"id": identifier, "state": "stopped"})
            identifier = request.url.path.rsplit("/", 1)[1]
            index = int(identifier[-1]) - 1
            await polls[index].hold()
            return httpx.Response(
                200,
                json={
                    "id": identifier,
                    "state": state if index == 0 else "stopped",
                    "metadata": {"from_poll": identifier},
                },
            )

        async with service(tmp_path, respond, CancellationProvider) as (client, app):
            url = await submit(client, job(iterations=2))
            for poll in polls:
                await poll.wait()
            pending = asyncio.create_task(client.post(url + "/cancel"))
            await cancel.wait()
            if order == "finished-during-cancel":
                polls[0].release.set()
                await until(client, url, lambda b: b["generations"][0]["finished"])
            cancel.release.set()
            assert (await asyncio.wait_for(pending, 2)).status_code == 200
            polls[0].release.set()
            # The metadata proves that the first generation's finished notification
            # has arrived; cancellation may already have set its finished flag.
            during = await until(
                client, url, lambda b: "from_poll" in b["generations"][0]["result"]["metadata"]
            )
            assert during["status"] == "running"
            assert [g["result"]["status"] for g in during["generations"]] == [
                "cancelled",
                "cancelled",
            ]
            assert (await client.post(url + "/fetch")).status_code == 409
            assert_record(tmp_path, during)
            polls[1].release.set()
            body = await until(client, url, lambda b: b["status"] != "running")
            assert body["status"] == "cancelled"
            for index, generation in enumerate(body["generations"], 1):
                result = generation["result"]
                assert result["status"] == "cancelled" and generation["error"] is None
                assert result["reference"]["request_id"] == f"image-{index}"
                assert result["reference"]["model"] == "example-image"
                assert generation["iteration"] == index
                assert generation["cancellation"]["result"]["status"] == "cancelled"
                assert result["metadata"]["from_poll"] == f"image-{index}"
                assert "submitted_at" in result["metadata"]
                assert result["artifacts"] == [] and result["receipt"] is None
            assert not list(tmp_path.rglob("*.png"))
            assert_record(tmp_path, body)
        async with restarted_service(tmp_path, respond, calls, body):
            pass
        assert sends == 2

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-67")
@pytest.mark.req("SP-GEVANNI-68")
@pytest.mark.parametrize(
    "first,second", [("stopped", "refused"), ("ready", "refused"), ("ready", "waiting")]
)
def test_route_and_accepted_notification_preserve_first_terminal(tmp_path, first, second):
    """A terminal response survives cancellation by both the route and acceptance notification."""

    async def exercise():
        create_second, cancel_first = ResponseGate(), ResponseGate()
        polls = [ResponseGate(), ResponseGate()]
        calls = []
        sends = 0
        cancels = {"image-1": 0, "image-2": 0}

        async def respond(request):
            nonlocal sends
            calls.append((request.method, request.url.path))
            if request.url.path == "/generate":
                sends += 1
                number = sends
                if number == 2:
                    await create_second.hold()
                return httpx.Response(200, json={"id": f"image-{number}", "state": "waiting"})
            if request.url.path.endswith("/cancel"):
                identifier = request.url.path.split("/")[-2]
                cancels[identifier] += 1
                if identifier == "image-1":
                    await cancel_first.hold()
                    answer = "stopped"
                else:
                    answer = first if cancels[identifier] == 1 else second
                if answer == "refused":
                    return httpx.Response(409, json={"error": {"code": "ALREADY_ENDED"}})
                return httpx.Response(
                    200,
                    json={
                        "id": identifier,
                        "state": answer,
                        "metadata": {"cancel_number": cancels[identifier]},
                    },
                )
            identifier = request.url.path.rsplit("/", 1)[1]
            index = int(identifier[-1]) - 1
            await polls[index].hold()
            return httpx.Response(
                200,
                json={
                    "id": identifier,
                    "state": "stopped" if index == 0 else "requires_action",
                    "metadata": {"from_poll": True},
                },
            )

        async with service(tmp_path, respond, CancellationProvider) as (client, app):
            url = await submit(client, job(iterations=2))
            await create_second.wait()
            await polls[0].wait()
            pending = asyncio.create_task(client.post(url + "/cancel"))
            await cancel_first.wait()
            create_second.release.set()
            await until(client, url, lambda b: b["generations"][1]["result"] is not None)
            cancel_first.release.set()
            assert (await asyncio.wait_for(pending, 2)).status_code == 200
            # Reaching this poll proves that the accepted callback has left its
            # cancellation lock; no second cancellation response is still pending.
            await polls[1].wait()
            for poll in polls:
                poll.release.set()
            body = await until(client, url, lambda b: b["status"] != "running")
            expected = "cancelled" if first == "stopped" else "completed"
            assert [g["result"]["status"] for g in body["generations"]] == ["cancelled", expected]
            assert cancels == {"image-1": 1, "image-2": 1 if first == "stopped" else 2}
            for index, generation in enumerate(body["generations"], 1):
                result = generation["result"]
                assert generation["error"] is None
                assert result["reference"]["request_id"] == f"image-{index}"
                assert result["metadata"]["cancel_number"] == 1
                assert result["metadata"]["from_poll"] is True
                assert "submitted_at" in result["metadata"]
                assert result["artifacts"] == [] and result["receipt"] is None
            cancellation = body["generations"][1]["cancellation"]
            if first == "stopped":
                assert cancellation["result"]["status"] == "cancelled"
                assert cancellation["error"] is None
            elif second == "waiting":
                assert cancellation["result"]["status"] == "in_progress"
                assert cancellation["error"] is None
            else:
                assert cancellation["result"] is None
                assert cancellation["error"]["status_code"] == 409
            assert not list(tmp_path.rglob("*.png"))
            assert_record(tmp_path, body)
        async with restarted_service(tmp_path, respond, calls, body):
            pass
        assert sends == 2

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-67")
@pytest.mark.req("SP-GEVANNI-68")
@pytest.mark.req("SP-GEVANNI-74")
@pytest.mark.parametrize("completed_in", ["create", "poll"])
@pytest.mark.parametrize("fail", [False, True])
@pytest.mark.parametrize("order", ["finished-during-cancel", "cancel-before-finished"])
def test_cancel_preserves_download_outcome_and_explicit_recovery(
    tmp_path, completed_in, fail, order
):
    """Cancellation preserves saves and download failures, which explicit fetch can recover."""

    async def exercise():
        download, cancel = ResponseGate(), ResponseGate()
        calls = []
        recovering = False
        ready = {
            "id": "image-1",
            "state": "ready",
            "images": [{"url": "https://media.test/image"}],
            "metadata": {"from_completion": True},
        }

        async def respond(request):
            calls.append((request.method, request.url.host, request.url.path))
            if request.url.host == "media.test":
                if not recovering:
                    await download.hold()
                    if fail:
                        return httpx.Response(404)
                return httpx.Response(200, content=b"downloaded image")
            if request.url.path.endswith("/cancel"):
                await cancel.hold()
                return httpx.Response(200, json={"id": "image-1", "state": "stopped"})
            if request.method == "POST" and completed_in == "poll":
                return httpx.Response(200, json={"id": "image-1", "state": "waiting"})
            return httpx.Response(200, json=ready)

        async with service(tmp_path, respond, CancellationProvider) as (client, app):
            url = await submit(client)
            await download.wait()
            before = (await client.get(url)).json()["generations"][0]
            assert before["result"]["status"] == (
                "completed" if completed_in == "create" else "in_progress"
            )
            assert before["result"]["artifacts"] == []
            assert (await client.post(url + "/fetch")).status_code == 409
            pending = asyncio.create_task(client.post(url + "/cancel"))
            await cancel.wait()
            if order == "finished-during-cancel":
                download.release.set()
                await until(client, url, lambda b: b["status"] != "running")
            cancel.release.set()
            assert (await asyncio.wait_for(pending, 2)).status_code == 200
            download.release.set()
            body = await until(client, url, lambda b: b["status"] != "running")
            generation = body["generations"][0]
            result = generation["result"]
            assert result["status"] == "completed"
            assert result["reference"] == before["result"]["reference"]
            assert result["metadata"]["from_completion"] is True
            assert "submitted_at" in result["metadata"]
            assert generation["cancellation"]["result"]["status"] == "cancelled"
            assert generation["cancellation"]["error"] is None
            assert result["receipt"] is None
            if fail:
                assert body["status"] == "failed"
                assert generation["error"]["type"] == "accepted_interaction"
                assert generation["error"]["status"] == "completed"
                assert generation["error"]["request_id"] == "image-1"
                assert generation["error"]["cause"]["status_code"] == 404
                assert result["artifacts"] == []
                assert not list(tmp_path.rglob("*.png"))
            else:
                assert body["status"] == "completed" and generation["error"] is None
                assert (
                    tmp_path / result["artifacts"][0]["path"]
                ).read_bytes() == b"downloaded image"
            assert_record(tmp_path, body)
        recovering = True
        async with restarted_service(tmp_path, respond, calls, body) as client:
            count = len(calls)
            fetched = (await client.post(url + "/fetch")).json()
            assert fetched["status"] == "completed"
            recovered = fetched["generations"][0]
            assert recovered["error"] is None
            assert recovered["cancellation"] == generation["cancellation"]
            assert recovered["result"]["reference"] == result["reference"]
            assert (
                tmp_path / recovered["result"]["artifacts"][0]["path"]
            ).read_bytes() == b"downloaded image"
            assert calls[count:] == (
                [
                    ("GET", "example.test", "/generations/image-1"),
                    ("GET", "media.test", "/image"),
                ]
                if fail
                else []
            )
            assert_record(tmp_path, fetched)
        assert calls.count(("POST", "example.test", "/generate")) == 1

    asyncio.run(exercise())
