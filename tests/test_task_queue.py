"""Public job/task/artifact behavior, with real SQLite and digestore storage."""

import asyncio
import base64
import json
import sqlite3
from contextlib import asynccontextmanager

import httpx
import pytest
from digestore import Store
from provider_example import ExampleModel, ExampleProvider

from gevanni.core import InteractionReference, ProviderRegistry
from gevanni.server import create_app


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
async def service(root, respond, *, store_dir=None, limit=8, provider=TaskProvider):
    registry = ProviderRegistry()
    registry.register(provider)
    app = create_app(
        root,
        registry=registry,
        transport=httpx.MockTransport(respond),
        store_dir=store_dir,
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
    scheduled = app.state.jobs.tasks.get(url.rsplit("/", 1)[1])
    if scheduled is not None:
        # Completion ends the wait; the timeout only bounds a stuck task under shared CPU load.
        await asyncio.wait_for(scheduled, 30)
    result = await client.get(url)
    assert result.status_code == 200, result.text
    return result.json()


@pytest.fixture(autouse=True)
def credentials(monkeypatch):
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")


@pytest.mark.req("SP-GEVANNI-42")
@pytest.mark.req("SP-GEVANNI-43")
@pytest.mark.req("SP-GEVANNI-44")
def test_iterations_and_matrix_expand_to_the_same_task_shape(tmp_path):
    """Task numbers, settled defaults and distinct seeds replace separate take/cell execution."""
    from gevanni.server import Job, Session

    session = Session(TaskProvider)
    plain = session.expand(Job.from_mapping(job(iterations=3), base_dir=tmp_path)).units
    matrix = session.expand(
        Job.from_mapping(
            job(
                iterations=9,
                matrix_axes={
                    "mode": "cartesian",
                    "axes": [{"field": "prompt", "values": ["A", "B", None]}],
                },
            ),
            base_dir=tmp_path,
        )
    ).units
    assert [u.number for u in plain] == [1, 2, 3]
    assert [u.number for u in matrix] == [1, 2, 3]
    for units in (plain, matrix):
        assert len({u.job.parameters["seed"] for u in units}) == 3
        assert all("output" not in json.loads(u.to_json()) for u in units)
    assert [u.label for u in matrix] == [{"prompt": "A"}, {"prompt": "B"}, {"prompt": None}]


@pytest.mark.req("SP-GEVANNI-113")
@pytest.mark.req("SP-GEVANNI-115")
@pytest.mark.req("SP-GEVANNI-116")
@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.parametrize("matrix", [False, True], ids=["iterations", "matrix"])
def test_partial_put_retries_only_unfinished_task_without_mixing_attempts(
    tmp_path, monkeypatch, matrix
):
    """A second put failure publishes no artifacts; retry preserves seeds and completed siblings."""
    original = Store.put
    puts = 0

    def put(store, stream, *args, **kwargs):
        nonlocal puts
        puts += 1
        if puts == 2:
            raise OSError("interrupted second put")
        return original(store, stream, *args, **kwargs)

    monkeypatch.setattr(Store, "put", put)
    sent = []

    def respond(request):
        sent.append(json.loads(request.content))
        return response(len(sent))

    async def exercise():
        async with service(tmp_path, respond) as (client, app):
            payload = job(iterations=2, max_concurrency=1)
            if matrix:
                payload["matrix_axes"] = {
                    "mode": "cartesian",
                    "axes": [{"field": "prompt", "values": ["A", "B"]}],
                }
            url = await submit(client, payload)
            before = await settled(client, app, url)
            assert before["status"] == "partial_failure"
            assert before["tasks"][0]["status"] == "storage_failed"
            assert before["tasks"][0]["provider_result"]["status"] == "completed"
            assert before["tasks"][0]["artifacts"] == []
            assert before["tasks"][1]["status"] == "completed"
            assert (await client.post(url + "/retry")).status_code == 202
            after = await settled(client, app, url)
            assert after["status"] == "completed", after
            assert len(sent) == 3
            assert sent[0] == sent[2]
            assert [len(t["attempts"]) for t in after["tasks"]] == [2, 1]
            for task, number in zip(after["tasks"], (3, 2), strict=True):
                values = [(await client.get(a["url"])).content for a in task["artifacts"]]
                assert values == [f"generation {number} image {i}".encode() for i in (1, 2)]
            with sqlite3.connect(tmp_path / ".gevanni/jobs.sqlite3") as db:
                assert db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 2
                assert db.execute("SELECT COUNT(*) FROM artifacts").fetchone()[0] == 4

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-104")
@pytest.mark.req("SP-GEVANNI-114")
@pytest.mark.req("SP-GEVANNI-70")
def test_duplicate_bytes_keep_two_artifacts_and_stream_from_external_store(tmp_path):
    """Artifact position remains distinct when digests match; MIME and ranges use stored records."""

    async def exercise():
        async with service(
            tmp_path / "root", lambda r: response(duplicate=True), store_dir=tmp_path / "outside"
        ) as (client, app):
            url = await submit(client)
            body = await settled(client, app, url)
            artifacts = body["tasks"][0]["artifacts"]
            assert [a["number"] for a in artifacts] == [1, 2]
            assert artifacts[0]["digest"] == artifacts[1]["digest"]
            assert artifacts[0]["url"] != artifacts[1]["url"]
            assert artifacts[0]["size_bytes"] == len(b"generation 1 image 1")
            result = await client.get(artifacts[0]["url"], headers={"Range": "bytes=0-9"})
            assert result.status_code == 206
            assert result.content == b"generation"
            assert result.headers["content-type"].startswith("image/png")
            assert not list((tmp_path / "outside/tmp").glob("lend-*"))
            rejected = await client.get(artifacts[0]["url"], headers={"Range": "bytes=9999-"})
            assert rejected.status_code == 416
            assert not list((tmp_path / "outside/tmp").glob("lend-*"))

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-86")
@pytest.mark.req("SP-GEVANNI-107")
def test_new_submissions_do_not_merge_and_deleted_ids_stay_deleted(tmp_path):
    """Deleting one job preserves another job and independently held content after restart."""
    sent = []

    def respond(request):
        sent.append(request)
        return response(duplicate=True)

    async def exercise():
        async with service(tmp_path, respond) as (client, app):
            first = await submit(client)
            a = await settled(client, app, first)
            second = await submit(client)
            b = await settled(client, app, second)
            assert first != second and len(sent) == 2
            artifact = b["tasks"][0]["artifacts"][0]
            key = artifact["digest"].removeprefix("sha256:")
            with app.state.input_store.open(key) as source:
                independent = source.read()
            assert (await client.delete(first)).status_code == 204
            assert (await client.get(artifact["url"])).content == independent
            assert a["tasks"][0]["artifacts"][0]["digest"] == artifact["digest"]
        async with service(tmp_path, respond) as (client, app):
            assert (await client.get(first)).status_code == 404
            assert (await client.post(first + "/retry")).status_code == 404
            assert len((await client.get("/api/jobs")).json()["jobs"]) == 1
            assert (await client.get(artifact["url"])).content == independent
            assert len(sent) == 2

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-87")
def test_old_root_is_rejected_without_modifying_old_database(tmp_path):
    """Legacy history receives a useful new-root instruction and remains byte-for-byte intact."""
    folder = tmp_path / ".gevanni"
    folder.mkdir()
    path = folder / "jobs.sqlite3"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE jobs(id TEXT PRIMARY KEY, accepted_at TEXT, record TEXT)")
        db.execute("PRAGMA user_version = 1")
    before = path.read_bytes()

    async def exercise():
        with pytest.raises(ValueError, match="new root"):
            async with service(tmp_path, lambda r: response()):
                pass

    asyncio.run(exercise())
    assert path.read_bytes() == before


@pytest.mark.req("SP-GEVANNI-115")
def test_record_commit_failure_is_distinct_from_provider_or_put_failure(tmp_path, monkeypatch):
    """All puts can succeed while the artifact transaction fails without publishing completion."""

    async def exercise():
        async with service(tmp_path, lambda r: response()) as (client, app):

            def fail(*args, **kwargs):
                raise sqlite3.OperationalError("commit failed")

            monkeypatch.setattr(app.state.jobs.store, "complete_task", fail)
            url = await submit(client)
            body = await settled(client, app, url)
            task = body["tasks"][0]
            assert task["status"] == "record_failed"
            assert task["provider_result"]["status"] == "completed"
            assert task["artifacts"] == []
            assert len(list(app.state.input_store.keys())) == 2

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-120")
def test_origin_check_covers_retry_before_processing(tmp_path):
    """Retry has the same single Origin check as existing state-changing routes."""

    async def exercise():
        async with service(tmp_path, lambda r: response()) as (client, app):
            url = await submit(client)
            await settled(client, app, url)
            for origin in ("null", "https://other.test"):
                result = await client.post(url + "/retry", headers={"Origin": origin})
                assert result.status_code == 403
            assert (
                await client.post(url + "/retry", headers={"Origin": "http://service.test"})
            ).status_code == 202

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.parametrize(
    "failure", ["failed", "rejected", "incomplete", "storage_failed", "record_failed"]
)
@pytest.mark.parametrize(
    "stopped,completed",
    [("in_progress", False), ("waiting", True), ("running", False)],
)
def test_stopped_tasks_keep_job_interrupted_despite_failed_siblings(
    tmp_path, failure, stopped, completed
):
    """Jobs report interruption for stopped work while preserving each task's recorded status."""

    async def exercise():
        async with service(tmp_path, lambda r: response()) as (client, app):
            statuses = (["completed"] if completed else []) + [failure, stopped]
            url = await submit(client, job(iterations=len(statuses)))
            await settled(client, app, url)
            identifier = url.rsplit("/", 1)[1]
            assert not app.state.jobs.running(identifier)
            record = app.state.jobs.record(identifier)
            for task, status in zip(record["tasks"], statuses, strict=True):
                if status != "completed":
                    task.update(status=status, artifacts=[], provider_result=None)
            app.state.jobs.store.write(record)

            result = await client.get(url)
            assert result.status_code == 200
            body = result.json()
            assert body["status"] == "interrupted"
            assert [task["status"] for task in body["tasks"]] == statuses

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-66")
@pytest.mark.parametrize(
    "statuses,expected",
    [
        (["completed"], "completed"),
        (["failed"], "failed"),
        (["completed", "failed"], "partial_failure"),
        (["cancelled", "not_submitted"], "cancelled"),
        (["not_submitted"], "not_submitted"),
    ],
)
def test_jobs_without_stopped_tasks_keep_their_outcomes(tmp_path, statuses, expected):
    """Jobs without stopped work retain completed, failed, cancelled and not-submitted outcomes."""

    async def exercise():
        async with service(tmp_path, lambda r: response()) as (client, app):
            url = await submit(client, job(iterations=len(statuses)))
            await settled(client, app, url)
            record = app.state.jobs.record(url.rsplit("/", 1)[1])
            for task, status in zip(record["tasks"], statuses, strict=True):
                if status != "completed":
                    task.update(status=status, artifacts=[], provider_result=None)
            app.state.jobs.store.write(record)

            result = await client.get(url)
            assert result.status_code == 200
            assert result.json()["status"] == expected

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-109")
@pytest.mark.parametrize("reference,submitted", [(False, False), (True, False), (True, True)])
def test_restart_preserves_settled_values_and_prefers_provider_reference(
    tmp_path, reference, submitted
):
    """Restart uses fixed seed/parameters and retrieves accepted work without expanding again."""
    sent = []

    def respond(request):
        sent.append(request)
        return response(8, reference=reference)

    async def exercise():
        async with service(tmp_path, lambda r: response()) as (client, app):
            url = await submit(client)
            await settled(client, app, url)
            record = app.state.jobs.record(url.rsplit("/", 1)[1])
            task = record["tasks"][0]
            fixed = task["parameters"].copy()
            task.update(
                status="running",
                artifacts=[],
                provider_result=None,
                attempts=[
                    {
                        "started_at": "2026-12-01T00:00:00Z",
                        "submitted_at": "2026-12-01T00:00:01Z" if submitted else None,
                        "reference": {
                            "request_id": "8",
                            "model": "example-image",
                            "can_fetch": True,
                        }
                        if reference
                        else None,
                        "cancellation": None,
                    }
                ],
            )
            app.state.jobs.store.write(record)
        async with service(tmp_path, respond) as (client, app):
            body = await settled(client, app, url)
            assert body["status"] == "completed", body
            assert body["tasks"][0]["parameters"] == fixed
            assert [r.method for r in sent] == ["GET" if reference else "POST"]
            if not reference:
                assert json.loads(sent[0].content) == fixed
            assert len(body["tasks"][0]["attempts"]) == (1 if reference else 2)

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-74")
def test_restart_without_job_secret_leaves_only_affected_task_failed(tmp_path):
    """Missing redacted values prevent resending one task without blocking its sibling."""

    async def exercise():
        async with service(tmp_path, lambda r: response()) as (client, app):
            url = await submit(client, job(iterations=2))
            await settled(client, app, url)
            record = app.state.jobs.record(url.rsplit("/", 1)[1])
            for task in record["tasks"]:
                task.update(status="waiting", attempts=[], artifacts=[], provider_result=None)
            record["tasks"][0]["parameters"]["prompt"] = "[REDACTED]"
            app.state.jobs.store.write(record)
        async with service(tmp_path, lambda r: response()) as (client, app):
            body = await settled(client, app, url)
            assert body["status"] == "partial_failure"
            assert body["tasks"][0]["status"] == "failed"
            assert "credentials" in json.dumps(body["tasks"][0]["error"])
            assert body["tasks"][1]["status"] == "completed"

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-103")
@pytest.mark.req("SP-GEVANNI-116")
def test_duplicate_retry_and_waiting_cancellation_never_send_a_task_twice(tmp_path):
    """Two retry requests serialize, queued jobs remain readable and cancellation stops sends."""

    async def exercise():
        release = asyncio.Event()
        started = asyncio.Condition()
        sent = []

        async def respond(request):
            async with started:
                sent.append(request)
                started.notify_all()
            await release.wait()
            return response(len(sent))

        async with service(tmp_path, respond, limit=1) as (client, app):
            a = await submit(client, job(iterations=2, max_concurrency=1))
            b = await submit(client)
            async with asyncio.timeout(30), started:
                await started.wait_for(lambda: len(sent) == 1)
            assert (await client.get(b)).json()["status"] == "running"
            assert (await client.delete(b)).status_code == 409
            results = await asyncio.gather(client.post(a + "/retry"), client.post(a + "/retry"))
            assert [r.status_code for r in results] == [202, 202]
            await client.post(b + "/cancel")
            release.set()
            body = await settled(client, app, b)
            assert body["tasks"][0]["status"] == "not_submitted"
            await settled(client, app, a)
            assert len(sent) == 2

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-70")
@pytest.mark.parametrize("failure", ["disconnect", "exception"])
def test_path_lease_spans_send_and_is_returned_when_send_fails(tmp_path, failure):
    """Even an aborted HTTP body keeps its borrowed path until send has unwound."""
    import io

    from gevanni.server.responses import ArtifactResponse

    store = Store(tmp_path)
    saved = store.put(io.BytesIO(b"bytes"))
    artifact = {"digest": "sha256:" + saved.sha256, "mime_type": "audio/wav"}
    response = ArtifactResponse(store, artifact, filename="sound.wav")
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
            assert len(list((tmp_path / "tmp").glob("lend-*"))) == 1
            if message["type"] == "http.response.body":
                if failure == "disconnect":
                    raise asyncio.CancelledError()
                raise OSError("disconnected")

        with pytest.raises(asyncio.CancelledError if failure == "disconnect" else OSError):
            await response(scope, receive, send)

    asyncio.run(exercise())
    assert not list((tmp_path / "tmp").glob("lend-*"))
    assert store.exists(saved.sha256)


@pytest.mark.req("SP-GEVANNI-51")
def test_artifact_download_names_follow_recorded_mime_and_extension_hint(tmp_path):
    """Clients receive a filename with the same extension as HTTP artifact delivery."""

    async def exercise():
        async with service(tmp_path, lambda r: response()) as (client, app):
            url = await submit(client)
            body = await settled(client, app, url)
            artifact = body["tasks"][0]["artifacts"][0]
            assert artifact["filename"].endswith("-1-1.png")
            delivered = await client.get(artifact["url"])
            assert artifact["filename"] in delivered.headers["content-disposition"]

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-115")
def test_artifact_transaction_rolls_back_all_rows_on_sql_failure(tmp_path, monkeypatch):
    """Failure after SQL inserts publishes neither an output row nor task completion."""
    from gevanni.server.store import JobStore

    write = JobStore.write_record

    def interrupted(db, record):
        write(db, record)
        if any(t["status"] == "completed" for t in record["tasks"]):
            raise sqlite3.OperationalError("failed before commit")

    monkeypatch.setattr(JobStore, "write_record", staticmethod(interrupted))

    async def exercise():
        async with service(tmp_path, lambda r: response()) as (client, app):
            url = await submit(client)
            body = await settled(client, app, url)
            assert body["tasks"][0]["status"] == "record_failed"
            assert body["tasks"][0]["artifacts"] == []
            with sqlite3.connect(tmp_path / ".gevanni/jobs.sqlite3") as db:
                assert db.execute("SELECT COUNT(*) FROM artifacts").fetchone()[0] == 0
                task = json.loads(db.execute("SELECT record FROM tasks").fetchone()[0])
                assert task["status"] == "record_failed"
                assert task["provider_result"]["status"] == "completed"

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-104")
@pytest.mark.req("SP-GEVANNI-86")
@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-114")
@pytest.mark.req("SP-GEVANNI-115")
def test_record_write_failure_keeps_active_sibling_protected(tmp_path, monkeypatch):
    """An uncommitted trial cannot send HTTP or replace durable memory while a sibling runs."""
    from gevanni.server.failures import RecordWriteError
    from gevanni.server.store import JobStore

    write = JobStore.write

    async def exercise():
        blocked, release, failed = asyncio.Event(), asyncio.Event(), asyncio.Event()
        sent = []

        def fail(store, record, *args, **kwargs):
            if record["tasks"][1]["attempts"] or record["tasks"][1]["error"]:
                failed.set()
                raise sqlite3.OperationalError("attempt commit failed")
            return write(store, record, *args, **kwargs)

        async def respond(request):
            sent.append(json.loads(request.content)["prompt"])
            blocked.set()
            await release.wait()
            return response()

        monkeypatch.setattr(JobStore, "write", fail)
        async with service(tmp_path, respond) as (client, app):
            url = await submit(
                client,
                job(
                    matrix_axes={
                        "mode": "cartesian",
                        "axes": [{"field": "prompt", "values": ["B", "A"]}],
                    }
                ),
            )
            await asyncio.wait_for(blocked.wait(), 30)
            await asyncio.wait_for(failed.wait(), 30)
            try:
                durable = JobStore(tmp_path).records[url.rsplit("/", 1)[1]]
                live = app.state.jobs.record(durable["id"])
                assert live["tasks"][1] == durable["tasks"][1]
                assert live["tasks"][1]["attempts"] == []
                assert sent == ["B"]
                assert (await client.get(url)).json()["status"] == "running"
                assert (await client.delete(url)).status_code == 409
            finally:
                release.set()
                with pytest.raises(RecordWriteError):
                    await asyncio.wait_for(app.state.jobs.tasks[url.rsplit("/", 1)[1]], 30)
            assert sent == ["B"]
            assert live["tasks"][0]["status"] == "completed"
            assert live["tasks"][1] == JobStore(tmp_path).records[live["id"]]["tasks"][1]

    asyncio.run(exercise())
