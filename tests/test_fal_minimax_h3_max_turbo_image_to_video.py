from __future__ import annotations

import pytest
from _fal_video_support import (
    SUPPORTED_APP_IDS,
    parameter_values,
    validate_parameters,
    validate_payload,
)
from pydantic import ValidationError

from gevanni.core.providers._fal_minimax import MinimaxH3MaxTurboImageToVideoConfig

APP_ID = "minimax/h3-max-turbo/image-to-video"


@pytest.mark.req("SP-GEVANNI-59")
def test_minimax_h3_max_turbo_image_to_video_accepts_schema_defaults() -> None:
    """Minimax h3 max turbo image to video accepts schema defaults."""
    config = MinimaxH3MaxTurboImageToVideoConfig(
        prompt="The camera slowly reveals a mountain landscape.", prompt_expansion_mode="balanced"
    )
    assert config.model_dump() == parameter_values(
        {
            "target_audio_url": None,
            "app_id": APP_ID,
            "prompt": "The camera slowly reveals a mountain landscape.",
            "duration": 5,
            "resolution": "768P",
            "seed": None,
            "enable_safety_checker": True,
            "sync_mode": False,
            "prompt_expansion_mode": "balanced",
            "image_url": None,
            "end_image_url": None,
        }
    )


@pytest.mark.req("SP-GEVANNI-59")
def test_minimax_h3_max_turbo_image_to_video_accepts_all_fields() -> None:
    """Minimax h3 max turbo image to video accepts all fields."""
    config = MinimaxH3MaxTurboImageToVideoConfig(
        prompt="Clouds drift overhead while the camera pulls back.",
        duration=15,
        resolution="1080P",
        seed=42,
        enable_safety_checker=False,
        sync_mode=True,
        prompt_expansion_mode="quality",
        image_url="https://example.com/first.png",
        end_image_url="https://example.com/last.png",
    )
    assert config.model_dump() == parameter_values(
        {
            "target_audio_url": None,
            "app_id": APP_ID,
            "prompt": "Clouds drift overhead while the camera pulls back.",
            "duration": 15,
            "resolution": "1080P",
            "seed": 42,
            "enable_safety_checker": False,
            "sync_mode": True,
            "prompt_expansion_mode": "quality",
            "image_url": "https://example.com/first.png",
            "end_image_url": "https://example.com/last.png",
        }
    )


@pytest.mark.req("SP-GEVANNI-59")
def test_minimax_h3_max_turbo_image_to_video_declares_optional_expansion_mode() -> None:
    """Minimax h3 max turbo image to video declares an optional expansion mode."""
    schema = MinimaxH3MaxTurboImageToVideoConfig.model_json_schema()
    assert set(schema.get("required", [])) == {"prompt"}
    assert schema["properties"]["prompt_expansion_mode"]["default"] == "balanced"


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("resolution", ["480P", "768P", "1080P"])
def test_minimax_h3_max_turbo_image_to_video_accepts_resolution_enum(resolution: str) -> None:
    """Minimax h3 max turbo image to video accepts resolution enum."""
    config = MinimaxH3MaxTurboImageToVideoConfig(
        prompt="Clouds drift over a quiet valley.",
        prompt_expansion_mode="balanced",
        resolution=resolution,
    )
    assert config.resolution == resolution


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("duration", [0.92, 1.5, 15])
def test_minimax_h3_max_turbo_image_to_video_accepts_duration_boundaries(duration: float) -> None:
    """Minimax h3 max turbo image to video accepts duration boundaries."""
    config = MinimaxH3MaxTurboImageToVideoConfig(
        prompt="Clouds drift over a quiet valley.",
        prompt_expansion_mode="balanced",
        duration=duration,
    )
    assert config.duration == duration


@pytest.mark.req("SP-GEVANNI-59")
def test_minimax_h3_max_turbo_image_to_video_accepts_backend_mode_perl() -> None:
    """Accepts "perl", a mode fal's backend listed in a 422 (actual API, 2026-12-10)."""
    config = MinimaxH3MaxTurboImageToVideoConfig(
        prompt="Clouds drift over a quiet valley.", prompt_expansion_mode="perl"
    )
    assert config.prompt_expansion_mode == "perl"


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("payload", "needle"),
    [
        ({"app_id": APP_ID, "prompt_expansion_mode": "balanced"}, "prompt"),
        (
            {
                "app_id": APP_ID,
                "prompt": "Clouds drift over a valley.",
                "prompt_expansion_mode": None,
            },
            "prompt_expansion_mode",
        ),
        ({"app_id": APP_ID, "prompt": "", "prompt_expansion_mode": "balanced"}, "prompt"),
        ({"app_id": APP_ID, "prompt": "x" * 50001, "prompt_expansion_mode": "balanced"}, "prompt"),
        (
            {
                "app_id": APP_ID,
                "prompt": "Clouds drift over a valley.",
                "prompt_expansion_mode": "balanced",
                "resolution": "4K",
            },
            "resolution",
        ),
        (
            {
                "app_id": APP_ID,
                "prompt": "Clouds drift over a valley.",
                "prompt_expansion_mode": "balanced",
                "duration": 0.91,
            },
            "duration",
        ),
        (
            {
                "app_id": APP_ID,
                "prompt": "Clouds drift over a valley.",
                "prompt_expansion_mode": "balanced",
                "duration": 16,
            },
            "duration",
        ),
        (
            {
                "app_id": APP_ID,
                "prompt": "Clouds drift over a valley.",
                "prompt_expansion_mode": "balanced",
                "unexpected": True,
            },
            "unexpected",
        ),
    ],
)
def test_minimax_h3_max_turbo_image_to_video_rejects_invalid_payloads(
    payload: dict[str, object], needle: str
) -> None:
    """Minimax h3 max turbo image to video rejects invalid payloads."""
    with pytest.raises(ValidationError, match=needle):
        MinimaxH3MaxTurboImageToVideoConfig.model_validate(parameter_values(payload))


@pytest.mark.req("SP-GEVANNI-59")
def test_minimax_h3_max_turbo_image_to_video_routes_through_registry() -> None:
    """Minimax h3 max turbo image to video routes through registry."""
    payload = {
        "app_id": APP_ID,
        "prompt": "Clouds drift over a quiet valley.",
        "prompt_expansion_mode": "balanced",
    }
    parsed = validate_payload(payload)
    validated = validate_parameters(
        APP_ID, {key: value for (key, value) in payload.items() if key != "app_id"}
    )
    assert APP_ID in SUPPORTED_APP_IDS
    assert isinstance(parsed, MinimaxH3MaxTurboImageToVideoConfig)
    assert isinstance(validated, MinimaxH3MaxTurboImageToVideoConfig)
    assert MinimaxH3MaxTurboImageToVideoConfig.seed_field == "seed"
