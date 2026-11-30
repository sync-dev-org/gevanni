import asyncio
import json
import os
import sqlite3
import subprocess
import sys
import threading
from datetime import UTC, datetime

import httpx
import pytest

pytest.importorskip("fastapi")
from test_server_jobs import ResponseGate, image_payload, job, service, submit, until

from gevanni.server.store import JobStore
from gevanni.server.validation import validate_job


@pytest.fixture(autouse=True)
def credentials(monkeypatch):
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")


@pytest.mark.req("SP-GEVANNI-85")
def test_history_lists_pending_submissions_newest_first_and_survives_restart(tmp_path):
    """History exposes each submission and generation without waiting for provider responses."""

    async def exercise():
        pending = ResponseGate()
        calls = []

        async def respond(request):
            calls.append(request)
            await pending.hold()
            return httpx.Response(200, json=image_payload(1))

        before = datetime.now(UTC)
        async with service(tmp_path, respond) as (client, app):
            assert (await client.get("/api/jobs")).json() == {"jobs": []}
            urls = [await submit(client, job(iterations=count)) for count in (1, 2)]
            await pending.wait()
            response = await asyncio.wait_for(client.get("/api/jobs"), 1)
            assert response.status_code == 200
            items = response.json()["jobs"]
            assert [item["id"] for item in items] == [url.rsplit("/", 1)[1] for url in urls[::-1]]
            for count, item in zip((2, 1), items, strict=True):
                assert item["provider"] == "example"
                assert item["model"] == "example-image"
                assert before <= datetime.fromisoformat(item["accepted_at"]) <= datetime.now(UTC)
                assert item["status"] == "running"
                assert item["generations"] == [
                    {
                        "iteration": number,
                        "cell": None,
                        "status": None,
                        "finished": False,
                        "skipped": False,
                        "error": None,
                    }
                    for number in range(1, count + 1)
                ]
                detail = (await client.get(f"/api/jobs/{item['id']}")).json()
                assert detail["accepted_at"] == item["accepted_at"]
        count = len(calls)
        async with service(tmp_path, respond) as (client, app):
            restored = (await client.get("/api/jobs")).json()["jobs"]
            assert restored == [{**item, "status": "interrupted"} for item in items]
            assert len(calls) == count

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-86")
@pytest.mark.parametrize("stage", ["initial", "response", "helpers"])
def test_deletion_refuses_active_work_then_keeps_output_after_removal(tmp_path, monkeypatch, stage):
    """Deletion protects initial, synchronous and finishing work, then removes only its history."""
    helper_started, helper_release = threading.Event(), threading.Event()
    original_replace = os.replace

    def replace(source, target):
        if stage == "helpers" and str(target).endswith(".json"):
            helper_started.set()
            if not helper_release.wait(5):
                raise TimeoutError("Test did not release the helper file write")
        return original_replace(source, target)

    monkeypatch.setattr(os, "replace", replace)

    async def exercise():
        pending = ResponseGate()

        async def respond(request):
            await pending.hold()
            return httpx.Response(200, json=image_payload(1))

        try:
            async with service(tmp_path, respond) as (client, app):
                # Submit and inspect without yielding to the generation task.
                provider = app.state.providers["example"]
                accepted = app.state.jobs.submit(
                    provider, validate_job(provider, job(), root=tmp_path)
                )
                url = accepted["status_url"]
                assert app.state.jobs.snapshot(accepted["id"])["generations"][0]["result"] is None
                if stage != "initial":
                    await pending.wait()
                if stage == "helpers":
                    pending.release.set()
                    assert await asyncio.to_thread(helper_started.wait, 3)
                    during = (await client.get(url)).json()
                    assert during["generations"][0]["result"]["status"] == "completed"
                response = await client.delete(url)
                assert response.status_code == 409, response.text
                assert response.json()["error"]["type"] == "http_error"
                assert (await client.get(url)).json()["status"] == "running"
                helper_release.set()
                pending.release.set()
                body = await until(client, url, lambda b: b["status"] == "completed")
                artifact = body["generations"][0]["result"]["artifacts"][0]["path"]
                assert (tmp_path / artifact).read_bytes() == b"image 1"
                response = await client.delete(url)
                assert response.status_code == 204, response.text
                assert response.content == b""
                assert (await client.get("/api/jobs")).json() == {"jobs": []}
                assert (await client.get(url)).status_code == 404
                assert (await client.delete(url)).status_code == 404
                assert (await client.get(f"/api/files/{artifact}")).content == b"image 1"
            async with service(tmp_path, respond) as (client, app):
                assert (await client.get("/api/jobs")).json() == {"jobs": []}
                assert (await client.get(url)).status_code == 404
                assert (tmp_path / artifact).read_bytes() == b"image 1"
        finally:
            helper_release.set()
            pending.release.set()

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-85")
@pytest.mark.req("SP-GEVANNI-86")
@pytest.mark.req("SP-GEVANNI-87")
def test_legacy_history_migrates_once_and_supports_fetch_cancel_and_delete(tmp_path):
    """Legacy references remain usable, unknown dates sort last and removed records never return."""

    async def exercise():
        pending = ResponseGate()
        calls = []
        recovering = False

        async def respond(request):
            calls.append(request)
            if request.url.path.endswith("/cancel"):
                return httpx.Response(200, json={"id": "image-1", "state": "stopped"})
            if request.method == "POST":
                return httpx.Response(200, json={"id": "image-1", "state": "waiting"})
            if not recovering:
                await pending.hold()
            return httpx.Response(200, json=image_payload(1))

        async with service(tmp_path / "source", respond) as (client, app):
            url = await submit(client)
            body = await until(client, url, lambda b: b["generations"][0]["result"] is not None)
        legacy = {k: v for k, v in body.items() if k not in {"status", "status_url", "accepted_at"}}
        root = tmp_path / "migrated"
        folder = root / ".gevanni/jobs"
        folder.mkdir(parents=True)
        for identifier in ("legacy-fetch", "legacy-cancel"):
            (folder / f"{identifier}.json").write_text(json.dumps({**legacy, "id": identifier}))
        originals = {path: path.read_bytes() for path in folder.glob("*.json")}
        count = len(calls)
        recovering = True
        async with service(root, respond) as (client, app):
            assert len(calls) == count
            url = await submit(client)
            await until(client, url, lambda b: b["status"] == "completed")
            items = (await client.get("/api/jobs")).json()["jobs"]
            assert items[0]["id"] == url.rsplit("/", 1)[1]
            assert {item["id"] for item in items[1:]} == {"legacy-fetch", "legacy-cancel"}
            assert all(item["accepted_at"] is None for item in items[1:])
            assert all(item["status"] == "interrupted" for item in items[1:])
            assert all(item["generations"][0]["status"] == "in_progress" for item in items[1:])
            detail = (await client.get("/api/jobs/legacy-fetch")).json()
            assert detail["generations"] == legacy["generations"]
            fetched = (await client.post("/api/jobs/legacy-fetch/fetch")).json()
            assert fetched["status"] == "completed"
            cancelled = (await client.post("/api/jobs/legacy-cancel/cancel")).json()
            assert cancelled["status"] == "cancelled"
            for identifier in ("legacy-fetch", "legacy-cancel"):
                assert (await client.delete(f"/api/jobs/{identifier}")).status_code == 204
        assert all(path.read_bytes() == content for path, content in originals.items())
        # Changing a retained legacy file cannot affect a migrated database.
        next(iter(originals)).write_text("not read after migration")
        count = len(calls)
        async with service(root, respond) as (client, app):
            assert len(calls) == count
            items = (await client.get("/api/jobs")).json()["jobs"]
            assert [item["id"] for item in items] == [url.rsplit("/", 1)[1]]
            for identifier in ("legacy-fetch", "legacy-cancel"):
                assert (await client.get(f"/api/jobs/{identifier}")).status_code == 404

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-86")
@pytest.mark.req("SP-GEVANNI-103")
@pytest.mark.parametrize("operation", ["fetch", "cancel"])
def test_delete_serializes_recovery_and_does_not_restore_a_removed_record(tmp_path, operation):
    """Recovery finishes before deletion; later recovery cannot revive the removed history."""

    async def exercise():
        pending, recovering = ResponseGate(), False
        operation_calls = []

        async def respond(request):
            if request.url.path == "/generate":
                return httpx.Response(200, json={"id": "image-1", "state": "waiting"})
            if recovering:
                operation_calls.append(request)
            await pending.hold()
            return httpx.Response(200, json={"id": "image-1", "state": "waiting"})

        async with service(tmp_path, respond) as (client, app):
            url = await submit(client)
            await pending.wait()
        pending, recovering = ResponseGate(), True
        async with service(tmp_path, respond) as (client, app):
            first = asyncio.create_task(client.post(url + "/" + operation))
            await pending.wait()
            deletion = asyncio.create_task(client.delete(url))
            await asyncio.sleep(0)
            queued = asyncio.create_task(client.post(url + "/" + operation))
            await asyncio.sleep(0)
            try:
                if operation == "fetch":
                    assert deletion.done() and deletion.result().status_code == 409
                    assert queued.done() and queued.result().status_code == 409
                else:
                    assert not deletion.done()
                    assert not queued.done()
            finally:
                pending.release.set()
            first, deletion, queued = await asyncio.wait_for(
                asyncio.gather(first, deletion, queued), 2
            )
            assert first.status_code == 200
            if operation == "fetch":
                assert deletion.status_code == queued.status_code == 409
                assert (await client.delete(url)).status_code == 204
            else:
                assert deletion.status_code == 204
                assert queued.status_code == 404
            assert len(operation_calls) == 1
            assert (await client.get("/api/jobs")).json() == {"jobs": []}
            assert (await client.get(url)).status_code == 404
        async with service(tmp_path, respond) as (client, app):
            assert (await client.get("/api/jobs")).json() == {"jobs": []}
            assert (await client.get(url)).status_code == 404
            assert len(operation_calls) == 1

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-87")
@pytest.mark.req("SP-GEVANNI-74")
@pytest.mark.parametrize("phase", ["before", "after"])
def test_process_exit_around_commit_preserves_one_complete_secret_safe_record(tmp_path, phase):
    """A process exiting on either side of commit leaves all old or all new references readable."""
    previous = {
        "id": "submission",
        "accepted_at": "2026-11-30T00:00:00+00:00",
        "generations": [{"reference": "first"}, {"reference": "second"}],
        "metadata": {"message": "[REDACTED]"},
    }
    updated = {
        **previous,
        "generations": [*previous["generations"], {"reference": "third", "data": "x" * 40000}],
    }
    store = JobStore(tmp_path, secrets={"synthetic-key"})
    store.write(previous, {"synthetic-key"})
    databases = list(tmp_path.rglob("*.sqlite3"))
    assert len(databases) == 1
    script = """
import json, os, sqlite3, sys
from pathlib import Path
from gevanni.server.store import JobStore
store = JobStore(Path(sys.argv[1]), secrets={"synthetic-key"})
connect = sqlite3.connect
class InterruptedConnection(sqlite3.Connection):
    def commit(self):
        if sys.argv[2] == "before":
            os._exit(91)
        super().commit()
        os._exit(91)
sqlite3.connect = lambda *args, **kwargs: connect(*args, **kwargs, factory=InterruptedConnection)
record = json.loads(sys.stdin.read())
record["metadata"]["message"] = "synthetic-key"
store.write(record, {"synthetic-key"})
raise AssertionError("The write did not cross the commit boundary")
"""
    process = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path), phase],
        input=json.dumps(updated),
        text=True,
        capture_output=True,
        timeout=10,
    )
    assert process.returncode == 91, process.stderr
    reopened = JobStore(tmp_path, secrets={"synthetic-key"})
    assert reopened.records == {"submission": previous if phase == "before" else updated}
    with sqlite3.connect(databases[0]) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    assert b"synthetic-key" not in databases[0].read_bytes()
