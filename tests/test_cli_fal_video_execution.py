"""CLI integration tests for fal video execution."""

import json

import httpx
import pytest
from test_fal_video_execution import APP_IDS, parameters_for
from typer.testing import CliRunner


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", APP_IDS)
def test_video_families_validate_jobs_and_reject_unknown_fields_without_credentials(
    tmp_path, monkeypatch, app_id, create_cli
):
    """Each migrated endpoint accepts valid jobs and rejects unknown parameters locally."""
    monkeypatch.delenv("FAL_KEY", raising=False)

    def unexpected_request(request):
        pytest.fail(f"Validation sent {request.method} {request.url}")

    app = create_cli(transport=httpx.MockTransport(unexpected_request))
    parameters = parameters_for(app_id)
    path = tmp_path / "job.json"
    job = {"app_id": app_id, "parameters": parameters}
    for invalid in (False, True):
        job["parameters"] = {**parameters, **({"unknown_option": True} if invalid else {})}
        with path.open("w", encoding="utf-8") as stream:
            json.dump(job, stream, indent=2)
        result = CliRunner().invoke(app, ["fal", "validate", "-c", str(path)])
        assert result.exit_code == int(invalid), result.output
        if invalid:
            assert "unknown_option" in result.output
