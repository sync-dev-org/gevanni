"""Check the job matrix and external destinations through the public task API."""

import asyncio
import json

import pytest
from test_task_queue import TaskModel, TaskProvider, job, response, service, settled, submit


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
