"""CLI integration tests for topaz."""

import json

import httpx
import pytest
from server_fixtures import upload_input
from test_topaz import video_parameters
from typer.testing import CliRunner


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-23")
@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.req("SP-GEVANNI-106")
def test_registration_adds_estimate_and_credits_commands_with_the_shared_transport(
    tmp_path, monkeypatch, create_cli
):
    """Topaz estimate and credits commands share configured authentication and return API values."""
    monkeypatch.setenv("TOPAZ_API_KEY", "synthetic-key")
    monkeypatch.setenv("TOPAZ_BASE_URL", "https://topaz.test")
    source = tmp_path / "input.mp4"
    source.write_bytes(b"video")
    requests = []

    def respond(request):
        requests.append(request)
        assert request.headers["X-API-Key"] == "synthetic-key"
        return httpx.Response(
            200,
            json={"balance": 12} if request.method == "GET" else {"estimates": {"cost": [1, 2]}},
        )

    app = create_cli(transport=httpx.MockTransport(respond))
    parameters = video_parameters(
        source, source_path=upload_input(create_cli.service().client, source)
    )
    job = tmp_path / "job.json"
    job.write_text(
        json.dumps({"app_id": "topaz/proteus", "parameters": parameters}, indent=2),
        encoding="utf-8",
    )
    runner = CliRunner()
    providers = runner.invoke(app, ["providers"])
    assert providers.exit_code == 0, providers.output
    assert "topaz" in providers.stdout.splitlines()
    estimate = runner.invoke(app, ["topaz", "estimate", "-c", str(job)])
    assert estimate.exit_code == 0, estimate.output
    assert json.loads(estimate.stdout)["estimates"] == {"cost": [1, 2]}
    credits = runner.invoke(app, ["topaz", "credits"])
    assert credits.exit_code == 0, credits.output
    assert json.loads(credits.stdout) == {"balance": 12}
    assert [r.url.path for r in requests] == ["/video/", "/account/v1/credits/balance"]


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-23")
@pytest.mark.req("SP-GEVANNI-61")
def test_image_estimate_reads_uploaded_dimensions_and_sends_form_fields(
    tmp_path, monkeypatch, create_cli
):
    """Image estimates read an uploaded image and send dimensions with the model's form fields."""
    from urllib.parse import parse_qs

    pytest.importorskip("cv2")
    monkeypatch.setenv("TOPAZ_API_KEY", "synthetic-key")
    monkeypatch.setenv("TOPAZ_BASE_URL", "https://topaz.test")
    source = tmp_path / "input.ppm"
    source.write_bytes(b"P6\n3 2\n255\n" + bytes([20, 30, 40]) * 6)

    def respond(request):
        assert request.url.path == "/image/v1/estimate-gen"
        form = parse_qs(request.content.decode())
        assert (form["input_width"], form["input_height"]) == (["3"], ["2"])
        assert "seed" not in form
        return httpx.Response(200, json={"credits": 2, "duration": 3})

    app = create_cli(transport=httpx.MockTransport(respond))
    ref = upload_input(create_cli.service().client, source, "image/x-portable-pixmap")
    job = tmp_path / "job.json"
    job.write_text(
        json.dumps({"app_id": "topaz/bloom-2", "parameters": {"source_path": ref}}, indent=2),
        encoding="utf-8",
    )

    result = CliRunner().invoke(app, ["topaz", "estimate", "-c", str(job)])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == {"credits": 2, "duration": 3}
