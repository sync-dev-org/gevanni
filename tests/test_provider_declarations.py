"""Core provider declarations and their behavior through the public service and command."""

import asyncio
import base64
import json
import os

import httpx
import pytest
from provider_example import ExampleConfig, ExampleModel
from task_support import artifact_bytes, run_task
from typer.testing import CliRunner

from gevanni.core import (
    APIError,
    GeminiConfig,
    GevanniError,
    JobValidationError,
    Media,
    Model,
    Provider,
    ProviderRegistry,
    Session,
    default_registry,
)
from gevanni.core.providers.base import Interaction
from gevanni.server import Job


class ExampleProvider(Provider):
    name = "example"
    config_type = ExampleConfig
    models = {ExampleModel.app_id: ExampleModel}
    accepts_request_id = True
    status_map = {
        "waiting": "in_progress",
        "ready": "completed",
        "stopped": "cancelled",
        "blocked": "rejected",
    }

    @staticmethod
    def parse_error(status_code, body, headers):
        from gevanni.core.errors import HTTPErrorDetails

        detail = body.get("error", {}) if isinstance(body, dict) else {}
        return HTTPErrorDetails(
            code=detail.get("code"),
            message=detail.get("message"),
            retryable=status_code == 429 or 500 <= status_code < 600,
        )

    @classmethod
    def known_secrets(cls):
        key = os.environ.get("EXAMPLE_API_KEY", "")
        return {key} if key else set()

    @classmethod
    def config_secrets(cls, config):
        return {config.api_key} if isinstance(config, ExampleConfig) and config.api_key else set()

    async def headers(self, method, url):
        return {"X-Example-Key": self._config.api_key}

    def interpret(self, payload):
        return Interaction(
            request_id=payload.get("id"),
            status=self.normalize_status(payload["state"]),
            media=tuple(
                Media("image/png", data=base64.b64decode(item["data"]), url=item.get("url"))
                if "data" in item
                else Media("image/png", url=item["url"])
                for item in payload.get("images", [])
            ),
            provider_status=payload["state"],
        )

    async def create(self, job, parameters):
        response = await self.client.request("POST", "generate", json=parameters.model_dump())
        return self.interpret(response.json())

    async def fetch(self, request_id):
        reference = self.operation_reference(request_id, "fetch")
        response = await self.client.request("GET", f"generations/{reference.request_id}")
        return self.interpret(response.json())

    async def cancel(self, request_id):
        reference = self.operation_reference(request_id, "cancel")
        response = await self.client.request("POST", f"generations/{reference.request_id}/cancel")
        return self.interpret(response.json())


@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.req("SP-GEVANNI-37")
@pytest.mark.parametrize(
    ("config", "expected_key", "expected_host"),
    [
        (None, "environment-key", "environment.test"),
        (ExampleConfig(api_key="explicit-key"), "explicit-key", "environment.test"),
        (ExampleConfig(base_url="https://explicit.test"), "environment-key", "explicit.test"),
        (
            ExampleConfig(api_key="explicit-key", base_url="https://explicit.test"),
            "explicit-key",
            "explicit.test",
        ),
    ],
)
def test_declared_provider_settings_assemble_sessions_without_provider_branches(
    monkeypatch, config, expected_key, expected_host
):
    """A provider's declared settings fill absent fields and preserve explicit values."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "environment-key")
    monkeypatch.setenv("EXAMPLE_BASE_URL", "https://environment.test")
    requests = []

    def respond(request):
        requests.append(request)
        assert request.url.host == expected_host
        assert request.headers["X-Example-Key"] == expected_key
        assert json.loads(request.content) == {"prompt": "Draw"}
        return httpx.Response(
            200, json={"state": "ready", "images": [{"data": base64.b64encode(b"PNG").decode()}]}
        )

    async def exercise():
        async with Session(
            ExampleProvider, config=config, transport=httpx.MockTransport(respond)
        ) as session:
            result = await run_task(
                session, Job(app_id=ExampleModel.app_id, parameters={"prompt": "Draw"})
            )
            assert (result.request_id, result.status, result.provider_status) == (
                None,
                "completed",
                "ready",
            )
            [artifact] = result.artifacts
            assert artifact.mime_type == "image/png"
            assert await artifact_bytes(artifact) == b"PNG"
            assert expected_key in session.secrets

    asyncio.run(exercise())
    assert len(requests) == 1


@pytest.mark.req("SP-GEVANNI-35")
@pytest.mark.req("SP-GEVANNI-39")
def test_declared_config_secrets_redact_validation_before_authentication(monkeypatch):
    """Validation needs no authentication and redacts explicitly supplied secrets."""
    monkeypatch.delenv("EXAMPLE_API_KEY", raising=False)
    monkeypatch.delenv("EXAMPLE_BASE_URL", raising=False)
    session = Session(ExampleProvider)
    job = Job(app_id=ExampleModel.app_id, parameters={"prompt": "Draw"})
    assert session.validate(job).app_id == ExampleModel.app_id
    key = "synthetic-private-key"
    session = Session(ExampleProvider, config=ExampleConfig(api_key=key))
    with pytest.raises(JobValidationError) as caught:
        session.validate(Job(app_id=ExampleModel.app_id, parameters={"prompt": f"invalid:{key}"}))
    assert key not in str(caught.value.issues)
    assert "[REDACTED]" in caught.value.issues[0].message


@pytest.mark.req("SP-GEVANNI-37")
@pytest.mark.req("SP-GEVANNI-39")
def test_declared_configuration_rejects_another_provider_type_before_transport():
    """A wrong provider's settings raise a library failure before sending a request."""

    def respond(request):
        raise AssertionError("Mismatched settings must not send a request")

    async def exercise():
        async with Session(
            ExampleProvider,
            config=GeminiConfig(api_key="wrong-provider-key"),
            transport=httpx.MockTransport(respond),
        ) as session:
            with pytest.raises(GevanniError, match="example requires ExampleConfig"):
                await run_task(
                    session, Job(app_id=ExampleModel.app_id, parameters={"prompt": "Draw"})
                )

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.parametrize("explicit", [False, True])
def test_declared_provider_secrets_redact_http_failures(monkeypatch, explicit):
    """A provider's environment and explicit secrets are removed from typed API failures."""
    key = "synthetic-private-key"
    monkeypatch.setenv("EXAMPLE_API_KEY", key if not explicit else "unused-environment-key")

    def respond(request):
        return httpx.Response(400, json={"error": {"code": f"bad-{key}", "message": key}})

    async def exercise():
        async with Session(
            ExampleProvider,
            config=ExampleConfig(api_key=key) if explicit else None,
            transport=httpx.MockTransport(respond),
        ) as session:
            with pytest.raises(APIError) as caught:
                await run_task(
                    session, Job(app_id=ExampleModel.app_id, parameters={"prompt": "Draw"})
                )
            assert caught.value.status_code == 400
            assert caught.value.code == "bad-[REDACTED]"
            assert caught.value.message == "[REDACTED]"

    asyncio.run(exercise())


@pytest.fixture
def stamp_registry():
    """Supply a registered provider with a distinct model and media response."""

    class Stamp(Model):
        app_id = "stamp-v1"
        caption_count: int

    class StampProvider(Provider):
        name = "stamp"
        models = {Stamp.app_id: Stamp}

        @classmethod
        def connection(cls):
            return ("https://stamp.test/", {"X-Stamp-Key": "stamp-key"})

        @classmethod
        def credentials_configured(cls, config=None):
            return True

        async def create(self, job, parameters):
            response = await self.client.request("POST", "stamp", json=parameters.model_dump())
            data = response.json()
            return Interaction(
                data["task"], "completed", (Media(mime_type="image/png", url=data["asset_url"]),)
            )

        async def fetch(self, request_id):
            raise AssertionError("The stamp request finishes synchronously")

        async def cancel(self, request_id):
            raise AssertionError("Cancellation is not used in this test")

    registry = default_registry()
    registry.register(StampProvider)
    return registry


@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.req("SP-GEVANNI-26")
def test_added_provider_uses_common_validation_runner_and_storage(
    write_job, raw_response, monkeypatch, create_cli, stamp_registry
):
    """A new provider with different parameters runs beside Gemini through the common commands."""
    requests = []
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-key")
    monkeypatch.delenv("GOOGLE_GEMINI_BASE_URL", raising=False)

    def respond(request):
        requests.append(request)
        if request.url.host == "stamp.test":
            assert json.loads(request.content) == {"caption_count": 2}
            return httpx.Response(
                200, json={"task": "stamp-001", "asset_url": "https://cdn.test/stamp.png"}
            )
        if request.url.host == "cdn.test":
            assert "X-Stamp-Key" not in request.headers
            return httpx.Response(200, content=b"stamp image")
        return httpx.Response(200, json=raw_response("image_create"))

    app = create_cli(registry=stamp_registry, transport=httpx.MockTransport(respond))
    runner = CliRunner()
    gemini_path = write_job()
    gemini_result = runner.invoke(app, ["gemini", "run", "-c", str(gemini_path)])
    assert gemini_result.exit_code == 0, gemini_result.output
    stamp_path = write_job("stamp-v1", {"caption_count": 2})
    stamp_result = runner.invoke(app, ["stamp", "run", "-c", str(stamp_path)])
    assert stamp_result.exit_code == 0, stamp_result.output
    gemini_artifact = json.loads(gemini_result.stdout)["tasks"][0]["artifacts"][0]
    stamp_payload = json.loads(stamp_result.stdout)
    stamp_artifact = stamp_payload["tasks"][0]["artifacts"][0]
    assert create_cli.service().client.get(gemini_artifact["url"]).content == b"generated image"
    assert create_cli.service().client.get(stamp_artifact["url"]).content == b"stamp image"
    assert stamp_payload["tasks"][0]["provider_result"]["request_id"] == "stamp-001"
    assert stamp_payload["status"] == "completed"
    assert [request.method for request in requests] == ["POST", "POST", "GET"]
    invalid_path = write_job("stamp-v1", {"prompt": "wrong provider parameters"})
    invalid = runner.invoke(app, ["stamp", "run", "-c", str(invalid_path)])
    assert invalid.exit_code != 0
    assert "caption_count" in invalid.stderr
    assert len(requests) == 3


@pytest.mark.req("SP-GEVANNI-24")
@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.req("SP-GEVANNI-46")
def test_one_provider_registration_adds_cli_generation_recovery_and_cache(
    tmp_path, monkeypatch, create_cli
):
    """One registration exposes a provider's jobs, polling, saved output and recovery commands."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "environment-key")
    monkeypatch.setenv("EXAMPLE_BASE_URL", "https://example.test/")

    class PausedProvider(ExampleProvider):
        status_map = {**ExampleProvider.status_map, "attention": "requires_action"}

    registry = ProviderRegistry()
    registry.register(PausedProvider)
    requests = []

    async def respond(request):
        requests.append(request)
        if request.url.host == "cdn.test":
            assert "X-Example-Key" not in request.headers
            return httpx.Response(200, content=b"downloaded PNG")
        assert request.headers["X-Example-Key"] == "environment-key"
        if request.url.path.endswith("/cancel"):
            return httpx.Response(200, json={"id": "example-1", "state": "stopped"})
        if request.method == "POST":
            return httpx.Response(200, json={"id": "example-1", "state": "waiting"})
        creates = [
            item
            for item in requests
            if item.method == "POST" and not item.url.path.endswith("/cancel")
        ]
        if len(creates) > 1:
            await asyncio.Event().wait()
        return httpx.Response(
            200,
            json={
                "id": "example-1",
                "state": "ready",
                "images": [{"url": "https://cdn.test/image.png"}],
            },
        )

    transport = httpx.MockTransport(respond)
    cache_dir = tmp_path / "cache"
    app = create_cli(registry=registry, transport=transport, cache_dir=cache_dir)
    path = tmp_path / "job.json"
    path.write_text(
        json.dumps({"app_id": "example-image", "parameters": {"prompt": "Draw"}}), encoding="utf-8"
    )
    runner = CliRunner()
    valid = runner.invoke(app, ["example", "validate", "-c", str(path)])
    assert valid.exit_code == 0, valid.output
    assert requests == []

    def submit():
        return runner.invoke(app, ["example", "run", "-c", str(path)])

    generated = submit()
    fetched = runner.invoke(
        app, ["example", "fetch", "--job-id", json.loads(generated.stdout)["id"]]
    )
    for outcome in (generated, fetched):
        assert outcome.exit_code == 0, outcome.output
        payload = json.loads(outcome.stdout)
        assert (payload["tasks"][0]["provider_result"]["request_id"], payload["status"]) == (
            "example-1",
            "completed",
        )
        artifact = payload["tasks"][0]["artifacts"][0]
        assert create_cli.service().client.get(artifact["url"]).content == b"downloaded PNG"
    accepted = (
        create_cli.service()
        .client.post("/api/providers/example/jobs", json=json.loads(path.read_text()))
        .json()
    )
    cancelled = runner.invoke(app, ["example", "cancel", "--job-id", accepted["id"]])
    assert cancelled.exit_code == 0, cancelled.output
    assert json.loads(cancelled.stdout)["tasks"][0]["provider_result"]["request_id"] == "example-1"
    assert json.loads(cancelled.stdout)["status"] == "cancelled"
    assert len(list(cache_dir.glob("*/metadata.json"))) == 1


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-111")
def test_provider_cli_hook_is_not_executed_by_service_client(create_cli, write_job):
    """Provider declarations cannot inject a command that bypasses the REST service."""

    class LegacyProvider(ExampleProvider):
        @classmethod
        def configure_cli(cls, commands, *, transport):
            raise AssertionError("CLI executed the provider's direct runtime hook")

    registry = ProviderRegistry()
    registry.register(LegacyProvider)
    app = create_cli(registry=registry)
    path = write_job("example-image", {"prompt": "Draw"})
    result = CliRunner().invoke(app, ["example", "validate", "-c", str(path)])
    assert result.exit_code == 0, result.output
    assert result.stdout == "valid: example-image\n"
    extra = CliRunner().invoke(app, ["example", "upload", "input.png"])
    assert extra.exit_code == 2
    assert "invalid choice" in extra.stderr and "upload" in extra.stderr
