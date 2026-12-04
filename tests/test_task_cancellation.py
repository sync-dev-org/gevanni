"""Confirmed cancellation remains stable while an earlier poll unwinds."""

import asyncio

import httpx
import pytest
from test_task_queue import TaskProvider, service, settled, submit


@pytest.mark.req("SP-GEVANNI-68")
@pytest.mark.parametrize("late_poll", [False, True])
def test_confirmed_cancellation_is_not_repeated_or_downgraded(tmp_path, monkeypatch, late_poll):
    """Repeated cancellation and late nonterminal polling preserve the confirmed terminal state."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    monkeypatch.setattr(
        TaskProvider, "status_map", {**TaskProvider.status_map, "attention": "requires_action"}
    )

    async def exercise():
        poll = asyncio.Event()
        release = asyncio.Event()
        cancels = []

        async def respond(request):
            if request.url.path.endswith("/cancel"):
                cancels.append(request)
                return httpx.Response(
                    200,
                    json={"id": "accepted", "state": "stopped" if len(cancels) == 1 else "waiting"},
                )
            if request.method == "GET":
                poll.set()
                await release.wait()
                return httpx.Response(200, json={"id": "accepted", "state": "attention"})
            return httpx.Response(
                200, json={"id": "accepted", "state": "waiting" if late_poll else "attention"}
            )

        async with service(tmp_path, respond) as (client, app):
            url = await submit(client)
            if late_poll:
                await asyncio.wait_for(poll.wait(), 30)
            else:
                await settled(client, app, url)
            try:
                first = await client.post(url + "/cancel")
                assert first.json()["tasks"][0]["status"] == "cancelled"
                if not late_poll:
                    second = await client.post(url + "/cancel")
                    assert (
                        second.json()["tasks"][0]["cancellation"]["result"]["status"] == "cancelled"
                    )
                    assert len(cancels) == 1
            finally:
                release.set()
            body = await settled(client, app, url)
            assert body["tasks"][0]["status"] == "cancelled"
            assert body["tasks"][0]["cancellation"]["result"]["status"] == "cancelled"

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-68")
def test_explicit_fetch_after_cancellation_can_save_already_accepted_work(tmp_path, monkeypatch):
    """An explicit fetch after an unconfirmed cancellation may still retrieve completed
    artifacts."""
    from test_task_queue import response

    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    monkeypatch.setattr(
        TaskProvider,
        ("status_map"),
        {**TaskProvider.status_map, ("attention"): ("requires_action")},
    )
    methods = []

    def respond(request):
        methods.append(request.method)
        if request.method == "GET":
            return response(7, reference=True)
        return httpx.Response(
            200,
            json={
                ("id"): ("7"),
                ("state"): ("waiting") if request.url.path.endswith("/cancel") else ("attention"),
            },
        )

    async def exercise():
        async with service(tmp_path, respond) as (client, app):
            url = await submit(client)
            await settled(client, app, url)
            await client.post(url + "/cancel")
            fetched = await client.post(url + "/fetch")
            assert fetched.status_code == 200
            assert fetched.json()["status"] == "completed"
            assert len(fetched.json()["tasks"][0]["artifacts"]) == 2

    asyncio.run(exercise())
    assert methods == ["POST", "POST", "GET"]
