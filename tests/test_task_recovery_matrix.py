"""Exercise real Topaz recovery states and cancellation commit boundaries with durable tasks."""

import asyncio
import os
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
from test_task_queue import response, service, settled, submit
from test_task_update_order import assert_persisted

from gevanni.core import InteractionReference, Result, default_registry
from gevanni.server.execution import now, result_payload
from gevanni.server.store import JobStore

TopazProvider = next(provider for provider in default_registry().all() if provider.name == "topaz")

TOPAZ_ACCEPT = r"""
import asyncio, os, sys
from pathlib import Path
import httpx
from test_topaz import video_parameters
from test_task_queue import service
from gevanni.core import default_registry
TopazProvider = next(provider for provider in default_registry().all() if provider.name == "topaz")
from gevanni.server.store import JobStore
root = Path(sys.argv[1]); root.mkdir(parents=True, exist_ok=True)
os.environ['TOPAZ_API_KEY']='synthetic-key'
os.environ['TOPAZ_BASE_URL']='https://topaz.test'
change=JobStore.change
def accepted(self, identifier, number=None, operation=None, value=None, **kwargs):
    result=change(self, identifier, number, operation, value, **kwargs)
    if operation=='notice' and value['kind']=='accepted': os._exit(17)
    return result
JobStore.change=accepted
async def exercise():
    transport=lambda r:httpx.Response(200,json={'requestId':'old'})
    async with service(root,transport,provider=TopazProvider) as (client,app):
        source=root/'source.mp4'; source.write_bytes(b'video')
        payload={'app_id':sys.argv[2],'parameters':video_parameters(source)}
        reply=await client.post('/api/providers/topaz/jobs',json=payload)
        assert reply.status_code==202,reply.text
        await app.state.jobs.tasks[reply.json()['id']]
asyncio.run(exercise())
"""


def crash_script(root, script, *arguments):
    env = os.environ.copy()
    env["PYTHONPATH"] = str(Path(__file__).resolve().parent)
    result = subprocess.run(
        [sys.executable, "-c", script, str(root), *arguments],
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 17, result.stderr
    return next(iter(JobStore(root).records.values()))


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-110")
@pytest.mark.req("SP-GEVANNI-61")
@pytest.mark.parametrize("express", [False, True])
@pytest.mark.parametrize(
    "state,fields,cancel_outcome,resend",
    [
        ("requested", {"uploadId": "upload"}, "canceling", True),
        ("accepted", {"urls": ["https://store.test/put?signature=synthetic"]}, "canceling", True),
        ("requested", {}, "canceling", True),
        ("requested", {}, "delete_error", True),
        ("requested", {}, "status_error", True),
        ("canceling", {}, "unused", True),
        ("initializing", {}, "unused", False),
        ("preprocessing", {}, "unused", False),
        ("processing", {}, "unused", False),
        ("postprocessing", {}, "unused", False),
        ("complete", {}, "unused", False),
        ("failed", {}, "unused", False),
    ],
)
def test_topaz_accepted_upload_recovers_from_actual_provider_progress_table(
    tmp_path, monkeypatch, state, fields, cancel_outcome, resend, express
):
    """Retrieve Topaz progress and replace upload-waiting stages without mixing trials."""
    monkeypatch.setenv("TOPAZ_API_KEY", "synthetic-key")
    monkeypatch.setenv("TOPAZ_BASE_URL", "https://topaz.test")
    app_id = "topaz/proteus/express" if express else "topaz/proteus"
    record = crash_script(tmp_path, TOPAZ_ACCEPT, app_id)
    original = record["tasks"][0]["parameters"].copy()
    calls = []
    old_reads = 0
    deleted = False

    class FastVideo(TopazProvider.model_for(app_id)):
        poll_interval = 0

    class FastTopaz(TopazProvider):
        models = {app_id: FastVideo}

    def respond(request):
        nonlocal old_reads, deleted
        calls.append((request.method, request.url.path))
        if request.method == "DELETE":
            deleted = True
            return httpx.Response(400 if cancel_outcome == "delete_error" else 204)
        if request.url.path == "/video/old/status":
            old_reads += 1
            if deleted:
                return (
                    httpx.Response(400)
                    if cancel_outcome == "status_error"
                    else httpx.Response(200, json={"status": "canceling"})
                )
            if (
                state in {"initializing", "preprocessing", "processing", "postprocessing"}
                and old_reads > 1
            ):
                return httpx.Response(
                    200,
                    json={"status": "complete", "download": {"url": "https://store.test/old.mp4"}},
                )
            return httpx.Response(
                200,
                json={
                    "status": state,
                    **fields,
                    **(
                        {"download": {"url": "https://store.test/old.mp4"}}
                        if state == "complete"
                        else {}
                    ),
                },
            )
        if request.method == "POST":
            assert request.url.path == ("/video/express" if express else "/video/")
            return httpx.Response(
                200,
                json={
                    "requestId": "new",
                    **({"uploadUrls": ["https://store.test/put"]} if express else {}),
                },
            )
        if request.url.path.endswith("/accept"):
            return httpx.Response(
                202, json={"urls": ["https://store.test/put?signature=synthetic"]}
            )
        if request.method == "PUT":
            return httpx.Response(200, headers={"ETag": "part"})
        if request.url.path.endswith("/complete-upload/"):
            return httpx.Response(202)
        if request.url.path.endswith("/status"):
            return httpx.Response(
                200, json={"status": "complete", "download": {"url": "https://store.test/new.mp4"}}
            )
        return httpx.Response(200, content=b"output")

    async def exercise():
        async with service(tmp_path, respond, provider=FastTopaz) as (client, app):
            body = await settled(client, app, "/api/jobs/" + record["id"])
            task = body["tasks"][0]
            assert task["status"] == ("failed" if state == "failed" else "completed"), (
                task["error"],
                calls,
            )
            assert task["parameters"] == original
            assert len(task["attempts"]) == 1 + int(resend)
            assert task["attempts"][0]["reference"]["request_id"] == "old"
            assert sum(method == "POST" for method, _ in calls) == int(resend)
            assert sum(method == "DELETE" for method, _ in calls) == int(
                resend and state != "canceling"
            )
            assert task["provider_result"]["request_id"] == ("new" if resend else "old")
            if state != "failed":
                assert (await client.get(task["artifacts"][0]["url"])).content == b"output"
            if resend and state != "canceling":
                cancelled = task["attempts"][0]["cancellation"]
                assert (
                    cancelled["error"]
                    if cancel_outcome.endswith("error")
                    else cancelled["result"]["status"] == "in_progress"
                )
            assert_persisted(tmp_path, body)

    asyncio.run(exercise())


CANCEL_COMMIT = r"""
import asyncio, os, sys
from pathlib import Path
import httpx
from test_task_queue import service,submit,job
from gevanni.server.store import JobStore
root,side=Path(sys.argv[1]),sys.argv[2]
os.environ['EXAMPLE_API_KEY']='synthetic-key'
write=JobStore.write
def cancel(self,record,*args,**kwargs):
    if record['cancel_requested'] and side=='before': os._exit(17)
    result=write(self,record,*args,**kwargs)
    if record['cancel_requested']: os._exit(17)
    return result
JobStore.write=cancel
async def exercise():
    polling=asyncio.Event(); never=asyncio.Event()
    async def respond(request):
        if request.method=='POST':
            return httpx.Response(200,json={'id':'accepted','state':'waiting'})
        polling.set();await never.wait()
    async with service(root,respond,limit=1) as (client,app):
        url=await submit(client,job(iterations=2,max_concurrency=1))
        await polling.wait()
        await client.post(url+'/cancel')
asyncio.run(exercise())
"""


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-68")
@pytest.mark.parametrize("side", ["before", "after"])
def test_cancel_commit_boundary_survives_process_exit_and_controls_recovery(
    tmp_path, monkeypatch, side
):
    """Only a committed cancellation prevents recovery sends, retaining accepted references."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    record = crash_script(tmp_path, CANCEL_COMMIT, side)
    parameters = [t["parameters"].copy() for t in record["tasks"]]
    assert record["cancel_requested"] is (side == "after")
    calls = []

    def respond(request):
        calls.append((request.method, request.url.path))
        if request.url.path.endswith("/cancel"):
            return httpx.Response(200, json={"id": "accepted", "state": "stopped"})
        body = response(1, reference=True).json()
        body["id"] = "accepted" if request.method == "GET" else "new"
        return httpx.Response(200, json=body)

    async def exercise():
        async with service(tmp_path, respond, limit=1) as (client, app):
            body = await settled(client, app, "/api/jobs/" + record["id"])
            tasks = body["tasks"]
            assert [t["parameters"] for t in tasks] == parameters
            assert tasks[0]["attempts"][0]["reference"]["request_id"] == "accepted"
            assert [t["status"] for t in tasks] == (
                ["cancelled", "not_submitted"] if side == "after" else ["completed", "completed"]
            )
            assert sum(method == "POST" and path == "/generate" for method, path in calls) == int(
                side == "before"
            )
            if side == "after":
                assert tasks[0]["cancellation"]["result"]["status"] == "cancelled"
            else:
                assert [(await client.get(t["artifacts"][0]["url"])).content for t in tasks] == [
                    b"generation 1 image 1",
                    b"generation 1 image 1",
                ]
            assert_persisted(tmp_path, body)

    asyncio.run(exercise())


async def cancel_recovery_waiting_for_capacity(root):
    """Restart two durable jobs so an accepted reference waits behind another job's slot."""
    first_poll = asyncio.Event()
    never = asyncio.Event()

    async def initial(request):
        if request.method == "POST":
            return httpx.Response(200, json={"id": "B", "state": "waiting"})
        first_poll.set()
        await never.wait()

    async with service(root, initial, limit=1) as (client, app):
        b = await submit(client)
        await first_poll.wait()
        a = await submit(client)
        record = app.state.jobs.record(a.rsplit("/", 1)[1])
        task = record["tasks"][0]
        ref = InteractionReference("A", model="example-image")
        task.update(
            status="in_progress",
            provider_result=result_payload(Result("A", "in_progress", reference=ref)),
            attempts=[
                {
                    "started_at": now(),
                    "submitted_at": now(),
                    "reference": vars(ref),
                    "cancellation": None,
                }
            ],
        )
        app.state.jobs.store.write(record)

    busy, release = asyncio.Event(), asyncio.Event()
    calls = []

    async def respond(request):
        calls.append((request.method, request.url.path))
        if request.url.path.endswith("/cancel"):
            return httpx.Response(200, json={"id": "A", "state": "stopped"})
        assert request.url.path == "/generations/B"
        busy.set()
        await release.wait()
        return response(count=1)

    async with service(root, respond, limit=1) as (client, app):
        await asyncio.wait_for(busy.wait(), 30)
        try:
            assert (await client.delete(a)).status_code == 409
            cancelled = (await client.post(a + "/cancel")).json()
            assert cancelled["cancel_requested"]
            final = await settled(client, app, a)
            assert final["tasks"][0]["status"] == "cancelled"
            assert len(final["tasks"][0]["attempts"]) == 1
            assert_persisted(root, final)
            assert ("GET", "/generations/A") not in calls
        finally:
            release.set()
        await settled(client, app, b)
