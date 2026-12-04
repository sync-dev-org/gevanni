"""One active sibling must not hide committed outputs or accepted/unaccepted failures."""

import asyncio
import json

import httpx
import pytest
from test_task_queue import job, response, service, settled, submit

from gevanni.server.store import JobStore


@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-66")
@pytest.mark.req("SP-GEVANNI-68")
@pytest.mark.req("SP-GEVANNI-74")
def test_success_and_both_failure_kinds_remain_visible_before_sibling_finishes(
    tmp_path, monkeypatch
):
    """Keep failure identity and known references visible beside early successful bytes."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")

    async def exercise():
        pending, release = asyncio.Event(), asyncio.Event()
        sends = []

        async def respond(request):
            if request.url.path.endswith("/cancel"):
                return httpx.Response(
                    200, json={"id": request.url.path.split("/")[-2], "state": "stopped"}
                )
            if request.method == "POST":
                prompt = json.loads(request.content)["prompt"]
                sends.append(prompt)
                if prompt == "ok":
                    return response(1, count=1, reference=True)
                if prompt == "before":
                    return httpx.Response(
                        400, json={"error": {"code": "BAD", "message": "synthetic-key"}}
                    )
                return httpx.Response(200, json={"id": prompt, "state": "waiting"})
            if request.url.path.endswith("/after"):
                return httpx.Response(
                    400, json={"error": {"code": "LATE", "message": "synthetic-key"}}
                )
            pending.set()
            await release.wait()
            return response(4, count=1, reference=True)

        async with service(tmp_path, respond, limit=4) as (client, app):
            url = await submit(
                client,
                job(
                    matrix_axes={
                        "mode": "cartesian",
                        "axes": [
                            {"field": "prompt", "values": ["ok", "before", "after", "pending"]}
                        ],
                    }
                ),
            )
            await asyncio.wait_for(pending.wait(), 30)
            try:
                jobs = app.state.jobs
                capacity = jobs.capacity
                identifier = url.rsplit("/", 1)[1]
                async with asyncio.timeout(30):
                    async with capacity.changed:
                        await capacity.changed.wait_for(
                            lambda: (
                                jobs.record(identifier)["tasks"][0]["status"] == "completed"
                                and capacity.active.total() == 1
                            )
                        )
                    body = (await client.get(url)).json()
                tasks = body["tasks"]
                assert [t["status"] for t in tasks[:3]] == ["completed", "failed", "failed"]
                assert tasks[1]["error"]["type"] == "api_error"
                assert tasks[2]["error"]["type"] == "accepted_interaction"
                assert tasks[2]["error"]["cause"]["type"] == "api_error"
                assert tasks[2]["attempts"][0]["reference"]["request_id"] == "after"
                assert (
                    await client.get(tasks[0]["artifacts"][0]["url"])
                ).content == b"generation 1 image 1"
                assert "synthetic-key" not in json.dumps(body)
                stored = JobStore(tmp_path).records[body["id"]]["tasks"]
                assert [t["status"] for t in stored[:3]] == ["completed", "failed", "failed"]
                cancelled = (await client.post(url + "/cancel")).json()
                assert cancelled["tasks"][0]["status"] == "completed"
                assert cancelled["tasks"][0]["artifacts"] == tasks[0]["artifacts"]
            finally:
                release.set()
            final = await settled(client, app, url)
            assert final["tasks"][0]["status"] == final["tasks"][3]["status"] == "completed"
            assert sorted(sends) == ["after", "before", "ok", "pending"]

    asyncio.run(exercise())
