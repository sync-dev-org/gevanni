"""CLI integration tests for fal nano banana execution."""

import json

import httpx
import pytest
from test_fal_nano_banana_execution import APP_IDS
from typer.testing import CliRunner


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.req("SP-GEVANNI-2")
@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.parametrize("app_id", APP_IDS)
def test_cli_validates_image_counts_without_credentials(tmp_path, monkeypatch, app_id, create_cli):
    """CLI validation accepts four images and rejects five for each endpoint."""
    monkeypatch.delenv("FAL_KEY", raising=False)

    def unexpected_request(request):
        pytest.fail(f"Validation must not send {request.method} {request.url}")

    parameters = {"prompt": "Draw a cat", "num_images": 4, "seed": -42}
    if app_id.endswith("/edit"):
        parameters["image_urls"] = ["https://input.test/cat.png"]
    job = {"app_id": app_id, "parameters": parameters}
    path = tmp_path / "job.json"
    app = create_cli(transport=httpx.MockTransport(unexpected_request))
    for count, expected_code in [(4, 0), (5, 1)]:
        parameters["num_images"] = count
        with path.open("w", encoding="utf-8") as stream:
            json.dump(job, stream, indent=2)
        result = CliRunner().invoke(app, ["fal", "validate", "-c", str(path)])
        assert result.exit_code == expected_code, result.output
        if expected_code:
            assert "num_images" in result.output
