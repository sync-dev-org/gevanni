"""Restart interrupted tasks while leaving recorded provider failures for explicit operations."""

import asyncio
import json
import sqlite3

import httpx
import pytest
from digestore import Store
from test_task_queue import TaskProvider, job, response, service, settled, submit


class FailureProvider(TaskProvider):
    status_map = {**TaskProvider.status_map, "failed": "failed", "incomplete": "incomplete"}


@pytest.fixture(autouse=True)
def credentials(monkeypatch):
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")


async def recorded_task(root, case):
    started, release = asyncio.Event(), asyncio.Event()

    async def respond(request):
        if request.url.path.endswith("/cancel"):
            return httpx.Response(200, json={"id": "known", "state": "stopped"})
        if case.startswith("create-"):
            return httpx.Response(
                int(case.rsplit("-", 1)[1]), json={"error": {"message": "creation failed"}}
            )
        if case == "interrupted":
            started.set()
            await release.wait()
        if request.method == "POST":
            return httpx.Response(200, json={"id": "known", "state": "waiting"})
        if case == "poll-500":
            return httpx.Response(500, json={"error": {"message": "processing failed"}})
        if case == "user-cancel":
            started.set()
            await release.wait()
        state = {
            "provider-failed": "failed",
            "rejected": "blocked",
            "incomplete": "incomplete",
            "provider-cancelled": "stopped",
            "user-cancel": "stopped",
        }[case]
        return httpx.Response(200, json={"id": "known", "state": state})

    async with service(root, respond, provider=FailureProvider) as (client, app):
        url = await submit(client)
        if case in {"interrupted", "user-cancel"}:
            await asyncio.wait_for(started.wait(), 30)
        if case == "user-cancel":
            assert (await client.post(url + "/cancel")).status_code == 200
            release.set()
        body = (
            (await client.get(url)).json()
            if case == "interrupted"
            else await settled(client, app, url)
        )
        return url, body


async def after_start(client, app, url):
    await asyncio.gather(*app.state.jobs.tasks.values())
    reply = await client.get(url)
    assert reply.status_code == 200, reply.text
    return reply.json()


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-116")
@pytest.mark.parametrize(
    "case,status",
    [
        ("create-400", "failed"),
        ("create-500", "failed"),
        ("create-503", "failed"),
        ("poll-500", "failed"),
        ("provider-failed", "failed"),
        ("rejected", "rejected"),
        ("incomplete", "incomplete"),
        ("provider-cancelled", "cancelled"),
        ("user-cancel", "cancelled"),
        ("interrupted", "running"),
    ],
)
def test_restart_leaves_recorded_provider_failures_until_explicit_retry(tmp_path, case, status):
    """Three restarts send nothing for a recorded failure; interrupted sends and retry still run."""
    calls = []

    def respond(request):
        calls.append((request.method, request.url.path))
        return response("known", reference=True)

    async def exercise():
        url, before = await recorded_task(tmp_path, case)
        original = before["tasks"][0]
        assert original["status"] == status, original
        assert len(original["attempts"]) == 1
        if case.startswith("create-"):
            assert original["error"]["status_code"] == int(case.rsplit("-", 1)[1])
        elif case == "poll-500":
            assert original["error"]["cause"]["status_code"] == 500
        for restart in range(3):
            calls.clear()
            async with service(tmp_path, respond, provider=FailureProvider) as (client, app):
                body = await after_start(client, app, url)
                assert calls == (
                    [("POST", "/generate")] if case == "interrupted" and restart == 0 else []
                )
                if case != "interrupted":
                    assert body["tasks"][0] == original
                else:
                    assert body["tasks"][0]["status"] == "completed"
                    assert len(body["tasks"][0]["attempts"]) == 2
                if restart == 2 and case != "interrupted":
                    reply = await client.post(url + "/retry")
                    assert reply.status_code == 202, reply.text
                    final = (await settled(client, app, url))["tasks"][0]
                    assert final["status"] == "completed"
                    assert final["parameters"] == original["parameters"]
                    assert len(final["attempts"]) == (1 if case == "poll-500" else 2)
                    assert calls == [
                        ("GET", "/generations/known")
                        if case == "poll-500"
                        else ("POST", "/generate")
                    ]
                    assert not (await client.get(url)).json()["cancel_requested"]

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-63")
def test_restart_recovers_interrupted_sibling_without_retrying_recorded_failure(tmp_path):
    """A recoverable task in the same job never causes its failed sibling to be sent again."""
    started, release = asyncio.Event(), asyncio.Event()
    initial_calls = 0
    calls = []

    async def initial(request):
        nonlocal initial_calls
        initial_calls += 1
        if initial_calls == 1:
            return httpx.Response(400, json={"error": {"message": "creation failed"}})
        started.set()
        await release.wait()

    def respond(request):
        calls.append(request)
        return response()

    async def exercise():
        async with service(tmp_path, initial, limit=1) as (client, app):
            url = await submit(client, job(iterations=2, max_concurrency=1))
            await asyncio.wait_for(started.wait(), 30)
            before = (await client.get(url)).json()
            assert [t["status"] for t in before["tasks"]] == ["failed", "running"]
        async with service(tmp_path, respond, limit=1) as (client, app):
            body = await after_start(client, app, url)
            assert body["tasks"][0] == before["tasks"][0]
            assert body["tasks"][1]["status"] == "completed"
            assert [len(t["attempts"]) for t in body["tasks"]] == [1, 2]
            assert len(calls) == 1
            assert json.loads(calls[0].content) == before["tasks"][1]["parameters"]

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-63")
def test_explicit_fetch_after_restart_can_retrieve_a_recorded_provider_failure(tmp_path):
    """Leaving a rejected task untouched at startup still permits explicit reference retrieval."""
    calls = []

    def respond(request):
        calls.append((request.method, request.url.path))
        return response("known", reference=True)

    async def exercise():
        url, before = await recorded_task(tmp_path, "rejected")
        async with service(tmp_path, respond, provider=FailureProvider) as (client, app):
            assert (await after_start(client, app, url))["tasks"] == before["tasks"]
            assert calls == []
            reply = await client.post(url + "/fetch")
            assert reply.status_code == 200, reply.text
            task = reply.json()["tasks"][0]
            assert task["status"] == "completed"
            assert len(task["attempts"]) == 1
            assert calls == [("GET", "/generations/known")]

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-104")
@pytest.mark.req("SP-GEVANNI-113")
@pytest.mark.req("SP-GEVANNI-115")
@pytest.mark.parametrize("failure", ["put", "commit"])
@pytest.mark.parametrize("reference", [False, True], ids=["new-attempt", "same-reference"])
def test_restart_still_recovers_storage_and_record_failures(
    tmp_path, monkeypatch, failure, reference
):
    """Saving failures recover by the recorded reference, or a new trial when none exists."""
    put = Store.put
    calls = []

    def fail_put(*args, **kwargs):
        raise OSError("artifact put failed")

    def respond(request):
        calls.append((request.method, request.url.path))
        return response(1, reference=reference)

    async def exercise():
        async with service(tmp_path, respond) as (client, app):
            if failure == "put":
                monkeypatch.setattr(Store, "put", fail_put)
            else:
                with sqlite3.connect(tmp_path / ".gevanni/jobs.sqlite3") as db:
                    db.execute(
                        "CREATE TRIGGER fail_artifacts BEFORE INSERT ON artifacts "
                        "BEGIN SELECT RAISE(ABORT, 'artifact commit failed'); END"
                    )
            url = await submit(client)
            before = await settled(client, app, url)
            task = before["tasks"][0]
            assert task["status"] == ("storage_failed" if failure == "put" else "record_failed")
            assert task["provider_result"]["status"] == "completed"
            assert task["artifacts"] == []
        monkeypatch.setattr(Store, "put", put)
        if failure == "commit":
            with sqlite3.connect(tmp_path / ".gevanni/jobs.sqlite3") as db:
                db.execute("DROP TRIGGER fail_artifacts")
        calls.clear()
        async with service(tmp_path, respond) as (client, app):
            final = (await after_start(client, app, url))["tasks"][0]
            assert final["status"] == "completed"
            assert final["parameters"] == task["parameters"]
            assert len(final["artifacts"]) == 2
            assert len(final["attempts"]) == (1 if reference else 2)
            assert calls == [("GET", "/generations/1") if reference else ("POST", "/generate")]

    asyncio.run(exercise())
