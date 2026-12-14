"""CLI integration tests for fal google openai xai execution."""

import json

import httpx
import pytest
from test_fal_google_openai_xai_execution import ENDPOINTS
from typer.testing import CliRunner


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(("app_id", "parameters"), [(app, params) for app, params, _ in ENDPOINTS])
def test_migrated_endpoints_validate_locally_and_reject_unknown_fields(
    tmp_path, monkeypatch, app_id, parameters, create_cli
):
    """CLI validation identifies each endpoint and reports the unknown field."""
    monkeypatch.delenv("FAL_KEY", raising=False)

    def unexpected_request(request):
        pytest.fail(f"Local validation sent {request.method} {request.url}")

    path = tmp_path / "job.json"
    app = create_cli(transport=httpx.MockTransport(unexpected_request))
    for extra, code in [({}, 0), ({"unknown_parameter": True}, 1)]:
        with path.open("w", encoding="utf-8") as stream:
            json.dump({"app_id": app_id, "parameters": {**parameters, **extra}}, stream, indent=2)
        result = CliRunner().invoke(app, ["fal", "validate", "-c", str(path)])
        assert result.exit_code == code, result.output
        assert ("unknown_parameter" if code else app_id) in result.output
