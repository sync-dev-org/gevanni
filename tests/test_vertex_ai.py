import base64
import json
import threading
import wave
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path

import google.auth
import httpx
import pytest
from google.auth.credentials import Credentials
from google.auth.exceptions import DefaultCredentialsError, RefreshError
from ruamel.yaml import YAML
from typer.testing import CliRunner


@pytest.fixture
def adc(monkeypatch):
    class TestCredentials(Credentials):
        def __init__(self):
            super().__init__()
            self.token = "synthetic-adc-initial-token"
            self.expiry = datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=1)
            self.refresh_threads = []
            self.refresh_error = None

        def refresh(self, request):
            self.refresh_threads.append(threading.get_ident())
            previous = self.token
            self.token = "synthetic-adc-refreshed-token"
            if self.refresh_error:
                raise RefreshError(f"Refresh failed: {previous}, {self.token}")
            self.expiry = datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=1)

    credentials = TestCredentials()
    calls = []

    def default(**kwargs):
        calls.append((threading.get_ident(), kwargs))
        return credentials, "adc-project-is-not-the-configured-project"

    monkeypatch.setattr(google.auth, "default", default)
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "test-project")
    monkeypatch.delenv("GOOGLE_CLOUD_LOCATION", raising=False)
    monkeypatch.delenv("GOOGLE_VERTEX_BASE_URL", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-gemini-key")
    monkeypatch.delenv("GOOGLE_GEMINI_BASE_URL", raising=False)
    return credentials, calls


@pytest.mark.req("SP-GEVANNI-3")
@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.req("SP-GEVANNI-26")
def test_same_video_job_sends_user_input_steps_and_saves_media_for_both_backends(
    tmp_path, write_job, raw_response, adc
):
    """Gemini and Vertex submit the same video input steps and poll with their own credentials."""
    from gevanni.cli import create_app

    (tmp_path / "reference.png").write_bytes(b"reference image")
    (tmp_path / "reference.mp4").write_bytes(b"reference video")
    path = write_job(
        "gemini-omni-1.2-flash",
        {
            "prompt": "A camera move",
            "images": ["reference.png"],
            "videos": ["reference.mp4"],
            "aspect_ratio": "16:9",
            "seed": 42,
            "duration": "6s",
            "resolution": "720p",
        },
    )
    original = path.read_bytes()
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(
            200, json=raw_response("video_create" if request.method == "POST" else "video_get")
        )

    app = create_app(transport=httpx.MockTransport(respond))
    for provider in ("gemini", "vertex-ai"):
        result = CliRunner().invoke(app, [provider, "run", "-c", str(path)])
        assert result.exit_code == 0, result.output
        payload = YAML(typ="safe").load(result.stdout)
        output = Path(payload["takes"][0]["batches"][0]["file_path"])
        assert output.read_bytes() == b"generated video"
        assert payload["status"] == "completed"
        assert payload["request_id"] == payload["takes"][0]["request_id"] == "video-001"
    assert [request.method for request in requests] == ["POST", "GET", "POST", "GET"]
    gemini, gemini_poll, vertex, vertex_poll = requests
    assert json.loads(gemini.content) == json.loads(vertex.content)
    assert json.loads(vertex.content) == {
        "model": "gemini-omni-1.2-flash",
        "input": [
            {
                "type": "user_input",
                "content": [
                    {"type": "text", "text": "A camera move"},
                    {
                        "type": "image",
                        "mime_type": "image/png",
                        "data": base64.b64encode(b"reference image").decode(),
                    },
                    {
                        "type": "video",
                        "mime_type": "video/mp4",
                        "data": base64.b64encode(b"reference video").decode(),
                    },
                ],
            }
        ],
        "response_format": {
            "type": "video",
            "aspect_ratio": "16:9",
            "duration": "6s",
            "resolution": "720p",
        },
        "generation_config": {"seed": 42},
        "background": True,
        "store": True,
    }
    assert gemini.url == "https://generativelanguage.googleapis.com/v1beta/interactions"
    assert vertex.url == (
        "https://aiplatform.googleapis.com/v1/projects/test-project/locations/global/interactions"
    )
    assert gemini.headers["x-goog-api-key"] == "synthetic-gemini-key"
    assert "authorization" not in gemini.headers
    assert vertex.headers["authorization"] == "Bearer synthetic-adc-initial-token"
    assert "x-goog-api-key" not in vertex.headers
    for create, poll in ((gemini, gemini_poll), (vertex, vertex_poll)):
        assert str(poll.url) == f"{create.url}/video-001"
    assert path.read_bytes() == original


@pytest.fixture
def generate_content_response():
    return {
        "responseId": "response-id-is-not-an-interaction-id",
        "candidates": [
            {
                "content": {
                    "parts": [
                        {"text": "Generated images"},
                        {
                            "inlineData": {
                                "mimeType": "image/png",
                                "data": base64.b64encode(b"first image").decode(),
                            }
                        },
                        {
                            "inlineData": {
                                "mimeType": "image/jpeg",
                                "data": base64.b64encode(b"second image").decode(),
                            }
                        },
                    ]
                }
            },
            {
                "content": {
                    "parts": [
                        {
                            "inlineData": {
                                "mimeType": "image/png",
                                "data": base64.b64encode(b"third image").decode(),
                            }
                        },
                    ]
                }
            },
        ],
    }


IMAGE_MODELS = (
    "gemini-3-pro-image",
    "gemini-3.1-flash-image",
    "gemini-3.1-flash-lite-image",
    "gemini-2.5-flash-image",
)
IMAGE_ASPECT_RATIOS = ("1:1", "2:3", "3:2", "3:4", "4:3", "4:5", "5:4", "9:16", "16:9", "21:9")
WIDE_IMAGE_ASPECT_RATIOS = ("1:4", "4:1", "1:8", "8:1")


@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.req("SP-GEVANNI-30")
@pytest.mark.parametrize(
    "app_id,image_config,video_input",
    [
        ("gemini-3-pro-image", {"aspectRatio": "1:8", "imageSize": "4K"}, False),
        ("gemini-3.1-flash-image", {"aspectRatio": "4:1", "imageSize": "512"}, True),
        ("gemini-3.1-flash-lite-image", {"aspectRatio": "8:1", "imageSize": "1K"}, True),
        ("gemini-2.5-flash-image", {"aspectRatio": "21:9"}, False),
        *[(app_id, {}, False) for app_id in IMAGE_MODELS],
    ],
)
def test_added_vertex_image_models_submit_parameters_and_save_inline_images(
    tmp_path, write_job, adc, generate_content_response, app_id, image_config, video_input
):
    """Each added image model sends its settings and saves every image with null recovery IDs."""
    from gevanni.cli import create_app

    (tmp_path / "reference.png").write_bytes(b"reference image")
    parameters = {"prompt": "A robot", "images": ["reference.png"]}
    parts = [
        {"text": "A robot"},
        {
            "inlineData": {
                "mimeType": "image/png",
                "data": base64.b64encode(b"reference image").decode(),
            }
        },
    ]
    if video_input:
        (tmp_path / "reference.mp4").write_bytes(b"reference video")
        parameters["videos"] = ["reference.mp4"]
        parts.append(
            {
                "inlineData": {
                    "mimeType": "video/mp4",
                    "data": base64.b64encode(b"reference video").decode(),
                }
            }
        )
    for job_field, api_field in (("aspect_ratio", "aspectRatio"), ("image_size", "imageSize")):
        if api_field in image_config:
            parameters[job_field] = image_config[api_field]
    path = write_job(app_id, parameters)
    original = path.read_bytes()
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json=generate_content_response)

    result = CliRunner().invoke(
        create_app(transport=httpx.MockTransport(respond)),
        ["vertex-ai", "run", "-c", str(path)],
    )
    assert result.exit_code == 0, result.output
    assert len(requests) == 1
    request = requests[0]
    assert request.method == "POST"
    assert str(request.url) == (
        "https://aiplatform.googleapis.com/v1/projects/test-project/locations/global/"
        f"publishers/google/models/{app_id}:generateContent"
    )
    config = {"responseModalities": ["IMAGE"]}
    if image_config:
        config["imageConfig"] = image_config
    assert json.loads(request.content) == {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": config,
    }
    assert request.headers["authorization"] == "Bearer synthetic-adc-initial-token"
    assert "x-goog-api-key" not in request.headers
    payload = YAML(typ="safe").load(result.stdout)
    assert payload["status"] == "completed"
    assert payload["request_id"] is None
    assert len(payload["takes"]) == 1
    take = payload["takes"][0]
    assert take["request_id"] is None
    expected = [
        tmp_path / f"output/v1-1/robot_v1-1-{n}.{ext}"
        for n, ext in enumerate(("png", "jpg", "png"), start=1)
    ]
    assert take["batches"] == [
        {"batch": n, "file_path": str(path)} for n, path in enumerate(expected, start=1)
    ]
    assert [path.read_bytes() for path in expected] == [
        b"first image",
        b"second image",
        b"third image",
    ]
    assert sorted(expected[0].parent.iterdir()) == sorted(expected)
    assert path.read_bytes() == original


@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.req("SP-GEVANNI-30")
@pytest.mark.parametrize(
    "app_id,field,value",
    [
        (app_id, "aspect_ratio", ratio)
        for app_id in IMAGE_MODELS
        for ratio in (
            IMAGE_ASPECT_RATIOS
            + (() if app_id == "gemini-2.5-flash-image" else WIDE_IMAGE_ASPECT_RATIOS)
        )
    ]
    + [
        (app_id, "image_size", size)
        for app_id, sizes in (
            ("gemini-3-pro-image", ("1K", "2K", "4K")),
            ("gemini-3.1-flash-image", ("512", "1K", "2K", "4K")),
            ("gemini-3.1-flash-lite-image", ("1K",)),
        )
        for size in sizes
    ],
)
def test_added_vertex_image_models_accept_supported_geometry(write_job, adc, app_id, field, value):
    """Validation accepts each model's documented aspect ratios and image sizes without ADC."""
    from gevanni.cli import create_app

    def respond(request):
        raise AssertionError("Validation must not call the API")

    result = CliRunner().invoke(
        create_app(transport=httpx.MockTransport(respond)),
        ["vertex-ai", "validate", "-c", str(write_job(app_id, {"prompt": "p", field: value}))],
    )
    assert result.exit_code == 0, result.output
    assert app_id in result.stdout
    assert adc[1] == []


@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.req("SP-GEVANNI-30")
@pytest.mark.parametrize("operation", ["run", "validate"])
@pytest.mark.parametrize(
    "app_id,field,value",
    [
        (app_id, field, value)
        for app_id in IMAGE_MODELS
        for field, value in (
            ("seed", 0),
            ("seed", 42),
            ("aspect_ratio", "7:5"),
            ("image_size", "8K"),
        )
    ]
    + [
        (app_id, "image_size", size)
        for app_id, sizes in (
            ("gemini-3-pro-image", ("512",)),
            ("gemini-3.1-flash-lite-image", ("512", "2K", "4K")),
            ("gemini-2.5-flash-image", ("512", "1K", "2K", "4K")),
        )
        for size in sizes
    ]
    + [("gemini-2.5-flash-image", "aspect_ratio", ratio) for ratio in WIDE_IMAGE_ASPECT_RATIOS]
    + [(app_id, "videos", ["reference.mp4"]) for app_id in (IMAGE_MODELS[0], IMAGE_MODELS[3])],
)
def test_added_vertex_image_models_reject_unsupported_parameters_before_adc(
    tmp_path, write_job, adc, app_id, field, value, operation
):
    """Unsupported geometry, seeds and video inputs fail before authentication or submission."""
    from gevanni.cli import create_app

    (tmp_path / "reference.mp4").write_bytes(b"reference video")
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(500)

    result = CliRunner().invoke(
        create_app(transport=httpx.MockTransport(respond)),
        ["vertex-ai", operation, "-c", str(write_job(app_id, {"prompt": "p", field: value}))],
    )
    assert result.exit_code == 1
    assert field in result.stderr
    assert "Unknown model" not in result.stderr
    assert adc[1] == []
    assert requests == []


@pytest.mark.req("SP-GEVANNI-3")
@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-25")
def test_vertex_image_sends_all_inputs_and_saves_candidates_without_interaction_id(
    tmp_path, write_job, adc, generate_content_response, monkeypatch
):
    """Vertex sends image and video references to generateContent and saves every inline image."""
    from gevanni.cli import create_app

    monkeypatch.setenv("GOOGLE_VERTEX_BASE_URL", "https://vertex.test/prefix")
    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "eu")
    adc[0].expiry = datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=1)
    (tmp_path / "reference.png").write_bytes(b"reference image")
    (tmp_path / "reference.mp4").write_bytes(b"reference video")
    path = write_job(
        parameters={
            "prompt": "A robot",
            "images": ["reference.png"],
            "videos": ["reference.mp4"],
            "aspect_ratio": "16:9",
            "image_size": "2K",
        }
    )
    original = path.read_bytes()
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json=generate_content_response)

    result = CliRunner().invoke(
        create_app(transport=httpx.MockTransport(respond)),
        ["vertex-ai", "run", "-c", str(path)],
    )
    assert result.exit_code == 0, result.output
    assert len(requests) == 1
    request = requests[0]
    assert request.method == "POST"
    assert str(request.url) == (
        "https://vertex.test/prefix/v1/projects/test-project/locations/eu/"
        "publishers/google/models/gemini-nano-banana-2.1:generateContent"
    )
    assert request.headers["authorization"] == "Bearer synthetic-adc-refreshed-token"
    assert "x-goog-api-key" not in request.headers
    assert json.loads(request.content) == {
        "contents": [
            {
                "role": "user",
                "parts": [
                    {"text": "A robot"},
                    {
                        "inlineData": {
                            "mimeType": "image/png",
                            "data": base64.b64encode(b"reference image").decode(),
                        }
                    },
                    {
                        "inlineData": {
                            "mimeType": "video/mp4",
                            "data": base64.b64encode(b"reference video").decode(),
                        }
                    },
                ],
            }
        ],
        "generationConfig": {
            "responseModalities": ["IMAGE"],
            "imageConfig": {"aspectRatio": "16:9", "imageSize": "2K"},
        },
    }
    payload = YAML(typ="safe").load(result.stdout)
    expected = [
        tmp_path / f"output/v1-1/robot_v1-1-{n}.{ext}"
        for n, ext in enumerate(("png", "jpg", "png"), start=1)
    ]
    assert payload == {
        "request_id": None,
        "status": "completed",
        "takes": [
            {
                "take": 1,
                "request_id": None,
                "batches": [
                    {"batch": n, "file_path": str(path)} for n, path in enumerate(expected, start=1)
                ],
            }
        ],
    }
    assert [path.read_bytes() for path in expected] == [
        b"first image",
        b"second image",
        b"third image",
    ]
    assert sorted(expected[0].parent.iterdir()) == sorted(expected)
    assert path.read_bytes() == original


@pytest.mark.req("SP-GEVANNI-3")
@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.parametrize("operation,seed", [("validate", 42), ("run", 0)])
def test_vertex_image_rejects_seed_before_authentication_or_submission(
    write_job, adc, operation, seed
):
    """Vertex image jobs reject unsupported seeds before ADC loading or API access."""
    from gevanni.cli import create_app

    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(500)

    path = write_job(parameters={"prompt": "A robot", "seed": seed})
    result = CliRunner().invoke(
        create_app(transport=httpx.MockTransport(respond)),
        ["vertex-ai", operation, "-c", str(path)],
    )
    assert result.exit_code == 1
    assert "seed" in result.stderr
    assert "not supported" in result.stderr
    assert requests == []
    assert adc[1] == []


@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.req("SP-GEVANNI-24")
@pytest.mark.req("SP-GEVANNI-26")
def test_vertex_image_saving_failure_returns_null_id_without_resubmission(
    tmp_path, write_job, adc, generate_content_response
):
    """A synchronous image saving failure reports no recovery ID and does not regenerate."""
    from gevanni.cli import create_app

    path = write_job()
    blocked_output = tmp_path / "output"
    blocked_output.write_bytes(b"file blocks the output directory")
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json=generate_content_response)

    result = CliRunner().invoke(
        create_app(transport=httpx.MockTransport(respond)),
        ["vertex-ai", "run", "-c", str(path)],
    )
    assert result.exit_code == 1
    assert YAML(typ="safe").load(result.stdout) == {
        "request_id": None,
        "takes": [],
        "status": "completed",
    }
    assert result.stderr
    assert [request.method for request in requests] == ["POST"]
    assert blocked_output.read_bytes() == b"file blocks the output directory"


@pytest.mark.req("SP-GEVANNI-3")
@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.parametrize("failure", ["http", "transport"])
def test_vertex_image_submission_failure_hides_tokens_without_retrying(write_job, adc, failure):
    """Vertex does not repeat an image generation POST or expose its ADC token on failure."""
    from gevanni.cli import create_app

    requests = []
    token = adc[0].token

    def respond(request):
        requests.append(request)
        if failure == "transport":
            raise httpx.ReadTimeout(f"Lost response for {token}", request=request)
        return httpx.Response(503, json={"error": {"message": f"Unavailable: {token}"}})

    result = CliRunner().invoke(
        create_app(transport=httpx.MockTransport(respond)),
        ["vertex-ai", "run", "-c", str(write_job())],
    )
    assert result.exit_code == 1
    assert len(requests) == 1
    assert requests[0].method == "POST"
    assert requests[0].url.path.endswith("/gemini-nano-banana-2.1:generateContent")
    assert result.stdout == ""
    assert result.stderr
    assert token not in result.stdout + result.stderr


@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.req("SP-GEVANNI-26")
@pytest.mark.parametrize("operation", ["fetch", "cancel"])
def test_vertex_video_id_remains_available_for_fetch_and_cancel(
    tmp_path, adc, raw_response, operation
):
    """Vertex fetches saved video interactions without inputs and cancels them with just an ID."""
    from gevanni.cli import create_app

    path = tmp_path / "job.yaml"
    path.write_text("app_id: gemini-omni-1.2-flash\noutput_dir: output\nslug: video\n")
    requests = []

    def respond(request):
        requests.append(request)
        payload = (
            raw_response("video_get")
            if operation == "fetch"
            else {"id": "video-001", "status": "cancelled"}
        )
        return httpx.Response(200, json=payload)

    args = ["vertex-ai", operation, "--request-id", "video-001"]
    if operation == "fetch":
        args += ["-c", str(path)]
    result = CliRunner().invoke(create_app(transport=httpx.MockTransport(respond)), args)
    assert result.exit_code == 0, result.output
    assert len(requests) == 1
    suffix = "" if operation == "fetch" else "/cancel"
    assert requests[0].url.path == (
        f"/v1/projects/test-project/locations/global/interactions/video-001{suffix}"
    )
    assert requests[0].method == ("GET" if operation == "fetch" else "POST")
    assert requests[0].headers["authorization"] == "Bearer synthetic-adc-initial-token"
    payload = YAML(typ="safe").load(result.stdout)
    assert payload["request_id"] == "video-001"
    assert payload["status"] == ("completed" if operation == "fetch" else "cancelled")
    if operation == "fetch":
        assert payload["takes"][0]["request_id"] == "video-001"
        assert (
            Path(payload["takes"][0]["batches"][0]["file_path"]).read_bytes() == b"generated video"
        )
    else:
        assert not (tmp_path / "output").exists()


@pytest.mark.req("SP-GEVANNI-23")
@pytest.mark.req("SP-GEVANNI-4")
def test_validate_checks_vertex_job_without_loading_adc(write_job, adc):
    """Vertex validation checks model parameters and local inputs without reading ADC."""
    from gevanni.cli import create_app

    def respond(request):
        raise AssertionError("Validation must not call the API")

    app = create_app(transport=httpx.MockTransport(respond))
    valid = CliRunner().invoke(app, ["vertex-ai", "validate", "-c", str(write_job())])
    assert valid.exit_code == 0, valid.output
    assert "gemini-nano-banana-2.1" in valid.stdout
    path = write_job(parameters={"prompt": "p", "images": ["missing.png"], "image_size": "8K"})
    invalid = CliRunner().invoke(app, ["vertex-ai", "validate", "-c", str(path)])
    assert invalid.exit_code == 1
    assert "images" in invalid.stderr
    assert "image_size" in invalid.stderr
    assert adc[1] == []


@pytest.mark.req("SP-GEVANNI-3")
@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.parametrize("operation", ["fetch", "cancel"])
def test_vertex_recovery_commands_use_configured_endpoint_and_location(
    tmp_path, raw_response, adc, monkeypatch, operation
):
    """Fetch needs only output fields and cancel only an ID, using the configured Vertex URL."""
    from gevanni.cli import create_app

    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "eu")
    monkeypatch.setenv("GOOGLE_VERTEX_BASE_URL", "https://vertex.test/prefix/")
    path = tmp_path / "job.yaml"
    path.write_text("app_id: gemini-nano-banana-2.1\noutput_dir: output\nslug: robot\n")
    requests = []

    def respond(request):
        requests.append(request)
        payload = (
            raw_response("image_create")
            if operation == "fetch"
            else {"id": "image-001", "status": "cancelled"}
        )
        return httpx.Response(200, json=payload)

    args = ["vertex-ai", operation, "--request-id", "id/with?reserved#characters"]
    if operation == "fetch":
        args += ["-c", str(path)]
    result = CliRunner().invoke(create_app(transport=httpx.MockTransport(respond)), args)
    assert result.exit_code == 0, result.output
    suffix = "/cancel" if operation == "cancel" else ""
    assert len(requests) == 1
    assert str(requests[0].url) == (
        "https://vertex.test/prefix/v1/projects/test-project/locations/eu/"
        f"interactions/id%2Fwith%3Freserved%23characters{suffix}"
    )
    assert requests[0].method == ("GET" if operation == "fetch" else "POST")
    assert requests[0].headers["authorization"] == "Bearer synthetic-adc-initial-token"
    if operation == "fetch":
        payload = YAML(typ="safe").load(result.stdout)
        assert (
            Path(payload["takes"][0]["batches"][0]["file_path"]).read_bytes() == b"generated image"
        )
    else:
        assert not (tmp_path / "output").exists()


@pytest.mark.req("SP-GEVANNI-3")
@pytest.mark.req("SP-GEVANNI-6")
def test_run_refreshes_expiring_adc_token_before_next_poll(write_job, raw_response, adc):
    """A long video run refreshes an expiring token off the event loop before its next poll."""
    from gevanni.cli import create_app

    credentials, calls = adc
    requests = []
    main_thread = threading.get_ident()

    def respond(request):
        requests.append(request)
        if len(requests) == 1:
            credentials.expiry = datetime.now(UTC).replace(tzinfo=None) + timedelta(seconds=30)
            return httpx.Response(200, json=raw_response("video_create"))
        return httpx.Response(200, json=raw_response("video_get"))

    result = CliRunner().invoke(
        create_app(transport=httpx.MockTransport(respond)),
        ["vertex-ai", "run", "-c", str(write_job("gemini-omni-1.2-flash"))],
    )
    assert result.exit_code == 0, result.output
    assert [r.headers["authorization"] for r in requests] == [
        "Bearer synthetic-adc-initial-token",
        "Bearer synthetic-adc-refreshed-token",
    ]
    assert len(calls) == 1
    assert calls[0][0] != main_thread
    assert calls[0][1] == {"scopes": ["https://www.googleapis.com/auth/cloud-platform"]}
    assert len(credentials.refresh_threads) == 1
    assert credentials.refresh_threads[0] != main_thread
    payload = YAML(typ="safe").load(result.stdout)
    assert Path(payload["takes"][0]["batches"][0]["file_path"]).read_bytes() == b"generated video"


@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.parametrize("failure", ["http", "transport", "interpretation", "refresh"])
def test_vertex_errors_and_recovery_output_redact_current_and_previous_tokens(
    write_job, raw_response, adc, failure
):
    """Diagnostics and accepted-interaction YAML hide every token used during the command."""
    from gevanni.cli import create_app

    credentials, _ = adc
    initial = credentials.token
    refreshed = "synthetic-adc-refreshed-token"
    requests = []

    def respond(request):
        requests.append(request)
        if len(requests) == 1:
            credentials.expiry = datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=1)
            credentials.refresh_error = failure == "refresh"
            payload = raw_response("video_create")
            payload["id"] = f"request-{initial}"
            return httpx.Response(200, json=payload)
        if failure == "http":
            return httpx.Response(
                401,
                json={"error": {"code": f"denied-{initial}", "message": f"Invalid {refreshed}"}},
            )
        if failure == "transport":
            raise httpx.ReadTimeout(f"Failed {initial}, {refreshed}", request=request)
        return httpx.Response(200, json={"id": refreshed, "status": "completed", "steps": []})

    result = CliRunner().invoke(
        create_app(transport=httpx.MockTransport(respond)),
        ["vertex-ai", "run", "-c", str(write_job("gemini-omni-1.2-flash"))],
    )
    assert result.exit_code == 1
    assert result.stderr
    assert initial not in result.stdout + result.stderr
    assert refreshed not in result.stdout + result.stderr
    payload = YAML(typ="safe").load(result.stdout)
    assert payload["request_id"] == "request-[REDACTED]"
    assert payload["takes"] == []
    if failure == "http":
        assert "denied-[REDACTED]" in result.stderr
        assert "Invalid [REDACTED]" in result.stderr
    if failure == "refresh":
        assert len(requests) == 1
        assert "Refresh failed" in result.stderr


@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.parametrize("missing", ["project", "adc"])
def test_missing_vertex_configuration_fails_before_api_request(
    write_job, adc, monkeypatch, missing
):
    """Missing project configuration or ADC produces a local diagnostic without API access."""
    from gevanni.cli import create_app

    if missing == "project":
        monkeypatch.delenv("GOOGLE_CLOUD_PROJECT")
    else:

        def absent(**kwargs):
            raise DefaultCredentialsError("Application default credentials are unavailable")

        monkeypatch.setattr(google.auth, "default", absent)

    def respond(request):
        raise AssertionError("Missing authentication must not call the API")

    result = CliRunner().invoke(
        create_app(transport=httpx.MockTransport(respond)),
        ["vertex-ai", "run", "-c", str(write_job())],
    )
    assert result.exit_code == 1
    assert result.stdout == ""
    assert ("GOOGLE_CLOUD_PROJECT" if missing == "project" else "credentials") in result.stderr


TTS_MODELS = ["gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"]
TTS_SPEAKERS = [{"name": "Joe", "voice": "Puck"}, {"name": "Jane", "voice": "Kore"}]
TTS_TURNS = [
    {"speaker": "Joe", "text": "How was your weekend?"},
    {"speaker": "Jane", "text": "It was great, thanks.", "style": "excited"},
    {"speaker": "Joe", "text": "Glad to hear it.", "style": "cheerful and friendly"},
]


@pytest.fixture
def speech_response():
    stream = BytesIO()
    with wave.open(stream, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(24000)
        audio.writeframes(b"\x01\x00\x02\x00")
    data = stream.getvalue()
    return data, {
        "responseId": "speech-response-is-not-an-interaction-id",
        "candidates": [
            {
                "content": {
                    "parts": [
                        {"text": "Generated speech"},
                        {
                            "inlineData": {
                                "mimeType": "audio/wav",
                                "data": base64.b64encode(data).decode(),
                            }
                        },
                    ]
                }
            }
        ],
    }


@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.req("SP-GEVANNI-24")
@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.req("SP-GEVANNI-30")
@pytest.mark.parametrize("model", TTS_MODELS)
@pytest.mark.parametrize("voice", [None, "Kore"])
@pytest.mark.parametrize("style", [None, "cheerful and friendly"])
def test_vertex_tts_speaks_verbatim_with_optional_voice_and_style_and_saves_wav(
    tmp_path, write_job, adc, speech_response, model, voice, style
):
    """Both TTS models send text, voice and style in their API fields and save the returned WAV."""
    from gevanni.cli import create_app

    parameters = {"prompt": "こんにちは。今日は良い天気ですね。"}
    if voice is not None:
        parameters["voice"] = voice
    if style is not None:
        parameters["style"] = style
    path = write_job(model, parameters, slug="greeting")
    original = path.read_bytes()
    requests = []
    data, response = speech_response

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json=response)

    result = CliRunner().invoke(
        create_app(transport=httpx.MockTransport(respond)),
        ["vertex-ai", "run", "-c", str(path)],
    )
    assert result.exit_code == 0, result.output
    assert len(requests) == 1
    request = requests[0]
    assert request.method == "POST"
    assert str(request.url) == (
        "https://aiplatform.googleapis.com/v1/projects/test-project/locations/global/"
        f"publishers/google/models/{model}:generateContent"
    )
    assert request.headers["authorization"] == "Bearer synthetic-adc-initial-token"
    assert "x-goog-api-key" not in request.headers
    part = {"text": parameters["prompt"]}
    if style is not None:
        part["speechMetadata"] = {"style": style}
    config = {"responseModalities": ["AUDIO"]}
    if voice is not None:
        config["speechConfig"] = {"voiceConfig": {"voice": voice}}
    assert json.loads(request.content) == {
        "contents": [{"role": "user", "parts": [part]}],
        "generationConfig": config,
    }
    output = tmp_path / "output/v1-1/greeting_v1-1-1.wav"
    assert YAML(typ="safe").load(result.stdout) == {
        "request_id": None,
        "status": "completed",
        "takes": [
            {
                "take": 1,
                "request_id": None,
                "batches": [{"batch": 1, "file_path": str(output)}],
            }
        ],
    }
    assert output.read_bytes() == data
    assert list(output.parent.iterdir()) == [output]
    assert path.read_bytes() == original


@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.req("SP-GEVANNI-30")
@pytest.mark.parametrize("model", TTS_MODELS)
def test_vertex_tts_preserves_dialogue_turns_styles_and_each_speakers_voice(
    tmp_path, write_job, adc, speech_response, model
):
    """Two-speaker TTS assigns each voice and preserves ordered turns with per-turn styles."""
    from gevanni.cli import create_app

    path = write_job(model, {"speakers": TTS_SPEAKERS, "turns": TTS_TURNS}, slug="dialogue")
    requests = []
    data, response = speech_response

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json=response)

    result = CliRunner().invoke(
        create_app(transport=httpx.MockTransport(respond)),
        ["vertex-ai", "run", "-c", str(path)],
    )
    assert result.exit_code == 0, result.output
    assert len(requests) == 1
    assert requests[0].url.path.endswith(f"/{model}:generateContent")
    assert json.loads(requests[0].content) == {
        "contents": [
            {
                "role": "user",
                "parts": [
                    {"text": "How was your weekend?", "speechMetadata": {"speaker": "Joe"}},
                    {
                        "text": "It was great, thanks.",
                        "speechMetadata": {"speaker": "Jane", "style": "excited"},
                    },
                    {
                        "text": "Glad to hear it.",
                        "speechMetadata": {"speaker": "Joe", "style": "cheerful and friendly"},
                    },
                ],
            }
        ],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "multiSpeakerVoiceConfig": {
                    "speakerVoiceConfigs": [
                        {"speaker": "Joe", "voiceConfig": {"voice": "Puck"}},
                        {"speaker": "Jane", "voiceConfig": {"voice": "Kore"}},
                    ]
                }
            },
        },
    }
    payload = YAML(typ="safe").load(result.stdout)
    output = tmp_path / "output/v1-1/dialogue_v1-1-1.wav"
    assert payload["request_id"] is None
    assert payload["takes"][0]["request_id"] is None
    assert payload["takes"][0]["batches"] == [{"batch": 1, "file_path": str(output)}]
    assert output.read_bytes() == data


@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.req("SP-GEVANNI-30")
@pytest.mark.parametrize("model", TTS_MODELS)
@pytest.mark.parametrize("operation", ["validate", "run"])
@pytest.mark.parametrize(
    "parameters,field",
    [
        ({}, "prompt"),
        ({"prompt": ""}, "prompt"),
        ({"prompt": "hello", "speakers": TTS_SPEAKERS, "turns": TTS_TURNS}, "prompt"),
        ({"prompt": "hello", "speakers": TTS_SPEAKERS}, "prompt"),
        ({"prompt": "hello", "turns": TTS_TURNS}, "prompt"),
        ({"speakers": TTS_SPEAKERS}, "turns"),
        ({"turns": TTS_TURNS}, "speakers"),
        ({"speakers": TTS_SPEAKERS[:1], "turns": TTS_TURNS}, "speakers"),
        (
            {"speakers": [*TTS_SPEAKERS, {"name": "Sam", "voice": "Puck"}], "turns": TTS_TURNS},
            "speakers",
        ),
        ({"speakers": [TTS_SPEAKERS[0], TTS_SPEAKERS[0]], "turns": TTS_TURNS}, "names"),
        ({"speakers": [{"name": "Joe"}, TTS_SPEAKERS[1]], "turns": TTS_TURNS}, "voice"),
        ({"speakers": TTS_SPEAKERS, "turns": [{"speaker": "Sam", "text": "hello"}]}, "speaker"),
        ({"speakers": TTS_SPEAKERS, "turns": []}, "turns"),
        ({"speakers": TTS_SPEAKERS, "turns": [{"speaker": "Joe", "text": ""}]}, "text"),
        ({"speakers": TTS_SPEAKERS, "turns": TTS_TURNS, "voice": "Kore"}, "voice"),
        ({"speakers": TTS_SPEAKERS, "turns": TTS_TURNS, "style": "calm"}, "style"),
        ({"prompt": "hello", "seed": 42}, "seed"),
        ({"prompt": "hello", "speechConfig": {}}, "speechConfig"),
        (
            {"speakers": [{"name": "Joe", "voice": ""}, TTS_SPEAKERS[1]], "turns": TTS_TURNS},
            "voice",
        ),
        (
            {
                "speakers": TTS_SPEAKERS,
                "turns": [{"speaker": "Joe", "text": "hello", "voice": "Kore"}],
            },
            "voice",
        ),
    ],
)
def test_vertex_tts_rejects_invalid_speech_jobs_before_authentication_or_submission(
    tmp_path, write_job, adc, model, operation, parameters, field
):
    """Invalid speech modes, speaker assignments and unsupported fields fail before ADC or HTTP."""
    from gevanni.cli import create_app

    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(500)

    result = CliRunner().invoke(
        create_app(transport=httpx.MockTransport(respond)),
        ["vertex-ai", operation, "-c", str(write_job(model, parameters))],
    )
    assert result.exit_code == 1
    assert "Unknown model" not in result.stderr
    assert field in result.stderr
    assert requests == []
    assert adc[1] == []
    assert not (tmp_path / "output").exists()


@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.req("SP-GEVANNI-30")
@pytest.mark.parametrize("model", TTS_MODELS)
@pytest.mark.parametrize(
    "parameters", [{"prompt": "hello"}, {"speakers": TTS_SPEAKERS, "turns": TTS_TURNS}]
)
def test_vertex_tts_validate_accepts_both_speech_modes_without_loading_adc(
    write_job, adc, model, parameters
):
    """Both TTS models validate a transcript or dialogue locally without ADC or API access."""
    from gevanni.cli import create_app

    def respond(request):
        raise AssertionError("Validation must not call the API")

    result = CliRunner().invoke(
        create_app(transport=httpx.MockTransport(respond)),
        ["vertex-ai", "validate", "-c", str(write_job(model, parameters))],
    )
    assert result.exit_code == 0, result.output
    assert model in result.stdout
    assert adc[1] == []


@pytest.fixture
def lyria_response():
    clips = []
    for frame in (1, 2, 3, 4):
        stream = BytesIO()
        with wave.open(stream, "wb") as audio:
            audio.setnchannels(2)
            audio.setsampwidth(2)
            audio.setframerate(48000)
            audio.writeframes(bytes([frame, 0]) * 4)
        clips.append(stream.getvalue())
    return clips


@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-24")
@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.req("SP-GEVANNI-30")
@pytest.mark.parametrize(
    "optional,instance_fields,api_parameters,returned_clips",
    [
        ({}, {}, {}, 1),
        ({"seed": 0}, {"seed": 0}, {}, 1),
        (
            {"seed": 98765, "negative_prompt": "drums, electric guitar"},
            {"seed": 98765, "negative_prompt": "drums, electric guitar"},
            {},
            1,
        ),
        ({"sample_count": 1}, {}, {"sample_count": 1}, 1),
        (
            {"sample_count": 4, "negative_prompt": "vocals"},
            {"negative_prompt": "vocals"},
            {"sample_count": 4},
            4,
        ),
        ({"sample_count": 4}, {}, {"sample_count": 4}, 2),
    ],
)
def test_vertex_lyria_submits_predict_fields_and_saves_every_returned_wav(
    tmp_path,
    write_job,
    adc,
    lyria_response,
    optional,
    instance_fields,
    api_parameters,
    returned_clips,
):
    """Lyria sends predict fields, saves returned WAVs unchanged and reports null recovery IDs."""
    from gevanni.cli import create_app

    prompt = "A calm acoustic folk song with a gentle guitar melody and soft strings."
    path = write_job("lyria-002", {"prompt": prompt, **optional}, slug="music")
    original = path.read_bytes()
    clips = lyria_response[:returned_clips]
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "predictions": [
                    {"audioContent": base64.b64encode(clip).decode(), "mimeType": "audio/wav"}
                    for clip in clips
                ],
                "deployedModelId": "deployment-is-not-an-interaction-id",
                "model": (
                    "projects/test-project/locations/global/publishers/google/models/lyria-002"
                ),
                "modelDisplayName": "Lyria 2",
            },
        )

    result = CliRunner().invoke(
        create_app(transport=httpx.MockTransport(respond)),
        ["vertex-ai", "run", "-c", str(path)],
    )
    assert result.exit_code == 0, result.output
    assert len(requests) == 1
    request = requests[0]
    assert request.method == "POST"
    assert str(request.url) == (
        "https://aiplatform.googleapis.com/v1/projects/test-project/locations/global/"
        "publishers/google/models/lyria-002:predict"
    )
    assert request.headers["authorization"] == "Bearer synthetic-adc-initial-token"
    assert "x-goog-api-key" not in request.headers
    assert json.loads(request.content) == {
        "instances": [{"prompt": prompt, **instance_fields}],
        "parameters": api_parameters,
    }
    outputs = [
        tmp_path / f"output/v1-1/music_v1-1-{batch}.wav" for batch in range(1, len(clips) + 1)
    ]
    assert YAML(typ="safe").load(result.stdout) == {
        "request_id": None,
        "status": "completed",
        "takes": [
            {
                "take": 1,
                "request_id": None,
                "batches": [
                    {"batch": batch, "file_path": str(output)}
                    for batch, output in enumerate(outputs, start=1)
                ],
            }
        ],
    }
    assert [output.read_bytes() for output in outputs] == clips
    assert set(outputs[0].parent.iterdir()) == set(outputs)
    assert path.read_bytes() == original


@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.req("SP-GEVANNI-30")
@pytest.mark.parametrize("operation", ["validate", "run"])
@pytest.mark.parametrize(
    "parameters,field",
    [
        ({}, "prompt"),
        ({"prompt": ""}, "prompt"),
        ({"prompt": "Folk music", "seed": 0, "sample_count": 1}, "seed"),
        ({"prompt": "Folk music", "sample_count": 0}, "sample_count"),
        ({"prompt": "Folk music", "sample_count": 5}, "sample_count"),
        ({"prompt": "Folk music", "sample_count": 1.5}, "sample_count"),
        ({"prompt": "Folk music", "sample_count": "2"}, "sample_count"),
        ({"prompt": "Folk music", "sample_count": True}, "sample_count"),
        ({"prompt": "Folk music", "seed": 1.5}, "seed"),
        ({"prompt": "Folk music", "seed": True}, "seed"),
        ({"prompt": "Folk music", "negative_prompt": 123}, "negative_prompt"),
        ({"prompt": "Folk music", "instances": []}, "instances"),
    ],
)
def test_vertex_lyria_rejects_invalid_music_jobs_before_authentication_or_submission(
    tmp_path, write_job, adc, operation, parameters, field
):
    """Invalid Lyria fields and seed with sample_count fail before ADC or HTTP access."""
    from gevanni.cli import create_app

    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(500)

    result = CliRunner().invoke(
        create_app(transport=httpx.MockTransport(respond)),
        ["vertex-ai", operation, "-c", str(write_job("lyria-002", parameters))],
    )
    assert result.exit_code == 1
    assert "Unknown model" not in result.stderr
    assert field in result.stderr
    assert requests == []
    assert adc[1] == []
    assert not (tmp_path / "output").exists()


@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-30")
def test_vertex_lyria_validate_works_without_adc_or_project(write_job, adc, monkeypatch):
    """A Lyria music job validates locally without project configuration or ADC."""
    from gevanni.cli import create_app

    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT")

    def respond(request):
        raise AssertionError("Validation must not call the API")

    result = CliRunner().invoke(
        create_app(transport=httpx.MockTransport(respond)),
        ["vertex-ai", "validate", "-c", str(write_job("lyria-002", {"prompt": "Folk music"}))],
    )
    assert result.exit_code == 0, result.output
    assert "lyria-002" in result.stdout
    assert adc[1] == []


@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.req("SP-GEVANNI-30")
@pytest.mark.parametrize(
    "audio_field,mime_type,extension",
    [
        ("bytesBase64Encoded", None, ".wav"),
        ("audioContent", None, ".wav"),
        ("bytesBase64Encoded", "audio/mpeg", ".mp3"),
    ],
)
def test_vertex_lyria_saves_observed_audio_field_and_defaults_missing_mime_to_wav(
    tmp_path, write_job, adc, lyria_response, audio_field, mime_type, extension
):
    """Lyria saves either audio field as WAV by default, or uses the supplied MIME."""
    from gevanni.cli import create_app

    audio = lyria_response[0] if extension == ".wav" else b"ID3 synthetic music"
    prediction = {audio_field: base64.b64encode(audio).decode()}
    if mime_type is not None:
        prediction["mimeType"] = mime_type
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json={"predictions": [prediction]})

    result = CliRunner().invoke(
        create_app(transport=httpx.MockTransport(respond)),
        ["vertex-ai", "run", "-c", str(write_job("lyria-002", slug="music"))],
    )
    assert result.exit_code == 0, result.output
    assert len(requests) == 1
    payload = YAML(typ="safe").load(result.stdout)
    output = tmp_path / f"output/v1-1/music_v1-1-1{extension}"
    assert payload == {
        "request_id": None,
        "status": "completed",
        "takes": [
            {
                "take": 1,
                "request_id": None,
                "batches": [{"batch": 1, "file_path": str(output)}],
            }
        ],
    }
    assert output.read_bytes() == audio
    assert list(output.parent.iterdir()) == [output]


@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.req("SP-GEVANNI-30")
@pytest.mark.parametrize("include_valid_prediction", [False, True])
def test_vertex_lyria_rejects_predictions_without_audio_with_a_clear_diagnostic(
    tmp_path, write_job, adc, lyria_response, include_valid_prediction
):
    """A prediction without audio fails the whole response with an audio-field diagnostic."""
    from gevanni.cli import create_app

    predictions = [{"mimeType": "audio/wav"}]
    if include_valid_prediction:
        predictions.insert(0, {"bytesBase64Encoded": base64.b64encode(lyria_response[0]).decode()})
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json={"predictions": predictions})

    result = CliRunner().invoke(
        create_app(transport=httpx.MockTransport(respond)),
        ["vertex-ai", "run", "-c", str(write_job("lyria-002"))],
    )
    assert result.exit_code == 1
    assert len(requests) == 1
    assert result.stdout == ""
    assert "Lyria" in result.stderr
    assert "audio" in result.stderr
    assert "bytesBase64Encoded" in result.stderr
    assert "audioContent" in result.stderr
    assert not (tmp_path / "output").exists()
