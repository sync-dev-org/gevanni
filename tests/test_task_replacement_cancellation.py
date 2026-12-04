"""Cancellation committed while replacement waits must prevent a new charged attempt."""

import asyncio

import httpx
import pytest
from test_task_queue import TaskProvider, response, service, settled, submit
from test_task_update_order import assert_persisted


class UploadProvider(TaskProvider):
    status_map = {**TaskProvider.status_map, "upload": "requires_continuation"}


@pytest.mark.req("SP-GEVANNI-63")
@pytest.mark.req("SP-GEVANNI-68")
@pytest.mark.req("SP-GEVANNI-116")
@pytest.mark.parametrize("restart", [False, True], ids=["explicit-retry", "restart-recovery"])
@pytest.mark.parametrize("replacement_fails", [False, True], ids=["cancel-reply", "cancel-error"])
def test_user_cancel_committed_during_upload_replacement_prevents_new_attempt(
    tmp_path, monkeypatch, restart, replacement_fails
):
    """Both recovery routes recheck persisted cancellation before creating another trial or POST."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")

    async def exercise():
        replacing, release = asyncio.Event(), asyncio.Event()
        recovering = False
        cancels = 0
        calls = []

        async def respond(request):
            nonlocal cancels
            if not recovering:
                return response(7, reference=True)
            calls.append((request.method, request.url.path))
            if request.method == "GET":
                return httpx.Response(200, json={"id": "7", "state": "upload"})
            if request.url.path.endswith("/cancel"):
                cancels += 1
                if cancels == 1:
                    replacing.set()
                    await release.wait()
                    if replacement_fails:
                        return httpx.Response(
                            400, json={"error": {"message": "replacement cancel failed"}}
                        )
                return httpx.Response(
                    200, json={"id": request.url.path.split("/")[-2], "state": "stopped"}
                )
            return response(8, reference=True)

        async def race(client, app, url):
            await asyncio.wait_for(replacing.wait(), 30)
            try:
                cancelled = await client.post(url + "/cancel")
                assert cancelled.json()["cancel_requested"] is True
            finally:
                release.set()
            body = await settled(client, app, url)
            task = body["tasks"][0]
            assert len(task["attempts"]) == 1
            assert not any(method == "POST" and path == "/generate" for method, path in calls)
            assert task["attempts"][0]["reference"]["request_id"] == "7"
            assert task["status"] != "not_submitted"
            assert task["cancellation"]["result"]["status"] == "cancelled"
            if replacement_fails:
                assert task["attempts"][0]["cancellation"]["error"] is not None
            assert_persisted(tmp_path, body)

        async with service(tmp_path, respond, provider=UploadProvider) as (client, app):
            url = await submit(client)
            await settled(client, app, url)
            record = app.state.jobs.record(url.rsplit("/", 1)[1])
            task = record["tasks"][0]
            task.update(status="running", artifacts=[], completed_at=None)
            task["provider_result"]["status"] = "in_progress"
            task["attempts"][-1]["submitted_at"] = None
            app.state.jobs.store.write(record)
            recovering = True
            if not restart:
                assert (await client.post(url + "/retry")).status_code == 202
                await race(client, app, url)
        if restart:
            async with service(tmp_path, respond, provider=UploadProvider) as (client, app):
                await race(client, app, url)

    asyncio.run(exercise())
