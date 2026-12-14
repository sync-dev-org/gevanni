import asyncio
import json
from contextlib import asynccontextmanager
from dataclasses import replace
from typing import ClassVar

import httpx
import pytest
from test_iterations import image_payload as image_payload
from test_matrix import MatrixModel
from test_provider_declarations import ExampleProvider

from gevanni.core import InteractionReference, ProviderRegistry
from gevanni.server import ExternalReceipt

pytest.importorskip("fastapi")
from server_fixtures import standard_app


class ServiceModel(MatrixModel):
    poll_interval = 0
    seed_field: ClassVar[str | None] = "noise_seed"
    noise_seed: int | None = None
    destination: str | None = None

    def external_destination(self):
        return self.destination


class ServiceProvider(ExampleProvider):
    models = {ServiceModel.app_id: ServiceModel}
    status_map = {**ExampleProvider.status_map, "failed": "failed"}

    async def create(self, job, parameters):
        response = await self.client.request(
            "POST", "generate", json=parameters.model_dump(mode="json")
        )
        return self.interpret(response.json())

    def interpret(self, payload):
        interaction = super().interpret(payload)
        reference = InteractionReference(
            interaction.request_id,
            model=ServiceModel.app_id,
            status_url=payload.get("status_url"),
            cancel_url=payload.get("cancel_url"),
            can_fetch=payload.get("can_fetch", True),
            can_cancel=payload.get("can_cancel", True),
            external_destination=payload.get("destination"),
        )
        receipt = (
            ExternalReceipt(payload["destination"], {"delivered": True})
            if payload.get("destination") and interaction.status == "completed"
            else None
        )
        return replace(interaction, reference=reference, receipt=receipt)

    async def fetch(self, request_id):
        reference = self.operation_reference(request_id, "fetch")
        assert reference.model == ServiceModel.app_id
        response = await self.client.request(
            "GET", reference.status_url or f"generations/{reference.request_id}"
        )
        return self.interpret(response.json())

    async def cancel(self, request_id):
        reference = self.operation_reference(request_id, "cancel")
        assert reference.model == ServiceModel.app_id
        response = await self.client.request(
            "POST", reference.cancel_url or f"generations/{reference.request_id}/cancel"
        )
        return self.interpret(response.json()) if response.content else None


def job(**updates):
    return {"app_id": "example-image", "parameters": {"prompt": "Bird"}, **updates}


@asynccontextmanager
async def service(root, respond, provider=ServiceProvider):
    registry = ProviderRegistry()
    registry.register(provider)
    app = standard_app(root, registry=registry, transport=httpx.MockTransport(respond))
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://service.test"
        ) as client,
    ):
        yield (client, app)


async def submit(client, payload=None):
    response = await client.post("/api/providers/example/jobs", json=payload or job())
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["status_url"] == f"/api/jobs/{body['id']}"
    return body["status_url"]


async def until(client, url, predicate):
    async with asyncio.timeout(30):
        while True:
            response = await client.get(url)
            assert response.status_code == 200, response.text
            body = response.json()
            if predicate(body):
                return body
            await asyncio.sleep(0.01)


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.req("SP-GEVANNI-43")
def test_fibo_iterations_send_and_record_distinct_automatic_seeds(tmp_path, monkeypatch):
    """A Fibo job without a seed sends and records a distinct seed for each of three tasks."""
    monkeypatch.setenv("FAL_KEY", "test-key")
    monkeypatch.setenv("FAL_QUEUE_RUN_HOST", "queue.test")
    sent = []

    def respond(request):
        assert request.url.host == "queue.test"
        if request.method == "POST":
            assert request.url.path == "/bria/fibo-2/generate"
            sent.append(json.loads(request.content))
            return httpx.Response(200, json={"request_id": str(len(sent)), "status": "COMPLETED"})
        return httpx.Response(200, json={"images": [{"url": "data:image/png,result"}]})

    async def exercise():
        app = standard_app(tmp_path, transport=httpx.MockTransport(respond))
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://service.test"
            ) as client,
        ):
            response = await client.post(
                "/api/providers/fal/jobs",
                json={
                    "app_id": "bria/fibo-2/generate",
                    "parameters": {"prompt": "A vase"},
                    "iterations": 3,
                },
            )
            assert response.status_code == 202, response.text
            record = await until(
                client,
                response.json()["status_url"],
                lambda body: all(
                    task["status"] in {"completed", "failed"} for task in body["tasks"]
                ),
            )
        assert len(sent) == len(record["tasks"]) == 3
        assert all(task["status"] == "completed" for task in record["tasks"]), record
        seeds = {item["seed"] for item in sent}
        assert len(seeds) == 3
        assert all(0 <= seed <= 2147483647 for seed in seeds)
        assert {task["parameters"]["seed"] for task in record["tasks"]} == seeds
        assert record["job"]["parameters"] == {"prompt": "A vase"}

    asyncio.run(exercise())
