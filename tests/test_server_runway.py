"""Runway through the standard REST service and the installed gev command."""

import json
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
from runway_openapi_support import documented_models
from server_fixtures import upload_input


@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-23")
@pytest.mark.req("SP-GEVANNI-217")
@pytest.mark.req("SP-GEVANNI-43")
def test_runway_cli_resolves_nested_matrix_inputs_through_rest(tmp_path, monkeypatch, cli_service):
    """Send matrix inputs via ephemeral uploads and give each Gen-4 image a distinct seed."""
    body_requests = []
    uploads = []
    uploaded_uri = "runway://test-upload-generated"
    secret = "test-runway-api-key"
    https_uri = "https://asset.test/input.png"
    runway_uri = "runway://written-reference"
    data_uri = "data:image/png;base64,QQ=="
    monkeypatch.setenv("RUNWAYML_API_SECRET", secret)
    monkeypatch.setenv("RUNWAYML_BASE_URL", "runway.test/proxy")

    def respond(request):
        path = request.url.path
        if path == "/proxy/v1/uploads":
            payload = json.loads(request.content)
            assert payload["type"] == "ephemeral"
            assert payload["filename"] in {"local.png", "cached.png"}
            return httpx.Response(
                200,
                json={
                    "uploadUrl": "https://runway.test/proxy/form",
                    "fields": {"key": "storage-key"},
                    "runwayUri": uploaded_uri,
                },
            )
        if path == "/proxy/form":
            assert "Authorization" not in request.headers
            assert "X-Runway-Version" not in request.headers
            uploads.append(request.content)
            return httpx.Response(204)
        if path == "/proxy/v1/text_to_image":
            assert str(request.url).startswith("https://")
            assert request.headers["Authorization"] == f"Bearer {secret}"
            assert request.headers["X-Runway-Version"] == "2024-11-06"
            body_requests.append(json.loads(request.content))
            return httpx.Response(200, json={"id": f"task-{len(body_requests)}"})
        if path.startswith("/proxy/v1/tasks/"):
            return httpx.Response(
                200, json={"status": "SUCCEEDED", "output": ["https://cdn.test/image.png"]}
            )
        assert request.url.host == "cdn.test"
        return httpx.Response(200, content=b"synthetic artifact")

    service = cli_service(root=tmp_path / "store", transport=httpx.MockTransport(respond))
    credentials = service.client.get("/api/providers").json()["credentials"]
    assert credentials["runway"] == {"configured": True}

    local = tmp_path / "local.png"
    local.write_bytes(b"local-content")
    cached = tmp_path / "cached.png"
    cached.write_bytes(b"cached-content")
    cached_input = upload_input(service.client, cached, "image/png")
    job = tmp_path / "job.json"
    job.write_text(
        json.dumps(
            {
                "app_id": "text_to_image/gen4_image",
                "parameters": {
                    "promptText": "A paper boat",
                    "ratio": "1280:720",
                    "referenceImages": [],
                },
                "matrix_axes": {
                    "mode": "cartesian",
                    "axes": [
                        {
                            "field": "referenceImages",
                            "values": [
                                [{"uri": local.name}, {"uri": cached_input}, {"uri": https_uri}],
                                [{"uri": runway_uri}, {"uri": data_uri}, {"uri": https_uri}],
                            ],
                        }
                    ],
                },
            }
        )
    )
    output = tmp_path / "reports"
    gev = Path(sys.executable).with_name("gev")
    run = subprocess.run(
        [str(gev), "runway", "run", "-c", str(job), "--server", service.url, "--out", str(output)],
        check=False,
        capture_output=True,
        text=True,
        timeout=35,
    )
    assert run.returncode == 0, run.stderr + run.stdout
    assert len(uploads) == 2
    assert any(b"local-content" in form for form in uploads)
    assert any(b"cached-content" in form for form in uploads)
    assert all(b"storage-key" in form for form in uploads)
    sent_uris = {tuple(image["uri"] for image in body["referenceImages"]) for body in body_requests}
    assert len(body_requests) == 2
    assert all(body["model"] == "gen4_image" for body in body_requests)
    seeds = {body["seed"] for body in body_requests}
    assert len(seeds) == 2 and all(0 <= seed <= 2**31 - 1 for seed in seeds)
    assert {task["seed"] for task in json.loads(run.stdout)["tasks"]} == seeds
    assert sent_uris == {
        (uploaded_uri, uploaded_uri, https_uri),
        (runway_uri, data_uri, https_uri),
    }
    (record,) = output.rglob("job.json")
    content = record.read_text()
    assert uploaded_uri not in content
    assert secret not in content
    assert runway_uri in content


@pytest.mark.req("SP-GEVANNI-218")
def test_runway_rest_reports_unconfirmed_cancellation(monkeypatch, cli_service):
    """Carry the acknowledged DELETE and the failed confirmation through the REST error."""
    monkeypatch.setenv("RUNWAYML_API_SECRET", "test-runway-api-key")
    monkeypatch.setenv("RUNWAYML_BASE_URL", "https://runway.test")
    calls = []

    def respond(request):
        calls.append(request.method)
        if calls == ["GET"]:
            return httpx.Response(200, json={"status": "RUNNING"})
        if request.method == "DELETE":
            return httpx.Response(204)
        return httpx.Response(404, json={"error": "Task not found"})

    service = cli_service(transport=httpx.MockTransport(respond))
    response = service.client.post(
        "/api/providers/runway/cancel", json={"reference": {"request_id": "task"}}
    )
    error = response.json()["error"]
    assert error["type"] == "accepted_interaction"
    assert error["status"] == "in_progress"
    assert "accepted the cancellation request" in error["message"]
    assert "could not be confirmed" in error["message"]
    assert error["cause"]["status_code"] == 404
    assert calls == ["GET", "DELETE", "GET"]


@pytest.mark.req("SP-GEVANNI-215")
@pytest.mark.req("SP-GEVANNI-161")
@pytest.mark.req("SP-GEVANNI-162")
@pytest.mark.req("SP-GEVANNI-167")
def test_runway_rest_exposes_all_audio_models_and_parameter_ui(cli_service):
    """Expose the audio model IDs and present primary fields, text areas, and seeds."""
    paths = {
        "sound_effect",
        "video_to_audio",
        "speech_to_speech",
        "text_to_speech",
        "text_to_music",
        "voice_dubbing",
        "voice_isolation",
        "audio_to_audio",
    }
    expected = {
        app_id: schema
        for app_id, schema in documented_models().items()
        if app_id.partition("/")[0] in paths
    }
    service = cli_service()
    response = service.client.get("/api/providers/runway/models")
    assert response.status_code == 200
    audio_ids = {
        app_id for app_id in response.json()["models"] if app_id.partition("/")[0] in paths
    }
    assert audio_ids == expected.keys()
    for app_id, contract in expected.items():
        response = service.client.get("/api/providers/runway/schema", params={"model": app_id})
        assert response.status_code == 200
        schema = response.json()
        fields = schema["properties"]
        assert any(field.get("ui", {}).get("important") is True for field in fields.values())
        assert {
            name for name, field in fields.items() if field.get("ui", {}).get("seed") is True
        } == (contract["properties"].keys() & {"seed"})
        for name in fields.keys() & {
            "promptText",
            "negativePrompt",
            "previousText",
            "nextText",
            "lyrics",
        }:
            assert fields[name]["ui"]["field"] == "textarea"


@pytest.mark.req("SP-GEVANNI-217")
@pytest.mark.parametrize(
    ("filename", "mime"),
    [
        ("reference.mp4", "video/mp4"),
        ("reference.mkv", "video/x-matroska"),
        ("reference.flv", "video/x-flv"),
    ],
)
def test_runway_cli_sends_nested_kling_reference_video(
    tmp_path, monkeypatch, cli_service, filename, mime
):
    """Resolve a local URI even when the public OpenAPI leaves the array items unspecified.

    The upload names the content type that https://docs.dev.runwayml.com/assets/inputs/
    lists for the file's format (section "Videos", read on 2026-12-25).
    """
    monkeypatch.setenv("RUNWAYML_API_SECRET", "test-runway-api-key")
    monkeypatch.setenv("RUNWAYML_BASE_URL", "https://runway.test")
    uploads = []
    creations = []
    reference = tmp_path / filename
    reference.write_bytes(b"example video")
    upload_uri = "runway://temporary-reference-video"

    def respond(request):
        match request.url.path:
            case "/v1/uploads":
                assert json.loads(request.content) == {
                    "filename": filename,
                    "type": "ephemeral",
                }
                return httpx.Response(
                    200,
                    json={
                        "uploadUrl": "https://runway.test/form",
                        "fields": {"key": "temporary-key"},
                        "runwayUri": upload_uri,
                    },
                )
            case "/form":
                assert "Authorization" not in request.headers
                uploads.append(request.content)
                return httpx.Response(204)
            case "/v1/text_to_video":
                creations.append(json.loads(request.content))
                return httpx.Response(200, json={"id": "video-task"})
            case "/v1/tasks/video-task":
                return httpx.Response(
                    200,
                    json={
                        "status": "SUCCEEDED",
                        "output": ["https://cdn.test/video.mp4"],
                    },
                )
            case "/video.mp4":
                return httpx.Response(200, content=b"generated video")
            case _:
                pytest.fail(f"Unexpected Runway request: {request.url}")

    service = cli_service(root=tmp_path / "store", transport=httpx.MockTransport(respond))
    response = service.client.get("/api/providers/runway/models")
    assert response.status_code == 200
    assert "text_to_video/kling_4" in response.json()["models"]

    parameters = {
        "promptText": "A green square against a blue background.",
        "referenceVideos": [{"uri": reference.name}],
    }
    job = tmp_path / "video.json"
    job.write_text(json.dumps({"app_id": "text_to_video/kling_4", "parameters": parameters}))
    gev = Path(sys.executable).with_name("gev")
    result = subprocess.run(
        [
            str(gev),
            "runway",
            "run",
            "-c",
            str(job),
            "--server",
            service.url,
            "--out",
            str(tmp_path / "output"),
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=35,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    (upload,) = uploads
    assert b"example video" in upload
    assert f"Content-Type: {mime}\r\n".encode() in upload
    assert creations == [
        parameters | {"model": "kling_4", "referenceVideos": [{"uri": upload_uri}]}
    ]
