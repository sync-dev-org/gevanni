"""Advertised parameter defaults must be usable in a validated job."""

from copy import deepcopy
from math import ceil

import httpx
import pytest
from pydantic import ValidationError

from gevanni.core import default_registry
from gevanni.server import Job

TestClient = pytest.importorskip("fastapi.testclient").TestClient
pytest.importorskip("python_multipart")

MODELS = [
    pytest.param(provider, app_id, id=f"{provider.name}:{app_id}")
    for provider in default_registry().all()
    for app_id in provider.models
]


@pytest.mark.req("SP-GEVANNI-43")
def test_top_level_seed_fields_are_declared_when_the_provider_uses_them():
    """The registry declares every effective top-level seed and excludes the measured exceptions."""
    gemini_25 = "gemini-2.5-flash-image"
    exceptions = {
        ("gemini", gemini_25),
        *(
            ("vertex-ai", model)
            for model in (
                gemini_25,
                "gemini-nano-banana-2.1",
                "gemini-nano-banana-3",
                "gemini-3-pro-image",
                "gemini-3.1-flash-image",
                "gemini-3.1-flash-lite-image",
            )
        ),
    }
    undeclared = {
        (provider.name, name)
        for provider in default_registry().all()
        for name, model in provider.models.items()
        if "seed" in model.model_fields and model.seed_field != "seed"
    }
    assert undeclared == exceptions


def required_value(schema, definitions, audio_file, name=""):
    """Supply small inputs; provider validation checks their cross-field constraints."""
    if "$ref" in schema:
        return required_value(definitions[schema["$ref"].split("/")[-1]], definitions, audio_file)
    if "default" in schema:
        return deepcopy(schema["default"])
    if "const" in schema:
        return schema["const"]
    if "enum" in schema:
        return schema["enum"][0]
    for union in ("anyOf", "oneOf"):
        if union in schema:
            return required_value(schema[union][0], definitions, audio_file, name)
    kind = schema.get("type")
    if kind == "object":
        return {
            key: required_value(schema["properties"][key], definitions, audio_file, key)
            for key in schema.get("required", ())
        }
    if kind == "array":
        return [
            required_value(schema["items"], definitions, audio_file, name)
            for _ in range(schema.get("minItems", 1))
        ]
    if kind in {"integer", "number"}:
        minimum = max(schema.get("minimum", 1), schema.get("exclusiveMinimum", 0) + 1)
        multiple = schema.get("multipleOf", 1)
        return ceil(minimum / multiple) * multiple
    if kind == "boolean":
        return True
    if kind == "string":
        if schema.get("format") == "uuid":
            return "123e4567-e89b-12d3-a456-426614174000"
        pattern = schema.get("pattern", "").replace(r"\/", "/")
        if (
            name.endswith(("url", "urls"))
            or schema.get("format") == "uri"
            or pattern.startswith("^https://")
        ):
            return "https://input.test/media.png"
        if schema.get("format") == "path":
            return str(audio_file)
        return "A bird sings a song. " * max(1, schema.get("minLength", 1))
    raise AssertionError(f"Add a required input example for {schema}")


def input_examples(provider, app_id, schema, definitions, audio_file):
    """Include alternative inputs for models with conditional requirements."""
    base = required_value(schema, definitions, audio_file)
    properties = schema["properties"]
    if app_id == "minimax/h3-max/insert-video":
        base.update(start_time=2, resume_time=3)
    if provider.name in {"openai", "litellm"} and app_id.endswith("/edit"):
        image_file = audio_file.with_suffix(".png")
        image_file.write_bytes(b"\x89PNG\r\n\x1a\nsource-image")
        base["image"] = str(image_file)
    if provider.name == "higgs" and app_id == "kling-video/o3/first-last-frame":
        base.update(prompt="A bird flies.", first_frame_url="https://input.test/image.png")
    if provider.name == "runway":
        if app_id == "text_to_image/nano_banana_3":
            base["ratio"] = required_value(properties["ratio"], definitions, audio_file)
        if app_id == "text_to_video/hailuo3":
            # A text-only request needs a concrete ratio; "adaptive" needs a visual reference.
            base["ratio"] = "16:9"
        if app_id == "text_to_music/eleven_music_v2_5":
            base["promptText"] = required_value(properties["promptText"], definitions, audio_file)
        if app_id == "recipes/multi_shot_video" and base["mode"] == "custom":
            # When duration is omitted, the three shots must total ten seconds.
            for shot, duration in zip(base["shots"], (3, 3, 4), strict=True):
                shot["duration"] = duration
    yield base
    if provider.name == "higgs" and app_id == "alibaba/qwen-image-3/text-to-image":
        yield base | {"prompt_extend": True}
    alternatives = (
        "prompt",
        "multi_prompt",
        "image_url",
        "image_urls",
        "video_url",
        "pdf_url",
        "reference_image_urls",
        "text_style_prompt",
        "image_style_url",
        "multiview_image_urls",
        "instrumental_id",
        "song_id",
        "upload_audio_id",
        "image_id",
        "video_id",
        "source_id",
        "source_url",
        "lyrics",
    )
    if provider.name == "fal":
        alternatives += {
            "alibaba/happy-wan/image-to-video": ("start_image_url", "end_image_url"),
            "kling/v4.5-preview/image-to-video": ("start_image_url",),
            "elevenlabs/music/v2.5": ("composition_plan",),
            "pixverse/v7/reference-to-video": ("image_references", "video_references"),
        }.get(app_id, ())
    for name in alternatives:
        if name in schema["properties"] and name not in base:
            field_schema = {k: v for k, v in schema["properties"][name].items() if k != "default"}
            yield base | {name: required_value(field_schema, definitions, audio_file, name)}
    if {"speakers", "turns"} <= schema["properties"].keys():
        speaker_key, turn_key = (
            ("speaker_id", "speaker_id") if provider.name == "fal" else ("name", "speaker")
        )
        yield base | {
            "speakers": [
                {speaker_key: "Alice", "voice": "Kore"},
                {speaker_key: "Bob", "voice": "Puck"},
            ],
            "turns": [{turn_key: "Alice", "text": "Hello"}],
        }
    if "regions" in schema["properties"]:
        yield base | {
            "reasoning_level": "high",
            "regions": [
                {"image_idx": 0, "x": 0, "y": 0, "width": 1, "height": 1, "note": "Paint it blue"}
            ],
        }
    if {"keyframes", "keyframe_indexes"} <= schema["properties"].keys():
        yield base | {"keyframes": ["https://input.test/image.png"], "keyframe_indexes": [0]}
    if provider.name == "topaz" and "source_container" in properties:
        width, height = 32, 24
        frame_rate = 24
        metadata = {
            "frame_count": 24,
            "frame_rate": frame_rate,
            "input_width": width,
            "input_height": height,
        }
        if app_id.removesuffix("/express") in {
            "topaz/hyperion-3-hdr",
            "topaz/hyperion-3-bit-depth",
        }:
            base = base | {"output_width": width, "output_height": height}
        video_file = audio_file.with_suffix(".mp4")
        video_file.write_bytes(b"video source")
        yield base | {
            "source_path": str(video_file),
            "source_container": "mp4",
            "source_size": video_file.stat().st_size,
            "duration": 1,
            **metadata,
        }
        if "source_external" in properties:
            external_source = base | {
                "source_external": {"presigned_url": "https://input.test/source.mp4"},
                "source_container": "mp4",
            }
            if app_id not in {
                "topaz/starlight-2.7/express",
                "topaz/starlight-fast-3/express",
                "topaz/hyperion-3-hdr/express",
                "topaz/hyperion-3-bit-depth/express",
            }:
                yield external_source
                yield base | {"source_path": str(video_file)}
                return
            yield external_source | metadata
        # A readable source lets validation recover omitted or explicitly null metadata.
        cv2 = pytest.importorskip("cv2")
        video_file = audio_file.with_suffix(".avi")
        image_file = audio_file.with_suffix(".ppm")
        header = f"P6\n{width} {height}\n255\n".encode("ascii")
        image_file.write_bytes(header + bytes([20, 30, 40]) * width * height)
        writer = cv2.VideoWriter(
            str(video_file), cv2.VideoWriter_fourcc(*"MJPG"), frame_rate, (width, height)
        )
        assert writer.isOpened()
        try:
            writer.write(cv2.imread(str(image_file)))
        finally:
            writer.release()
        yield base | {"source_path": str(video_file)}


@pytest.fixture
def schema_service(tmp_path):
    from server_fixtures import standard_app

    def no_requests(request):
        pytest.fail("Schema discovery and job validation must not call a provider")

    with TestClient(standard_app(tmp_path, transport=httpx.MockTransport(no_requests))) as client:
        yield client


@pytest.fixture
def model_inputs(schema_service, tmp_path, provider, app_id):
    response = schema_service.get(
        f"/api/providers/{provider.name}/schema", params={"model": app_id}
    )
    assert response.status_code == 200
    schema = response.json()
    audio_file = tmp_path / "input.wav"
    audio_file.write_bytes(b"RIFF-audio")

    def error_for(parameters):
        try:
            provider.validate(
                Job.from_mapping(
                    {"app_id": app_id, "parameters": deepcopy(parameters)}, base_dir=tmp_path
                )
            )
        except ValidationError as error:
            return str(error)
        return None

    definitions = schema.get("$defs", {})
    branches = schema.get("oneOf") or schema.get("anyOf") or [schema]
    branch_inputs = []
    for number, branch in enumerate(branches, start=1):
        examples = list(input_examples(provider, app_id, branch, definitions, audio_file))
        errors = [error_for(parameters) for parameters in examples]
        valid = [
            parameters for parameters, error in zip(examples, errors, strict=True) if error is None
        ]
        assert valid, f"Supply valid required inputs for {app_id}, schema branch {number}: {errors}"
        branch_inputs.append((branch["properties"], valid))
    return branch_inputs, error_for


@pytest.mark.req("SP-GEVANNI-64")
@pytest.mark.req("SP-GEVANNI-65")
@pytest.mark.req("SP-GEVANNI-98")
@pytest.mark.parametrize(("provider", "app_id"), MODELS)
def test_each_advertised_default_is_accepted_in_a_job(model_inputs):
    """Every model accepts each advertised default with the other required inputs supplied."""
    branch_inputs, error_for = model_inputs
    failures = {}
    for number, (properties, valid) in enumerate(branch_inputs, start=1):
        for name, field in properties.items():
            if "default" not in field:
                continue
            errors = [error_for(parameters | {name: field["default"]}) for parameters in valid]
            if all(error is not None for error in errors):
                failures[number, name] = {"default": field["default"], "error": errors[0]}
    assert not failures, failures


@pytest.mark.req("SP-GEVANNI-64")
@pytest.mark.req("SP-GEVANNI-65")
@pytest.mark.req("SP-GEVANNI-98")
@pytest.mark.parametrize(("provider", "app_id"), MODELS)
def test_all_advertised_defaults_are_accepted_together_in_a_job(model_inputs):
    """Every model accepts all advertised defaults together with its required inputs."""
    branch_inputs, error_for = model_inputs
    for number, (properties, valid) in enumerate(branch_inputs, start=1):
        defaults = {
            name: field["default"] for name, field in properties.items() if "default" in field
        }
        # Explicit examples supply conditionally required fields that may default to null.
        errors = [error_for(defaults | parameters) for parameters in valid]
        assert any(error is None for error in errors), (number, errors[0])
