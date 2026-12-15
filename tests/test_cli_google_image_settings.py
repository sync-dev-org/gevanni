"""CLI integration tests for google image settings."""

import base64
import json

import google.auth
import httpx
import pytest
from google.auth.credentials import AnonymousCredentials
from server_fixtures import upload_input
from test_google_image_settings import (
    INVALID,
    MODELS,
    SAFETY,
    SEARCH_CASES,
    THINKING_LEVELS,
    VERTEX_SAFETY,
)
from typer.testing import CliRunner


@pytest.fixture
def image_cli(monkeypatch, create_cli):
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-key")
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", "https://gemini.test")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "test-project")
    monkeypatch.setenv("GOOGLE_VERTEX_BASE_URL", "https://vertex.test")
    monkeypatch.setattr(google.auth, "default", lambda **kwargs: (AnonymousCredentials(), None))
    requests = []
    data = base64.b64encode(b"generated image").decode()

    def respond(request):
        requests.append(request)
        if request.url.path.endswith("/interactions"):
            payload = {
                "id": "image-001",
                "status": "completed",
                "steps": [
                    {
                        "type": "model_output",
                        "content": [{"type": "image", "mime_type": "image/png", "data": data}],
                    }
                ],
            }
        else:
            payload = {
                "candidates": [
                    {
                        "content": {
                            "parts": [{"inlineData": {"mimeType": "image/png", "data": data}}]
                        }
                    }
                ]
            }
        return httpx.Response(200, json=payload)

    app = create_cli(transport=httpx.MockTransport(respond))

    def invoke(provider, operation, path):
        return CliRunner().invoke(app, [provider, operation, "-c", str(path)])

    return (invoke, requests)


@pytest.mark.req("SP-GEVANNI-60")
@pytest.mark.parametrize("provider", ["gemini", "vertex-ai"])
def test_image_job_validates_local_media_by_filename(tmp_path, write_job, image_cli, provider):
    """Both commands accept 3GPP video and APNG and JFIF images and reject text as video."""
    for filename in ("clip.3gp", "animation.apng", "photo.jfif", "notes.txt"):
        (tmp_path / filename).write_bytes(filename.encode())
    parameters = {
        "prompt": "Draw a scene from the references",
        "images": ["animation.apng", "photo.jfif"],
        "videos": ["clip.3gp"],
    }
    invoke, requests = image_cli
    model = "gemini-nano-banana-2.1"

    valid = invoke(provider, "validate", write_job(model, parameters))
    assert valid.exit_code == 0, valid.output

    invalid = invoke(provider, "validate", write_job(model, parameters | {"videos": ["notes.txt"]}))
    assert invalid.exit_code == 1, invalid.output
    assert "videos[0]" in invalid.stderr and "video file" in invalid.stderr
    assert requests == []


@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-60")
@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.parametrize("provider", ["gemini", "vertex-ai"])
@pytest.mark.parametrize("model", MODELS)
def test_image_jobs_send_pdf_instruction_safety_and_thinking(
    tmp_path, write_job, image_cli, monkeypatch, provider, model, create_cli
):
    """Both commands validate the same settings, read uploaded PDFs and send API fields."""
    (tmp_path / "brief.pdf").write_bytes(b"%PDF-1.7 brief")
    (tmp_path / "ref.png").write_bytes(b"reference image")
    client = create_cli.service().client
    parameters = {
        "prompt": "Draw the brief",
        "images": [upload_input(client, tmp_path / "ref.png")],
        "documents": [upload_input(client, tmp_path / "brief.pdf")],
        "system_instruction": "Use the brand colors.",
        "safety_settings": SAFETY,
        "aspect_ratio": "16:9",
    }
    if model != MODELS[4]:
        parameters["thinking_level"] = "high"
    if provider == "gemini":
        parameters["seed"] = 0
    path = write_job(model, parameters)
    original = path.read_bytes()
    monkeypatch.chdir(tmp_path.parent)
    invoke, requests = image_cli
    validated = invoke(provider, "validate", path)
    assert validated.exit_code == 0, validated.output
    assert requests == []
    result = invoke(provider, "run", path)
    assert result.exit_code == 0, result.output
    assert len(requests) == 1
    encoded_image = base64.b64encode(b"reference image").decode()
    encoded_pdf = base64.b64encode(b"%PDF-1.7 brief").decode()
    if provider == "gemini":
        config = {"seed": 0}
        if model != MODELS[4]:
            config["thinking_level"] = "high"
        expected = {
            "model": model,
            "input": [
                {
                    "type": "user_input",
                    "content": [
                        {"type": "text", "text": "Draw the brief"},
                        {"type": "image", "mime_type": "image/png", "data": encoded_image},
                        {"type": "document", "mime_type": "application/pdf", "data": encoded_pdf},
                    ],
                }
            ],
            "response_format": {"type": "image", "aspect_ratio": "16:9"},
            "generation_config": config,
            "system_instruction": parameters["system_instruction"],
            "safety_settings": SAFETY,
        }
    else:
        config = {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": "16:9"}}
        if model != MODELS[4]:
            config["thinkingConfig"] = {"thinkingLevel": "HIGH"}
        expected = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"text": "Draw the brief"},
                        {"inlineData": {"mimeType": "image/png", "data": encoded_image}},
                        {"inlineData": {"mimeType": "application/pdf", "data": encoded_pdf}},
                    ],
                }
            ],
            "generationConfig": config,
            "systemInstruction": {"parts": [{"text": parameters["system_instruction"]}]},
            "safetySettings": VERTEX_SAFETY,
        }
    assert json.loads(requests[0].content) == expected
    assert path.read_bytes() == original


@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-60")
@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.parametrize("provider", ["gemini", "vertex-ai"])
@pytest.mark.parametrize("model,search_types,vertex_search", SEARCH_CASES)
def test_image_jobs_map_web_and_image_search(
    write_job, image_cli, provider, model, search_types, vertex_search
):
    """Google Search preserves the selected search types and omits an unspecified selection."""
    tool = {"type": "google_search"}
    if search_types is not None:
        tool["search_types"] = search_types
    path = write_job(model, {"prompt": "Draw a butterfly", "tools": [tool]})
    invoke, requests = image_cli
    validated = invoke(provider, "validate", path)
    assert validated.exit_code == 0, validated.output
    result = invoke(provider, "run", path)
    assert result.exit_code == 0, result.output
    assert len(requests) == 1
    body = json.loads(requests[0].content)
    if provider == "gemini":
        assert body == {
            "model": model,
            "input": [
                {"type": "user_input", "content": [{"type": "text", "text": "Draw a butterfly"}]}
            ],
            "response_format": {"type": "image"},
            "tools": [tool],
        }
    else:
        assert body == {
            "contents": [{"role": "user", "parts": [{"text": "Draw a butterfly"}]}],
            "generationConfig": {"responseModalities": ["IMAGE"]},
            "tools": [{"googleSearch": vertex_search}],
        }


@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-60")
@pytest.mark.parametrize("provider", ["gemini", "vertex-ai"])
@pytest.mark.parametrize(
    "model,level", [(m, level) for m, levels in THINKING_LEVELS for level in levels]
)
def test_each_image_model_sends_its_documented_thinking_levels(
    write_job, image_cli, provider, model, level
):
    """Every documented thinking level validates locally and is sent without an implicit seed."""
    invoke, requests = image_cli
    path = write_job(model, {"prompt": "p", "thinking_level": level})
    result = invoke(provider, "validate", path)
    assert result.exit_code == 0, result.output
    assert requests == []
    result = invoke(provider, "run", path)
    assert result.exit_code == 0, result.output
    assert len(requests) == 1
    body = json.loads(requests[0].content)
    if provider == "gemini":
        assert body["generation_config"] == {"thinking_level": level}
    else:
        assert body["generationConfig"] == {
            "responseModalities": ["IMAGE"],
            "thinkingConfig": {"thinkingLevel": level.upper()},
        }


@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-60")
@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.parametrize("provider", ["gemini", "vertex-ai"])
@pytest.mark.parametrize("operation", ["validate", "run"])
@pytest.mark.parametrize("model,extra,field", INVALID)
def test_invalid_image_settings_fail_before_api_access(
    tmp_path, write_job, image_cli, provider, operation, model, extra, field, create_cli
):
    """Unsupported thinking and search, malformed settings and invalid PDFs fail locally."""
    (tmp_path / "ref.png").write_bytes(b"reference")
    (tmp_path / "unknown.extension").write_bytes(b"unknown MIME")
    (tmp_path / "directory.pdf").mkdir()
    invoke, requests = image_cli
    if "documents" in extra:
        path = tmp_path / extra["documents"][0]
        if path.is_file():
            extra = {"documents": [upload_input(create_cli.service().client, path)]}
    result = invoke(provider, operation, write_job(model, {"prompt": "p", **extra}))
    assert result.exit_code == 1
    assert field in result.stderr, result.output
    assert requests == []
