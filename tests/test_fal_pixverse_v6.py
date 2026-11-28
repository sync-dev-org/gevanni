from __future__ import annotations

import pytest
from _fal_video_support import (
    SUPPORTED_APP_IDS,
    BaseFalConfig,
    config_class_for_app_id,
    parameter_values,
    validate_parameters,
    validate_payload,
)
from pydantic import ValidationError

TEXT = "fal-ai/pixverse/v6/text-to-video"
IMAGE = "fal-ai/pixverse/v6/image-to-video"
EXTEND = "fal-ai/pixverse/v6/extend"
TRANSITION = "fal-ai/pixverse/v6/transition"
INPUTS = {
    TEXT: {"prompt": "A river flows."},
    IMAGE: {"prompt": "Animate the scene.", "image_url": "https://example.com/start.png"},
    EXTEND: {"prompt": "Continue the scene.", "video_url": "https://example.com/input.mp4"},
    TRANSITION: {
        "prompt": "Transition to night.",
        "first_image_url": "https://example.com/start.png",
        "end_image_url": "https://example.com/end.png",
    },
}


@pytest.fixture(params=INPUTS)
def payload(request: pytest.FixtureRequest) -> dict[str, object]:
    return {"app_id": request.param, **INPUTS[request.param]}


def config_for(payload: dict[str, object]) -> BaseFalConfig:
    config_class = config_class_for_app_id(str(payload["app_id"]))
    assert config_class is not None
    return config_class.model_validate(parameter_values(payload))


@pytest.mark.req("SP-GEVANNI-59")
def test_pixverse_v6_defaults_match_each_generation_mode(payload: dict[str, object]) -> None:
    """Pixverse v6 defaults match each generation mode."""
    expected = {
        **payload,
        "resolution": "720p",
        "duration": 5,
        "negative_prompt": "",
        "style": None,
        "seed": None,
        "generate_audio_switch": False,
    }
    if payload["app_id"] != EXTEND:
        expected.update(
            generate_multi_clip_switch=False, thinking_type=None, enable_safety_checker=True
        )
    if payload["app_id"] in (TEXT, TRANSITION):
        expected["aspect_ratio"] = "16:9"
    assert config_for(payload).model_dump() == parameter_values(expected)


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("duration", 1),
        ("duration", 15),
        ("resolution", "360p"),
        ("resolution", "540p"),
        ("resolution", "720p"),
        ("resolution", "1080p"),
        ("style", "anime"),
        ("style", "3d_animation"),
        ("style", "clay"),
        ("style", "comic"),
        ("style", "cyberpunk"),
    ],
)
def test_pixverse_v6_accepts_duration_boundaries_resolutions_and_styles(
    payload: dict[str, object], field: str, value: object
) -> None:
    """Pixverse v6 accepts duration boundaries resolutions and styles."""
    assert getattr(config_for({**payload, field: value}), field) == value


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("field", "value"),
    [("duration", 0), ("duration", 16), ("resolution", "4K"), ("style", "realistic")],
)
def test_pixverse_v6_rejects_invalid_generation_options(
    payload: dict[str, object], field: str, value: object
) -> None:
    """Pixverse v6 rejects invalid generation options."""
    with pytest.raises(ValidationError, match=field):
        config_for({**payload, field: value})


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("field", ["prompt", "negative_prompt"])
def test_pixverse_v6_checks_utf8_bytes_for_both_prompts(
    payload: dict[str, object], field: str
) -> None:
    """Pixverse v6 checks utf8 bytes for both prompts."""
    text = "あ" * 682 + "ab"
    assert getattr(config_for({**payload, field: text}), field) == text
    with pytest.raises(ValidationError, match=field):
        config_for({**payload, field: "あ" * 683})


@pytest.mark.req("SP-GEVANNI-59")
def test_pixverse_v6_accepts_seed_and_audio_options(payload: dict[str, object]) -> None:
    """Pixverse v6 accepts seed and audio options."""
    config = config_for({**payload, "seed": -1, "generate_audio_switch": True})
    assert config.seed == -1
    assert config.generate_audio_switch is True


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("app_id", "field"),
    [(app_id, field) for (app_id, parameters) in INPUTS.items() for field in parameters],
)
def test_pixverse_v6_requires_each_mode_input(app_id: str, field: str) -> None:
    """Pixverse v6 requires each mode input."""
    parameters = {key: value for (key, value) in INPUTS[app_id].items() if key != field}
    with pytest.raises(ValidationError, match=field):
        config_for({"app_id": app_id, **parameters})


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    "aspect_ratio", ["16:9", "4:3", "1:1", "3:4", "9:16", "2:3", "3:2", "21:9"]
)
def test_pixverse_v6_transition_accepts_aspect_ratios(aspect_ratio: str) -> None:
    """Pixverse v6 transition accepts aspect ratios."""
    config = config_for({"app_id": TRANSITION, **INPUTS[TRANSITION], "aspect_ratio": aspect_ratio})
    assert config.aspect_ratio == aspect_ratio


@pytest.mark.req("SP-GEVANNI-59")
def test_pixverse_v6_transition_rejects_unsupported_aspect_ratio() -> None:
    """Pixverse v6 transition rejects unsupported aspect ratio."""
    with pytest.raises(ValidationError, match="aspect_ratio"):
        config_for({"app_id": TRANSITION, **INPUTS[TRANSITION], "aspect_ratio": "auto"})


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("thinking_type", [None, "enabled", "disabled", "auto"])
def test_pixverse_v6_transition_accepts_prompt_optimization(thinking_type: str | None) -> None:
    """Pixverse v6 transition accepts prompt optimization."""
    config = config_for(
        {
            "app_id": TRANSITION,
            **INPUTS[TRANSITION],
            "thinking_type": thinking_type,
            "generate_multi_clip_switch": True,
            "enable_safety_checker": False,
        }
    )
    assert config.thinking_type == thinking_type
    assert config.generate_multi_clip_switch is True
    assert config.enable_safety_checker is False


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    "field",
    ["aspect_ratio", "generate_multi_clip_switch", "thinking_type", "enable_safety_checker"],
)
def test_pixverse_v6_extend_rejects_options_not_supported_by_extension(field: str) -> None:
    """Pixverse v6 extend rejects options not supported by extension."""
    with pytest.raises(ValidationError, match=field):
        config_for({"app_id": EXTEND, **INPUTS[EXTEND], field: None})


@pytest.mark.req("SP-GEVANNI-59")
def test_pixverse_v6_endpoints_are_registered_with_seed_metadata(
    payload: dict[str, object],
) -> None:
    """Pixverse v6 endpoints are registered with seed metadata."""
    app_id = str(payload["app_id"])
    assert app_id in SUPPORTED_APP_IDS
    config = config_for(payload)
    assert config.seed_field == "seed"
    assert isinstance(validate_payload(payload), type(config))
    assert isinstance(validate_parameters(app_id, INPUTS[app_id]), type(config))
