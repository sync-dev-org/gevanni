"""CLI integration tests for fal."""

from pathlib import Path

import httpx
import pytest
from test_fal import assert_upload_failures, failing_upload
from typer.testing import CliRunner


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.req("SP-GEVANNI-52")
@pytest.mark.req("SP-GEVANNI-53")
def test_cli_reports_the_fallback_upload_failure(tmp_path, monkeypatch, create_cli):
    """The CLI displays the fallback error without copying either authorization value."""
    path, requests, transport = failing_upload(tmp_path)
    monkeypatch.setenv("FAL_KEY", "test-key")
    outcome = CliRunner().invoke(create_cli(transport=transport), ["fal", "upload", str(path)])
    assert outcome.exit_code == 1
    assert outcome.stdout == ""
    assert_upload_failures(outcome.stderr, requests)


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-52")
def test_multipart_failure_does_not_copy_authentication_into_cli_output(
    tmp_path, monkeypatch, create_cli
):
    """The CLI displays a multipart failure without copying credentials from headers."""
    monkeypatch.setenv("FAL_KEY", "test-key")
    path = tmp_path / "large.bin"
    with path.open("wb") as file:
        file.truncate(100 * 1024 * 1024 + 1)
    requests = []

    def respond(request):
        requests.append(request)
        if request.url.path == "/storage/auth/token":
            return httpx.Response(
                200,
                json={
                    "token": "synthetic-cdn-token",
                    "token_type": "Bearer",
                    "base_url": "https://multipart.test",
                    "expires_at": "9999-01-01T00:00:00+00:00",
                },
            )
        assert str(request.url) == "https://multipart.test/files/upload/multipart"
        assert request.headers["Authorization"] == "Bearer synthetic-cdn-token"
        return httpx.Response(503, json={"detail": "Upload unavailable"})

    outcome = CliRunner().invoke(
        create_cli(transport=httpx.MockTransport(respond)), ["fal", "upload", str(path)]
    )
    assert outcome.exit_code == 1
    assert outcome.stdout == ""
    assert "Upload unavailable" in outcome.stderr
    assert "test-key" not in outcome.stderr
    assert "synthetic-cdn-token" not in outcome.stderr
    assert len(requests) == 2


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-23")
@pytest.mark.req("SP-GEVANNI-26")
def test_upload_cli_continues_after_a_failed_file_and_prints_successful_tsv(
    tmp_path, monkeypatch, create_cli
):
    """Upload returns URLs for successful files while reporting individual failures and exit 1."""
    monkeypatch.setenv("FAL_KEY", "test-key")
    good = tmp_path / "sample.png"
    good.write_bytes(b"PNG")
    missing = tmp_path / "missing.png"
    requests = []

    def respond(request):
        requests.append(request)
        if request.url.path == "/storage/auth/token":
            assert request.headers["Authorization"] == "Key test-key"
            return httpx.Response(
                200,
                json={
                    "token": "cdn-token",
                    "token_type": "Bearer",
                    "base_url": "https://multipart.test",
                    "expires_at": "9999-01-01T00:00:00+00:00",
                },
            )
        assert str(request.url) == "https://v3.fal.media/files/upload"
        assert request.method == "POST"
        assert request.headers["Authorization"] == "Bearer cdn-token"
        assert request.headers["Content-Type"] == "image/png"
        assert request.headers["X-Fal-File-Name"] == good.name
        assert request.content == b"PNG"
        return httpx.Response(200, json={"access_url": "https://cdn.test/a.png"})

    result = CliRunner().invoke(
        create_cli(transport=httpx.MockTransport(respond)),
        ["fal", "upload", str(missing), str(good)],
    )
    assert result.exit_code == 1, result.output
    assert result.stdout == f"{good}\thttps://cdn.test/a.png\n"
    assert str(missing) in result.stderr
    assert "test-key" not in result.output
    assert len(requests) == 2


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-2")
@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-23")
@pytest.mark.parametrize("name", ["qwen-text", "qwen-edit", "kling-video"])
def test_example_jobs_validate_without_credentials_or_network(monkeypatch, name, create_cli):
    """The service validates the image and video examples without loading a provider API key."""
    monkeypatch.delenv("FAL_KEY", raising=False)

    def respond(request):
        raise AssertionError("Validation must not access the API")

    path = Path(__file__).parent / "fixtures" / "fal" / f"{name}.json"
    result = CliRunner().invoke(
        create_cli(transport=httpx.MockTransport(respond)), ["fal", "validate", "-c", str(path)]
    )
    assert result.exit_code == 0, result.output
    assert "valid:" in result.stdout
