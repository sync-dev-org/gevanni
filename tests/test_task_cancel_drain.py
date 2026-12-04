"""Cancellation must drain actual download cleanup before another task owns the slot."""

import asyncio

import httpx
import pytest
from test_task_queue import job, response, service, settled, submit


@pytest.mark.req("SP-GEVANNI-36")
@pytest.mark.req("SP-GEVANNI-68")
@pytest.mark.req("SP-GEVANNI-103")
def test_cancelled_execution_drains_download_cleanup_before_next_job_sends(tmp_path, monkeypatch):
    """A cancelled runtime task keeps its capacity until the external download has unwound."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")

    async def exercise():
        downloading, cleaning, release_cleanup, never = (asyncio.Event() for _ in range(4))
        sent = []

        async def respond(request):
            if request.method == "GET":
                downloading.set()
                try:
                    await never.wait()
                finally:
                    cleaning.set()
                    await release_cleanup.wait()
                return httpx.Response(200, content=b"unused")
            sent.append(request)
            if len(sent) == 1:
                return httpx.Response(
                    200,
                    json={
                        "id": "first",
                        "state": "ready",
                        "images": [{"url": "https://cdn.test/first.png"}],
                    },
                )
            return response(2, count=1)

        async with service(tmp_path, respond, limit=1) as (client, app):
            first = await submit(client)
            await asyncio.wait_for(downloading.wait(), 30)
            second = await submit(client, job(parameters={"prompt": "second"}))
            current = app.state.jobs.tasks[first.rsplit("/", 1)[1]]
            current.cancel()
            await asyncio.wait_for(cleaning.wait(), 30)
            try:
                assert len(sent) == 1
                assert app.state.jobs.capacity.active.total() == 1
                assert not current.done()
                assert (await client.delete(first)).status_code == 409
            finally:
                release_cleanup.set()
                with pytest.raises(asyncio.CancelledError):
                    await current
            done = await settled(client, app, second)
            interrupted = (await client.get(first)).json()["tasks"][0]
            assert interrupted["status"] != "cancelled"
            assert interrupted["cancellation"] is None
            assert interrupted["artifacts"] == []
            assert done["status"] == "completed"
            assert (
                await client.get(done["tasks"][0]["artifacts"][0]["url"])
            ).content == b"generation 2 image 1"
            assert len(sent) == 2

    asyncio.run(exercise())
