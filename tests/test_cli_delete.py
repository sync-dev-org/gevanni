"""Users remove one job at a time through the CLI's REST client."""

import asyncio
import threading
import time

import httpx
import pytest
from typer.testing import CliRunner

from gevanni.cli import create_app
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
@pytest.mark.req("SP-GEVANNI-86")
@pytest.mark.req("SP-GEVANNI-100")
def test_delete_removes_only_the_selected_job_from_service_history(
    cli_service, raw_response, monkeypatch
):
    """Deleting one job reports its ID and removes it from REST history and retrieval."""
    monkeypatch.setenv("GEMINI_API_KEY", "service-only-synthetic-key")
    service = cli_service(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json=raw_response("image_create"))
        )
    )
    identifiers = []
    for prompt in ("Bird", "Robot"):
        response = service.client.post(
            "/api/providers/gemini/jobs",
            json={"app_id": "gemini-nano-banana-2.1", "parameters": {"prompt": prompt}},
        )
        response.raise_for_status()
        identifiers.append(response.json()["id"])
    for identifier in identifiers:
        wait_until_finished(service, identifier)

    result = CliRunner().invoke(
        create_app(),
        ["gemini", "delete", "--job-id", identifiers[0], "--server", service.url],
    )

    assert result.exit_code == 0, result.output
    assert identifiers[0] in result.stdout
    assert "deleted" in result.stdout.lower()
    history = service.client.get("/api/jobs").json()["jobs"]
    assert [job["id"] for job in history] == [identifiers[1]]
    assert service.client.get(f"/api/jobs/{identifiers[0]}").status_code == 404


@pytest.mark.req("SP-GEVANNI-159")
def test_delete_running_job_reports_reason_and_recovery(cli_service, raw_response, monkeypatch):
    """A busy job remains in history and users see cancellation and completion alternatives."""
    monkeypatch.setenv("GEMINI_API_KEY", "service-only-synthetic-key")
    started = threading.Event()
    release = threading.Event()

    async def respond(request):
        started.set()
        while not release.is_set():
            await asyncio.sleep(0.01)
        return httpx.Response(200, json=raw_response("image_create"))

    service = cli_service(transport=httpx.MockTransport(respond))
    response = service.client.post(
        "/api/providers/gemini/jobs",
        json={"app_id": "gemini-nano-banana-2.1", "parameters": {"prompt": "Bird"}},
    )
    response.raise_for_status()
    identifier = response.json()["id"]
    try:
        assert started.wait(timeout=15), "Service did not start processing"
        result = CliRunner().invoke(
            create_app(),
            ["gemini", "delete", "--job-id", identifier, "--server", service.url],
        )
        assert result.exit_code == 1, result.output
        assert "409" in result.stderr
        assert "running" in result.stderr.lower() or "processing" in result.stderr.lower()
        assert f"gev gemini cancel --job-id {identifier}" in result.stderr
        assert f"--server {service.url}" in result.stderr
        assert "wait" in result.stderr.lower()
        assert "finish" in result.stderr.lower()
        history = service.client.get("/api/jobs").json()["jobs"]
        assert [job["id"] for job in history] == [identifier]
    finally:
        release.set()


@pytest.mark.req("SP-GEVANNI-159")
def test_delete_missing_job_reports_not_found(cli_service):
    """Deleting an unknown acceptance ID fails with the service's not-found reason."""
    service = cli_service(
        transport=httpx.MockTransport(lambda request: pytest.fail("Provider called"))
    )
    result = CliRunner().invoke(
        create_app(),
        ["gemini", "delete", "--job-id", "missing-job", "--server", service.url],
    )
    assert result.exit_code == 1, result.output
    assert "404" in result.stderr
    assert "not found" in result.stderr.lower()


@pytest.mark.req("SP-GEVANNI-159")
@pytest.mark.parametrize("provider", [provider.name for provider in default_registry().all()])
def test_delete_help_explains_scope_and_recovery_for_each_provider(provider):
    """Every provider explains one-job deletion, preserved files, and how to handle busy jobs."""
    result = CliRunner().invoke(create_app(), [provider, "delete", "--help"], terminal_width=240)
    assert result.exit_code == 0, result.output
    output = " ".join(result.stdout.split()).lower()
    for element in (
        "--job-id",
        "--server",
        "one job",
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
    result = CliRunner().invoke(create_app(), ["gemini", "delete", *arguments])
    assert result.exit_code == exit_code, result.output
    assert reason in result.output.lower()
