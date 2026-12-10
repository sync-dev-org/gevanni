"""Retry distinguishes a retrievable generation from a confirmed terminal failure."""

import asyncio
import json

import httpx
import pytest
from test_task_queue import TaskProvider, response, service, settled, submit

from gevanni.core import default_registry
from gevanni.server.store import JobStore


@pytest.mark.req("SP-GEVANNI-52")
@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-116")
@pytest.mark.parametrize("operation", ["retry", "restart", "fetch"])
def test_fal_no_media_failure_is_resubmitted_only_by_explicit_retry(
    tmp_path, monkeypatch, operation
):
    """Retry resubmits fal's 422; restart preserves its failure and fetch reuses its reference."""
    monkeypatch.setenv("FAL_KEY", "synthetic-key")
    monkeypatch.setenv("FAL_QUEUE_RUN_HOST", "queue.test")
    provider = next(p for p in default_registry().all() if p.name == "fal")
    sent, calls = [], []

    def respond(request):
        calls.append((request.method, request.url.path))
        if request.method == "POST":
            sent.append(json.loads(request.content))
            return httpx.Response(
                200,
                json={
                    "request_id": f"attempt-{len(sent)}",
                    "status": "IN_QUEUE",
                    "status_url": f"https://queue.test/requests/attempt-{len(sent)}/status",
                },
            )
        if request.url.path.endswith("/status"):
            return httpx.Response(200, json={"status": "COMPLETED"})
        if request.url.path == "/requests/attempt-1":
            return httpx.Response(
                422,
                json={"detail": "No media generated", "error_type": "no_media_generated"},
            )
        if request.url.path == "/requests/attempt-2":
            return httpx.Response(200, json={"images": [{"url": "https://output.test/new.png"}]})
        assert request.url.host == "output.test"
        return httpx.Response(200, content=b"new attempt output")

    async def check(client, app, url, before):
        body = await settled(client, app, url)
        task = body["tasks"][0]
        stored = JobStore(tmp_path).records[body["id"]]["tasks"][0]
        assert stored == app.state.jobs.record(body["id"])["tasks"][0]
        assert task["parameters"] == before["parameters"]
        assert task["attempts"][0] == before["attempts"][0]
        if operation == "retry":
            assert task["status"] == "completed", body
            assert len(task["attempts"]) == len(sent) == 2
            assert task["attempts"][1]["reference"]["request_id"] == "attempt-2"
            assert task["attempts"][1]["submitted_at"] is not None
            assert sent[0] == sent[1]
            assert calls.count(("GET", "/requests/attempt-1")) == 1
            assert len(task["artifacts"]) == 1
            assert (await client.get(task["artifacts"][0]["url"])).content == b"new attempt output"
        else:
            assert task["status"] == "failed"
            assert len(task["attempts"]) == len(sent) == 1
            assert task["artifacts"] == []
            assert calls.count(("GET", "/requests/attempt-1")) == (
                1 if operation == "restart" else 2
            )

    async def exercise():
        async with service(tmp_path, respond, provider=provider) as (client, app):
            submitted = await client.post(
                "/api/providers/fal/jobs",
                json={"app_id": "fal-ai/nano-banana-2", "parameters": {"prompt": "Bird"}},
            )
            assert submitted.status_code == 202, submitted.text
            url = submitted.json()["status_url"]
            before = (await settled(client, app, url))["tasks"][0]
            assert before["status"] == "failed"
            assert before["provider_result"]["status"] == "completed"
            assert before["error"]["type"] == "accepted_interaction"
            cause = before["error"]["cause"]
            assert (cause["type"], cause["status_code"], cause["code"], cause["retryable"]) == (
                "api_error",
                422,
                "no_media_generated",
                False,
            )
            assert len(before["attempts"]) == 1
            assert before["artifacts"] == []
            if operation == "retry":
                reply = await client.post(url + "/retry")
                assert reply.status_code == 202
                assert reply.json()["tasks"] == [
                    {"number": 1, "next_operation": "send", "attempt": 2}
                ]
                await check(client, app, url, before)
            elif operation == "fetch":
                assert (await client.post(url + "/fetch")).status_code == 200
                await check(client, app, url, before)
        if operation == "restart":
            before_restart = list(calls)
            async with service(tmp_path, respond, provider=provider) as (client, app):
                await check(client, app, url, before)
                assert calls == before_restart

    asyncio.run(exercise())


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
