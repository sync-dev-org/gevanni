"""Order provider and storage responses without treating cancellation as generation output."""

import asyncio
import sqlite3
import threading

import httpx
import pytest
from digestore import Store
from test_task_queue import TaskProvider, response, service, settled, submit

from gevanni.server.store import JobStore


class AttentionProvider(TaskProvider):
    status_map = {
        **TaskProvider.status_map,
        "attention": "requires_action",
        "upload": "requires_continuation",
    }


def assert_persisted(root, body):
    stored = JobStore(root).records[body["id"]]["tasks"][0]
    task = body["tasks"][0]
    for key in ("status", "error"):
        assert stored[key] == task[key]

    def check_result(saved, visible, attempt):
        if saved is None:
            assert visible is None
            return
        assert {k: v for k, v in visible.items() if k not in {"reference", "request_id"}} == {
            k: v for k, v in saved.items() if k not in {"reference", "request_id"}
        }
        if attempt and attempt["reference"]:
            assert visible["reference"] == attempt["reference"]
            assert visible["request_id"] == attempt["reference"]["request_id"]
        else:
            assert visible["request_id"] is None

    def check_cancel(saved, visible, attempt):
        if saved is None:
            assert visible is None
        else:
            assert saved["error"] == visible["error"]
            check_result(saved["result"], visible["result"], attempt)

    current = stored["attempts"][-1] if stored["attempts"] else None
    check_result(stored["provider_result"], task["provider_result"], current)
    check_cancel(stored["cancellation"], task["cancellation"], current)
    for saved, visible in zip(stored["attempts"], task["attempts"], strict=True):
        assert {k: v for k, v in saved.items() if k != "cancellation"} == {
            k: v for k, v in visible.items() if k != "cancellation"
        }
        check_cancel(saved["cancellation"], visible["cancellation"], saved)
    assert stored["artifacts"] == [
        {k: v for k, v in a.items() if k not in {"url", "filename"}} for a in task["artifacts"]
    ]
    return stored


@pytest.mark.req("SP-GEVANNI-68")
@pytest.mark.req("SP-GEVANNI-115")
@pytest.mark.req("SP-GEVANNI-116")
@pytest.mark.parametrize(
    "cancel_first", [False, True], ids=["late-cancel-after-commit", "cancel-before-completed-poll"]
)
def test_completed_outputs_and_cancel_reply_coexist_in_either_response_order(
    tmp_path, monkeypatch, cancel_first
):
    """Keep committed outputs after cancellation and save already-started completed polls."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")

    async def exercise():
        polling, finish_generation, cancelling, finish_cancel = (asyncio.Event() for _ in range(4))
        sends = []

        async def respond(request):
            if request.url.path.endswith("/cancel"):
                cancelling.set()
                await finish_cancel.wait()
                return httpx.Response(200, json={"id": "1", "state": "stopped"})
            if request.method == "POST":
                sends.append(request)
                return httpx.Response(200, json={"id": "1", "state": "waiting"})
            polling.set()
            await finish_generation.wait()
            return response(1, reference=True)

        async with service(tmp_path, respond) as (client, app):
            url = await submit(client)
            await asyncio.wait_for(polling.wait(), 30)
            cancel = asyncio.create_task(client.post(url + "/cancel"))
            await asyncio.wait_for(cancelling.wait(), 30)
            try:
                if cancel_first:
                    finish_cancel.set()
                    await cancel
                finish_generation.set()
                completed = await settled(client, app, url)
                assert completed["tasks"][0]["status"] == "completed"
            finally:
                finish_generation.set()
                finish_cancel.set()
                await cancel
            body = (await client.get(url)).json()
            task = body["tasks"][0]
            assert task["status"] == task["provider_result"]["status"] == "completed"
            assert task["cancellation"]["result"]["status"] == "cancelled"
            assert [(await client.get(a["url"])).content for a in task["artifacts"]] == [
                b"generation 1 image 1",
                b"generation 1 image 2",
            ]
            assert_persisted(tmp_path, body)
            retry = await client.post(url + "/retry")
            assert retry.json()["tasks"] == [{"number": 1, "next_operation": "skip", "attempt": 1}]
            await settled(client, app, url)
            assert len(sends) == 1

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-46")
@pytest.mark.req("SP-GEVANNI-68")
@pytest.mark.parametrize("late_state", ["waiting", "attention"])
def test_confirmed_cancel_survives_an_already_started_nonterminal_fetch(
    tmp_path, monkeypatch, late_state
):
    """A stale nonterminal fetch cannot replace the separately confirmed cancellation."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")

    async def exercise():
        fetched, release = asyncio.Event(), asyncio.Event()

        async def respond(request):
            if request.url.path.endswith("/cancel"):
                return httpx.Response(200, json={"id": "1", "state": "stopped"})
            if request.method == "POST":
                return httpx.Response(200, json={"id": "1", "state": "attention"})
            fetched.set()
            await release.wait()
            return httpx.Response(200, json={"id": "1", "state": late_state})

        async with service(tmp_path, respond, provider=AttentionProvider) as (client, app):
            url = await submit(client)
            await settled(client, app, url)
            pending = asyncio.create_task(client.post(url + "/fetch"))
            await asyncio.wait_for(fetched.wait(), 30)
            try:
                cancelled = await client.post(url + "/cancel")
                assert cancelled.json()["tasks"][0]["status"] == "cancelled"
            finally:
                release.set()
            body = (await pending).json()
            assert body["tasks"][0]["status"] == "cancelled"
            assert body["tasks"][0]["cancellation"]["result"]["status"] == "cancelled"
            assert body["tasks"][0]["artifacts"] == []
            assert_persisted(tmp_path, body)

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-68")
@pytest.mark.req("SP-GEVANNI-104")
@pytest.mark.req("SP-GEVANNI-115")
@pytest.mark.req("SP-GEVANNI-116")
@pytest.mark.parametrize("failure", ["none", "put", "commit"])
def test_cancel_during_put_keeps_completed_generation_and_storage_outcome_separate(
    tmp_path, monkeypatch, failure
):
    """A cancellation reply during storage cannot replace the generation that produced the bytes."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    entered, release = threading.Event(), threading.Event()
    put = Store.put
    writes = 0

    def hold(store, *args, **kwargs):
        nonlocal writes
        writes += 1
        if writes == 1:
            entered.set()
            assert release.wait(60)
            if failure == "put":
                raise OSError("put failed")
        return put(store, *args, **kwargs)

    monkeypatch.setattr(Store, "put", hold)
    if failure == "commit":
        write = JobStore.write_record

        def fail_commit(db, record):
            write(db, record)
            if any(t["status"] == "completed" for t in record["tasks"]):
                raise sqlite3.OperationalError("completion failed")

        monkeypatch.setattr(JobStore, "write_record", staticmethod(fail_commit))

    async def exercise():
        sends = []

        async def respond(request):
            if request.url.path.endswith("/cancel"):
                return httpx.Response(200, json={"id": "1", "state": "stopped"})
            if request.method == "POST":
                sends.append(request)
                return httpx.Response(200, json={"id": "1", "state": "waiting"})
            return response(1, reference=True)

        async with service(tmp_path, respond) as (client, app):
            url = await submit(client)
            try:
                assert await asyncio.to_thread(entered.wait, 30)
                await client.post(url + "/cancel")
            finally:
                release.set()
            body = await settled(client, app, url)
            task = body["tasks"][0]
            assert task["provider_result"]["status"] == "completed"
            assert task["cancellation"]["result"]["status"] == "cancelled"
            assert (
                task["status"]
                == {"none": "completed", "put": "storage_failed", "commit": "record_failed"}[
                    failure
                ]
            )
            if failure == "none":
                assert [(await client.get(a["url"])).content for a in task["artifacts"]] == [
                    b"generation 1 image 1",
                    b"generation 1 image 2",
                ]
            else:
                assert task["artifacts"] == []
                assert task["error"]["type"] == (
                    "storage_error" if failure == "put" else "record_error"
                )
            assert_persisted(tmp_path, body)
            if failure == "commit":
                monkeypatch.setattr(JobStore, "write_record", staticmethod(write))
            retry = (await client.post(url + "/retry")).json()
            assert retry["tasks"] == [
                {
                    "number": 1,
                    "next_operation": "skip" if failure == "none" else "fetch",
                    "attempt": 1,
                }
            ]
            recovered = await settled(client, app, url)
            assert recovered["tasks"][0]["status"] == "completed"
            assert len(sends) == 1
            assert [
                (await client.get(a["url"])).content for a in recovered["tasks"][0]["artifacts"]
            ] == [
                b"generation 1 image 1",
                b"generation 1 image 2",
            ]
            assert_persisted(tmp_path, recovered)

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-48")
@pytest.mark.req("SP-GEVANNI-68")
@pytest.mark.req("SP-GEVANNI-115")
def test_completed_cancel_response_without_outputs_does_not_complete_task(tmp_path, monkeypatch):
    """A cancellation response describing completion is not an artifact publication."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")

    async def exercise():
        def respond(request):
            if request.method == "GET":
                return response(1, reference=True)
            return httpx.Response(
                200,
                json={
                    "id": "1",
                    "state": "ready" if request.url.path.endswith("/cancel") else "attention",
                },
            )

        async with service(tmp_path, respond, provider=AttentionProvider) as (client, app):
            url = await submit(client)
            await settled(client, app, url)
            cancelled = (await client.post(url + "/cancel")).json()
            assert cancelled["tasks"][0]["cancellation"]["result"]["status"] == "completed"
            assert cancelled["tasks"][0]["status"] != "completed"
            assert cancelled["tasks"][0]["artifacts"] == []
            assert_persisted(tmp_path, cancelled)
            fetched = (await client.post(url + "/fetch")).json()
            assert fetched["tasks"][0]["status"] == "completed"
            assert len(fetched["tasks"][0]["artifacts"]) == 2
            assert_persisted(tmp_path, fetched)

    asyncio.run(exercise())
