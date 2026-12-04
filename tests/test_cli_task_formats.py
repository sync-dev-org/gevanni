"""CLI delivery of provider formats missing a MIME type."""

import json

import httpx
import pytest
from test_task_format_boundaries import format_provider
from test_task_queue import job, response
from typer.testing import CliRunner

from gevanni.cli import create_app
from gevanni.core import ProviderRegistry


@pytest.mark.req("SP-GEVANNI-51")
@pytest.mark.req("SP-GEVANNI-66")
@pytest.mark.req("SP-GEVANNI-70")
def test_cli_uses_provider_extension_for_missing_mime_through_download(
    tmp_path, cli_service, monkeypatch
):
    """CLI output identifies the provider format and its artifact can be downloaded unchanged."""
    monkeypatch.setenv("EXAMPLE_API_KEY", "synthetic-key")
    registry = ProviderRegistry()
    registry.register(format_provider(None, "glb"))
    running = cli_service(
        registry=registry, transport=httpx.MockTransport(lambda r: response(count=1))
    )
    config = tmp_path / "job.json"
    config.write_text(json.dumps(job()), encoding="utf-8")
    cli = create_app(registry=registry)
    result = CliRunner().invoke(cli, ["example", "run", "-c", str(config), "--server", running.url])
    assert result.exit_code == 0, result.output
    body = json.loads(result.stdout)
    artifact = body["tasks"][0]["artifacts"][0]
    assert artifact["filename"].endswith(".glb")
    destination = tmp_path / artifact["filename"]
    downloaded = CliRunner().invoke(
        cli,
        [
            "example",
            "download",
            "--job-id",
            body["id"],
            "--task",
            "1",
            "--artifact",
            "1",
            "--output",
            str(destination),
            "--server",
            running.url,
        ],
    )
    assert downloaded.exit_code == 0, downloaded.output
    assert destination.suffix == ".glb"
    assert destination.read_bytes() == b"generation 1 image 1"
