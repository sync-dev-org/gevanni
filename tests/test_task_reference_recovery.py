"""Recover accepted work from committed attempt facts after transport or notice failures."""

import asyncio
import base64
import json
import sqlite3

import httpx
import pytest
from test_task_queue import response, service, settled, submit
from test_task_update_order import AttentionProvider

from gevanni.core import default_registry
from gevanni.server.failures import RecordWriteError
from gevanni.server.store import JobStore


@pytest.fixture(autouse=True)
def credentials(monkeypatch):
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")


def durable_task(root, body, app):
    stored = JobStore(root).records[body["id"]]["tasks"][0]
    assert stored == app.state.jobs.record(body["id"])["tasks"][0]
    return stored


@pytest.mark.req("SP-GEVANNI-152")
@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-116")
@pytest.mark.parametrize("operation", ["restart", "fetch", "retry", "cancel"])
def test_litellm_omni_retains_its_deployment_in_durable_references(
    tmp_path, monkeypatch, operation
):
    """Recovery and explicit operations use the recorded Omni deployment without resubmitting."""
    monkeypatch.setenv("LITELLM_API_KEY", "synthetic-key")
    monkeypatch.setenv("LITELLM_BASE_URL", "https://litellm.test/proxy/")
    provider = next(row for row in default_registry().all() if row.name == "litellm")
    calls = []
    deployment = "deployment-durable"
    model = "gemini-omni-1.2-flash"

    def respond(request):
        calls.append(request)
        if request.url.path == "/proxy/v1beta/interactions":
            return httpx.Response(
                200,
                headers={"x-litellm-model-id": deployment},
                json={"id": "omni-durable", "status": "requires_action"},
            )
        if request.url.path.endswith("/cancel"):
            return httpx.Response(200, json={"id": "omni-durable", "status": "cancelled"})
        return httpx.Response(
            200,
            json={
                "id": "omni-durable",
                "status": "completed",
                "steps": [
                    {
                        "type": "model_output",
                        "content": [
                            {
                                "type": "video",
                                "mime_type": "video/mp4",
                                "data": base64.b64encode(b"durable video").decode(),
                            }
                        ],
                    }
                ],
            },
        )

    def check_reference(reference):
        assert reference["model"] == model
        for field in ("status_url", "cancel_url"):
            assert isinstance(reference[field], str)
            assert httpx.URL(reference[field]).params["model"] == deployment

    async def check(client, app, url):
        body = await settled(client, app, url)
        task = durable_task(tmp_path, body, app)
        assert task["status"] == ("cancelled" if operation == "cancel" else "completed")
        assert len(task["attempts"]) == 1
        check_reference(task["attempts"][0]["reference"])
        assert len(calls) == 2
        assert dict(calls[1].url.params) == {"model": deployment}
        assert calls[1].headers["x-litellm-model"] == deployment
        if operation != "cancel":
            artifact = body["tasks"][0]["artifacts"][0]
            assert (await client.get(artifact["url"])).content == b"durable video"

    async def exercise():
        async with service(tmp_path, respond, provider=provider) as (client, app):
            reply = await client.post(
                "/api/providers/litellm/jobs",
                json={"app_id": model, "parameters": {"prompt": "A camera"}},
            )
            assert reply.status_code == 202, reply.text
            url = reply.json()["status_url"]
            body = await settled(client, app, url)
            task = durable_task(tmp_path, body, app)
            check_reference(task["attempts"][0]["reference"])
            if operation != "restart":
                reply = await client.post(url + "/" + operation)
                assert reply.status_code == (202 if operation == "retry" else 200), reply.text
                await check(client, app, url)
        if operation == "restart":
            async with service(tmp_path, respond, provider=provider) as (client, app):
                await check(client, app, url)

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-104")
@pytest.mark.req("SP-GEVANNI-116")
@pytest.mark.parametrize(
    "failure", ["poll-503", "poll-429", "poll-transport", "download-503", "download-429"]
)
def test_retry_fetches_accepted_generation_after_processing_failure(tmp_path, failure):
    """A recoverable poll or download failure resumes the attempt and saves its original output."""
    calls = []
    failing = True

    def respond(request):
        calls.append((request.method, request.url.path))
        if request.method == "POST":
            return httpx.Response(200, json={"id": "accepted", "state": "waiting"})
        download = request.url.host == "download.test"
        if failing and download == failure.startswith("download"):
            if failure == "poll-transport":
                raise httpx.ConnectError("connection lost", request=request)
            return httpx.Response(
                int(failure.rsplit("-", 1)[1]),
                json={"error": {"message": "cannot retrieve yet"}},
            )
        if download:
            return httpx.Response(200, content=b"original output")
        return httpx.Response(
            200,
            json={
                "id": "accepted",
                "state": "ready",
                "images": [{"url": "https://download.test/image"}],
            },
        )

    async def exercise():
        nonlocal failing
        async with service(tmp_path, respond) as (client, app):
            url = await submit(client)
            before = await settled(client, app, url)
            assert before["tasks"][0]["status"] == "failed"
            assert before["tasks"][0]["provider_result"]["status"] == (
                "completed" if failure.startswith("download") else "in_progress"
            )
            cause = before["tasks"][0]["error"]["cause"]
            if failure == "poll-transport":
                assert cause["type"] == "transport_error"
            else:
                assert cause["type"] == "api_error"
                assert cause["retryable"] is True
            failing = False
            retry = await client.post(url + "/retry")
            assert retry.json()["tasks"] == [{"number": 1, "next_operation": "fetch", "attempt": 1}]
            body = await settled(client, app, url)
            task = durable_task(tmp_path, body, app)
            assert task["status"] == "completed"
            assert len(task["attempts"]) == 1
            assert calls.count(("POST", "/generate")) == 1
            artifact = body["tasks"][0]["artifacts"][0]
            assert (await client.get(artifact["url"])).content == b"original output"

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-67")
@pytest.mark.req("SP-GEVANNI-109")
@pytest.mark.req("SP-GEVANNI-114")
@pytest.mark.req("SP-GEVANNI-116")
@pytest.mark.parametrize("operation", ["fetch", "cancel", "restart"])
@pytest.mark.parametrize("notices", ["none", "both", "submitted", "both-and-result"])
def test_normal_result_recovers_reference_and_submission_after_notice_write_failure(
    tmp_path, monkeypatch, operation, notices
):
    """Normal sends record acceptance and completed submission for every recovery path."""
    calls, denied = [], []
    write = JobStore.write
    remaining = {"none": 0, "both": 2, "submitted": 1, "both-and-result": 3}[notices]
    submission_times = []

    def fail_notices(store, record, *args, **kwargs):
        task = record["tasks"][0]
        trial = task["attempts"][-1] if task["attempts"] else None
        if (
            len(denied) < remaining
            and trial
            and trial["reference"]
            and (notices != "submitted" or trial["submitted_at"])
        ):
            denied.append(trial)
            raise sqlite3.OperationalError("notice write failed")
        outcome = write(store, record, *args, **kwargs)
        if trial and trial["submitted_at"]:
            submission_times.append(trial["submitted_at"])
        return outcome

    gets = 0

    def respond(request):
        nonlocal gets
        calls.append((request.method, request.url.path))
        if request.url.path.endswith("/cancel"):
            return httpx.Response(200, json={"id": "known", "state": "stopped"})
        if request.method == "POST":
            return httpx.Response(200, json={"id": "known", "state": "attention"})
        gets += 1
        if operation == "restart" and gets == 1:
            return httpx.Response(200, json={"id": "known", "state": "waiting"})
        return response("known", reference=True)

    async def check(client, app, body):
        stored = durable_task(tmp_path, body, app)
        assert len(stored["attempts"]) == 1
        assert stored["attempts"][0]["reference"]["request_id"] == "known"
        assert stored["attempts"][0]["submitted_at"] is not None
        assert calls.count(("POST", "/generate")) == 1
        if operation == "cancel":
            assert ("POST", "/generations/known/cancel") in calls
            assert stored["cancellation"]["result"]["status"] == "cancelled"
        else:
            assert ("GET", "/generations/known") in calls
            assert stored["status"] == "completed"
            artifact = body["tasks"][0]["artifacts"][0]
            assert (await client.get(artifact["url"])).content == b"generation known image 1"
        # Only the attempt owns the reference in durable records; the REST result projects it.
        assert "reference" not in stored["provider_result"]
        assert "request_id" not in stored["provider_result"]
        assert body["tasks"][0]["provider_result"]["reference"]["request_id"] == "known"

    async def exercise():
        monkeypatch.setattr(JobStore, "write", fail_notices)
        async with service(tmp_path, respond, provider=AttentionProvider) as (client, app):
            url = await submit(client)
            before = await settled(client, app, url)
            assert len(denied) == remaining
            stored = durable_task(tmp_path, before, app)
            assert stored["attempts"][0]["reference"] is not None
            assert stored["attempts"][0]["submitted_at"] is not None
            assert stored["attempts"][0]["submitted_at"] == submission_times[0]
            monkeypatch.setattr(JobStore, "write", write)
            if operation != "restart":
                result = await client.post(url + "/" + operation)
                assert result.status_code == 200, result.text
                await check(client, app, result.json())
        if operation == "restart":
            async with service(tmp_path, respond, provider=AttentionProvider) as (client, app):
                await check(client, app, await settled(client, app, url))

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-74")
@pytest.mark.req("SP-GEVANNI-114")
def test_all_reference_writes_failing_leave_memory_equal_to_sqlite(tmp_path, monkeypatch):
    """A lost result cannot invent a durable reference or hide failure of the last write."""
    write = JobStore.write

    def fail(store, record, *args, **kwargs):
        task = record["tasks"][0]
        if task["attempts"] and (
            task["attempts"][-1]["reference"] or task["provider_result"] or task["error"]
        ):
            raise sqlite3.OperationalError("reference and result writes fail")
        return write(store, record, *args, **kwargs)

    async def exercise():
        monkeypatch.setattr(JobStore, "write", fail)
        async with service(
            tmp_path,
            lambda r: httpx.Response(200, json={"id": "known", "state": "attention"}),
            provider=AttentionProvider,
        ) as (client, app):
            url = await submit(client)
            with pytest.raises(RecordWriteError):
                await settled(client, app, url)
            body = (await client.get(url)).json()
            stored = durable_task(tmp_path, body, app)
            assert stored["attempts"][0]["reference"] is None
            assert stored["attempts"][0]["submitted_at"] is None
            assert stored["provider_result"] is None
            assert "known" not in json.dumps(stored)

    asyncio.run(exercise())
