"""Parameter contracts adapted from falx 00425e8: test_veo3_1_first_last_frame_to_video.py."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from gevanni.core.providers._fal_veo3 import Veo31FirstLastFrameToVideoConfig


@pytest.mark.req("SP-GEVANNI-59")
def test_veo3_1_first_last_frame_to_video_accepts_schema_defaults() -> None:
    """Veo3 1 first last frame to video accepts schema defaults."""
    config = Veo31FirstLastFrameToVideoConfig(
        prompt="Animate smoothly from the first frame to the last frame.",
        first_frame_url="https://example.com/first.png",
        last_frame_url="https://example.com/last.png",
    )
    assert config.model_dump() == {
        "prompt": "Animate smoothly from the first frame to the last frame.",
        "aspect_ratio": "auto",
        "duration": "8s",
        "negative_prompt": None,
        "resolution": "720p",
        "generate_audio": True,
        "seed": None,
        "auto_fix": False,
        "safety_tolerance": "4",
        "first_frame_url": "https://example.com/first.png",
        "last_frame_url": "https://example.com/last.png",
    }


@pytest.mark.req("SP-GEVANNI-59")
def test_veo3_1_first_last_frame_to_video_accepts_all_fields() -> None:
    """Veo3 1 first last frame to video accepts all fields."""
    config = Veo31FirstLastFrameToVideoConfig(
        prompt="Move from morning to night with a smooth camera arc.",
        aspect_ratio="9:16",
        duration="6s",
        negative_prompt="jitter",
        resolution="1080p",
        generate_audio=False,
        seed=9001,
        auto_fix=True,
        safety_tolerance="2",
        first_frame_url="https://example.com/morning.png",
        last_frame_url="https://example.com/night.png",
    )
    assert config.aspect_ratio == "9:16"
    assert config.duration == "6s"
    assert config.negative_prompt == "jitter"
    assert config.resolution == "1080p"
    assert config.generate_audio is False
    assert config.seed == 9001
    assert config.auto_fix is True
    assert config.safety_tolerance == "2"


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("payload", "needle"),
    [
        (
            {"prompt": "Animate between frames.", "last_frame_url": "https://example.com/last.png"},
            "first_frame_url",
        ),
        (
            {
                "prompt": "Animate between frames.",
                "first_frame_url": "https://example.com/first.png",
            },
            "last_frame_url",
        ),
        (
            {
                "prompt": "Animate between frames.",
                "first_frame_url": "https://example.com/first.png",
                "last_frame_url": "https://example.com/last.png",
                "aspect_ratio": "1:1",
            },
            "aspect_ratio",
        ),
        (
            {
                "prompt": "Animate between frames.",
                "first_frame_url": "https://example.com/first.png",
                "last_frame_url": "https://example.com/last.png",
                "resolution": "2k",
            },
            "resolution",
        ),
    ],
)
def test_veo3_1_first_last_frame_to_video_rejects_invalid_payloads(
    payload: dict[str, object], needle: str
) -> None:
    """Veo3 1 first last frame to video rejects invalid payloads."""
    with pytest.raises(ValidationError, match=needle):
        Veo31FirstLastFrameToVideoConfig.model_validate(payload)
