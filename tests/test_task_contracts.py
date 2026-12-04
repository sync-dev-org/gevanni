"""Retain job history and matrix promises through the public task API."""

import asyncio
import json
from dataclasses import replace

import pytest
from test_task_queue import TaskModel, TaskProvider, job, response, service, settled, submit


@pytest.mark.req("SP-GEVANNI-85")
def test_history_orders_models_and_live_task_summaries_and_preserves_them_after_restart(
    tmp_path, monkeypatch
):
    """History exposes newest-first acceptance and each model's pending tasks before completion."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    stamps = iter(["2026-12-01T00:00:01+00:00", "2026-12-01T00:00:02+00:00"])
    monkeypatch.setattr("gevanni.server.jobs.now", lambda: next(stamps))

    class OtherModel(TaskModel):
        app_id = "example-other"

    class TwoModels(TaskProvider):
        models = {TaskModel.app_id: TaskModel, OtherModel.app_id: OtherModel}

        async def create(self, job, parameters):
            interaction = await super().create(job, parameters)
            return replace(interaction, reference=replace(interaction.reference, model=job.app_id))

    async def exercise():
        release = asyncio.Event()
        started = asyncio.Event()
        calls = []

        async def respond(request):
            calls.append(request)
            if len(calls) == 2:
                started.set()
            await release.wait()
            return response(count=1)

        async with service(tmp_path, respond, provider=TwoModels, limit=3) as (client, app):
            old = await submit(client, job(iterations=2, max_concurrency=1))
            new = await submit(client, job(app_id=OtherModel.app_id, max_concurrency=1))
            await asyncio.wait_for(started.wait(), 30)
            try:
                async with asyncio.timeout(30):
                    rows = (await client.get("/api/jobs")).json()["jobs"]
                assert [r["id"] for r in rows] == [new.rsplit("/", 1)[1], old.rsplit("/", 1)[1]]
                assert [r["accepted_at"] for r in rows] == [
                    "2026-12-01T00:00:02+00:00",
                    "2026-12-01T00:00:01+00:00",
                ]
                assert [r["job"]["app_id"] for r in rows] == [OtherModel.app_id, TaskModel.app_id]
                assert [r["provider"] for r in rows] == ["example", "example"]
                assert [r["status"] for r in rows] == ["running", "running"]
                assert [[t["status"] for t in r["tasks"]] for r in rows] == [
                    ["running"],
                    ["running", "waiting"],
                ]
            finally:
                release.set()
            await settled(client, app, old)
            await settled(client, app, new)

        def unexpected(request):
            pytest.fail("Completed history must not send or retrieve generation again")

        async with service(tmp_path, unexpected, provider=TwoModels) as (client, app):
            restored = (await client.get("/api/jobs")).json()["jobs"]
            assert [r["id"] for r in restored] == [r["id"] for r in rows]
            assert [r["accepted_at"] for r in restored] == [r["accepted_at"] for r in rows]
            assert [r["job"]["app_id"] for r in restored] == [OtherModel.app_id, TaskModel.app_id]
            assert all(r["status"] == "completed" for r in restored)
            assert [[t["number"] for t in r["tasks"]] for r in restored] == [[1], [1, 2]]
            assert all(t["status"] == "completed" for r in restored for t in r["tasks"])

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-85")
def test_each_job_list_item_holds_the_record_read_by_the_job_id_during_and_after_processing(
    tmp_path, monkeypatch
):
    """Each listed job carries its sent settings, numbered and labelled tasks, states and artifacts.

    The list item equals the job's own record while one task has finished and the other is still
    being generated, and again after the job has finished.
    """
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    settings = job(
        max_concurrency=1,
        matrix_axes={"mode": "cartesian", "axes": [{"field": "prompt", "values": ["A", "B"]}]},
    )

    async def exercise():
        release = asyncio.Event()
        second = asyncio.Event()
        calls = 0

        async def respond(request):
            nonlocal calls
            calls += 1
            number = calls
            if number == 2:
                second.set()
                await release.wait()
            return response(number, count=2)

        def listed(history, identifier):
            return next(item for item in history.json()["jobs"] if item["id"] == identifier)

        async with service(tmp_path, respond) as (client, app):
            url = await submit(client, settings)
            identifier = url.rsplit("/", 1)[1]
            try:
                async with asyncio.timeout(30):
                    await second.wait()
                    while (record := (await client.get(url)).json())["tasks"][0][
                        "status"
                    ] != "completed":
                        await asyncio.sleep(0.01)
                assert [t["status"] for t in record["tasks"]] == ["completed", "running"]
                assert len(record["tasks"][0]["artifacts"]) == 2
                assert listed(await client.get("/api/jobs"), identifier) == record
            finally:
                release.set()

            record = await settled(client, app, url)
            item = listed(await client.get("/api/jobs"), identifier)
            assert item == record
            assert item["provider"] == "example"
            assert item["accepted_at"] is not None
            assert item["job"]["parameters"]["prompt"] == "Bird"
            assert item["job"]["matrix_axes"] == settings["matrix_axes"]
            assert item["job"]["max_concurrency"] == 1
            assert [t["number"] for t in item["tasks"]] == [1, 2]
            assert [t["label"] for t in item["tasks"]] == [{"prompt": "A"}, {"prompt": "B"}]
            assert [t["status"] for t in item["tasks"]] == ["completed", "completed"]
            numbers = [[a["number"] for a in t["artifacts"]] for t in item["tasks"]]
            assert numbers == [[1, 2], [1, 2]]
            for task in item["tasks"]:
                for artifact in task["artifacts"]:
                    assert artifact["digest"].startswith("sha256:")
                    assert (await client.get(artifact["url"])).status_code == 200

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-42")
@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.parametrize("matrix", [False, True], ids=["iterations", "matrix"])
def test_repeated_external_destination_is_rejected_before_any_task_is_accepted(
    tmp_path, monkeypatch, matrix
):
    """All duplicate external destinations are rejected before provider credentials or sends."""
    monkeypatch.delenv("EXAMPLE_API_KEY", raising=False)

    class DestinationModel(TaskModel):
        destination: str

        def external_destination(self):
            return self.destination

    class DestinationProvider(TaskProvider):
        models = {DestinationModel.app_id: DestinationModel}

    calls = []
    payload = job(parameters={"prompt": "Bird", "destination": "s3://bucket/output"}, iterations=2)
    if matrix:
        payload["matrix_axes"] = {
            "mode": "cartesian",
            "axes": [{"field": "prompt", "values": ["A", "B"]}],
        }

    async def exercise():
        async with service(tmp_path, lambda r: calls.append(r), provider=DestinationProvider) as (
            client,
            app,
        ):
            reply = await client.post("/api/providers/example/jobs", json=payload)
            assert reply.status_code == 422, reply.text
            assert "same external destination" in reply.text
            assert (await client.get("/api/jobs")).json()["jobs"] == []

    asyncio.run(exercise())
    assert calls == []


@pytest.mark.req("SP-GEVANNI-42")
@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.parametrize(
    "invalid_last", [False, True], ids=["ordered-product", "invalid-last-combination"]
)
def test_two_axis_product_keeps_null_inheritance_and_task_order(
    tmp_path, monkeypatch, invalid_last
):
    """A 2x3 matrix validates every combination, preserves nulls and orders results by task."""
    from pydantic import Field

    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")

    class Dimensions(TaskModel):
        width: int = Field(ge=1)
        height: int = Field(ge=1)

    class MatrixProvider(TaskProvider):
        models = {Dimensions.app_id: Dimensions}

    sent = []

    def respond(request):
        values = json.loads(request.content)
        sent.append(values)
        number = values["width"] * 100 + values["height"]
        return response(number, count=1)

    payload = job(
        parameters={"prompt": "base", "width": 4, "height": 6},
        iterations=9,
        matrix_axes={
            "mode": "cartesian",
            "axes": [
                {"field": "width", "values": [16, 32]},
                {
                    "fields": ["height", "prompt"],
                    "value_set": [[8, "One"], [None, "Two"], [0 if invalid_last else 12, None]],
                },
            ],
        },
    )

    async def exercise():
        async with service(tmp_path, respond, provider=MatrixProvider) as (client, app):
            if invalid_last:
                reply = await client.post("/api/providers/example/jobs", json=payload)
                assert reply.status_code == 422
                assert {
                    i["location"][1]
                    for i in reply.json()["error"]["issues"]
                    if i["location"][0] == "cells"
                } == {3, 6}
                assert sent == []
                assert (await client.get("/api/jobs")).json()["jobs"] == []
                return
            url = await submit(client, payload)
            body = await settled(client, app, url)
            assert body["status"] == "completed", body
            assert body["job"]["iterations"] == 9
            tasks = body["tasks"]
            expected = [
                (w, h, prompt)
                for w in (16, 32)
                for h, prompt in ((8, "One"), (6, "Two"), (12, "base"))
            ]
            assert [t["number"] for t in tasks] == list(range(1, 7))
            assert [
                (t["parameters"]["width"], t["parameters"]["height"], t["parameters"]["prompt"])
                for t in tasks
            ] == expected
            assert [t["label"] for t in tasks] == [
                {"width": w, "height": h, "prompt": p}
                for w in (16, 32)
                for h, p in ((8, "One"), (None, "Two"), (12, None))
            ]
            assert sorted((v["width"], v["height"], v["prompt"]) for v in sent) == sorted(expected)
            for task, (width, height, _) in zip(tasks, expected, strict=True):
                assert (
                    await client.get(task["artifacts"][0]["url"])
                ).content == f"generation {width * 100 + height} image 1".encode()

    asyncio.run(exercise())
