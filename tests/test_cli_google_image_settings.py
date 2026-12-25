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

from gevanni.core import Job, JobValidationError, Session


@pytest.fixture
def image_cli(tmp_path, monkeypatch, create_cli):
    marker = tmp_path / "test-adc.json"
    marker.write_text("{}", encoding="utf-8")
    monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", str(marker))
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
        "safety_settings": (
            SAFETY
            if provider == "gemini"
            else [item for item in SAFETY if item["type"] != "jailbreak"]
        ),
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
            "safetySettings": [
                item for item in VERTEX_SAFETY if item["category"] != "HARM_CATEGORY_JAILBREAK"
            ],
        }
    assert json.loads(requests[0].content) == expected
    assert path.read_bytes() == original


@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-60")
@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.req("SP-GEVANNI-43")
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
        seed = json.loads(result.stdout)["tasks"][0]["seed"]
        assert 0 <= seed <= 2**31 - 1
        assert body == {
            "model": model,
            "input": [
                {"type": "user_input", "content": [{"type": "text", "text": "Draw a butterfly"}]}
            ],
            "response_format": {"type": "image"},
            "generation_config": {"seed": seed},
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
@pytest.mark.req("SP-GEVANNI-43")
@pytest.mark.parametrize("provider", ["gemini", "vertex-ai"])
@pytest.mark.parametrize(
    "model,level", [(m, level) for m, levels in THINKING_LEVELS for level in levels]
)
def test_each_image_model_sends_its_documented_thinking_levels(
    write_job, image_cli, provider, model, level
):
    """Every documented thinking level is sent alongside any applicable automatic seed."""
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
        generation_config = body["generation_config"]
        seed = generation_config.pop("seed")
        assert 0 <= seed <= 2**31 - 1
        assert json.loads(result.stdout)["tasks"][0]["seed"] == seed
        assert generation_config == {"thinking_level": level}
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


def _assert_media_count(
    image_cli, client, write_job, provider, model, field, path, count, *, valid
):
    invoke, requests = image_cli
    session = Session(provider)
    parameters = {"prompt": "Draw the references", field: [str(path)] * count}
    job = Job(app_id=model, parameters=parameters)
    if valid:
        assert session.validate(job).app_id == model
    else:
        with pytest.raises(JobValidationError) as error:
            session.validate(job)
        assert [issue.location for issue in error.value.issues] == [(field,)]

    upload = upload_input(client, path)
    payload = {"app_id": model, "parameters": parameters | {field: [upload] * count}}
    response = client.post(f"/api/providers/{provider}/jobs/validate", json=payload)
    assert response.status_code == (200 if valid else 422), response.text
    if not valid:
        assert [issue["location"] for issue in response.json()["error"]["issues"]] == [[field]]

    result = invoke(provider, "validate", write_job(model, parameters))
    assert result.exit_code == (0 if valid else 1), result.output
    if not valid:
        assert field in result.stderr
    assert requests == []


@pytest.mark.req("SP-GEVANNI-64")
@pytest.mark.req("SP-GEVANNI-65")
@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    "provider,model,field,suffix,maximum",
    [
        ("gemini", "gemini-nano-banana-2.1", "images", "png", 14),
        ("gemini", "gemini-3.1-flash-image", "images", "png", 14),
        ("gemini", "gemini-3-pro-image", "images", "png", 14),
        ("vertex-ai", "gemini-nano-banana-2.1", "videos", "mp4", 10),
        ("vertex-ai", "gemini-3.1-flash-image", "videos", "mp4", 10),
        ("vertex-ai", "gemini-3.1-flash-lite-image", "videos", "mp4", 10),
    ],
)
def test_image_input_count_respects_documented_limit(
    tmp_path, write_job, image_cli, create_cli, provider, model, field, suffix, maximum
):
    """Python, REST and gev accept the documented count and locate an excess input."""
    client = create_cli.service().client
    reference = tmp_path / f"reference.{suffix}"
    reference.write_bytes(b"reference")
    _assert_media_count(
        image_cli, client, write_job, provider, model, field, reference, maximum, valid=True
    )
    _assert_media_count(
        image_cli, client, write_job, provider, model, field, reference, maximum + 1, valid=False
    )
    schema = client.get(f"/api/providers/{provider}/schema", params={"model": model})
    assert schema.raise_for_status().json()["properties"][field]["maxItems"] == maximum


@pytest.mark.req("SP-GEVANNI-60")
@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("model", MODELS)
def test_image_safety_categories_match_the_provider(write_job, image_cli, create_cli, model):
    """Agent Platform accepts four filters and rejects jailbreak, which Gemini accepts."""
    client = create_cli.service().client
    invoke, requests = image_cli
    categories = ["harassment", "hate_speech", "sexually_explicit", "dangerous_content"]
    settings = [{"type": category, "threshold": "block_only_high"} for category in categories]
    parameters = {"prompt": "Draw a butterfly", "safety_settings": settings}
    vertex_job = invoke("vertex-ai", "validate", write_job(model, parameters))
    assert vertex_job.exit_code == 0, vertex_job.output

    settings.append({"type": "jailbreak", "threshold": "block_only_high"})
    path = write_job(model, parameters)
    assert invoke("gemini", "validate", path).exit_code == 0
    rejected = invoke("vertex-ai", "validate", path)
    assert rejected.exit_code == 1, rejected.output
    assert "safety_settings[4].type" in rejected.stderr

    schema = client.get("/api/providers/vertex-ai/schema", params={"model": model})
    schema = schema.raise_for_status().json()
    item = schema["properties"]["safety_settings"]["anyOf"][0]["items"]["$ref"]
    assert set(schema["$defs"][item.rsplit("/", 1)[-1]]["properties"]["type"]["enum"]) == set(
        categories
    )
    assert requests == []


@pytest.mark.req("SP-GEVANNI-42")
@pytest.mark.req("SP-GEVANNI-44")
@pytest.mark.req("SP-GEVANNI-165")
def test_last_matrix_cell_above_image_limit_prevents_every_submission(
    tmp_path, write_job, image_cli, create_cli
):
    """A final matrix cell with too many references prevents even valid cells from running."""
    client = create_cli.service().client
    reference = tmp_path / "reference.png"
    reference.write_bytes(b"reference")
    uploaded = upload_input(client, reference)
    invoke, requests = image_cli
    parameters = {"prompt": "Draw the references", "images": []}
    model = "gemini-3.1-flash-image"
    axis = {"field": "images", "values": [[], [uploaded] * 14]}
    matrix = {"mode": "cartesian", "axes": [axis]}
    valid = invoke("gemini", "validate", write_job(model, parameters, matrix_axes=matrix))
    assert valid.exit_code == 0, valid.output
    axis["values"].append([uploaded] * 15)

    result = invoke("gemini", "run", write_job(model, parameters, matrix_axes=matrix))
    assert result.exit_code == 1, result.output
    assert "images" in result.stderr
    assert requests == []


@pytest.mark.req("SP-GEVANNI-60")
@pytest.mark.req("SP-GEVANNI-165")
def test_agent_platform_pro_image_rejects_video(tmp_path, write_job, image_cli, create_cli):
    """Agent Platform 3 Pro Image accepts a prompt and rejects a video attachment.

    On 2026-12-18 synchronous generateContent returned HTTP 200 and one inline
    image for the text control. Adding one MP4 returned HTTP 400 INVALID_ARGUMENT
    with "Video input modality is not enabled for this model".
    """
    client = create_cli.service().client
    reference = tmp_path / "reference.mp4"
    reference.write_bytes(b"reference")
    model = "gemini-3-pro-image"
    _assert_media_count(
        image_cli, client, write_job, "vertex-ai", model, "videos", reference, 0, valid=True
    )
    _assert_media_count(
        image_cli, client, write_job, "vertex-ai", model, "videos", reference, 1, valid=False
    )


@pytest.mark.req("SP-GEVANNI-60")
@pytest.mark.req("SP-GEVANNI-165")
def test_agent_platform_flash_25_accepts_four_pdfs(tmp_path, write_job, image_cli, create_cli):
    """Agent Platform 2.5 Flash Image accepts a job with four input PDFs.

    On 2026-12-18 synchronous generateContent returned HTTP 200 and one inline
    image each with 0, 1, 3 and 4 one-page PDFs.
    """
    client = create_cli.service().client
    reference = tmp_path / "reference.pdf"
    reference.write_bytes(b"reference")
    _assert_media_count(
        image_cli,
        client,
        write_job,
        "vertex-ai",
        "gemini-2.5-flash-image",
        "documents",
        reference,
        4,
        valid=True,
    )


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("model", ["gemini-3.1-flash-lite-image", "gemini-2.5-flash-image"])
def test_gemini_other_image_models_keep_their_reference_count(
    tmp_path, write_job, image_cli, create_cli, model
):
    """The reference counts of Gemini Flash-Lite Image and 2.5 Flash Image remain valid."""
    reference = tmp_path / "reference.png"
    reference.write_bytes(b"reference")
    _assert_media_count(
        image_cli,
        create_cli.service().client,
        write_job,
        "gemini",
        model,
        "images",
        reference,
        15,
        valid=True,
    )


@pytest.mark.req("SP-GEVANNI-64")
@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    "model,count", [(model, 4 if model == MODELS[4] else 15) for model in MODELS]
)
def test_agent_platform_accepts_images_above_documented_recommendation(
    tmp_path, write_job, image_cli, create_cli, model, count
):
    """Agent Platform accepts a reference count above the image model's recommendation.

    On 2026-12-18 synchronous generateContent returned HTTP 200 and one inline
    image per request with 3 and 4 PNGs for 2.5 Flash Image and with 14 and
    15 PNGs each for Nano Banana 2.1, 3.1 Flash Image, 3.1 Flash-Lite Image and
    3 Pro Image. These outcomes include retries after HTTP 429 RESOURCE_EXHAUSTED.
    """
    client = create_cli.service().client
    reference = tmp_path / "reference.png"
    reference.write_bytes(b"reference")
    _assert_media_count(
        image_cli, client, write_job, "vertex-ai", model, "images", reference, count, valid=True
    )
    schema = client.get("/api/providers/vertex-ai/schema", params={"model": model})
    assert "maxItems" not in schema.raise_for_status().json()["properties"]["images"]
