"""Nano Banana 3 model contracts through the standard REST service."""

import base64
import json

import google.auth
import httpx
import pytest
from google.auth.credentials import AnonymousCredentials
from server_fixtures import standard_app, upload_input

TestClient = pytest.importorskip("fastapi.testclient").TestClient
pytest.importorskip("python_multipart")

GOOGLE_MODEL = "gemini-nano-banana-3"
GOOGLE_PROVIDERS = ("gemini", "vertex-ai")
FAL_MODELS = ("google/nano-banana-3", "google/nano-banana-3/edit")
ASPECT_RATIOS = [
    "1:1",
    "2:3",
    "3:2",
    "3:4",
    "4:3",
    "4:5",
    "5:4",
    "9:16",
    "16:9",
    "21:9",
    "1:8",
    "8:1",
    "1:4",
    "4:1",
]
THINKING_LEVELS = ["minimal", "medium", "high"]
SIZES = ["1K", "2K", "4K", "8K"]
BACKGROUNDS = ["auto", "transparent", "opaque"]
PROMPT = "Draw a blue ceramic teapot"
IMAGE_URL = "https://input.test/teapot.png"
MASK_URL = "https://input.test/mask.png"
GENERATED = b"generated image"
ENCODED = base64.b64encode(GENERATED).decode("ascii")


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-key")
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", "https://gemini.test")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "test-project")
    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "global")
    monkeypatch.setenv("GOOGLE_VERTEX_BASE_URL", "https://vertex.test")
    monkeypatch.setenv("FAL_KEY", "synthetic-key")
    monkeypatch.setenv("FAL_QUEUE_RUN_HOST", "https://fal.test")
    marker = tmp_path / "test-adc.json"
    marker.write_text("{}", encoding="utf-8")
    monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", str(marker))
    monkeypatch.setattr(google.auth, "default", lambda **kwargs: (AnonymousCredentials(), None))
    submissions = []

    def respond(request):
        if request.method == "POST":
            submissions.append((request.url.path, json.loads(request.content)))
        if request.url.host == "gemini.test":
            return httpx.Response(
                200,
                json={
                    "id": "gemini-result",
                    "status": "completed",
                    "steps": [
                        {
                            "type": "model_output",
                            "content": [
                                {"type": "image", "mime_type": "image/png", "data": ENCODED}
                            ],
                        }
                    ],
                },
            )
        if request.url.host == "vertex.test":
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {"inlineData": {"mimeType": "image/png", "data": ENCODED}}
                                ]
                            }
                        }
                    ]
                },
            )
        assert request.url.host == "fal.test"
        if request.method == "POST":
            return httpx.Response(200, json={"request_id": "fal-result", "status": "COMPLETED"})
        return httpx.Response(200, json={"images": [{"url": f"data:image/png;base64,{ENCODED}"}]})

    app = standard_app(tmp_path / "service", transport=httpx.MockTransport(respond))
    with TestClient(app) as client:
        yield client, submissions


def _schema(client, provider, model):
    listed = client.get(f"/api/providers/{provider}/models").raise_for_status().json()
    assert model in listed["models"]
    return (
        client.get(f"/api/providers/{provider}/schema", params={"model": model})
        .raise_for_status()
        .json()
    )


def _string_enum(values):
    return {"type": "string", "enum": values}


def _nullable(schema):
    return {"anyOf": [schema, {"type": "null"}]}


@pytest.mark.req("SP-GEVANNI-205")
@pytest.mark.req("SP-GEVANNI-60")
@pytest.mark.parametrize("provider", GOOGLE_PROVIDERS)
def test_google_nano_banana_3_schema_registers_image_and_edit_controls(service, provider):
    """Both Google model schemas offer 8K, transparency and the supported image controls."""
    client, submissions = service
    schema = _schema(client, provider, GOOGLE_MODEL)
    fields = schema["properties"]
    assert schema["required"] == ["prompt"]
    assert {
        "images",
        "videos",
        "documents",
        "tools",
        "system_instruction",
        "safety_settings",
    } <= fields.keys()
    for field, values in {
        "aspect_ratio": ASPECT_RATIOS,
        "image_size": SIZES,
        "thinking_level": THINKING_LEVELS,
        "background": BACKGROUNDS,
    }.items():
        assert fields[field]["anyOf"] == _nullable(_string_enum(values))["anyOf"]
        assert fields[field]["default"] is None
    assert "mime_type" not in fields
    assert submissions == []


@pytest.mark.req("SP-GEVANNI-205")
@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("provider", "field", "suffix", "maximum"),
    [("gemini", "images", "png", 14), ("vertex-ai", "videos", "mp4", 10)],
)
def test_google_nano_banana_3_validates_documented_input_counts(
    service, tmp_path, provider, field, suffix, maximum
):
    """Gemini allows up to 14 reference images and Agent Platform up to 10 input videos."""
    client, _ = service
    fields = _schema(client, provider, GOOGLE_MODEL)["properties"]
    reference = tmp_path / f"reference.{suffix}"
    reference.write_bytes(b"reference")
    uploaded = upload_input(client, reference)
    job = {"app_id": GOOGLE_MODEL, "parameters": {"prompt": PROMPT, field: [uploaded] * maximum}}
    route = f"/api/providers/{provider}/jobs/validate"
    response = client.post(route, json=job)
    assert response.status_code == 200, response.text
    _assert_rejected(service, provider, GOOGLE_MODEL, {field: [uploaded] * (maximum + 1)}, [field])
    assert fields[field]["maxItems"] == maximum


@pytest.mark.req("SP-GEVANNI-205")
@pytest.mark.req("SP-GEVANNI-165")
def test_agent_platform_nano_banana_3_accepts_fifteen_reference_images(service, tmp_path):
    """Agent Platform's 14-image recommendation does not set a REST validation limit.

    On 2026-12-18 synchronous generateContent returned HTTP 200 and one inline
    image with 14 input images and again with 15 input images.
    """
    client, submissions = service
    reference = tmp_path / "reference.png"
    reference.write_bytes(b"reference")
    upload = upload_input(client, reference)
    response = client.post(
        "/api/providers/vertex-ai/jobs/validate",
        json={"app_id": GOOGLE_MODEL, "parameters": {"prompt": PROMPT, "images": [upload] * 15}},
    )
    assert response.status_code == 200, response.text
    assert submissions == []


@pytest.mark.req("SP-GEVANNI-205")
@pytest.mark.req("SP-GEVANNI-60")
@pytest.mark.req("SP-GEVANNI-165")
def test_agent_platform_nano_banana_3_offers_supported_safety_settings(service):
    """The REST schema and validator accept content filters available to this model."""
    client, submissions = service
    schema = _schema(client, "vertex-ai", GOOGLE_MODEL)
    definition = schema["properties"]["safety_settings"]["anyOf"][0]["items"]["$ref"]
    categories = schema["$defs"][definition.rsplit("/", 1)[-1]]["properties"]["type"]["enum"]
    route = "/api/providers/vertex-ai/jobs/validate"
    job = {
        "app_id": GOOGLE_MODEL,
        "parameters": {
            "prompt": PROMPT,
            "safety_settings": [{"type": "dangerous_content", "threshold": "block_only_high"}],
        },
    }
    response = client.post(route, json=job)
    assert response.status_code == 200, response.text
    job["parameters"]["safety_settings"][0]["type"] = "jailbreak"
    response = client.post(route, json=job)
    assert response.status_code == 422, response.text
    (issue,) = response.json()["error"]["issues"]
    assert issue["location"] == ["safety_settings", 0, "type"]
    assert set(categories) == {
        "hate_speech",
        "dangerous_content",
        "harassment",
        "sexually_explicit",
    }
    assert submissions == []


@pytest.mark.req("SP-GEVANNI-206")
@pytest.mark.parametrize("model", FAL_MODELS)
def test_fal_nano_banana_3_schema_matches_openapi(service, model):
    """The REST schema exposes the fields and constraints in fal's 2026-12-25 OpenAPI.

    Source: https://fal.ai/api/openapi/queue/openapi.json?endpoint_id=<model>
    """
    client, submissions = service
    schema = _schema(client, "fal", model)
    assert schema["required"] == ["prompt"]
    expected = {
        "prompt": {"type": "string", "minLength": 3, "maxLength": 50000},
        "num_images": {"type": "integer", "minimum": 1, "maximum": 4, "default": 1},
        "seed": _nullable({"type": "integer"}),
        "aspect_ratio": {
            **_nullable(
                _string_enum(
                    [
                        "auto",
                        "21:9",
                        "16:9",
                        "3:2",
                        "4:3",
                        "5:4",
                        "1:1",
                        "4:5",
                        "3:4",
                        "2:3",
                        "9:16",
                        "4:1",
                        "1:4",
                        "8:1",
                        "1:8",
                    ]
                )
            ),
            "default": "auto",
        },
        "output_format": {**_string_enum(["jpeg", "png", "webp"]), "default": "png"},
        "safety_tolerance": {**_string_enum(["1", "2", "3", "4", "5", "6"]), "default": "4"},
        "system_prompt": {"type": "string", "maxLength": 50000, "default": ""},
        "resolution": {**_string_enum(SIZES), "default": "1K"},
        "background": {**_string_enum(BACKGROUNDS), "default": "auto"},
        "thinking_level": {**_nullable(_string_enum(THINKING_LEVELS)), "default": "medium"},
        "limit_generations": {"type": "boolean", "default": True},
        **dict.fromkeys(
            ("sync_mode", "enable_web_search", "enable_image_search"),
            {"type": "boolean", "default": False},
        ),
    }
    if model.endswith("/edit"):
        expected.update(
            dict.fromkeys(("video_url", "pdf_url", "mask_url"), _nullable({"type": "string"}))
        )
        expected["image_urls"] = {"type": "array", "items": {"type": "string"}}
        presets = ["square_hd", "square", "portrait_4_3", "portrait_16_9"]
        presets += ["landscape_4_3", "landscape_16_9"]
        size = {"$ref": "#/$defs/ImageSize"}
        expected["image_size"] = {"anyOf": [_string_enum(presets), size, {"type": "null"}]}
        side = {"type": "integer", "exclusiveMinimum": 0, "maximum": 14142, "default": 512}
        sides = schema["$defs"]["ImageSize"]["properties"]
        assert {
            name: {key: val for key, val in shape.items() if key != "title"}
            for name, shape in sides.items()
        } == {"width": side, "height": side}
    actual = {
        field: {key: val for key, val in shape.items() if key not in {"title", "description", "ui"}}
        for field, shape in schema["properties"].items()
    }
    if model.endswith("/edit"):
        # REST also accepts gevanni upload references where fal takes URL strings.
        image_items = actual["image_urls"]["items"]
        assert image_items["anyOf"][0] == {"type": "string"}
        assert image_items["anyOf"][1]["type"] == "object"
        actual["image_urls"]["items"] = image_items["anyOf"][0]
        for field in ("video_url", "pdf_url", "mask_url"):
            remote, upload, null = actual[field]["anyOf"]
            assert upload["type"] == "object"
            actual[field]["anyOf"] = [remote, null]
    assert actual == expected
    assert submissions == []


def _assert_rejected(service, provider, model, values, fields):
    client, submissions = service
    route = f"/api/providers/{provider}/jobs/validate"
    job = {"app_id": model, "parameters": {"prompt": PROMPT, **values}}
    response = client.post(route, json=job)
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["type"] == "job_validation"
    assert {tuple(issue["location"]) for issue in error["issues"]} == {(name,) for name in fields}
    assert submissions == []


@pytest.mark.req("SP-GEVANNI-205")
@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("provider", "field", "value"),
    [
        ("gemini", "aspect_ratio", "7:3"),
        ("gemini", "thinking_level", "low"),
        ("gemini", "image_size", "512"),
        ("vertex-ai", "aspect_ratio", "7:3"),
        ("vertex-ai", "thinking_level", "low"),
        ("vertex-ai", "image_size", "512"),
        ("vertex-ai", "seed", 42),
    ],
)
def test_google_rejects_unsupported_nano_banana_3_options(service, provider, field, value):
    """The service rejects options the Google APIs do not accept for Nano Banana 3.

    Gemini Interactions on 2026-12-18 returned HTTP 400 for 7:3 and "Image size 512
    is not supported for this model". The same day, explicitly submitting low
    returned HTTP 400 "Thinking level THINKING_LEVEL_LOW is not supported for this model".
    The Agent Platform model card lists the allowed ratios, sizes and thinking levels.
    Agent Platform generateContent returned HTTP 400 INVALID_ARGUMENT on 2026-12-18
    with "seed is not supported for this model." when sent seed 42.
    """
    _assert_rejected(service, provider, GOOGLE_MODEL, {field: value}, [field])


@pytest.mark.req("SP-GEVANNI-205")
@pytest.mark.parametrize("provider", GOOGLE_PROVIDERS)
def test_google_nano_banana_3_does_not_take_a_job_mime_type(service, provider):
    """The background setting selects transparency without a separate output MIME job field."""
    _assert_rejected(
        service,
        provider,
        GOOGLE_MODEL,
        {"background": "transparent", "mime_type": "image/png"},
        ["mime_type"],
    )


@pytest.mark.req("SP-GEVANNI-206")
@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("model", FAL_MODELS)
@pytest.mark.parametrize("output_format", ["jpeg", "webp"])
def test_fal_nano_banana_3_transparency_requires_png(service, model, output_format):
    """Fal's OpenAPI requires PNG when the user asks for a transparent background."""
    _assert_rejected(
        service,
        "fal",
        model,
        {
            "background": "transparent",
            "output_format": output_format,
            **({"image_urls": [IMAGE_URL]} if model.endswith("/edit") else {}),
        },
        ["background", "output_format"],
    )


@pytest.mark.req("SP-GEVANNI-206")
@pytest.mark.req("SP-GEVANNI-165")
def test_fal_nano_banana_3_mask_needs_a_first_image(service):
    """A video reference suffices for editing, but a mask needs a first image to edit."""
    client, _ = service
    model = FAL_MODELS[1]
    values = {"video_url": "https://input.test/reference.mp4"}
    response = client.post(
        "/api/providers/fal/jobs/validate",
        json={"app_id": model, "parameters": {"prompt": PROMPT, **values}},
    )
    assert response.status_code == 200, response.text
    _assert_rejected(
        service, "fal", model, values | {"mask_url": MASK_URL}, ["mask_url", "image_urls"]
    )


def _run_job(client, provider, model, parameters):
    result = client.post(
        f"/api/providers/{provider}/jobs",
        json={"app_id": model, "parameters": {"prompt": PROMPT, **parameters}},
    )
    assert result.status_code == 202, result.text
    path = result.json()["status_url"]
    client.get(f"{path}/events").raise_for_status()
    job = client.get(path).raise_for_status().json()
    assert job["status"] == "completed", job
    (task,) = job["tasks"]
    (artifact,) = task["artifacts"]
    assert client.get(artifact["url"]).raise_for_status().content == GENERATED
    return task


@pytest.mark.req("SP-GEVANNI-205")
@pytest.mark.req("SP-GEVANNI-60")
@pytest.mark.req("SP-GEVANNI-189")
@pytest.mark.req("SP-GEVANNI-43")
@pytest.mark.parametrize("provider", GOOGLE_PROVIDERS)
def test_google_nano_banana_3_sends_edit_and_image_output_options(service, tmp_path, provider):
    """An edit sends local image and PDF data, Google controls, and 8K transparent output.

    On 2026-12-18 both Google APIs returned an RGBA PNG when the background was
    transparent and MIME type was omitted. With transparent JPEG both returned
    HTTP 400 requiring image/png.
    """
    client, submissions = service
    reference = tmp_path / "reference.png"
    reference.write_bytes(b"reference png")
    document = tmp_path / "guide.pdf"
    document.write_bytes(b"%PDF-1.7 brief")
    image64 = base64.b64encode(reference.read_bytes()).decode("ascii")
    pdf64 = base64.b64encode(document.read_bytes()).decode("ascii")
    safety = {"type": "dangerous_content", "threshold": "block_only_high"}
    tool = {"type": "google_search", "search_types": ["web_search", "image_search"]}
    instruction = "Follow the style guide."
    output = {
        "background": "transparent",
        "image_size": "8K",
        "aspect_ratio": "1:1",
    }
    task = _run_job(
        client,
        provider,
        GOOGLE_MODEL,
        {
            "images": [upload_input(client, reference)],
            "documents": [upload_input(client, document)],
            "thinking_level": "high",
            "system_instruction": instruction,
            "tools": [tool],
            "safety_settings": [safety],
            **output,
        },
    )
    if provider == "gemini":
        seed = submissions[0][1]["generation_config"]["seed"]
        assert 0 <= seed <= 2**31 - 1
        assert task["seed"] == seed
        assert submissions == [
            (
                "/v1beta/interactions",
                {
                    "model": GOOGLE_MODEL,
                    "input": [
                        {
                            "type": "user_input",
                            "content": [
                                {"type": "text", "text": PROMPT},
                                {"type": "image", "mime_type": "image/png", "data": image64},
                                {"type": "document", "mime_type": "application/pdf", "data": pdf64},
                            ],
                        }
                    ],
                    "response_format": {"type": "image", **output},
                    "generation_config": {"thinking_level": "high", "seed": seed},
                    "tools": [tool],
                    "system_instruction": instruction,
                    "safety_settings": [safety],
                },
            )
        ]
    else:
        path = (
            "/v1/projects/test-project/locations/global/publishers/google/models/"
            f"{GOOGLE_MODEL}:generateContent"
        )
        assert submissions == [
            (
                path,
                {
                    "contents": [
                        {
                            "role": "user",
                            "parts": [
                                {"text": PROMPT},
                                {"inlineData": {"mimeType": "image/png", "data": image64}},
                                {"inlineData": {"mimeType": "application/pdf", "data": pdf64}},
                            ],
                        }
                    ],
                    "generationConfig": {
                        "responseModalities": ["IMAGE"],
                        "thinkingConfig": {"thinkingLevel": "HIGH"},
                        "imageConfig": {
                            "aspectRatio": "1:1",
                            "imageSize": "8K",
                            "background": "TRANSPARENT",
                        },
                    },
                    "tools": [
                        {"googleSearch": {"searchTypes": {"webSearch": {}, "imageSearch": {}}}}
                    ],
                    "systemInstruction": {"parts": [{"text": instruction}]},
                    "safetySettings": [
                        {
                            "category": "HARM_CATEGORY_DANGEROUS_CONTENT",
                            "threshold": "BLOCK_ONLY_HIGH",
                        }
                    ],
                },
            )
        ]


@pytest.mark.req("SP-GEVANNI-206")
@pytest.mark.parametrize("model", FAL_MODELS)
def test_fal_nano_banana_3_sends_options_and_defaults(service, model):
    """Fal receives defaults alongside explicit output options and any edit references."""
    client, submissions = service
    edit_fields = (
        {"image_urls": [IMAGE_URL], "mask_url": MASK_URL} if model.endswith("/edit") else {}
    )
    values = {"seed": 0, "resolution": "8K", "background": "transparent", **edit_fields}
    _run_job(client, "fal", model, values)
    assert submissions == [
        (
            f"/{model}",
            {
                "prompt": PROMPT,
                "num_images": 1,
                "aspect_ratio": "auto",
                "output_format": "png",
                "safety_tolerance": "4",
                "sync_mode": False,
                "system_prompt": "",
                "limit_generations": True,
                "enable_web_search": False,
                "enable_image_search": False,
                "thinking_level": "medium",
                **values,
            },
        )
    ]
