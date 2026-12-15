import asyncio
import json

import httpx
import pytest
from typer.testing import CliRunner


@pytest.mark.req("SP-GEVANNI-3")
@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.req("SP-GEVANNI-24")
@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.parametrize("failure", ["unauthorized", "server", "connection", "api_error"])
def test_run_returns_accepted_id_when_polling_fails(write_job, monkeypatch, failure, create_cli):
    """A failed poll returns the accepted ID in stdout so the caller can fetch or cancel it."""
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
    assert result.stderr
    if failure == "api_error":
        assert f"Bad key {key}" in result.stderr
        assert "invalid_key" in result.stderr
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
