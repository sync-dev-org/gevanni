"""Provider accessory commands use the same real REST service as generation."""

import json
from urllib.parse import parse_qs

import httpx
import pytest
from server_fixtures import upload_input
from test_cli import cli_app
from typer.testing import CliRunner


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-65")
@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.req("SP-GEVANNI-187")
def test_validate_uses_uploaded_inputs_in_shared_cache_without_cli_credentials(
    cli_service, write_job, tmp_path, monkeypatch
):
    """A job outside the service root can reference inputs in an external cache."""
    root = tmp_path / "service"
    root.mkdir()
    (root / "reference.png").write_bytes(b"image")
    calls = []
    service = cli_service(
        root=root,
        cache_dir=tmp_path / "shared",
        transport=httpx.MockTransport(lambda request: calls.append(request)),
    )
    ref = service.client.post(
        "/api/uploads", files={"file": ("stored.png", b"image", "image/png")}
    ).json()["input"]
    path = write_job(
        parameters={
            "prompt": "Bird",
            "images": [upload_input(service.client, root / "reference.png"), ref],
        }
    )
    monkeypatch.setenv("GEVANNI_SERVER_URL", service.url)
    result = CliRunner().invoke(cli_app(), ["gemini", "validate", "-c", str(path)])
    assert result.exit_code == 0, result.output
    assert result.stdout == "valid: gemini-nano-banana-2.1\n"
    assert calls == []
    assert not (root / "output").exists()


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-65")
@pytest.mark.req("SP-GEVANNI-70")
@pytest.mark.req("SP-GEVANNI-74")
@pytest.mark.parametrize("invalid", ["parameters", "output"])
def test_validate_returns_safe_service_validation_errors(
    cli_service, write_job, tmp_path, monkeypatch, invalid
):
    """Whole-job validation reports invalid fields before provider access."""
    key = "service-synthetic-key"
    monkeypatch.setenv("GEMINI_API_KEY", key)
    root = tmp_path / "service"
    root.mkdir()
    payload = {"parameters": {"prompt": "Bird"}}
    if invalid == "parameters":
        payload["parameters"]["image_size"] = key
    else:
        payload["output_dir"] = "../outside"
    calls = []
    service = cli_service(root=root, transport=httpx.MockTransport(lambda r: calls.append(r)))
    result = CliRunner().invoke(
        cli_app(),
        ["gemini", "validate", "-c", str(write_job(**payload)), "--server", service.url],
    )
    assert result.exit_code == 1, result.output
    assert "422" in result.stderr
    assert ("image_size" if invalid == "parameters" else "output_dir") in result.stderr
    assert key not in result.stdout + result.stderr
    assert calls == []


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-59")
def test_fal_upload_sends_external_file_bytes_via_service_and_keeps_partial_success(
    cli_service, tmp_path, monkeypatch
):
    """Files outside root reach fal through multipart while a missing file preserves later URLs."""
    monkeypatch.setenv("FAL_KEY", "service-fal-key")
    root = tmp_path / "service"
    root.mkdir()
    source = tmp_path / "reference.png"
    source.write_bytes(b"original image")
    calls = []

    def respond(request):
        calls.append(request)
        if request.url.path == "/storage/auth/token":
            assert request.headers["Authorization"] == "Key service-fal-key"
            return httpx.Response(
                200,
                json={
                    "token": "service-cdn-token",
                    "token_type": "Bearer",
                    "base_url": "https://cdn.test",
                    "expires_at": "9999-01-01T00:00:00+00:00",
                },
            )
        assert str(request.url) == "https://v3.fal.media/files/upload"
        assert request.content == source.read_bytes()
        assert request.headers["X-Fal-File-Name"] == source.name
        assert request.headers["Content-Type"] == "image/png"
        assert request.headers["Authorization"] == "Bearer service-cdn-token"
        return httpx.Response(200, json={"access_url": "https://cdn.test/reference.png"})

    service = cli_service(root=root, transport=httpx.MockTransport(respond))
    result = CliRunner().invoke(
        cli_app(),
        ["fal", "upload", str(tmp_path / "missing.png"), str(source), "--server", service.url],
    )
    assert result.exit_code == 1, result.output
    assert result.stdout == f"{source}\thttps://cdn.test/reference.png\n"
    assert "missing.png" in result.stderr
    assert len(calls) == 2


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-61")
@pytest.mark.parametrize("operation", ["image", "video", "credits"])
def test_topaz_accessory_commands_use_service_authentication_and_preserve_provider_values(
    cli_service, write_job, tmp_path, monkeypatch, operation
):
    """Image dimensions, video creation estimates and account values pass through the service."""
    monkeypatch.setenv("TOPAZ_API_KEY", "service-topaz-key")
    monkeypatch.setenv("TOPAZ_BASE_URL", "https://topaz.test")
    source = tmp_path / ("input.ppm" if operation == "image" else "input.mp4")
    source.write_bytes(b"P6\n3 2\n255\n" + bytes([20, 30, 40]) * 6)
    payload = (
        {"balance": 12, "details": [1, 2]}
        if operation == "credits"
        else {"requestId": "estimate-id", "estimates": {"cost": [1, 2]}, "extra": "preserved"}
    )
    calls = []

    def respond(request):
        calls.append(request)
        assert request.headers["X-API-Key"] == "service-topaz-key"
        if operation == "image":
            assert request.url.path == "/image/v1/estimate-gen"
            form = parse_qs(request.content.decode())
            assert (form["input_width"], form["input_height"]) == (["3"], ["2"])
        elif operation == "video":
            assert request.method == "POST" and request.url.path == "/video/"
            assert json.loads(request.content)["source"]["size"] == source.stat().st_size
        else:
            assert request.method == "GET"
            assert request.url.path == "/account/v1/credits/balance"
        return httpx.Response(200, json=payload)

    service = cli_service(transport=httpx.MockTransport(respond))
    if operation == "image":
        pytest.importorskip("cv2")
        config = write_job(
            "topaz/bloom-2",
            {"source_path": upload_input(service.client, source, "image/x-portable-pixmap")},
        )
    elif operation == "video":
        from test_topaz import video_parameters

        config = write_job(
            "topaz/proteus",
            video_parameters(source, source_path=upload_input(service.client, source)),
        )
    args = (
        ["topaz", "credits"] if operation == "credits" else ["topaz", "estimate", "-c", str(config)]
    )
    result = CliRunner().invoke(cli_app(), [*args, "--server", service.url])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == payload
    assert len(calls) == 1


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.parametrize("operation", ["validate", "upload", "estimate", "credits"])
def test_accessory_commands_report_unavailable_service_without_provider_credentials(
    write_job, tmp_path, operation
):
    """Every accessory command fails with the common address and startup hint."""
    address = "http://127.0.0.1:1"
    if operation == "validate":
        args = ["gemini", operation, "-c", str(write_job())]
    elif operation == "estimate":
        args = ["topaz", operation, "-c", str(write_job())]
    elif operation == "credits":
        args = ["topaz", operation]
    else:
        path = tmp_path / "upload.png"
        path.write_bytes(b"image")
        args = ["fal", operation, str(path)]
    result = CliRunner().invoke(cli_app(), [*args, "--server", address])
    assert result.exit_code == 1, result.output
    assert address in result.stderr and "GEVANNI_SERVER_URL" in result.stderr


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-39")
@pytest.mark.req("SP-GEVANNI-74")
@pytest.mark.parametrize("failure", ["api", "transport"])
def test_provider_operation_routes_keep_typed_failure_details(cli_service, monkeypatch, failure):
    """Immediate failures retain the provider's HTTP details or the transport kind."""
    key = "synthetic-topaz-secret"
    monkeypatch.setenv("TOPAZ_API_KEY", key)

    def respond(request):
        if failure == "transport":
            raise httpx.ReadError("connection interrupted", request=request)
        return httpx.Response(
            401, json={"errorCode": f"UNAUTHORIZED-{key}", "message": f"Invalid key {key}"}
        )

    service = cli_service(transport=httpx.MockTransport(respond))
    response = service.client.get("/api/providers/topaz/credits")
    assert response.status_code == 502
    error = response.json()["error"]
    assert error["type"] == ("api_error" if failure == "api" else "transport_error")
    if failure == "api":
        assert error["status_code"] == 401
        assert error["code"] == f"UNAUTHORIZED-{key}"
        assert error["message"] == f"Invalid key {key}"
    else:
        assert error["kind"] == "ReadError"
        assert key not in response.text
    result = CliRunner().invoke(cli_app(), ["topaz", "credits", "--server", service.url])
    assert result.exit_code == 1
    assert ("HTTP 401" if failure == "api" else "ReadError") in result.stderr
    if failure == "api":
        assert f"Invalid key {key}" in result.stderr
    else:
        assert key not in result.stdout + result.stderr


@pytest.mark.req("SP-GEVANNI-100")
@pytest.mark.req("SP-GEVANNI-70")
@pytest.mark.req("SP-GEVANNI-74")
@pytest.mark.req("SP-GEVANNI-61")
@pytest.mark.parametrize("invalid", ["input", "symlink", "output", "express", "parameters"])
def test_estimate_rejects_invalid_job_before_contacting_topaz(
    cli_service, tmp_path, invalid, monkeypatch
):
    """Estimates reject local paths and invalid or express jobs before provider access."""
    from test_topaz import video_parameters

    monkeypatch.delenv("TOPAZ_API_KEY", raising=False)
    root = tmp_path / "service"
    root.mkdir()
    source = root / "input.mp4"
    source.write_bytes(b"video")
    parameters = video_parameters(source)
    payload = {"app_id": "topaz/proteus", "parameters": parameters}
    expected = "POST /api/uploads"
    if invalid in {"input", "symlink"}:
        outside = tmp_path / "outside.mp4"
        outside.write_bytes(b"video")
        if invalid == "symlink":
            (root / "link.mp4").symlink_to(outside)
            parameters["source_path"] = "link.mp4"
        else:
            parameters["source_path"] = str(outside)
    elif invalid == "output":
        expected = "output_dir"
        payload.update(output_dir="../outside", slug="estimate")
    elif invalid == "express":
        payload["app_id"] = "topaz/proteus/express"
        expected = "Express video estimates"
    else:
        parameters["output_width"] = 0
        expected = "output_width"
    calls = []
    service = cli_service(root=root, transport=httpx.MockTransport(lambda r: calls.append(r)))
    if invalid not in {"input", "symlink"}:
        parameters["source_path"] = upload_input(service.client, source)
    response = service.client.post("/api/providers/topaz/jobs/estimate", json=payload)
    assert response.status_code == 422, response.text
    assert response.json()["error"]["type"] == "job_validation"
    assert expected in response.text
    assert calls == []
