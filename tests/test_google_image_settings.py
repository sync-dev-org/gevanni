"""Google image jobs share settings and map them to each generation API."""

import asyncio
import base64
import json

import google.auth
import httpx
import pytest
from google.auth.credentials import AnonymousCredentials
from typer.testing import CliRunner

from gevanni.core import Session
from gevanni.server import Job

MODELS = [
    "gemini-nano-banana-2.1",
    "gemini-3-pro-image",
    "gemini-3.1-flash-image",
    "gemini-3.1-flash-lite-image",
    "gemini-2.5-flash-image",
]
THINKING_LEVELS = [
    (MODELS[0], ["minimal", "medium", "high"]),
    (MODELS[1], ["high"]),
    (MODELS[2], ["minimal", "high"]),
    (MODELS[3], ["minimal", "high"]),
    (MODELS[4], []),
]
SAFETY = [
    {"type": "harassment", "threshold": "block_low_and_above", "method": "severity"},
    {"type": "hate_speech", "threshold": "block_medium_and_above"},
    {"type": "sexually_explicit", "threshold": "block_only_high", "method": "probability"},
    {"type": "dangerous_content", "threshold": "off"},
    {"type": "jailbreak", "threshold": "block_only_high"},
]
VERTEX_SAFETY = [
    {
        "category": "HARM_CATEGORY_HARASSMENT",
        "threshold": "BLOCK_LOW_AND_ABOVE",
        "method": "SEVERITY",
    },
    {"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_MEDIUM_AND_ABOVE"},
    {
        "category": "HARM_CATEGORY_SEXUALLY_EXPLICIT",
        "threshold": "BLOCK_ONLY_HIGH",
        "method": "PROBABILITY",
    },
    {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "OFF"},
    {"category": "HARM_CATEGORY_JAILBREAK", "threshold": "BLOCK_ONLY_HIGH"},
]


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


@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-60")
@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.parametrize("provider", ["gemini", "vertex-ai"])
@pytest.mark.parametrize("model", MODELS)
def test_image_jobs_send_pdf_instruction_safety_and_thinking(
    tmp_path, write_job, image_cli, monkeypatch, provider, model
):
    """Both commands validate the same settings, resolve PDFs beside JSON and send API fields."""
    (tmp_path / "brief.pdf").write_bytes(b"%PDF-1.7 brief")
    (tmp_path / "ref.png").write_bytes(b"reference image")
    parameters = {
        "prompt": "Draw the brief",
        "images": ["ref.png"],
        "documents": ["brief.pdf"],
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


SEARCH_CASES = [
    (model, search_types, vertex_search)
    for model in (MODELS[0], MODELS[2])
    for search_types, vertex_search in (
        (None, {}),
        (["web_search"], {"searchTypes": {"webSearch": {}}}),
        (["image_search"], {"searchTypes": {"imageSearch": {}}}),
        (["web_search", "image_search"], {"searchTypes": {"webSearch": {}, "imageSearch": {}}}),
    )
] + [(MODELS[1], None, {}), (MODELS[1], ["web_search"], {"searchTypes": {"webSearch": {}}})]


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


INVALID = (
    [
        (model, {"thinking_level": level}, "thinking_level")
        for model, levels in THINKING_LEVELS
        for level in ("minimal", "low", "medium", "high", "xhigh", "HIGH")
        if level not in levels
    ]
    + [(model, {"tools": [{"type": "google_search"}]}, "tools") for model in (MODELS[3], MODELS[4])]
    + [
        (
            MODELS[1],
            {"tools": [{"type": "google_search", "search_types": ["image_search"]}]},
            "tools",
        ),
        (
            MODELS[0],
            {"tools": [{"type": "google_search", "search_types": ["videos"]}]},
            "search_types",
        ),
        (MODELS[0], {"tools": [{"type": "function"}]}, "type"),
        (MODELS[0], {"tools": [{"type": "google_search", "unknown": True}]}, "unknown"),
        (MODELS[0], {"safety_settings": [{"type": "harassment"}]}, "threshold"),
        (MODELS[0], {"safety_settings": [{"type": "unknown", "threshold": "off"}]}, "type"),
        (
            MODELS[0],
            {"safety_settings": [{"type": "harassment", "threshold": "invalid"}]},
            "threshold",
        ),
        (
            MODELS[0],
            {"safety_settings": [{"type": "harassment", "threshold": "off", "method": "invalid"}]},
            "method",
        ),
        (MODELS[0], {"system_instruction": ["not text"]}, "system_instruction"),
        (MODELS[0], {"documents": ["missing.pdf"]}, "documents"),
        (MODELS[0], {"documents": ["ref.png"]}, "documents"),
        (MODELS[0], {"documents": ["unknown.extension"]}, "documents"),
        (MODELS[0], {"documents": ["directory.pdf"]}, "documents"),
    ]
)


@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-60")
@pytest.mark.req("SP-GEVANNI-25")
@pytest.mark.parametrize("provider", ["gemini", "vertex-ai"])
@pytest.mark.parametrize("operation", ["validate", "run"])
@pytest.mark.parametrize("model,extra,field", INVALID)
def test_invalid_image_settings_fail_before_api_access(
    tmp_path, write_job, image_cli, provider, operation, model, extra, field
):
    """Unsupported thinking and search, malformed settings and invalid PDFs fail locally."""
    (tmp_path / "ref.png").write_bytes(b"reference")
    (tmp_path / "unknown.extension").write_bytes(b"unknown MIME")
    (tmp_path / "directory.pdf").mkdir()
    invoke, requests = image_cli
    result = invoke(provider, operation, write_job(model, {"prompt": "p", **extra}))
    assert result.exit_code == 1
    assert field in result.stderr, result.output
    assert requests == []


@pytest.mark.req("SP-GEVANNI-4")
@pytest.mark.req("SP-GEVANNI-60")
@pytest.mark.req("SP-GEVANNI-38")
@pytest.mark.parametrize("provider", ["gemini", "vertex-ai"])
def test_mapping_pdf_paths_use_the_callers_base_directory(tmp_path, monkeypatch, provider):
    """Mapping jobs resolve PDF inputs from the supplied directory, independently of cwd."""
    (tmp_path / "brief.pdf").write_bytes(b"%PDF brief")
    monkeypatch.chdir(tmp_path.parent)
    job = Job.from_mapping(
        {"app_id": MODELS[0], "parameters": {"prompt": "p", "documents": ["brief.pdf"]}},
        base_dir=tmp_path,
    )

    async def exercise():
        async with Session(provider) as session:
            assert session.validate(job).status == "valid"

    asyncio.run(exercise())
