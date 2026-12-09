"""CLI usage guidance and local provider/model discovery."""

import json
from importlib.metadata import version

import httpx
import pytest
from provider_example import ExampleModel, ExampleProvider
from typer.testing import CliRunner

from gevanni.cli import create_app
from gevanni.core import ProviderRegistry, default_registry


def help_text(*arguments):
    result = CliRunner().invoke(create_app(), [*arguments, "--help"], terminal_width=240)
    assert result.exit_code == 0, result.output
    return " ".join(result.stdout.split())


@pytest.mark.req("SP-GEVANNI-23")
@pytest.mark.req("SP-GEVANNI-100")
def test_main_help_explains_workflow_and_common_recovery_steps():
    """Users can start the service, choose its URL, and recover from setup failures."""
    output = help_text()
    for element in (
        "REST",
        "gev serve",
        "127.0.0.1:8716",
        "GEVANNI_SERVER_URL",
        "--server",
        "Examples:",
        "Related:",
        "Windows",
        "terminal",
        "certificate",
        "--system-certs",
        "gevanni[server,media]",
        "environment",
        "--root",
        "~/.gevanni",
    ):
        assert element in output
    for provider in default_registry().all():
        assert provider.name in output


@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-23")
@pytest.mark.parametrize(
    "provider,settings",
    [
        ("gemini", ["GEMINI_API_KEY", "GOOGLE_GEMINI_BASE_URL"]),
        ("vertex-ai", ["ADC", "GOOGLE_VERTEX_BASE_URL"]),
        ("fal", ["FAL_KEY", "FAL_QUEUE_RUN_HOST", "FAL_RUN_HOST"]),
        ("topaz", ["TOPAZ_API_KEY", "TOPAZ_BASE_URL", "/express", "estimate"]),
        ("openai", ["OPENAI_API_KEY", "OPENAI_BASE_URL", "/edit"]),
        ("litellm", ["LITELLM_API_KEY", "LITELLM_BASE_URL", "/edit"]),
    ],
)
def test_provider_help_explains_service_environment_and_model_discovery(provider, settings):
    """Each provider names the service's settings and directs users to its model catalog."""
    output = help_text(provider)
    for element in [*settings, "service", f"gev {provider} models", "Examples:", "Related:"]:
        assert element in output


@pytest.mark.req("SP-GEVANNI-23")
@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.parametrize(
    "arguments,elements",
    [
        (["litellm", "run"], ["JSON", "iterations", "default", "1", "8", "Ctrl-C", "retry"]),
        (["gemini", "fetch"], ["--job-id", "service", "request_id"]),
        (["gemini", "cancel"], ["--job-id", "completed"]),
        (["gemini", "retry"], ["unfinished", "new", "--job-id"]),
        (["gemini", "export"], ["--directory", "server", "root"]),
        (["gemini", "download"], ["--task", "--artifact", "--output", "1", "local"]),
        (["gemini", "validate"], ["--config", "JSON", "credentials", "root"]),
        (["gemini", "models"], ["app_id", "offline"]),
        (["fal", "upload"], ["FILES", "local", "TSV"]),
        (["topaz", "estimate"], ["--config", "express", "credits"]),
        (["topaz", "credits"], ["account", "service"]),
        pytest.param(
            ["serve"],
            ["--port", "8716", "127.0.0.1", "~/.gevanni", "store", "8", "--open"],
            marks=[pytest.mark.req("SP-GEVANNI-72"), pytest.mark.req("SP-GEVANNI-143")],
        ),
    ],
)
def test_command_help_provides_examples_related_commands_and_option_meanings(arguments, elements):
    """Each operation explains its inputs, defaults, output location and next useful command."""
    output = help_text(*arguments)
    for element in [*elements, "Examples:", "Related:"]:
        assert element in output


@pytest.mark.req("SP-GEVANNI-23")
@pytest.mark.req("SP-GEVANNI-122")
def test_help_and_model_catalog_work_offline_and_follow_registered_names(monkeypatch):
    """Help and catalog use registered names without contacting services or providers."""

    def no_network(*args, **kwargs):
        pytest.fail("Local help and model discovery must not open an HTTP client")

    monkeypatch.setattr(httpx, "AsyncClient", no_network)
    monkeypatch.setattr(httpx, "Client", no_network)

    class CatalogProvider(ExampleProvider):
        name = "catalog"
        models = {"newly-registered-model": ExampleModel}

    registry = ProviderRegistry()
    registry.register(CatalogProvider)
    app = create_app(registry=registry)
    runner = CliRunner()
    for arguments in (["--help"], ["catalog", "--help"], ["catalog", "run", "--help"]):
        result = runner.invoke(app, arguments)
        assert result.exit_code == 0, result.output
    result = runner.invoke(app, ["catalog", "models"])
    assert result.exit_code == 0, result.output
    assert result.stdout.splitlines() == ["newly-registered-model"]


@pytest.mark.req("SP-GEVANNI-23")
def test_version_reports_installed_distribution_version_without_a_service():
    """The CLI identifies the installed gevanni version and exits successfully."""
    result = CliRunner().invoke(create_app(), ["--version"])
    assert result.exit_code == 0, result.output
    assert result.stdout.strip() == f"gevanni {version('gevanni')}"


@pytest.mark.req("SP-GEVANNI-100")
def test_help_json_examples_validate_through_the_service_without_provider_access(cli_service):
    """The advertised minimal and matrix JSON jobs can be validated as written."""
    output = CliRunner().invoke(create_app(), ["--help"], terminal_width=80).stdout
    examples = []
    for start, char in enumerate(output):
        if char != "{":
            continue
        try:
            value, _ = json.JSONDecoder().raw_decode(output[start:])
        except ValueError:
            continue
        if isinstance(value, dict) and "app_id" in value:
            examples.append(value)
    assert any(set(job) == {"app_id", "parameters"} for job in examples)
    assert any("iterations" in job and "matrix_axes" in job for job in examples)
    service = cli_service(
        transport=httpx.MockTransport(lambda request: pytest.fail("Provider called"))
    )
    for job in examples:
        response = service.client.post("/api/providers/gemini/jobs/validate", json=job)
        assert response.status_code == 200, response.text
