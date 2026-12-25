import asyncio
import base64
import hashlib
import json

import httpx
import pytest
from test_task_queue import TaskModel, TaskProvider
from typer.testing import CliRunner


@pytest.mark.req("SP-GEVANNI-3")
@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.req("SP-GEVANNI-24")
@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.parametrize("failure", ["unauthorized", "server", "connection", "api_error"])
def test_run_returns_accepted_id_when_polling_fails(write_job, monkeypatch, failure, create_cli):
    """A failed poll returns the accepted ID in stdout so the caller can fetch or cancel it.

    Stderr says that the failure followed acceptance and gives the provider's reason once.
    """
    key = "synthetic-key-must-remain-hidden"
    monkeypatch.setenv("GEMINI_API_KEY", key)
    requests = []

    def respond(request):
        requests.append(request)
        if request.method == "POST":
            return httpx.Response(
                200, json={"id": "known-background-id", "status": "in_progress", "steps": []}
            )
        if failure == "connection":
            raise httpx.ConnectError(f"connection failed with {key}", request=request)
        if failure == "api_error":
            return httpx.Response(
                401, json={"error": {"message": f"Bad key {key}", "code": "invalid_key"}}
            )
        return httpx.Response(401 if failure == "unauthorized" else 503, text=key)

    result = CliRunner().invoke(
        create_cli(transport=httpx.MockTransport(respond)),
        ["gemini", "run", "-c", str(write_job("gemini-omni-1.2-flash"))],
    )
    assert result.exit_code == 1
    assert (
        json.loads(result.stdout)["tasks"][0]["provider_result"]["request_id"]
        == "known-background-id"
    )
    assert json.loads(result.stdout)["tasks"][0]["provider_result"]["status"] == "in_progress"
    assert sum(request.method == "POST" for request in requests) == 1
    gets = [request for request in requests if request.method == "GET"]
    assert len(gets) == (1 if failure in {"unauthorized", "api_error"} else 3)
    assert all(request.url.path == "/v1beta/interactions/known-background-id" for request in gets)
    (line,) = [line for line in result.stderr.splitlines() if line.startswith("Task 1: ")]
    assert line.count("accepted interaction could not be processed") == 1, line
    assert line.count("API request failed") == 1, line
    if failure == "api_error":
        assert line.count(f"Bad key {key}") == 1, line
        assert line.count("invalid_key") == 1, line
    else:
        assert key not in result.stdout + result.stderr


@pytest.mark.req("SP-GEVANNI-3")
@pytest.mark.req("SP-GEVANNI-5")
def test_run_returns_accepted_id_when_polling_times_out(write_job, monkeypatch, create_cli):
    """A polling timeout returns the same recovery JSON as other polling failures."""
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    real_timeout = asyncio.timeout
    monkeypatch.setattr(asyncio, "timeout", lambda seconds: real_timeout(0))
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(
            200, json={"id": "known-background-id", "status": "in_progress", "steps": []}
        )

    result = CliRunner().invoke(
        create_cli(transport=httpx.MockTransport(respond)),
        ["gemini", "run", "-c", str(write_job("gemini-omni-1.2-flash"))],
    )
    assert result.exit_code == 1
    assert (
        json.loads(result.stdout)["tasks"][0]["provider_result"]["request_id"]
        == "known-background-id"
    )
    assert json.loads(result.stdout)["tasks"][0]["provider_result"]["status"] == "in_progress"
    assert "Timed out" in result.stderr
    assert [request.method for request in requests] == ["POST"]


@pytest.mark.req("SP-GEVANNI-188")
def test_retry_restores_a_lost_png_whose_saved_bytes_held_the_generation_record(
    write_job, monkeypatch, create_cli, tmp_path
):
    """A PNG recovered without its embedded record replaces the lost file and its checksum."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    png = (
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5E"
        "rkJggg=="
    )
    submitted = []

    def respond(request):
        if request.method == "POST":
            submitted.append(request)
        identifier = (
            f"request-{len(submitted)}"
            if request.method == "POST"
            else request.url.path.rsplit("/", 1)[1]
        )
        return httpx.Response(
            200, json={"id": identifier, "state": "ready", "images": [{"data": png}]}
        )

    app = create_cli(transport=httpx.MockTransport(respond), providers=(TaskProvider,))
    config = write_job(TaskModel.app_id, iterations=2)
    out = tmp_path / "saved"
    result = CliRunner().invoke(app, ["example", "run", "-c", str(config), "--out", str(out)])
    assert result.exit_code == 0, result.output
    (path,) = out.glob("*/job.json")
    lost, kept = path.with_name("1-1.png"), path.with_name("2-1.png")
    embedded = kept.read_bytes()
    assert lost.read_bytes() != base64.b64decode(png) != embedded
    record = json.loads(path.read_bytes())
    lost.unlink()

    result = CliRunner().invoke(app, ["example", "retry", "--job-record", str(path)])
    assert result.exit_code == 0, result.output
    assert lost.read_bytes() == base64.b64decode(png)
    assert kept.read_bytes() == embedded
    record["tasks"][0]["artifacts"][0]["sha256"] = hashlib.sha256(lost.read_bytes()).hexdigest()
    assert json.loads(path.read_bytes()) == record
    assert len(submitted) == 2
