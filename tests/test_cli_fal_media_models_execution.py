"""CLI integration tests for fal media models execution."""

import json

import httpx
import pytest
from test_fal_media_models_execution import CASES
from typer.testing import CliRunner


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", CASES)
def test_cli_validates_endpoints_without_credentials(tmp_path, monkeypatch, app_id, create_cli):
    """Service validation rejects unsupported fields before provider HTTP for every endpoint."""
    monkeypatch.delenv("FAL_KEY", raising=False)

    def unexpected(request):
        pytest.fail(f"Validation sent {request.method} {request.url}")

    transport = httpx.MockTransport(unexpected)
    parameters = dict(CASES[app_id]["parameters"])
    path = tmp_path / "job.json"
    app = create_cli(transport=transport)
    for invalid in (False, True):
        if invalid:
            parameters["unsupported_option"] = True
        with path.open("w", encoding="utf-8") as stream:
            json.dump({"app_id": app_id, "parameters": parameters}, stream, indent=2)
        result = CliRunner().invoke(app, ["fal", "validate", "-c", str(path)])
        assert result.exit_code == int(invalid), result.output
        if invalid:
            assert "unsupported_option" in result.output
