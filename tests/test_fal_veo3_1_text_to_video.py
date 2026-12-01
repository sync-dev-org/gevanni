"""Parameter contracts adapted from falx 00425e8: test_veo3_1_text_to_video.py."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from gevanni.core.providers._fal_veo3 import Veo31TextToVideoConfig


@pytest.mark.req("SP-GEVANNI-59")
def test_veo3_1_text_to_video_accepts_schema_defaults() -> None:
    """Veo3 1 text to video accepts schema defaults."""
    config = Veo31TextToVideoConfig(prompt="A cinematic street interview at sunset.")
    assert config.model_dump() == {
        "prompt": "A cinematic street interview at sunset.",
        "aspect_ratio": "16:9",
        "duration": "8s",
        "negative_prompt": None,
        "resolution": "720p",
        "generate_audio": True,
        "seed": None,
        "auto_fix": True,
        "safety_tolerance": "4",
    }


@pytest.mark.req("SP-GEVANNI-59")
def test_veo3_1_text_to_video_accepts_all_fields() -> None:
    """Veo3 1 text to video accepts all fields."""
    config = Veo31TextToVideoConfig(
        prompt="A crisp documentary shot of a tram crossing a bridge.",
        aspect_ratio="9:16",
        duration="6s",
        negative_prompt="blur, distortion",
        resolution="1080p",
        generate_audio=False,
        seed=1234,
        auto_fix=False,
        safety_tolerance="6",
    )
    assert config.aspect_ratio == "9:16"
    assert config.duration == "6s"
    assert config.negative_prompt == "blur, distortion"
    assert config.resolution == "1080p"
    assert config.generate_audio is False
    assert config.seed == 1234
    assert config.auto_fix is False
    assert config.safety_tolerance == "6"


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("duration", ["4s", "6s", "8s"])
def test_veo3_1_text_to_video_accepts_duration_values(duration: str) -> None:
    """Veo3 1 text to video accepts duration values."""
    config = Veo31TextToVideoConfig(prompt="A quiet city park.", duration=duration)
    assert config.duration == duration


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("payload", "needle"),
    [
        ({}, "prompt"),
        ({"prompt": "A quiet city park.", "aspect_ratio": "auto"}, "aspect_ratio"),
        ({"prompt": "A quiet city park.", "duration": "5s"}, "duration"),
        ({"prompt": "A quiet city park.", "resolution": "480p"}, "resolution"),
        ({"prompt": "A quiet city park.", "safety_tolerance": "7"}, "safety_tolerance"),
        (
            {"prompt": "A quiet city park.", "image_url": "https://example.com/input.png"},
            "image_url",
        ),
    ],
)
def test_veo3_1_text_to_video_rejects_invalid_payloads(
    payload: dict[str, object], needle: str
) -> None:
    """Veo3 1 text to video rejects invalid payloads."""
    with pytest.raises(ValidationError, match=needle):
        Veo31TextToVideoConfig.model_validate(payload)
