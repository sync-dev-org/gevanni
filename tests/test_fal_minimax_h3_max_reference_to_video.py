from __future__ import annotations

import pytest
from _fal_video_support import (
    SUPPORTED_APP_IDS,
    validate_payload,
)
from _fal_video_support import parameter_values as service_parameter_values
from _fal_video_support import validate_parameters as validate_service_parameters
from pydantic import ValidationError

from gevanni.core import Job, JobValidationError, Session
from gevanni.core.providers._fal_minimax import (
    MinimaxH3MaxReferenceToVideoConfig as ReferenceToVideoModel,
)

REFERENCES = (
    "reference_image_urls",
    "reference_video_urls",
    "reference_audio_urls",
    "reference_conditions",
)


def _with_reference(parameters):
    """Give a job without any reference field the one reference it needs.

    fal's backend refused a reference-to-video job without a reference image, video or
    audio with a 422 (called directly on 2026-12-10), so gevanni refuses it too.
    """
    if any(field in parameters for field in REFERENCES):
        return parameters
    return {**parameters, "reference_image_urls": ["https://example.com/reference.png"]}


def parameter_values(parameters):
    return service_parameter_values(_with_reference(parameters))


def validate_parameters(app_id, parameters):
    return validate_service_parameters(app_id, _with_reference(parameters))


class MinimaxH3MaxReferenceToVideoConfig:
    """The model, given the one reference a job needs when the test supplies none."""

    def __new__(cls, **parameters):
        return ReferenceToVideoModel(**_with_reference(parameters))

    @staticmethod
    def model_validate(parameters, **options):
        return ReferenceToVideoModel.model_validate(_with_reference(parameters), **options)

    @staticmethod
    def model_json_schema(**options):
        return ReferenceToVideoModel.model_json_schema(**options)


APP_ID = "minimax/h3-max/reference-to-video"


@pytest.mark.req("SP-GEVANNI-59")
def test_minimax_h3_max_reference_to_video_accepts_schema_defaults() -> None:
    """Minimax h3 max reference to video accepts schema defaults."""
    config = MinimaxH3MaxReferenceToVideoConfig(
        prompt="Keep the woman and dog consistent while they walk through a garden.",
        prompt_expansion_mode="balanced",
    )
    assert config.model_dump() == parameter_values(
        {
            "target_audio_url": None,
            "image_url": None,
            "end_image_url": None,
            "middle_image_url": None,
            "middle_frame_time": None,
            "reference_conditions": [],
            "app_id": APP_ID,
            "prompt": "Keep the woman and dog consistent while they walk through a garden.",
            "duration": 5,
            "resolution": "768P",
            "seed": None,
            "enable_safety_checker": True,
            "sync_mode": False,
            "prompt_expansion_mode": "balanced",
            "aspect_ratio": "adaptive",
            "reference_image_urls": ["https://example.com/reference.png"],
            "reference_video_urls": [],
            "reference_audio_urls": [],
        }
    )


@pytest.mark.req("SP-GEVANNI-59")
def test_minimax_h3_max_reference_to_video_accepts_all_fields() -> None:
    """Minimax h3 max reference to video accepts all fields."""
    config = MinimaxH3MaxReferenceToVideoConfig(
        prompt="Use Image 1, Video 1, and Audio 1 to guide the scene.",
        duration=15,
        resolution="1080P",
        seed=42,
        enable_safety_checker=False,
        sync_mode=True,
        prompt_expansion_mode="quality",
        aspect_ratio="21:9",
        reference_image_urls=["https://example.com/subject.png"],
        reference_video_urls=["https://example.com/motion.mp4"],
        reference_audio_urls=["https://example.com/dialogue.wav"],
    )
    assert config.model_dump() == parameter_values(
        {
            "target_audio_url": None,
            "image_url": None,
            "end_image_url": None,
            "middle_image_url": None,
            "middle_frame_time": None,
            "reference_conditions": [],
            "app_id": APP_ID,
            "prompt": "Use Image 1, Video 1, and Audio 1 to guide the scene.",
            "duration": 15,
            "resolution": "1080P",
            "seed": 42,
            "enable_safety_checker": False,
            "sync_mode": True,
            "prompt_expansion_mode": "quality",
            "aspect_ratio": "21:9",
            "reference_image_urls": ["https://example.com/subject.png"],
            "reference_video_urls": ["https://example.com/motion.mp4"],
            "reference_audio_urls": ["https://example.com/dialogue.wav"],
        }
    )


@pytest.mark.req("SP-GEVANNI-59")
def test_minimax_h3_max_reference_to_video_declares_optional_expansion_mode() -> None:
    """Minimax h3 max reference to video declares an optional expansion mode."""
    schema = MinimaxH3MaxReferenceToVideoConfig.model_json_schema()
    assert set(schema.get("required", [])) == {"prompt"}
    assert schema["properties"]["prompt_expansion_mode"]["default"] == "balanced"


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("field_name", "max_items"),
    [("reference_image_urls", 9), ("reference_video_urls", 3), ("reference_audio_urls", 3)],
)
def test_minimax_h3_max_reference_to_video_declares_optional_array_only_reference_fields(
    field_name: str, max_items: int
) -> None:
    """Minimax h3 max reference to video declares optional array only reference fields."""
    schema = MinimaxH3MaxReferenceToVideoConfig.model_json_schema()
    property_schema = schema["properties"][field_name]
    assert field_name not in schema.get("required", [])
    assert property_schema["type"] == "array"
    assert property_schema["maxItems"] == max_items
    assert "anyOf" not in property_schema
    assert "default" not in property_schema


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("resolution", ["480P", "768P", "1080P"])
def test_minimax_h3_max_reference_to_video_accepts_resolution_enum(resolution: str) -> None:
    """Minimax h3 max reference to video accepts resolution enum."""
    config = MinimaxH3MaxReferenceToVideoConfig(
        prompt="Use Image 1 as the visual reference.",
        prompt_expansion_mode="balanced",
        resolution=resolution,
    )
    assert config.resolution == resolution


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("aspect_ratio", ["adaptive", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"])
def test_minimax_h3_max_reference_to_video_accepts_aspect_ratio_enum(aspect_ratio: str) -> None:
    """Minimax h3 max reference to video accepts aspect ratio enum."""
    config = MinimaxH3MaxReferenceToVideoConfig(
        prompt="Use Image 1 as the visual reference.",
        prompt_expansion_mode="balanced",
        aspect_ratio=aspect_ratio,
    )
    assert config.aspect_ratio == aspect_ratio


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("duration", [0.92, 1.5, 15])
def test_minimax_h3_max_reference_to_video_accepts_duration_boundaries(duration: float) -> None:
    """Minimax h3 max reference to video accepts duration boundaries."""
    config = MinimaxH3MaxReferenceToVideoConfig(
        prompt="Use Image 1 as the visual reference.",
        prompt_expansion_mode="balanced",
        duration=duration,
    )
    assert config.duration == duration


@pytest.mark.req("SP-GEVANNI-59")
def test_minimax_h3_max_reference_to_video_accepts_backend_mode_perl() -> None:
    """Accepts "perl", a mode fal's backend listed in a 422 (actual API, 2026-12-10)."""
    config = MinimaxH3MaxReferenceToVideoConfig(
        prompt="Use Image 1 as the visual reference.", prompt_expansion_mode="perl"
    )
    assert config.prompt_expansion_mode == "perl"


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    "field_name", ["reference_image_urls", "reference_video_urls", "reference_audio_urls"]
)
def test_minimax_h3_max_reference_to_video_rejects_explicit_null_reference_fields(
    field_name: str,
) -> None:
    """Minimax h3 max reference to video rejects explicit null reference fields."""
    with pytest.raises(ValidationError, match=field_name):
        MinimaxH3MaxReferenceToVideoConfig.model_validate(
            parameter_values(
                {
                    "app_id": APP_ID,
                    "prompt": "Use Image 1 as the visual reference.",
                    "prompt_expansion_mode": "balanced",
                    field_name: None,
                }
            )
        )


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("field_name", "count"),
    [("reference_image_urls", 10), ("reference_video_urls", 4), ("reference_audio_urls", 4)],
)
def test_minimax_h3_max_reference_to_video_rejects_too_many_files_per_modality(
    field_name: str, count: int
) -> None:
    """Minimax h3 max reference to video rejects too many files per modality."""
    payload: dict[str, object] = {
        "app_id": APP_ID,
        "prompt": "Use Image 1 as the visual reference.",
        "prompt_expansion_mode": "balanced",
        "reference_image_urls": ["https://example.com/visual.png"],
        field_name: [f"https://example.com/reference-{index}" for index in range(count)],
    }
    with pytest.raises(ValidationError, match=field_name):
        MinimaxH3MaxReferenceToVideoConfig.model_validate(parameter_values(payload))


@pytest.mark.req("SP-GEVANNI-59")
def test_minimax_h3_max_reference_to_video_accepts_full_twelve_file_budget() -> None:
    """Minimax h3 max reference to video accepts full twelve file budget."""
    config = MinimaxH3MaxReferenceToVideoConfig(
        prompt="Use the full multimodal reference budget.",
        prompt_expansion_mode="balanced",
        reference_image_urls=[f"https://example.com/image-{index}.png" for index in range(9)],
        reference_video_urls=[f"https://example.com/video-{index}.mp4" for index in range(3)],
    )
    assert len(config.reference_image_urls) + len(config.reference_video_urls) == 12


@pytest.mark.req("SP-GEVANNI-59")
def test_minimax_h3_max_reference_to_video_rejects_more_than_twelve_files() -> None:
    """Minimax h3 max reference to video rejects more than twelve files."""
    with pytest.raises(ValidationError, match="together allow at most 12 files"):
        MinimaxH3MaxReferenceToVideoConfig(
            prompt="Use the supplied references.",
            prompt_expansion_mode="balanced",
            reference_image_urls=[f"https://example.com/image-{index}.png" for index in range(9)],
            reference_video_urls=[f"https://example.com/video-{index}.mp4" for index in range(3)],
            reference_audio_urls=["https://example.com/audio.wav"],
        )


@pytest.mark.req("SP-GEVANNI-59")
def test_minimax_h3_max_reference_to_video_accepts_audio_without_visual_reference() -> None:
    """Minimax h3 max reference to video accepts audio without visual reference."""
    config = MinimaxH3MaxReferenceToVideoConfig(
        prompt="Use Audio 1 to guide the scene.",
        prompt_expansion_mode="balanced",
        reference_audio_urls=["https://example.com/dialogue.wav"],
    )
    assert config.model_dump()["reference_audio_urls"] == ["https://example.com/dialogue.wav"]


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("payload", "needle"),
    [
        ({"app_id": APP_ID, "prompt_expansion_mode": "balanced"}, "prompt"),
        (
            {
                "app_id": APP_ID,
                "prompt": "Use Image 1 as the reference.",
                "prompt_expansion_mode": None,
            },
            "prompt_expansion_mode",
        ),
        ({"app_id": APP_ID, "prompt": "", "prompt_expansion_mode": "balanced"}, "prompt"),
        ({"app_id": APP_ID, "prompt": "x" * 50001, "prompt_expansion_mode": "balanced"}, "prompt"),
        (
            {
                "app_id": APP_ID,
                "prompt": "Use Image 1 as the reference.",
                "prompt_expansion_mode": "balanced",
                "resolution": "4K",
            },
            "resolution",
        ),
        (
            {
                "app_id": APP_ID,
                "prompt": "Use Image 1 as the reference.",
                "prompt_expansion_mode": "balanced",
                "aspect_ratio": "2:1",
            },
            "aspect_ratio",
        ),
        (
            {
                "app_id": APP_ID,
                "prompt": "Use Image 1 as the reference.",
                "prompt_expansion_mode": "balanced",
                "duration": 0.91,
            },
            "duration",
        ),
        (
            {
                "app_id": APP_ID,
                "prompt": "Use Image 1 as the reference.",
                "prompt_expansion_mode": "balanced",
                "duration": 16,
            },
            "duration",
        ),
        (
            {
                "app_id": APP_ID,
                "prompt": "Use Image 1 as the reference.",
                "prompt_expansion_mode": "balanced",
                "unexpected": True,
            },
            "unexpected",
        ),
    ],
)
def test_minimax_h3_max_reference_to_video_rejects_invalid_payloads(
    payload: dict[str, object], needle: str
) -> None:
    """Minimax h3 max reference to video rejects invalid payloads."""
    with pytest.raises(ValidationError, match=needle):
        MinimaxH3MaxReferenceToVideoConfig.model_validate(parameter_values(payload))


@pytest.mark.req("SP-GEVANNI-59")
def test_minimax_h3_max_reference_to_video_routes_through_registry() -> None:
    """Minimax h3 max reference to video routes through registry."""
    payload = {
        "app_id": APP_ID,
        "prompt": "Use Image 1 as the visual reference.",
        "prompt_expansion_mode": "balanced",
        "reference_image_urls": ["https://example.com/reference.png"],
    }
    parsed = validate_payload(payload)
    validated = validate_parameters(
        APP_ID, {key: value for (key, value) in payload.items() if key != "app_id"}
    )
    assert APP_ID in SUPPORTED_APP_IDS
    assert isinstance(parsed, ReferenceToVideoModel)
    assert isinstance(validated, ReferenceToVideoModel)
    assert ReferenceToVideoModel.seed_field == "seed"


@pytest.mark.req("SP-GEVANNI-165")
def test_middle_frame_time_explains_how_to_add_a_middle_image():
    """Adding a middle image also needs opening and closing images at a native resolution."""
    url = "https://example.com/reference.png"
    base = {
        "prompt": "Follow the boat.",
        "prompt_expansion_mode": "balanced",
        "reference_image_urls": [url],
        "resolution": "1080P",
    }
    session = Session("fal")
    with pytest.raises(JobValidationError) as caught:
        session.validate(Job(app_id=APP_ID, parameters=base | {"middle_frame_time": 1}))

    fields = ("middle_frame_time", "middle_image_url", "image_url", "end_image_url", "resolution")
    assert tuple(issue.location for issue in caught.value.issues) == tuple((f,) for f in fields)
    (message,) = {issue.message for issue in caught.value.issues}
    assert all(field in message for field in fields)
    assert "480P" in message and "768P" in message
    assert "leave middle_frame_time empty" in message
    for repair in (
        base,
        base | dict.fromkeys(fields[1:4], url) | {"middle_frame_time": 1, "resolution": "768P"},
    ):
        assert session.validate(Job(app_id=APP_ID, parameters=repair)).status == "valid"
