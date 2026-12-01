import asyncio
from contextlib import asynccontextmanager
from dataclasses import replace
from typing import ClassVar

import httpx
import pytest
from provider_example import ExampleProvider
from test_iterations import image_payload as image_payload
from test_matrix import MatrixModel

from gevanni.core import InteractionReference
from gevanni.core.providers import ProviderRegistry
from gevanni.server import ExternalReceipt

pytest.importorskip("fastapi")
from gevanni.server import create_app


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
    app = create_app(root, registry=registry, transport=httpx.MockTransport(respond))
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
    async with asyncio.timeout(4):
        while True:
            response = await client.get(url)
            assert response.status_code == 200, response.text
            body = response.json()
            if predicate(body):
                return body
            await asyncio.sleep(0.001)
