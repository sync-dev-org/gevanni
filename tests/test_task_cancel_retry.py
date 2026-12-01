"""Explicit retry is the only operation that clears durable cancellation for a new send."""

import asyncio
import json

import httpx
import pytest
from test_task_queue import job, response, service, settled, submit
from test_task_update_order import AttentionProvider, assert_persisted


@pytest.mark.req("SP-GEVANNI-43")
@pytest.mark.req("SP-GEVANNI-68")
@pytest.mark.req("SP-GEVANNI-116")
def test_retry_after_waiting_cancel_uses_fixed_values_and_starts_only_unfinished_tasks(
    tmp_path, monkeypatch
):
    """An unsent cancelled task has no trial until explicit retry clears its durable intent."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")

    async def exercise():
        entered, release = asyncio.Event(), asyncio.Event()
        sent = []

        async def respond(request):
            prompt = json.loads(request.content)["prompt"]
            sent.append(json.loads(request.content))
            if prompt == "blocker":
                entered.set()
                await release.wait()
            return response(count=1)

        async with service(tmp_path, respond, limit=1) as (client, app):
            blocker = await submit(client, job(parameters={"prompt": "blocker"}))
            await entered.wait()
            url = await submit(client, job(iterations=2))
            fixed = [t["parameters"].copy() for t in (await client.get(url)).json()["tasks"]]
            try:
                await client.post(url + "/cancel")
                cancelled = await settled(client, app, url)
                assert [t["status"] for t in cancelled["tasks"]] == [
                    "not_submitted",
                    "not_submitted",
                ]
                assert all(t["attempts"] == [] for t in cancelled["tasks"])
                assert len(sent) == 1
            finally:
                release.set()
            await settled(client, app, blocker)
            assert (await client.post(url + "/retry")).status_code == 202
            done = await settled(client, app, url)
            assert done["cancel_requested"] is False
            assert [t["parameters"] for t in done["tasks"]] == fixed
            assert all(
                t["status"] == "completed" and len(t["attempts"]) == 1 for t in done["tasks"]
            )
            assert len(sent) == 3

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-68")
@pytest.mark.req("SP-GEVANNI-113")
@pytest.mark.req("SP-GEVANNI-116")
def test_new_trial_retains_previous_trial_cancellation_and_fixed_parameters(tmp_path, monkeypatch):
    """Retry creates a new generation while retaining the previous cancellation in its old trial."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    sent = []

    def respond(request):
        if request.url.path.endswith("/cancel"):
            return httpx.Response(200, json={"id": "1", "state": "stopped"})
        assert request.method == "POST"
        sent.append(json.loads(request.content))
        return (
            httpx.Response(200, json={"id": "1", "state": "attention"})
            if len(sent) == 1
            else response(2, reference=True)
        )

    async def exercise():
        async with service(tmp_path, respond, provider=AttentionProvider) as (client, app):
            url = await submit(client)
            await settled(client, app, url)
            await client.post(url + "/cancel")
            assert (await client.post(url + "/retry")).status_code == 202
            done = await settled(client, app, url)
            task = done["tasks"][0]
            assert task["status"] == task["provider_result"]["status"] == "completed"
            assert len(task["attempts"]) == 2
            assert task["attempts"][0]["cancellation"]["result"]["status"] == "cancelled"
            assert task["attempts"][0]["cancellation"]["result"]["reference"]["request_id"] == "1"
            assert task["provider_result"]["reference"]["request_id"] == "2"
            assert task["cancellation"] is None
            assert sent[0] == sent[1]
            assert_persisted(tmp_path, done)

    asyncio.run(exercise())
