"""Parameter contracts adapted from falx 00425e8: test_veo3_1_image_to_video.py."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from gevanni.core.providers._fal_veo3 import Veo31ImageToVideoConfig


@pytest.mark.req("SP-GEVANNI-59")
def test_veo3_1_image_to_video_accepts_schema_defaults() -> None:
    """Veo3 1 image to video accepts schema defaults."""
    config = Veo31ImageToVideoConfig(
        prompt="The subject turns toward the camera.", image_url="https://example.com/input.png"
    )
    assert config.model_dump() == {
        "prompt": "The subject turns toward the camera.",
        "aspect_ratio": "auto",
        "duration": "8s",
        "negative_prompt": None,
        "resolution": "720p",
        "generate_audio": True,
        "seed": None,
        "auto_fix": False,
        "safety_tolerance": "4",
        "image_url": "https://example.com/input.png",
    }


@pytest.mark.req("SP-GEVANNI-59")
def test_veo3_1_image_to_video_accepts_all_fields() -> None:
    """Veo3 1 image to video accepts all fields."""
    config = Veo31ImageToVideoConfig(
        prompt="Animate the product with a slow dolly-in.",
        aspect_ratio="16:9",
        duration="4s",
        negative_prompt="low detail",
        resolution="4k",
        generate_audio=False,
        seed=42,
        auto_fix=True,
        safety_tolerance="5",
        image_url="https://example.com/product.png",
    )
    assert config.aspect_ratio == "16:9"
    assert config.duration == "4s"
    assert config.negative_prompt == "low detail"
    assert config.resolution == "4k"
    assert config.generate_audio is False
    assert config.seed == 42
    assert config.auto_fix is True
    assert config.safety_tolerance == "5"


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("aspect_ratio", ["auto", "16:9", "9:16"])
def test_veo3_1_image_to_video_accepts_aspect_ratio_values(aspect_ratio: str) -> None:
    """Veo3 1 image to video accepts aspect ratio values."""
    config = Veo31ImageToVideoConfig(
        prompt="Animate the subject.",
        image_url="https://example.com/input.png",
        aspect_ratio=aspect_ratio,
    )
    assert config.aspect_ratio == aspect_ratio


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("payload", "needle"),
    [
        ({"prompt": "Animate the subject."}, "image_url"),
        ({"image_url": "https://example.com/input.png"}, "prompt"),
        (
            {
                "prompt": "Animate the subject.",
                "image_url": "https://example.com/input.png",
                "aspect_ratio": "1:1",
            },
            "aspect_ratio",
        ),
        (
            {
                "prompt": "Animate the subject.",
                "image_url": "https://example.com/input.png",
                "duration": "10s",
            },
            "duration",
        ),
    ],
)
def test_veo3_1_image_to_video_rejects_invalid_payloads(
    payload: dict[str, object], needle: str
) -> None:
    """Veo3 1 image to video rejects invalid payloads."""
    with pytest.raises(ValidationError, match=needle):
        Veo31ImageToVideoConfig.model_validate(payload)
