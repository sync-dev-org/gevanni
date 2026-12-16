"""Users remove one job at a time through the CLI's REST client."""

import time

import httpx
import pytest
from test_cli import cli_app
from typer.testing import CliRunner

from gevanni.core import default_registry


def wait_until_finished(service, identifier):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        record = service.client.get(f"/api/jobs/{identifier}").json()
        if record["status"] != "running":
            assert record["status"] == "completed", record
            return
        time.sleep(0.01)
    raise AssertionError("Service did not finish the job")


@pytest.mark.req("SP-GEVANNI-159")
@pytest.mark.req("SP-GEVANNI-174")
@pytest.mark.parametrize("provider", [provider.name for provider in default_registry().all()])
def test_delete_help_explains_scope_and_recovery_for_each_provider(provider):
    """Help explains job history, preserved files, and how to handle busy jobs."""
    result = CliRunner().invoke(cli_app(), [provider, "delete", "--help"], terminal_width=240)
    assert result.exit_code == 0, result.output
    output = " ".join(result.stdout.split()).lower()
    for element in (
        "--job-id",
        "--server",
        "one job",
        "standard server has no job history to delete",
        "store",
        "files",
        "preserved",
        "Examples:",
        "Related:",
        f"gev {provider} delete --job-id JOB_ID",
        f"gev {provider} cancel",
        f"gev {provider} fetch",
        "wait",
        "finish",
    ):
        assert element.lower() in output


@pytest.mark.req("SP-GEVANNI-159")
@pytest.mark.parametrize(
    "arguments,exit_code,reason",
    [([], 2, "--job-id"), (["--job-id", ""], 1, "empty"), (["--job-id", "one", "two"], 2, "two")],
)
def test_delete_requires_one_nonempty_job_id_without_contacting_service(
    arguments, exit_code, reason, monkeypatch
):
    """Missing, empty, or extra job IDs fail before opening a service connection."""

    def no_network(**kwargs):
        pytest.fail("Invalid job IDs must not open an HTTP client")

    monkeypatch.setattr(httpx, "AsyncClient", no_network)
    result = CliRunner().invoke(cli_app(), ["gemini", "delete", *arguments])
    assert result.exit_code == exit_code, result.output
    assert reason in result.output.lower()


@pytest.mark.req("SP-GEVANNI-159")
@pytest.mark.req("SP-GEVANNI-174")
@pytest.mark.req("SP-GEVANNI-64")
def test_gev_delete_on_standard_server_preserves_the_job_and_artifacts(
    cli_service, monkeypatch, raw_response
):
    """The command reports that the standard server has no job history to delete."""
    import httpx

    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-service-key")
    service = cli_service(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json=raw_response("image_create"))
        )
    )
    accepted = service.client.post(
        "/api/providers/gemini/jobs",
        json={"app_id": "gemini-nano-banana-2.1", "parameters": {"prompt": "Bird"}},
    ).json()
    status_url = accepted["status_url"]
    assert service.client.get(f"{status_url}/events").status_code == 200
    state = service.client.get(status_url).json()
    artifact = state["tasks"][0]["artifacts"][0]["url"]

    result = CliRunner().invoke(
        cli_app(), ["gemini", "delete", "--job-id", accepted["id"], "--server", service.url]
    )
    assert result.exit_code == 0, result.output
    assert accepted["id"] in result.stdout
    assert "no job history" in result.stdout.lower()
    assert "Job deleted:" not in result.stdout
    models = CliRunner().invoke(cli_app(), ["gemini", "models", "--server", service.url])
    assert models.exit_code == 0, models.output
    assert "gemini-nano-banana-2.1" in models.stdout.splitlines()
    assert service.client.delete(status_url).json() == {"deleted": False}
    assert service.client.get(status_url).json() == state
    assert service.client.get(artifact).content == b"generated image"
    assert service.client.delete("/api/jobs/unknown").status_code == 404
