"""CLI integration tests for fal bytedance execution."""

import json

import httpx
import pytest
from test_fal_bytedance_execution import APP_IDS, parameters_for
from typer.testing import CliRunner


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", APP_IDS)
def test_bytedance_jobs_validate_in_cli_without_credentials(
    app_id, tmp_path, monkeypatch, create_cli
):
    """The service validates every migrated endpoint and rejects unknown parameters."""
    monkeypatch.delenv("FAL_KEY", raising=False)
    parameters = parameters_for(app_id)

    def unexpected_request(request):
        pytest.fail(f"Validation sent {request.method} {request.url}")

    app = create_cli(transport=httpx.MockTransport(unexpected_request))
    path = tmp_path / "job.json"
    for extra, expected_code in [({}, 0), ({"unknown_parameter": True}, 1)]:
        with path.open("w", encoding="utf-8") as stream:
            json.dump({"app_id": app_id, "parameters": {**parameters, **extra}}, stream, indent=2)
        result = CliRunner().invoke(app, ["fal", "validate", "-c", str(path)])
        assert result.exit_code == expected_code, result.output
        if expected_code:
            assert "unknown_parameter" in result.output


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("prefix", ["fal-ai/", ""])
@pytest.mark.parametrize("return_urls", ["true", "false", "1", "0", True, False])
def test_seedream_lite_accepts_boolean_url_preference(prefix, return_urls, write_job, create_cli):
    """CLI validation accepts string and boolean URL preferences without generating images."""
    path = write_job(
        prefix + "bytedance/seedream/v5/lite/text-to-image",
        {"prompt": "A crane.", "return_byteplus_urls": return_urls},
    )
    transport = httpx.MockTransport(lambda request: pytest.fail("Validation sent a request"))
    result = CliRunner().invoke(
        create_cli(transport=transport), ["fal", "validate", "-c", str(path)]
    )
    assert result.exit_code == 0, result.output
