"""Failed record transactions preserve the last durable task and fail waiting operations."""

import asyncio
import copy
import sqlite3

import httpx
import pytest
from test_task_queue import response, service, settled, submit

from gevanni.server.store import JobStore


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-114")
@pytest.mark.req("SP-GEVANNI-115")
def test_failed_attempt_commit_sends_nothing_and_preserves_durable_task(tmp_path, monkeypatch):
    """No HTTP starts when its attempt cannot commit, and no memory-only trial appears."""
    from gevanni.server.failures import RecordWriteError

    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    write = JobStore.write
    calls = []

    def fail(store, record, *args, **kwargs):
        if any(t["attempts"] or t["error"] for t in record["tasks"]):
            raise sqlite3.OperationalError("cannot begin")
        return write(store, record, *args, **kwargs)

    monkeypatch.setattr(JobStore, "write", fail)

    async def exercise():
        async with service(tmp_path, lambda r: calls.append(r)) as (client, app):
            url = await submit(client)
            identifier = url.rsplit("/", 1)[1]
            with pytest.raises(RecordWriteError):
                await app.state.jobs.tasks[identifier]
            live = app.state.jobs.record(identifier)
            assert live == JobStore(tmp_path).records[identifier]
            assert live["tasks"][0]["attempts"] == []
            assert live["tasks"][0]["status"] == "waiting"

    asyncio.run(exercise())
    assert calls == []


@pytest.mark.req("SP-GEVANNI-74")
@pytest.mark.req("SP-GEVANNI-104")
@pytest.mark.req("SP-GEVANNI-114")
@pytest.mark.req("SP-GEVANNI-115")
def test_explicit_fetch_reports_record_failure_without_publishing_uncommitted_memory(
    tmp_path, monkeypatch
):
    """A waiting fetch fails with the record stage when even its error cannot be persisted."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")

    async def exercise():
        async with service(tmp_path, lambda r: response(1, reference=True)) as (client, app):
            url = await submit(client)
            await settled(client, app, url)
            identifier = url.rsplit("/", 1)[1]
            record = app.state.jobs.record(identifier)
            record["tasks"][0].update(status="storage_failed", artifacts=[])
            app.state.jobs.store.write(record)
            before = copy.deepcopy(record)

            def fail(*args, **kwargs):
                raise sqlite3.OperationalError("cannot record even the error")

            monkeypatch.setattr(app.state.jobs.store, "write", fail)
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
                base_url="http://service.test",
            ) as external:
                reply = await external.post(url + "/fetch")
                assert reply.status_code == 500, reply.text
                assert reply.json()["error"]["type"] == "record_error"
            assert record == before
            assert record == JobStore(tmp_path).records[identifier]

    asyncio.run(exercise())
