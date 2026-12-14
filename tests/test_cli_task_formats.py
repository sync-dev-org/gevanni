"""CLI delivery of provider formats missing a MIME type."""

import json

import httpx
import pytest
from test_cli import cli_app
from typer.testing import CliRunner


@pytest.mark.req("SP-GEVANNI-51")
@pytest.mark.req("SP-GEVANNI-66")
@pytest.mark.req("SP-GEVANNI-70")
def test_cli_uses_provider_extension_for_missing_mime_through_download(
    tmp_path, cli_service, monkeypatch, write_job
):
    """CLI output identifies the provider format and its artifact can be downloaded unchanged."""
    monkeypatch.setenv("FAL_KEY", "synthetic-key")

    def respond(request):
        if request.method == "POST":
            return httpx.Response(200, json={"request_id": "accepted", "status": "COMPLETED"})
        if request.url.host == "cdn.test":
            return httpx.Response(200, content=b"generation 1 image 1")
        return httpx.Response(200, json={"mesh": {"url": "https://cdn.test/output.glb"}})

    running = cli_service(transport=httpx.MockTransport(respond))
    config = write_job("alibaba/qwen-image-3/text-to-image", {"prompt": "Bird"})
    cli = cli_app()
    output = tmp_path / "generated"
    result = CliRunner().invoke(
        cli, ["fal", "run", "-c", str(config), "--server", running.url, "--out", str(output)]
    )
    assert result.exit_code == 0, result.output
    body = json.loads(result.stdout)
    artifact = body["tasks"][0]["artifacts"][0]
    assert artifact["mime_type"] is None
    assert artifact["filename"].endswith(".glb")
    assert (output / body["id"] / "1-1.glb").read_bytes() == b"generation 1 image 1"
    destination = tmp_path / artifact["filename"]
    downloaded = CliRunner().invoke(
        cli,
        [
            "fal",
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
