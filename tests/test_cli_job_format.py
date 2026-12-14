import json

import pytest
from test_cli import cli_app
from typer.testing import CliRunner


@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.parametrize("extension", ["yaml", "yml"])
def test_run_requires_json_extension_before_contacting_service(tmp_path, extension):
    """A legacy job filename still asks for JSON before contacting the service."""
    path = tmp_path / f"job.{extension}"
    path.write_text(json.dumps({"app_id": "example", "parameters": {}}), encoding="utf-8")
    result = CliRunner().invoke(
        cli_app(),
        [
            "gemini",
            "run",
            "-c",
            str(path),
            "--server",
            "http://127.0.0.1:1",
        ],
    )
    assert result.exit_code == 1
    assert "JSON" in result.stderr and ".json" in result.stderr


@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-38")
@pytest.mark.parametrize("suffix", [".yaml", ".yml"])
@pytest.mark.parametrize("content", [b"{}", b"\xff"])
def test_validate_legacy_job_requests_json_before_reading(tmp_path, suffix, content):
    """Validation explains which file format to use even when the file cannot be decoded."""
    path = tmp_path / f"job{suffix}"
    path.write_bytes(content)
    result = CliRunner().invoke(
        cli_app(), ["gemini", "validate", "-c", str(path), "--server", "https://test.example"]
    )
    assert result.exit_code == 1
    assert "Use a JSON job file" in result.stderr
