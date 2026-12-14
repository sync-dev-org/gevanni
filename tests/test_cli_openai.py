"""CLI integration tests for openai."""

import json

import httpx
import pytest
from test_openai import MODELS, response
from test_openai import openai_environment as openai_environment
from typer.testing import CliRunner


@pytest.mark.req("SP-GEVANNI-23")
@pytest.mark.req("SP-GEVANNI-77")
def test_openai_cli_runs_through_the_default_registry(write_job, tmp_path, create_cli):
    """The registered openai subcommand validates and generates a saved answer through the CLI."""
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json=response())

    path = write_job(MODELS[0], {"input": "Question"})
    app = create_cli(transport=httpx.MockTransport(respond))
    cli = CliRunner()
    discovered = cli.invoke(app, ["providers"])
    assert discovered.exit_code == 0, discovered.output
    assert "openai" in discovered.stdout.splitlines()
    valid = cli.invoke(app, ["openai", "validate", "--config", str(path)])
    assert valid.exit_code == 0, valid.output
    assert requests == []
    result = cli.invoke(app, ["openai", "run", "--config", str(path)])
    assert result.exit_code == 0, result.output
    assert len(requests) == 1
    artifact = json.loads(result.stdout)["tasks"][0]["artifacts"][0]
    delivered = create_cli.service().client.get(artifact["url"])
    assert delivered.json() == response()
    assert artifact["mime_type"] == "application/json"
    assert "openai-test-secret" not in result.output
