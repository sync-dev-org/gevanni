from __future__ import annotations

import pytest
from pydantic import ValidationError

from gevanni.core.providers._fal_kling_v3 import (
    KlingV3ImageElementInput,
    KlingVideoV3ProMotionControlConfig,
)


@pytest.mark.req("SP-GEVANNI-59")
def test_kling_v3_motion_control_config_accepts_minimal_required_fields() -> None:
    """Kling v3 motion control config accepts minimal required fields."""
    config = KlingVideoV3ProMotionControlConfig(
        image_url="https://example.com/character.png",
        video_url="https://example.com/motion.mp4",
        character_orientation="image",
    )
    assert config.prompt is None
    assert config.image_url == "https://example.com/character.png"
    assert config.video_url == "https://example.com/motion.mp4"
    assert config.character_orientation == "image"
    assert config.elements is None
    assert config.keep_original_sound is True


@pytest.mark.req("SP-GEVANNI-59")
def test_kling_v3_motion_control_config_accepts_all_fields() -> None:
    """Kling v3 motion control config accepts all fields."""
    config = KlingVideoV3ProMotionControlConfig(
        prompt="Make the character perform the same dance as the reference video.",
        image_url="https://example.com/character.webp",
        video_url="https://example.com/motion.mp4",
        character_orientation="video",
        elements=[
            KlingV3ImageElementInput(
                frontal_image_url="https://example.com/face-front.png",
                reference_image_urls=[
                    "https://example.com/face-left.png",
                    "https://example.com/face-right.png",
                ],
            )
        ],
        keep_original_sound=False,
    )
    assert config.model_dump() == {
        "enable_safety_checker": True,
        "prompt": "Make the character perform the same dance as the reference video.",
        "image_url": "https://example.com/character.webp",
        "video_url": "https://example.com/motion.mp4",
        "character_orientation": "video",
        "elements": [
            {
                "frontal_image_url": "https://example.com/face-front.png",
                "reference_image_urls": [
                    "https://example.com/face-left.png",
                    "https://example.com/face-right.png",
                ],
            }
        ],
        "keep_original_sound": False,
    }


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("character_orientation", ["image", "video"])
def test_kling_v3_motion_control_config_accepts_character_orientation_enum(
    character_orientation: str,
) -> None:
    """Kling v3 motion control config accepts character orientation enum."""
    config = KlingVideoV3ProMotionControlConfig.model_validate(
        {
            "image_url": "https://example.com/character.jpg",
            "video_url": "https://example.com/motion.mp4",
            "character_orientation": character_orientation,
        }
    )
    assert config.character_orientation == character_orientation


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("payload", "needle"),
    [
        (
            {"video_url": "https://example.com/motion.mp4", "character_orientation": "image"},
            "image_url",
        ),
        (
            {"image_url": "https://example.com/character.jpg", "character_orientation": "image"},
            "video_url",
        ),
        (
            {
                "image_url": "https://example.com/character.jpg",
                "video_url": "https://example.com/motion.mp4",
            },
            "character_orientation",
        ),
        (
            {
                "image_url": "https://example.com/character.jpg",
                "video_url": "https://example.com/motion.mp4",
                "character_orientation": "front",
            },
            "character_orientation",
        ),
        (
            {
                "image_url": "https://example.com/character.jpg",
                "video_url": "https://example.com/motion.mp4",
                "character_orientation": "image",
                "unexpected": True,
            },
            "unexpected",
        ),
        (
            {
                "prompt": "x" * 2501,
                "image_url": "https://example.com/character.jpg",
                "video_url": "https://example.com/motion.mp4",
                "character_orientation": "image",
            },
            "prompt",
        ),
        (
            {
                "image_url": "https://example.com/character.jpg",
                "video_url": "https://example.com/motion.mp4",
                "character_orientation": "video",
                "elements": [
                    {"frontal_image_url": "https://example.com/face-1.png"},
                    {"frontal_image_url": "https://example.com/face-2.png"},
                ],
            },
            "elements",
        ),
        (
            {
                "image_url": "https://example.com/character.jpg",
                "video_url": "https://example.com/motion.mp4",
                "character_orientation": "image",
                "elements": [{"frontal_image_url": "https://example.com/face-front.png"}],
            },
            "character_orientation",
        ),
        (
            {
                "image_url": "https://example.com/character.jpg",
                "video_url": "https://example.com/motion.mp4",
                "character_orientation": "video",
                "elements": [{}],
            },
            "frontal_image_url or reference_image_urls",
        ),
        (
            {
                "image_url": "https://example.com/character.jpg",
                "video_url": "https://example.com/motion.mp4",
                "character_orientation": "video",
                "elements": [{"reference_image_urls": []}],
            },
            "reference_image_urls",
        ),
        (
            {
                "image_url": "https://example.com/character.jpg",
                "video_url": "https://example.com/motion.mp4",
                "character_orientation": "video",
                "elements": [
                    {
                        "reference_image_urls": [
                            "https://example.com/face-1.png",
                            "https://example.com/face-2.png",
                            "https://example.com/face-3.png",
                            "https://example.com/face-4.png",
                        ]
                    }
                ],
            },
            "reference_image_urls",
        ),
    ],
)
def test_kling_v3_motion_control_config_rejects_invalid_payloads(
    payload: dict[str, object], needle: str
) -> None:
    """Kling v3 motion control config rejects invalid payloads."""
    with pytest.raises(ValidationError, match=needle):
        KlingVideoV3ProMotionControlConfig.model_validate(payload)
