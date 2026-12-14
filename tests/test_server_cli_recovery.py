"""Provider recovery and typed cancellation through the standard HTTP service."""

import json
from email.message import Message
from pathlib import Path

import httpx
import pytest
from test_cli_gemini_models import (
    IMAGE_MODELS,
    MUSIC_MODELS,
    TTS_MODELS,
    inline,
    interaction,
    saved,
)
from test_cli_gemini_models import wav as wav
from test_cli_vertex_ai import adc as adc
from test_fal import TEXT
from test_topaz import EXTERNAL_DESTINATIONS
from typer.testing import CliRunner


def restored(service, provider, operation, request_id, *, model=None, **fields):
    return service.client.post(
        f"/api/providers/{provider}/{operation}",
        json={"reference": {"request_id": request_id, "model": model, **fields}},
    )


def files(service, payload):
    downloaded = []
    for artifact in payload["artifacts"]:
        response = service.client.get(artifact["url"])
        assert response.status_code == 200
        headers = Message()
        headers["Content-Disposition"] = response.headers["Content-Disposition"]
        downloaded.append((Path(headers.get_filename()).suffix, response.content))
    return downloaded


@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-194")
@pytest.mark.parametrize("operation", ["run", "recover", "cancel"])
def test_missing_service_api_key_fails_without_provider_access(
    write_job, monkeypatch, operation, cli_service
):
    """Generation and operations on existing references diagnose missing credentials locally."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    sent = []

    def respond(request):
        sent.append(request)
        return httpx.Response(500)

    service = cli_service(transport=httpx.MockTransport(respond))
    if operation == "run":
        from test_cli import cli_app

        path = write_job()
        result = CliRunner().invoke(
            cli_app(),
            [
                "gemini",
                "run",
                "-c",
                str(path),
                "--server",
                service.url,
                "--out",
                str(path.parent / "reports"),
            ],
        )
        assert result.exit_code == 1
        assert "credentials" in result.stderr.lower()
    else:
        response = restored(service, "gemini", operation, "image-001")
        assert response.status_code == 503
        assert response.json()["error"]["reason"] == "unconfigured"
    assert sent == []


@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.req("SP-GEVANNI-174")
@pytest.mark.req("SP-GEVANNI-176")
@pytest.mark.parametrize("status", ["in_progress", "completed", "failed", "cancelled"])
def test_recovery_retrieves_one_interaction_and_saves_only_completed_output(
    raw_response, monkeypatch, status, cli_service
):
    """Recovery reports pending or terminal states and stores media after completion."""
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    sent = []
    payload = raw_response("image_create")
    payload["status"] = status

    def respond(request):
        sent.append(request)
        return httpx.Response(200, json=payload)

    service = cli_service(transport=httpx.MockTransport(respond))
    response = restored(service, "gemini", "recover", "image-001")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["result"]["status"] == status
    assert [(request.method, request.url.path) for request in sent] == [
        ("GET", "/v1beta/interactions/image-001")
    ]
    assert files(service, payload) == (
        [(".png", b"generated image")] if status == "completed" else []
    )


@pytest.mark.req("SP-GEVANNI-3")
@pytest.mark.req("SP-GEVANNI-176")
def test_cancel_posts_to_interaction_cancel_endpoint(monkeypatch, cli_service):
    """A typed cancellation needs only the saved reference to call the correct operation."""
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    sent = []

    def respond(request):
        sent.append(request)
        return httpx.Response(200, json={"id": "video-001", "status": "cancelled", "steps": []})

    service = cli_service(transport=httpx.MockTransport(respond))
    response = restored(service, "gemini", "cancel", "video-001")
    assert response.status_code == 200, response.text
    assert response.json()["result"]["request_id"] == "video-001"
    assert response.json()["result"]["status"] == "cancelled"
    assert [(request.method, request.url.path) for request in sent] == [
        ("POST", "/v1beta/interactions/video-001/cancel")
    ]


@pytest.mark.req("SP-GEVANNI-6")
@pytest.mark.req("SP-GEVANNI-176")
@pytest.mark.req("SP-GEVANNI-194")
@pytest.mark.parametrize("operation", ["recover", "cancel"])
@pytest.mark.parametrize("custom_endpoint", [False, True])
def test_vertex_reference_operations_use_the_current_endpoint(
    raw_response, adc, monkeypatch, operation, custom_endpoint, cli_service
):
    """Vertex uses the configured endpoint, location and escaped provider ID for typed requests."""
    if custom_endpoint:
        monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "eu")
        monkeypatch.setenv("GOOGLE_VERTEX_BASE_URL", "https://vertex.test/prefix/")
    sent = []

    def respond(request):
        sent.append(request)
        payload = (
            raw_response("video_get")
            if operation == "recover"
            else {"id": "video-001", "status": "cancelled"}
        )
        return httpx.Response(200, json=payload)

    service = cli_service(transport=httpx.MockTransport(respond))
    response = restored(
        service,
        "vertex-ai",
        operation,
        "video/with?reserved#characters",
        model="gemini-omni-1.2-flash",
    )
    assert response.status_code == 200, response.text
    (request,) = sent
    endpoint = (
        "https://vertex.test/prefix" if custom_endpoint else "https://aiplatform.googleapis.com"
    )
    location = "eu" if custom_endpoint else "global"
    suffix = "" if operation == "recover" else "/cancel"
    assert str(request.url) == (
        f"{endpoint}/v1/projects/test-project/locations/{location}/interactions/"
        f"video%2Fwith%3Freserved%23characters{suffix}"
    )
    assert request.method == ("GET" if operation == "recover" else "POST")
    assert request.headers["authorization"] == "Bearer synthetic-adc-initial-token"
    assert "x-litellm-model" not in request.headers
    if operation == "recover":
        assert files(service, response.json()) == [(".mp4", b"generated video")]
    else:
        assert response.json()["result"]["status"] == "cancelled"


@pytest.mark.req("SP-GEVANNI-51")
@pytest.mark.req("SP-GEVANNI-70")
@pytest.mark.req("SP-GEVANNI-176")
@pytest.mark.parametrize(
    ("content_type", "filename", "data", "expected_mime", "suffix"),
    [
        ("audio/wav", "speech.wav", b"WAV", "audio/wav", ".wav"),
        ("model/gltf-binary", "scene.glb", b"GLB", "model/gltf-binary", ".glb"),
        ("application/octet-stream", "scene.glb", b"GLB", None, ".glb"),
        ("application/octet-stream; charset=binary", "scene.glb", b"GLB", None, ".glb"),
        (None, "scene.glb", b"GLB", None, ".glb"),
    ],
)
def test_recovered_output_keeps_provider_mime_and_extension(
    monkeypatch, cli_service, content_type, filename, data, expected_mime, suffix
):
    """Recovered streams retain their format even when the MIME is absent or generic."""
    monkeypatch.setenv("FAL_KEY", "test-key")
    file = {"url": "https://cdn.test/download", "file_name": filename}
    if content_type is not None:
        file["content_type"] = content_type

    def respond(request):
        if request.url.host == "cdn.test":
            return httpx.Response(200, content=data)
        if request.url.path.endswith("/status"):
            return httpx.Response(200, json={"status": "COMPLETED"})
        return httpx.Response(200, json={"outputs": {"media": file}})

    service = cli_service(transport=httpx.MockTransport(respond))
    response = restored(service, "fal", "recover", "stored", model=TEXT)
    assert response.status_code == 200, response.text
    (artifact,) = response.json()["artifacts"]
    assert artifact["mime_type"] == expected_mime
    assert artifact["extension_hint"] == suffix
    downloaded = service.client.get(artifact["url"])
    assert downloaded.headers["content-type"] == (expected_mime or "application/octet-stream")
    assert downloaded.content == data


@pytest.mark.req("SP-GEVANNI-47")
@pytest.mark.req("SP-GEVANNI-50")
@pytest.mark.req("SP-GEVANNI-176")
@pytest.mark.parametrize("access_mode", ["presigned_url", "assume_role"])
def test_recovery_returns_external_delivery_without_reopening_input(
    tmp_path, monkeypatch, access_mode, cli_service
):
    """Topaz returns the external receipt without downloading a file or reading source media."""
    monkeypatch.setenv("TOPAZ_API_KEY", "synthetic-key")
    monkeypatch.setenv("TOPAZ_BASE_URL", "https://topaz.test")
    external, destination = EXTERNAL_DESTINATIONS[access_mode]
    sent = []

    def respond(request):
        sent.append(request)
        assert request.method == "GET"
        assert request.url == "https://topaz.test/video/accepted-video/status"
        assert request.headers["X-API-Key"] == "synthetic-key"
        return httpx.Response(200, json={"status": "complete"})

    service = cli_service(transport=httpx.MockTransport(respond))
    response = restored(
        service,
        "topaz",
        "recover",
        "accepted-video",
        model="topaz/proteus",
        external_destination=external.get("presigned_url", destination),
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["artifacts"] == []
    assert payload["result"]["status"] == "completed"
    receipt = payload["result"]["receipt"]
    assert receipt["destination"] == destination
    assert receipt["metadata"]["access_mode"] == access_mode
    assert "synthetic-key" not in response.text
    assert "private-signature" not in response.text
    assert len(sent) == 1
    assert not (tmp_path / "removed.mp4").exists()


@pytest.fixture
def gemini_server(monkeypatch, create_cli):
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-gemini-key")
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", "https://gemini.test/")

    def start(response):
        sent = []

        def respond(request):
            sent.append(request)
            return httpx.Response(200, json=response)

        app = create_cli(transport=httpx.MockTransport(respond))
        return app, create_cli.service(), sent

    return start


@pytest.mark.req("SP-GEVANNI-32")
@pytest.mark.req("SP-GEVANNI-33")
@pytest.mark.req("SP-GEVANNI-176")
@pytest.mark.parametrize("model", [*IMAGE_MODELS, *TTS_MODELS, *MUSIC_MODELS])
def test_recovery_uses_response_media_policy_without_generation_inputs(gemini_server, wav, model):
    """The typed route selects images, speech or music without a local job or input."""
    if model in IMAGE_MODELS:
        part, expected = inline("image", "image/png", b"image"), [(".png", b"image")]
    elif model in TTS_MODELS:
        part, expected = inline("audio", "audio/wav", wav), [(".wav", wav)]
    else:
        part = inline("audio", "audio/mpeg", b"ID3 music")
        expected = [(".mp3", b"ID3 music"), (".txt", "歌詞".encode())]
    _, service, sent = gemini_server(interaction(model, [part, {"type": "text", "text": "歌詞"}]))
    response = restored(service, "gemini", "recover", "generated-001", model=model)
    assert response.status_code == 200, response.text
    assert files(service, response.json()) == expected
    assert [(request.method, str(request.url)) for request in sent] == [
        ("GET", "https://gemini.test/v1beta/interactions/generated-001")
    ]


@pytest.mark.req("SP-GEVANNI-75")
@pytest.mark.req("SP-GEVANNI-188")
@pytest.mark.parametrize("model", [*IMAGE_MODELS, *TTS_MODELS, *MUSIC_MODELS])
@pytest.mark.parametrize("operation", ["run", "recover"])
@pytest.mark.parametrize("has_value", [False, True])
def test_completed_generation_without_media_uses_any_returned_value(
    write_job, gemini_server, model, operation, has_value
):
    """A completed response uses JSON for returned values, or fails if it has no output."""
    value = [{"type": "text", "text": "A model answer"}] if has_value else []
    provider_payload = interaction(model, value)
    app, service, sent = gemini_server(provider_payload)
    if operation == "run":
        result = CliRunner().invoke(app, ["gemini", "run", "-c", str(write_job(model))])
        assert result.exit_code == (0 if has_value else 1), result.output
        if has_value:
            result.client = service.client
            [(suffix, data)] = saved(result)
        else:
            assert json.loads(result.stdout)["tasks"][0]["artifacts"] == []
    else:
        response = restored(service, "gemini", "recover", "generated-001", model=model)
        assert response.status_code == (200 if has_value else 502), response.text
        if has_value:
            [(suffix, data)] = files(service, response.json())
        else:
            assert response.json()["error"]["type"] == "accepted_interaction"
    assert len(sent) == 1
    if has_value:
        assert suffix == ".json"
        assert json.loads(data) == {
            "steps": [step for step in provider_payload["steps"] if step["type"] == "model_output"]
        }


@pytest.mark.req("SP-GEVANNI-5")
@pytest.mark.req("SP-GEVANNI-32")
@pytest.mark.parametrize("operation", ["run", "recover"])
@pytest.mark.parametrize("data", [None, "invalid!", ""])
def test_music_with_invalid_or_empty_audio_fails_without_saving_lyrics(
    write_job, gemini_server, operation, data
):
    """Invalid music streams fail without completing a lyrics-only artifact."""
    app, service, sent = gemini_server(
        interaction(
            "lyria-3.5",
            [{"type": "text", "text": "Lyrics"}],
            [{"type": "audio", "mime_type": "audio/mpeg", "data": data}],
        )
    )
    if operation == "run":
        result = CliRunner().invoke(app, ["gemini", "run", "-c", str(write_job("lyria-3.5"))])
        assert result.exit_code == 1, result.output
        assert json.loads(result.stdout)["tasks"][0]["artifacts"] == []
    else:
        response = restored(service, "gemini", "recover", "generated-001", model="lyria-3.5")
        assert response.status_code == 502, response.text
        assert response.json()["error"]["type"] == "generation_error"
        assert not list((service.root / "cache").iterdir())
    assert len(sent) == 1
