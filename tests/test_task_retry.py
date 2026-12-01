"""Retry distinguishes a retrievable generation from a confirmed terminal failure."""

import asyncio
import json

import httpx
import pytest
from test_task_queue import TaskProvider, response, service, settled, submit


@pytest.mark.req("SP-GEVANNI-116")
@pytest.mark.parametrize("state", ["failed", "blocked", "incomplete", "stopped"])
def test_retry_sends_new_attempt_for_confirmed_terminal_failure(tmp_path, monkeypatch, state):
    """Retry names the task that incurs a new submission, retaining its settled parameters."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    monkeypatch.setattr(
        TaskProvider,
        "status_map",
        {**TaskProvider.status_map, "failed": "failed", "incomplete": "incomplete"},
    )
    sent = []

    def respond(request):
        assert request.method == "POST", "Terminal failures cannot yield new artifacts by fetching"
        sent.append(json.loads(request.content))
        return (
            httpx.Response(200, json={"id": "failed", "state": state})
            if len(sent) == 1
            else response()
        )

    async def exercise():
        async with service(tmp_path, respond) as (client, app):
            url = await submit(client)
            before = await settled(client, app, url)
            assert before["tasks"][0]["status"] != "completed"
            reply = await client.post(url + "/retry")
            assert reply.status_code == 202
            assert reply.json()["tasks"] == [{"number": 1, "next_operation": "send", "attempt": 2}]
            after = await settled(client, app, url)
            assert after["status"] == "completed", after
            assert len(after["tasks"][0]["attempts"]) == 2
            assert sent[0] == sent[1]

    asyncio.run(exercise())
