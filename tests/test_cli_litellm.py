"""CLI integration tests for litellm."""

import json

import httpx
import pytest
from test_litellm import KEY, respond_to_generation
from test_litellm import litellm_environment as litellm_environment
from typer.testing import CliRunner


@pytest.mark.req("SP-GEVANNI-23")
@pytest.mark.req("SP-GEVANNI-152")
def test_litellm_cli_runs_through_the_default_registry(write_job, raw_response, create_cli):
    """The registered litellm subcommand validates and generates a saved image through the CLI."""
    requests = []
    respond = respond_to_generation(raw_response)

    def record(request):
        requests.append(request)
        return respond(request)

    path = write_job("gemini-nano-banana-2.1", {"prompt": "A robot"})
    app = create_cli(transport=httpx.MockTransport(record))
    cli = CliRunner()
    discovered = cli.invoke(app, ["providers"])
    assert discovered.exit_code == 0, discovered.output
    assert "litellm" in discovered.stdout.splitlines()
    valid = cli.invoke(app, ["litellm", "validate", "--config", str(path)])
    assert valid.exit_code == 0, valid.output
    assert requests == []
    result = cli.invoke(app, ["litellm", "run", "--config", str(path)])
    assert result.exit_code == 0, result.output
    assert [str(r.url) for r in requests] == ["https://litellm.test/v1/images/generations"]
    assert json.loads(result.stdout)["tasks"][0]["artifacts"][0]["mime_type"] == "image/png"
    assert KEY not in result.output
