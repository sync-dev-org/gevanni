"""Parameter contracts adapted from falx 00425e8: test_veo3_1_reference_to_video.py."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from gevanni.core.providers._fal_veo3 import Veo31ReferenceToVideoConfig


@pytest.mark.req("SP-GEVANNI-59")
def test_veo3_1_reference_to_video_accepts_schema_defaults() -> None:
    """Veo3 1 reference to video accepts schema defaults."""
    config = Veo31ReferenceToVideoConfig(
        prompt="Animate the references into a cohesive product shot.",
        image_urls=["https://example.com/ref-1.png", "https://example.com/ref-2.png"],
    )
    assert config.model_dump() == {
        "prompt": "Animate the references into a cohesive product shot.",
        "aspect_ratio": "16:9",
        "duration": "8s",
        "resolution": "720p",
        "generate_audio": True,
        "auto_fix": False,
        "safety_tolerance": "4",
        "image_urls": ["https://example.com/ref-1.png", "https://example.com/ref-2.png"],
    }


@pytest.mark.req("SP-GEVANNI-59")
def test_veo3_1_reference_to_video_accepts_all_fields() -> None:
    """Veo3 1 reference to video accepts all fields."""
    config = Veo31ReferenceToVideoConfig(
        prompt="Use the references to preserve the character identity.",
        aspect_ratio="9:16",
        duration="8s",
        resolution="4k",
        generate_audio=False,
        auto_fix=True,
        safety_tolerance="1",
        image_urls=["https://example.com/ref.png"],
    )
    assert config.aspect_ratio == "9:16"
    assert config.duration == "8s"
    assert config.resolution == "4k"
    assert config.generate_audio is False
    assert config.auto_fix is True
    assert config.safety_tolerance == "1"


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("duration", ["4s", "12s", "custom-duration"])
def test_veo3_1_reference_to_video_rejects_unsupported_duration(duration: str) -> None:
    """Veo3 1 reference to video rejects unsupported duration."""
    with pytest.raises(ValidationError, match="duration"):
        Veo31ReferenceToVideoConfig(
            prompt="Animate the references.",
            image_urls=["https://example.com/ref.png"],
            duration=duration,
        )


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("payload", "needle"),
    [
        ({"image_urls": ["https://example.com/ref.png"]}, "prompt"),
        ({"prompt": "Animate the references."}, "image_urls"),
        (
            {
                "prompt": "Animate the references.",
                "image_urls": ["https://example.com/ref.png"],
                "aspect_ratio": "auto",
            },
            "aspect_ratio",
        ),
        (
            {
                "prompt": "Animate the references.",
                "image_urls": ["https://example.com/ref.png"],
                "negative_prompt": "blur",
            },
            "negative_prompt",
        ),
        (
            {
                "prompt": "Animate the references.",
                "image_urls": ["https://example.com/ref.png"],
                "seed": 42,
            },
            "seed",
        ),
    ],
)
def test_veo3_1_reference_to_video_rejects_invalid_payloads(
    payload: dict[str, object], needle: str
) -> None:
    """Veo3 1 reference to video rejects invalid payloads."""
    with pytest.raises(ValidationError, match=needle):
        Veo31ReferenceToVideoConfig.model_validate(payload)
