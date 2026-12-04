import json

import pytest
from typer.testing import CliRunner

from gevanni.cli import create_app


@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.parametrize("extension", ["yaml", "yml"])
def test_run_requires_json_extension_before_contacting_service(tmp_path, extension):
    """A legacy job filename still asks for JSON before contacting the service."""
    path = tmp_path / f"job.{extension}"
    path.write_text(json.dumps({"app_id": "example", "parameters": {}}), encoding="utf-8")
    result = CliRunner().invoke(
        create_app(),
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
