"""CLI integration tests for fal other."""

import json

import httpx
import pytest
from test_fal_other import CASES, ENDPOINTS, INVALID_REQUESTS
from typer.testing import CliRunner


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(("app_id", "case"), ENDPOINTS, ids=[app for app, _ in ENDPOINTS])
def test_cli_validates_all_migrated_endpoints_without_credentials(
    tmp_path, monkeypatch, app_id, case, create_cli
):
    """CLI commands validate locally and reject unrecognized options before sending."""
    monkeypatch.delenv("FAL_KEY", raising=False)

    def unexpected_request(request):
        pytest.fail(f"Local validation sent {request.method} {request.url}")

    transport = httpx.MockTransport(unexpected_request)
    path = tmp_path / "job.json"
    app = create_cli(transport=transport)
    for extra, exit_code in [({}, 0), ({"unexpected": True}, 1)]:
        parameters = {**case["parameters"], **extra}
        with path.open("w", encoding="utf-8") as file:
            json.dump({"app_id": app_id, "parameters": parameters}, file, indent=2)
        result = CliRunner().invoke(app, ["fal", "validate", "-c", str(path)])
        assert result.exit_code == exit_code, result.output
        if extra:
            assert "unexpected" in result.output


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("app_id", "changes", "needle"),
    INVALID_REQUESTS,
)
def test_cli_reports_invalid_combinations_and_nested_values(
    tmp_path, app_id, changes, needle, create_cli
):
    """CLI diagnostics explain which constraint the job violates."""
    parameters = {**CASES[app_id]["parameters"], **changes}
    path = tmp_path / "invalid.json"
    with path.open("w", encoding="utf-8") as file:
        json.dump({"app_id": app_id, "parameters": parameters}, file, indent=2)
    result = CliRunner().invoke(create_cli(), ["fal", "validate", "-c", str(path)])
    assert result.exit_code == 1, result.output
    assert needle in result.output
