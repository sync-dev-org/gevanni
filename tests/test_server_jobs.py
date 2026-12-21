import asyncio
import json
from contextlib import asynccontextmanager
from dataclasses import replace
from email.parser import BytesParser
from email.policy import default
from typing import ClassVar

import httpx
import pytest
from test_iterations import image_payload as image_payload
from test_matrix import MatrixModel
from test_provider_declarations import ExampleProvider

from gevanni.core import InteractionReference, default_registry
from gevanni.server import ExternalReceipt, Job
from gevanni.server.units import expand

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


async def completed_standard_job(root, respond, provider, payload):
    async with service(root, respond, provider=None) as (client, _):
        response = await client.post(f"/api/providers/{provider}/jobs", json=payload)
        assert response.status_code == 202, response.text
        record = await until(
            client,
            response.json()["status_url"],
            lambda body: body["status"] in {"completed", "failed"},
        )
    assert record["status"] == "completed", [task["error"] for task in record["tasks"]]
    return record


@pytest.mark.req("SP-GEVANNI-43")
@pytest.mark.parametrize(
    ("app_id", "inputs", "lower", "upper"),
    [
        ("higgsfield-ai/soul/standard", {}, 1, 1_000_000),
        ("higgsfield-ai/soul/v2/standard", {}, 1, 1_000_000),
        ("higgsfield-ai/soul/cinema", {}, 1, 1_000_000),
        ("wan/v2.6/text-to-video", {}, 0, 10_000_000),
        ("wan/v2.6/image-to-video", {"image_url": "https://input.test/frame.png"}, 0, 10_000_000),
    ],
)
def test_higgs_iterations_send_distinct_seeds_in_model_range(
    tmp_path, monkeypatch, app_id, inputs, lower, upper
):
    """Three SOUL or Wan tasks each send a distinct seed in the model's nonnegative range."""
    monkeypatch.setenv("HF_KEY", "test-key:synthetic-secret")
    monkeypatch.setenv("HIGGSFIELD_BASE_URL", "https://higgs.test")
    sent = []

    def respond(request):
        if request.url.host == "output.test":
            return httpx.Response(200, content=b"output")
        assert request.url.host == "higgs.test"
        if request.method == "POST":
            assert request.url.path == f"/{app_id}"
            sent.append(json.loads(request.content)["seed"])
            return httpx.Response(200, json={"request_id": str(len(sent)), "status": "queued"})
        assert request.method == "GET"
        _, _, request_id, operation = request.url.path.split("/")
        assert operation == "status"
        if app_id.startswith("wan/"):
            media = {"video": {"url": "https://output.test/clip.mp4"}}
        else:
            media = {"images": [{"url": "https://output.test/image.png"}]}
        return httpx.Response(200, json={"request_id": request_id, "status": "completed", **media})

    record = asyncio.run(
        completed_standard_job(
            tmp_path,
            respond,
            "higgs",
            {"app_id": app_id, "parameters": {"prompt": "A bird", **inputs}, "iterations": 3},
        )
    )
    assert len(set(sent)) == len(sent) == 3
    assert all(lower <= seed <= upper for seed in sent)
    assert {task["seed"] for task in record["tasks"]} == set(sent)


@pytest.mark.req("SP-GEVANNI-43")
@pytest.mark.parametrize("written_seed", [{}, {"seed": 42}], ids=["automatic", "written"])
def test_bloom_iterations_send_distinct_or_written_seeds(tmp_path, monkeypatch, written_seed):
    """Bloom sends three distinct in-range form values or repeats a written seed."""
    monkeypatch.setenv("TOPAZ_API_KEY", "test-key")
    monkeypatch.setenv("TOPAZ_BASE_URL", "https://topaz.test")
    sent = []

    def respond(request):
        if request.method == "POST":
            assert str(request.url) == "https://topaz.test/image/v1/enhance-gen/async"
            message = BytesParser(policy=default).parsebytes(
                b"Content-Type: "
                + request.headers["Content-Type"].encode()
                + b"\r\n\r\n"
                + request.content
            )
            seed = next(
                part.get_payload(decode=True)
                for part in message.iter_parts()
                if part.get_param("name", header="Content-Disposition") == "seed"
            )
            sent.append(int(seed))
            return httpx.Response(200, json={"process_id": f"image-{len(sent)}"})
        if request.url.host == "storage.test":
            return httpx.Response(200, content=b"enhanced-image")
        if request.url.path.startswith("/image/v1/status/"):
            return httpx.Response(200, json={"status": "Completed", "output_format": "png"})
        assert request.url.path.startswith("/image/v1/download/")
        return httpx.Response(200, json={"download_url": "https://storage.test/output.png"})

    record = asyncio.run(
        completed_standard_job(
            tmp_path,
            respond,
            "topaz",
            {
                "app_id": "topaz/bloom-2",
                "parameters": {"source_id": "test-image", **written_seed},
                "iterations": 3,
            },
        )
    )
    assert len(sent) == 3
    if written_seed:
        assert sent == [written_seed["seed"]] * 3
    else:
        assert len(set(sent)) == 3
        assert all(1 <= seed <= 2_000 for seed in sent)
    assert {task["seed"] for task in record["tasks"]} == set(sent)


@pytest.mark.req("SP-GEVANNI-43")
def test_bloom_expansion_uses_every_seed_before_repeating():
    """Each full pass through Bloom's 2,000 possible seeds uses every value once."""
    provider = next(item for item in default_registry().all() if item.name == "topaz")
    units = expand(
        provider,
        Job(app_id="topaz/bloom-2", parameters={"source_id": "test-image"}, iterations=4_001),
        None,
    )
    seeds = [unit.spec.seed for unit in units]
    accepted = set(range(1, 2_001))
    assert len(seeds) == 4_001
    assert set(seeds[:2_000]) == set(seeds[2_000:4_000]) == accepted
    assert seeds[-1] in accepted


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
@pytest.mark.req("SP-GEVANNI-222")
@pytest.mark.parametrize(
    ("app_id", "required_parameters"),
    [
        ("bytedance/seedance-2.6/reference-to-video", {}),
        ("pixverse/v7/text-to-video", {}),
        ("pixverse/v7/image-to-video", {"image_url": "https://input.test/frame.png"}),
        (
            "pixverse/v7/reference-to-video",
            {"image_references": [{"image_url": "https://input.test/frame.png"}]},
        ),
    ],
)
@pytest.mark.parametrize("seed_parameter", [{}, {"seed": 42}], ids=["omitted", "explicit"])
def test_new_fal_video_iterations_send_automatic_or_written_seeds(
    tmp_path, monkeypatch, app_id, required_parameters, seed_parameter
):
    """Two video tasks send a written seed or each send a distinct automatic seed."""
    monkeypatch.setenv("FAL_KEY", "test-key")
    monkeypatch.setenv("FAL_QUEUE_RUN_HOST", "queue.test")
    sent = []

    def respond(request):
        assert request.url.host == "queue.test"
        if request.method == "POST":
            assert request.url.path == f"/{app_id}"
            sent.append(json.loads(request.content))
            return httpx.Response(200, json={"request_id": str(len(sent)), "status": "COMPLETED"})
        return httpx.Response(200, json={"video": {"url": "data:video/mp4,result"}})

    async def exercise():
        async with service(tmp_path, respond, provider=None) as (client, _):
            response = await client.post(
                "/api/providers/fal/jobs",
                json={
                    "app_id": app_id,
                    "parameters": {
                        "prompt": "A bird takes flight.",
                        **required_parameters,
                        **seed_parameter,
                    },
                    "iterations": 2,
                },
            )
            assert response.status_code == 202, response.text
            record = await until(
                client,
                response.json()["status_url"],
                lambda body: body["status"] in {"completed", "failed"},
            )
        assert len(sent) == len(record["tasks"]) == 2
        assert all(task["status"] == "completed" for task in record["tasks"]), record
        seeds = {body["seed"] for body in sent}
        if seed_parameter:
            assert seeds == {seed_parameter["seed"]}
        else:
            assert len(seeds) == 2
            assert all(0 <= seed <= 2**31 - 1 for seed in seeds)
        assert {task["seed"] for task in record["tasks"]} == seeds

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-43")
@pytest.mark.parametrize(
    ("app_id", "parameters"),
    [
        ("elevenlabs/tts/eleven-v4", {"text": "Hello."}),
        ("elevenlabs/tts/eleven-v4-turbo", {"text": "Hello."}),
        (
            "elevenlabs/music/v2.5",
            {
                "composition_plan": {
                    "chunks": [
                        {"text": "Hello.", "positive_styles": ["piano"], "duration_ms": 3000}
                    ]
                }
            },
        ),
    ],
)
@pytest.mark.parametrize("seed", [None, 42], ids=["omitted", "explicit"])
def test_new_fal_audio_models_send_automatic_or_written_seeds(
    tmp_path, monkeypatch, app_id, parameters, seed
):
    """TTS and composition-plan music tasks each get a seed unless a value is written."""
    monkeypatch.setenv("FAL_KEY", "test-key")
    monkeypatch.setenv("FAL_QUEUE_RUN_HOST", "queue.test")
    sent = []
    written = parameters if seed is None else parameters | {"seed": seed}

    def respond(request):
        assert request.url.host == "queue.test"
        if request.method == "POST":
            assert request.url.path == f"/{app_id}"
            sent.append(json.loads(request.content))
            return httpx.Response(200, json={"request_id": str(len(sent)), "status": "COMPLETED"})
        return httpx.Response(200, json={"audio": {"url": "data:audio/mpeg,result"}})

    async def exercise():
        async with service(tmp_path, respond, provider=None) as (client, _):
            response = await client.post(
                "/api/providers/fal/jobs",
                json={"app_id": app_id, "parameters": written, "iterations": 3},
            )
            assert response.status_code == 202, response.text
            record = await until(
                client,
                response.json()["status_url"],
                lambda body: body["status"] in {"completed", "failed"},
            )
        assert record["status"] == "completed", record
        assert len(sent) == len(record["tasks"]) == 3
        seeds = {body["seed"] for body in sent}
        if seed is None:
            assert len(seeds) == 3
            assert all(0 <= value <= 2**31 - 1 for value in seeds)
        else:
            assert seeds == {seed}
        assert {task["seed"] for task in record["tasks"]} == seeds

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-43")
def test_fal_prompt_mode_music_sends_no_seed(tmp_path, monkeypatch):
    """A music prompt skips automatic seeding and retains a null seed in task state."""
    monkeypatch.setenv("FAL_KEY", "test-key")
    monkeypatch.setenv("FAL_QUEUE_RUN_HOST", "queue.test")
    sent = []
    app_id = "elevenlabs/music/v2.5"

    def respond(request):
        assert request.url.host == "queue.test"
        if request.method == "POST":
            assert request.url.path == f"/{app_id}"
            sent.append(json.loads(request.content))
            return httpx.Response(200, json={"request_id": "music", "status": "COMPLETED"})
        return httpx.Response(200, json={"audio": {"url": "data:audio/mpeg,result"}})

    record = asyncio.run(
        completed_standard_job(
            tmp_path, respond, "fal", {"app_id": app_id, "parameters": {"prompt": "A lullaby"}}
        )
    )
    assert len(sent) == 1 and "seed" not in sent[0]
    assert record["tasks"][0]["seed"] is None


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
