import asyncio
import base64
import json
from pathlib import Path

import httpx
import pytest
from provider_example import ExampleConfig, ExampleModel, ExampleProvider
from typer.testing import CliRunner

from gevanni import APIError, GeminiConfig, GevanniError, Job, JobValidationError, Session
from gevanni.cli import create_app
from gevanni.providers import ProviderRegistry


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
            200,
            json={
                "state": "ready",
                "images": [{"data": base64.b64encode(b"PNG").decode()}],
            },
        )

    async def exercise():
        async with Session(
            ExampleProvider, config=config, transport=httpx.MockTransport(respond)
        ) as session:
            result = await session.run(
                Job(app_id=ExampleModel.app_id, parameters={"prompt": "Draw"})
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
                await session.run(Job(app_id=ExampleModel.app_id, parameters={"prompt": "Draw"}))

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
                await session.run(Job(app_id=ExampleModel.app_id, parameters={"prompt": "Draw"}))
            assert caught.value.status_code == 400
            assert caught.value.code == "bad-[REDACTED]"
            assert caught.value.message == "[REDACTED]"

    asyncio.run(exercise())


@pytest.mark.req("SP-GEVANNI-24")
@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.req("SP-GEVANNI-46")
def test_one_provider_registration_adds_cli_generation_recovery_and_storage(tmp_path, monkeypatch):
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
    app = create_app(registry=registry, transport=transport)
    path = tmp_path / "job.json"
    path.write_text(
        json.dumps(
            {
                "app_id": "example-image",
                "parameters": {"prompt": "Draw"},
                "output_dir": "output",
                "slug": "example",
            }
        )
    )
    runner = CliRunner()
    valid = runner.invoke(app, ["example", "validate", "-c", str(path)])
    assert valid.exit_code == 0, valid.output
    assert requests == []
    for operation in ("run", "fetch"):
        arguments = ["example", operation, "-c", str(path)]
        if operation == "fetch":
            arguments += ["--request-id", "example-1"]
        outcome = runner.invoke(app, arguments)
        assert outcome.exit_code == 0, outcome.output
        payload = json.loads(outcome.stdout)
        assert (payload["request_id"], payload["status"]) == ("example-1", "completed")
        saved = Path(payload["takes"][0]["batches"][0]["file_path"])
        assert saved.read_bytes() == b"downloaded PNG"
    cancelled = runner.invoke(app, ["example", "cancel", "--request-id", "example-1"])
    assert cancelled.exit_code == 0, cancelled.output
    assert json.loads(cancelled.stdout) == {
        "request_id": "example-1",
        "status": "cancelled",
    }
    assert len(list((tmp_path / "output").glob("v*/*.png"))) == 2


@pytest.mark.req("SP-GEVANNI-23")
@pytest.mark.req("SP-GEVANNI-26")
def test_provider_adds_its_own_command_and_receives_the_cli_transport(monkeypatch):
    """A provider's extra command is available beside common commands and uses its transport."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "environment-key")
    monkeypatch.setenv("EXAMPLE_BASE_URL", "https://example.test/")
    registry = ProviderRegistry()
    registry.register(ExampleProvider)
    requests = []

    def respond(request):
        requests.append(request)
        assert request.url.path == "/upload"
        assert request.headers["X-Example-Key"] == "environment-key"
        assert json.loads(request.content) == {"name": "input.png"}
        return httpx.Response(200, json={"url": "https://cdn.test/uploaded.png"})

    app = create_app(registry=registry, transport=httpx.MockTransport(respond))
    outcome = CliRunner().invoke(app, ["example", "upload", "input.png"])
    assert outcome.exit_code == 0, outcome.output
    assert outcome.stdout.strip() == "https://cdn.test/uploaded.png"
    assert len(requests) == 1


@pytest.mark.req("SP-GEVANNI-23")
@pytest.mark.parametrize("name", ["run", "fetch", "cancel", "validate"])
def test_provider_cannot_replace_a_common_cli_command(name):
    """A conflicting provider command is rejected while constructing the CLI."""

    class ConflictingProvider(ExampleProvider):
        @classmethod
        def configure_cli(cls, commands, *, transport):
            @commands.command(name=name)
            def replacement():
                pass

    registry = ProviderRegistry()
    registry.register(ConflictingProvider)
    with pytest.raises(ValueError, match=name):
        create_app(registry=registry)


@pytest.mark.req("SP-GEVANNI-23")
@pytest.mark.parametrize("named", [False, True])
def test_provider_cannot_replace_common_commands_through_a_command_group(named):
    """Provider command groups cannot replace common commands by naming or merging a group."""
    import typer

    class ConflictingProvider(ExampleProvider):
        @classmethod
        def configure_cli(cls, commands, *, transport):
            extra = typer.Typer(name="run" if named else None)

            @extra.command(name="run")
            def replacement():
                pass

            commands.add_typer(extra)

    registry = ProviderRegistry()
    registry.register(ConflictingProvider)
    with pytest.raises(ValueError, match="run"):
        create_app(registry=registry)
