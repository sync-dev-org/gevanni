"Explicit null parameters reach fal while omitted defaults retain their payloads."

import asyncio
import json
from pathlib import Path

import httpx
import pytest
from task_support import artifact_bytes, run_task

from gevanni.core import FalConfig, Job, JobValidationError, Session
from gevanni.core.providers.fal import FalProvider

OPENAPI_OPTIONAL_PARAMETERS = json.loads(
    (Path(__file__).parent / "fixtures" / "fal_nullability.json").read_text(encoding="utf-8")
)["optional_parameters"]
IMAGE_URL = "https://input.test/image.png"
PROMPT = {"prompt": "Draw an ocean"}


def permits_null(schema, definitions):
    if "$ref" in schema:
        return permits_null(definitions[schema["$ref"].removeprefix("#/$defs/")], definitions)
    if "anyOf" in schema:
        return any(permits_null(member, definitions) for member in schema["anyOf"])
    if "oneOf" in schema:
        return sum(permits_null(member, definitions) for member in schema["oneOf"]) == 1
    if "const" in schema:
        return schema["const"] is None
    if "enum" in schema:
        return None in schema["enum"]
    if "type" in schema:
        kind = schema["type"]
        return "null" in ([kind] if isinstance(kind, str) else kind)
    return True


def optional_field_nullability(schema):
    definitions = schema.get("$defs", {})

    def visit(node, path):
        if "$ref" in node:
            yield from visit(definitions[node["$ref"].removeprefix("#/$defs/")], path)
        for keyword in ("anyOf", "oneOf"):
            for branch in node.get(keyword, ()):
                yield from visit(branch, path)
        if "items" in node:
            yield from visit(node["items"], path + "[]")
        for name, field in node.get("properties", {}).items():
            field_path = f"{path}.{name}" if path else name
            if name not in node.get("required", ()):
                yield field_path, permits_null(field, definitions)
            yield from visit(field, field_path)

    return set(visit(schema, ""))


@pytest.mark.req("SP-GEVANNI-165")
def test_openapi_nullability_record_covers_the_fal_registry():
    """The fal OpenAPI record covers every registered model."""
    assert FalProvider.models.keys() == OPENAPI_OPTIONAL_PARAMETERS.keys()


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize("app_id", OPENAPI_OPTIONAL_PARAMETERS)
def test_optional_parameters_advertise_fal_nullability(app_id):
    """Optional job parameters match the recorded public fal OpenAPI.

    The collection dates are 2026-12-15 for the original models, 2026-12-18 for Nano Banana 3,
    and 2026-12-21 for FLUX 3.1, Muse Image 2, Meshy 7.5, and ElevenLabs speech and music.
    Nano Banana 3 edit and prompt_expansion_mode on MiniMax H3 Max follow the 2026-12-25 OpenAPI.
    That OpenAPI types the Hyper3D bone length as nullable, but its description says "explicit
    null is not accepted".
    The 2026-12-15 API responses in #53 take precedence. Response 040 accepted
    null for SAM image point_prompts. Responses 044–046 required Grok edit
    image_urls, which is therefore no longer an optional parameter.
    """
    schema = FalProvider.model_for(app_id).parameter_schema()
    record = OPENAPI_OPTIONAL_PARAMETERS[app_id]
    expected = {
        **dict.fromkeys(record["rejects_null"], False),
        **dict.fromkeys(record["accepts_null"], True),
    }
    if app_id == "fal-ai/sam-3-1/image":
        expected["point_prompts"] = True
    if app_id == "hyper3d/rigging":
        expected["hierarchy[].length"] = False
    if app_id == "xai/grok-imagine-image/v2.0/edit":
        del expected["image_urls"]
    assert optional_field_nullability(schema) == set(expected.items())


@pytest.mark.req("SP-GEVANNI-164")
@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("app_id", "parameters", "field"),
    [
        ("minimax/h3-image/text-to-image", PROMPT, "loras"),
        ("hyper3d/lowpoly/image-to-3d", {"image_urls": [IMAGE_URL]}, "image_labels"),
        ("krea/v3/edit", {**PROMPT, "image_urls": [IMAGE_URL]}, "regions"),
        ("openai/gpt-image-2.5/flare/text-to-image", PROMPT, "image_size"),
        ("fal-ai/bytedance/seedream/v5/lite/text-to-image", PROMPT, "image_size"),
        ("alibaba/qwen-image-3/text-to-image", PROMPT, "image_size"),
    ],
)
def test_fal_run_refuses_explicit_null_before_http(app_id, parameters, field):
    """A null rejected by fal identifies its field before any provider request.

    The 2026-12-15 fal API probe (#53 responses 028, 049, 064, 067, 070, 073)
    returned HTTP 422 for these null parameters and succeeded on omission.
    """
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(422, json={"detail": "The provider received an invalid job"})

    async def exercise():
        async with Session(
            "fal",
            config=FalConfig(api_key="test-key", base_url="https://queue.test"),
            transport=httpx.MockTransport(respond),
        ) as session:
            job = Job(app_id=app_id, parameters={**parameters, field: None})
            with pytest.raises(JobValidationError) as rejected:
                await session.run(job)
            assert any(issue.location[:1] == (field,) for issue in rejected.value.issues)

    asyncio.run(exercise())
    assert requests == []


@pytest.mark.req("SP-GEVANNI-165")
@pytest.mark.parametrize(
    ("app_id", "parameters", "field"),
    [
        ("blackforestlabs/flux-3/klein/text-to-image", PROMPT, "bounding_boxes"),
        ("recraft/v4.1/flash/v2/text-to-image", PROMPT, "background_color"),
        ("fal-ai/sam-3-1/image", {"image_url": IMAGE_URL}, "point_prompts"),
        ("google/gemini-3.8-flash-tts", {"prompt": "Hello."}, "speakers"),
        ("ideogram/vector/text-to-vector", PROMPT, "image_urls"),
        (
            "kotoba-technologies/kotoba-stt/v1/speech-to-text",
            {"audio_url": "https://input.test/audio.wav", "language": "en"},
            "keywords",
        ),
        ("kling/v4/text-to-video", PROMPT, "multi_prompt"),
        ("mureka/v9/generate/song", {"lyrics": "Sing about the ocean."}, "styles"),
    ],
)
def test_fal_payload_keeps_explicit_null_when_the_api_accepts_it(app_id, parameters, field):
    """Explicit nulls accepted by fal remain in the request.

    The 2026-12-15 fal API probe (#53 responses 031, 037, 040, 052, 061, 076, 058)
    accepted these null parameters for the probed models. The recorded Gemini 3.8
    Flash TTS schema permits null for speakers.
    """
    job = Job(app_id=app_id, parameters={**parameters, field: None})
    assert Session("fal").validate(job).app_id == app_id
    validated = FalProvider.validate(job)
    assert FalProvider._parameter_payload(validated)[field] is None


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("app_id", "parameters", "field", "value"),
    [
        ("bria/fibo-2/generate", PROMPT, "seed", 17),
        ("minimax/h3-image/text-to-image", PROMPT, "loras", []),
        ("hyper3d/lowpoly/image-to-3d", {"image_urls": [IMAGE_URL]}, "image_labels", ["F"]),
        ("krea/v3/edit", {**PROMPT, "image_urls": [IMAGE_URL]}, "regions", []),
        (
            "google/gemini-omni-flash/v1.2/reference-to-video",
            PROMPT,
            "image_urls",
            [IMAGE_URL],
        ),
    ],
)
def test_fal_payload_omits_unspecified_fields_and_sends_valid_values(
    app_id, parameters, field, value
):
    """A field without a provider default stays absent unless the job supplies a value."""
    omitted = FalProvider.validate(Job(app_id=app_id, parameters=parameters))
    supplied = FalProvider.validate(Job(app_id=app_id, parameters={**parameters, field: value}))

    omitted_payload = FalProvider._parameter_payload(omitted)
    assert field not in omitted_payload
    assert FalProvider._parameter_payload(supplied) == {**omitted_payload, field: value}


@pytest.mark.req("SP-GEVANNI-59")
def test_fal_sam_omitted_points_still_send_an_empty_array():
    """Omitting point_prompts retains the empty array previously sent to SAM."""
    job = Job(app_id="fal-ai/sam-3-1/image", parameters={"image_url": IMAGE_URL})
    assert FalProvider._parameter_payload(FalProvider.validate(job))["point_prompts"] == []


def submitted_parameters(app_id, parameters):
    submissions = []

    def respond(request):
        if request.method == "POST":
            assert request.url.path == "/" + app_id
            submissions.append(json.loads(request.content))
            return httpx.Response(200, json={"request_id": "example", "status": "COMPLETED"})
        return httpx.Response(200, json={"video": {"url": "data:video/mp4,result"}})

    async def exercise():
        async with Session(
            "fal",
            config=FalConfig(api_key="test-key", base_url="https://queue.test"),
            transport=httpx.MockTransport(respond),
        ) as session:
            result = await run_task(session, Job(app_id=app_id, parameters=parameters))
            assert await artifact_bytes(result.artifacts[0]) == b"result"

    asyncio.run(exercise())
    assert len(submissions) == 1
    return submissions[0]


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    "app_id",
    [
        "alibaba/wan-3.0-prime/image-to-video",
        "alibaba/wan-3.0/image-to-video",
        "alibaba/wan-3.0-prime/reference-to-video",
        "alibaba/wan-3.0/reference-to-video",
    ],
)
@pytest.mark.parametrize(("duration", "expected"), [({}, 5), ({"duration": None}, None)])
def test_wan_sends_explicit_smart_duration_and_keeps_the_omitted_default(
    app_id, duration, expected
):
    """Wan receives null for smart duration and five seconds when duration is omitted."""
    parameters = {"prompt": "A quiet ocean", "seed": 17, **duration}
    if app_id.endswith("image-to-video"):
        parameters["start_image_url"] = "https://input.test/start.png"
    payload = submitted_parameters(app_id, parameters)
    assert payload["duration"] == expected
    assert "end_image_url" not in payload
    assert "file_url" not in payload


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("app_id", "parameters", "field", "expected"),
    [
        (
            "minimax/h3/text-to-video/lora",
            {
                "prompt": "A quiet ocean",
                "seed": 17,
                "loras": [{"path": "owner/first", "weight_name": None}, {"path": "owner/second"}],
            },
            "loras",
            [
                {"path": "owner/first", "weight_name": None, "scale": 1},
                {"path": "owner/second", "scale": 1},
            ],
        ),
        (
            "luma/agent/ray/v3.2/video-to-video",
            {
                "prompt": "A quiet ocean",
                "video_url": "https://input.test/source.mp4",
                "controls": {"pose": {"strength": None}, "depth": {}},
            },
            "controls",
            {"pose": {"enabled": True, "strength": None}, "depth": {"enabled": True}},
        ),
        (
            "fal-ai/nano-banana-2",
            {
                "prompt": "Draw an ocean",
                "seed": 17,
                "history": [
                    {
                        "role": "user",
                        "parts": [
                            {"type": "text", "text": "A quiet ocean", "thought": None},
                            {"type": "text", "text": "At sunset"},
                        ],
                    }
                ],
            },
            "history",
            [
                {
                    "role": "user",
                    "parts": [
                        {"type": "text", "text": "A quiet ocean", "thought": None},
                        {"type": "text", "text": "At sunset"},
                    ],
                }
            ],
        ),
    ],
)
def test_nested_parameters_keep_explicit_nulls_and_omit_unspecified_nulls(
    app_id, parameters, field, expected
):
    """Nested objects and lists preserve nulls only where the caller supplied those fields."""
    payload = submitted_parameters(app_id, parameters)
    assert payload[field] == expected


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("app_id", "parameters"),
    [
        ("alibaba/qwen-image-3/text-to-image", {"prompt": "Draw an ocean", "seed": 17}),
        (
            "kling/v4/flash/reference-to-video",
            {
                "prompt": "An ocean",
                "elements": [{"frontal_image_url": "https://input.test/start.png"}],
            },
        ),
        (
            "fal-ai/nano-banana-2",
            {
                "prompt": "Draw an ocean",
                "seed": 17,
                "history": [{"role": "user", "parts": [{"type": "text", "text": "Ocean"}]}],
            },
        ),
    ],
)
def test_jobs_without_explicit_nulls_keep_the_existing_submission_body(app_id, parameters):
    """Existing flat and nested jobs retain every value in the previous non-null payload."""
    expected = FalProvider.validate(Job(app_id=app_id, parameters=parameters)).model_dump(
        exclude_none=True
    )
    assert submitted_parameters(app_id, parameters) == expected
