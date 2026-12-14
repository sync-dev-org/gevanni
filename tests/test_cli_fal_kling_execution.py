"""CLI integration tests for fal kling execution."""

import json

import httpx
import pytest
from test_fal_kling_execution import APP_IDS, parameters_for
from typer.testing import CliRunner


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", APP_IDS)
def test_kling_endpoints_validate_locally_and_reject_unknown_parameters(
    tmp_path, monkeypatch, app_id, create_cli
):
    """Each Kling endpoint accepts its inputs and rejects unknown fields before authentication."""
    monkeypatch.delenv("FAL_KEY", raising=False)

    def unexpected_request(request):
        pytest.fail(f"Validation sent {request.method} {request.url}")

    app = create_cli(transport=httpx.MockTransport(unexpected_request))
    job = {"app_id": app_id, "parameters": parameters_for(app_id)}
    path = tmp_path / "job.json"
    for valid in (True, False):
        if not valid:
            job["parameters"]["unexpected_option"] = True
        with path.open("w", encoding="utf-8") as stream:
            json.dump(job, stream, indent=2)
        result = CliRunner().invoke(app, ["fal", "validate", "-c", str(path)])
        assert result.exit_code == (0 if valid else 1), result.output
        if not valid:
            assert "unexpected_option" in result.output
