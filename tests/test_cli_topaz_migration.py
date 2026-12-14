"""CLI integration tests for topaz migration."""

import json

import httpx
import pytest
from server_fixtures import upload_input
from test_topaz_migration import MODELS, parameters_for
from typer.testing import CliRunner


@pytest.mark.req("SP-GEVANNI-61")
@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.parametrize("app_id", MODELS)
def test_cli_validates_migrated_models_offline(app_id, tmp_path, monkeypatch, create_cli):
    """CLI validation accepts each Topaz model and rejects an invalid range without a key."""
    monkeypatch.delenv("TOPAZ_API_KEY", raising=False)

    def unexpected_request(request):
        pytest.fail(f"Validation called the provider: {request.method} {request.url}")

    app = create_cli(transport=httpx.MockTransport(unexpected_request))
    parameters = parameters_for(app_id)
    if "source_path" in parameters:
        source = tmp_path / parameters["source_path"]
        source.write_bytes(b"video")
        parameters["source_path"] = upload_input(create_cli.service().client, source)
    path = tmp_path / "job.json"
    job_data = {"app_id": app_id, "parameters": parameters}
    path.write_text(json.dumps(job_data, indent=2), encoding="utf-8")
    result = CliRunner().invoke(app, ["topaz", "validate", "-c", str(path)])
    assert result.exit_code == 0, result.output
    assert app_id in result.output
    field = "creativity" if MODELS[app_id]["family"] == "image" else "output_width"
    parameters[field] = 0
    path.write_text(json.dumps(job_data, indent=2), encoding="utf-8")
    result = CliRunner().invoke(app, ["topaz", "validate", "-c", str(path)])
    assert result.exit_code != 0
    assert field in result.output
