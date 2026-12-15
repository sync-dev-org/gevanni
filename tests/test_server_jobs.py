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

from gevanni.core import InteractionReference
from gevanni.server import ExternalReceipt

pytest.importorskip("fastapi")
from server_fixtures import standard_app

FIBO_JOB_PARAMETERS = {
    "bria/fibo-2/generate": {"prompt": "A vase"},
    "bria/fibo-2/edit": {
        "instruction": "Make the vase blue",
        "image_urls": ["https://input.test/vase.png"],
    },
}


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
    providers = None if provider is None else (provider,)
    app = standard_app(root, providers=providers, transport=httpx.MockTransport(respond))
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


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("route", ["/jobs/validate", "/jobs"])
@pytest.mark.parametrize(
    ("app_id", "uses_matrix", "locations"),
    [
        ("bria/fibo-2/generate", False, [["seed"]]),
        ("bria/fibo-2/edit", False, [["seed"]]),
        pytest.param(
            "bria/fibo-2/generate",
            True,
            [["cells", 2, "seed"]],
            marks=pytest.mark.req("SP-GEVANNI-44"),
        ),
    ],
)
def test_fibo_rest_rejects_explicit_null_seed(
    tmp_path, monkeypatch, app_id, uses_matrix, locations, route
):
    """REST reports invalid seeds at their job or cell locations before any provider request.

    The 2026-12-15 fal OpenAPI requires an integer when a Fibo 2 seed is supplied.
    """
    monkeypatch.setenv("FAL_KEY", "test-key")
    monkeypatch.setenv("FAL_QUEUE_RUN_HOST", "queue.test")
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(200, json={"request_id": "request", "status": "COMPLETED"})

    async def exercise():
        payload = {"app_id": app_id, "parameters": {**FIBO_JOB_PARAMETERS[app_id], "seed": None}}
        if uses_matrix:
            payload["matrix_axes"] = {
                "mode": "cartesian",
                "axes": [{"field": "seed", "values": [17, None]}],
            }
        async with service(tmp_path, respond, provider=None) as (client, _):
            response = await client.post(f"/api/providers/fal{route}", json=payload)
            assert response.status_code == 422, response.text
            error = response.json()["error"]
            assert error["type"] == "job_validation"
            assert [issue["location"] for issue in error["issues"]] == locations
        assert calls == []

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-43")
@pytest.mark.parametrize(
    ("app_id", "written_parameters", "expected_seed"),
    [
        *((app, parameters, None) for app, parameters in FIBO_JOB_PARAMETERS.items()),
        *((app, {**parameters, "seed": 17}, 17) for app, parameters in FIBO_JOB_PARAMETERS.items()),
        ("alibaba/qwen-image-3/text-to-image", {"prompt": "A vase", "seed": None}, None),
    ],
)
def test_fal_rest_iterations_send_and_record_automatic_or_written_seeds(
    tmp_path, monkeypatch, app_id, written_parameters, expected_seed
):
    """REST generates seeds for missing and accepted null inputs and reuses a supplied integer."""
    monkeypatch.setenv("FAL_KEY", "test-key")
    monkeypatch.setenv("FAL_QUEUE_RUN_HOST", "queue.test")
    sent = []

    def respond(request):
        assert request.url.host == "queue.test"
        if request.method == "POST":
            assert request.url.path == f"/{app_id}"
            sent.append(json.loads(request.content))
            return httpx.Response(200, json={"request_id": str(len(sent)), "status": "COMPLETED"})
        return httpx.Response(200, json={"images": [{"url": "data:image/png,result"}]})

    async def exercise():
        async with service(tmp_path, respond, provider=None) as (client, _):
            response = await client.post(
                "/api/providers/fal/jobs",
                json={
                    "app_id": app_id,
                    "parameters": written_parameters,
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
        if expected_seed is None:
            assert len(seeds) == 3
            assert all(isinstance(seed, int) and 0 <= seed <= 2147483647 for seed in seeds)
        else:
            assert seeds == {expected_seed}
        assert {task["parameters"]["seed"] for task in record["tasks"]} == seeds
        assert record["job"]["parameters"] == written_parameters

    asyncio.run(exercise())
