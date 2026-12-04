"""Crash the service process at durable boundaries, then reopen the real records/store."""

import asyncio
import os
import subprocess
import sys
from pathlib import Path

import pytest
from test_task_queue import response, service
from test_task_update_order import assert_persisted

from gevanni.server.store import JobStore

SCRIPT = r"""
import asyncio, os, sys
from pathlib import Path
from digestore import Store
from test_task_queue import service, submit, response
from gevanni.server.execution import TaskExecutor
from gevanni.server.store import JobStore
root, phase = Path(sys.argv[1]), sys.argv[2]

def die(): os._exit(17)
if phase == 'before_send':
    async def send(*args, **kwargs): die()
    TaskExecutor.send = send
elif phase in {'before_reference', 'after_reference'}:
    change = JobStore.change
    def record(self, identifier, number=None, operation=None, value=None, **kwargs):
        accepted = operation == 'notice' and value['kind'] == 'accepted'
        if accepted and phase == 'before_reference': die()
        result = change(self, identifier, number, operation, value, **kwargs)
        if accepted and phase == 'after_reference': die()
        return result
    JobStore.change = record
elif phase == 'partial_put':
    put = Store.put
    def save(self, *args, **kwargs):
        saved = put(self, *args, **kwargs)
        die()
    Store.put = save
elif phase == 'during_commit':
    write = JobStore.write_record
    def commit(db, record):
        db.execute('PRAGMA cache_size=1')
        write(db, record)
        if any(t['status'] == 'completed' for t in record['tasks']): die()
    JobStore.write_record = staticmethod(commit)
else:
    complete = JobStore.complete_task
    def publish(self, *args, **kwargs):
        if phase == 'before_commit': die()
        complete(self, *args, **kwargs)
        die()
    JobStore.complete_task = publish

async def exercise():
    async with service(root, lambda request: response(7, reference=True)) as (client, app):
        if not app.state.jobs.store.records:
            url = await submit(client)
            identifier = url.rsplit('/', 1)[1]
        else:
            identifier = next(iter(app.state.jobs.store.records))
        await app.state.jobs.tasks[identifier]
asyncio.run(exercise())
"""


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-113")
@pytest.mark.req("SP-GEVANNI-115")
@pytest.mark.parametrize(
    "phase",
    [
        "before_send",
        "before_reference",
        "after_reference",
        "partial_put",
        "before_commit",
        "during_commit",
        "after_commit",
    ],
)
def test_process_exit_recovers_task_without_changing_seed_or_committed_artifacts(
    tmp_path, monkeypatch, phase
):
    """A real process exit leaves a complete transaction or a recoverable, fixed task."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    env = os.environ.copy()
    env["PYTHONPATH"] = str(Path(__file__).resolve().parent)
    result = subprocess.run(
        [sys.executable, "-c", SCRIPT, str(tmp_path), phase],
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 17, result.stderr
    records = JobStore(tmp_path).records
    identifier, record = next(iter(records.items()))
    parameters = record["tasks"][0]["parameters"].copy()
    assert (
        record["tasks"][0]["status"] == "completed"
        if phase == "after_commit"
        else record["tasks"][0]["status"] != "completed"
    )
    calls = []

    def respond(request):
        calls.append(request.method)
        return response(7, reference=True)

    async def exercise():
        async with service(tmp_path, respond) as (client, app):
            if identifier in app.state.jobs.tasks:
                await asyncio.wait_for(app.state.jobs.tasks[identifier], 30)
            body = (await client.get("/api/jobs/" + identifier)).json()
            assert body["status"] == "completed", body
            task = body["tasks"][0]
            assert task["parameters"] == parameters
            assert [(await client.get(a["url"])).content for a in task["artifacts"]] == [
                b"generation 7 image 1",
                b"generation 7 image 2",
            ]

    asyncio.run(exercise())
    assert calls == (
        []
        if phase == "after_commit"
        else ["POST"]
        if phase in {"before_send", "before_reference"}
        else ["GET"]
    )


@pytest.mark.req("SP-GEVANNI-43")
@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-113")
@pytest.mark.parametrize("second_phase", ["before_reference", "after_reference"])
def test_repeated_process_exit_uses_latest_trial_without_reexpanding_seed(
    tmp_path, monkeypatch, second_phase
):
    """A second crash either preserves its newest reference or requires exactly one new trial."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    env = os.environ.copy()
    env["PYTHONPATH"] = str(Path(__file__).resolve().parent)
    for phase in ("before_reference", second_phase):
        result = subprocess.run(
            [sys.executable, "-c", SCRIPT, str(tmp_path), phase],
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
        )
        assert result.returncode == 17, result.stderr
    record = next(iter(JobStore(tmp_path).records.values()))
    assert len(record["tasks"][0]["attempts"]) == 2
    parameters = record["tasks"][0]["parameters"].copy()
    calls = []

    def respond(request):
        calls.append(request.method)
        return response(7, reference=True)

    async def exercise():
        async with service(tmp_path, respond) as (client, app):
            await app.state.jobs.tasks[record["id"]]
            body = (await client.get("/api/jobs/" + record["id"])).json()
            task = body["tasks"][0]
            assert task["status"] == "completed"
            assert task["parameters"] == parameters
            assert len(task["attempts"]) == (2 if second_phase == "after_reference" else 3)
            assert [(await client.get(a["url"])).content for a in task["artifacts"]] == [
                b"generation 7 image 1",
                b"generation 7 image 2",
            ]
            assert_persisted(tmp_path, body)

    asyncio.run(exercise())
    assert calls == ["GET" if second_phase == "after_reference" else "POST"]
