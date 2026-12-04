import asyncio
import base64
import json

import httpx
import pytest
from provider_example import ExampleConfig, ExampleModel, ExampleProvider
from task_support import run_task
from typer.testing import CliRunner

from gevanni.core import (
    APIError,
    GeminiConfig,
    GevanniError,
    JobValidationError,
    ProviderRegistry,
    Session,
)
from gevanni.server import Job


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
            assert [(item.data, item.mime_type) for item in result.artifacts] == [
                (b"PNG", "image/png")
            ]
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


@pytest.mark.req("SP-GEVANNI-24")
@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.req("SP-GEVANNI-46")
def test_one_provider_registration_adds_cli_generation_recovery_and_storage(
    tmp_path, monkeypatch, create_cli
):
    """One registration exposes a provider's jobs, polling, saved output and recovery commands."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "environment-key")
    monkeypatch.setenv("EXAMPLE_BASE_URL", "https://example.test/")
    registry = ProviderRegistry()
    registry.register(ExampleProvider)
    requests = []

    def respond(request):
        requests.append(request)
        if request.url.host == "cdn.test":
            assert "X-Example-Key" not in request.headers
            return httpx.Response(200, content=b"downloaded PNG")
        assert request.headers["X-Example-Key"] == "environment-key"
        if request.url.path.endswith("/cancel"):
            return httpx.Response(200, json={"id": "example-1", "state": "stopped"})
        if request.method == "POST":
            return httpx.Response(200, json={"id": "example-1", "state": "waiting"})
        return httpx.Response(
            200,
            json={
                "id": "example-1",
                "state": "ready",
                "images": [{"url": "https://cdn.test/image.png"}],
            },
        )

    transport = httpx.MockTransport(respond)
    app = create_cli(registry=registry, transport=transport)
    path = tmp_path / "job.json"
    path.write_text(
        json.dumps({"app_id": "example-image", "parameters": {"prompt": "Draw"}}), encoding="utf-8"
    )
    runner = CliRunner()
    valid = runner.invoke(app, ["example", "validate", "-c", str(path)])
    assert valid.exit_code == 0, valid.output
    assert requests == []
    for operation in ("run", "fetch"):
        arguments = ["example", operation, "-c", str(path)]
        if operation == "fetch":
            arguments = [
                "example",
                operation,
                "--job-id",
                create_cli.recover("example", path, "example-1"),
            ]
        outcome = runner.invoke(app, arguments)
        assert outcome.exit_code == 0, outcome.output
        payload = json.loads(outcome.stdout)
        assert (payload["tasks"][0]["provider_result"]["request_id"], payload["status"]) == (
            "example-1",
            "completed",
        )
        artifact = payload["tasks"][0]["artifacts"][0]
        assert create_cli.service().client.get(artifact["url"]).content == b"downloaded PNG"
    cancelled = runner.invoke(
        app, ["example", "cancel", "--job-id", create_cli.recover("example", path, "example-1")]
    )
    assert cancelled.exit_code == 0, cancelled.output
    assert json.loads(cancelled.stdout)["tasks"][0]["provider_result"]["request_id"] == "example-1"
    assert json.loads(cancelled.stdout)["status"] == "cancelled"
    assert len(list(create_cli.service().app.state.input_store.keys())) == 1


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
    assert "No such command" in extra.stderr
