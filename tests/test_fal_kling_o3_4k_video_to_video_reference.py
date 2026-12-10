from __future__ import annotations

import pytest
from pydantic import ValidationError

from gevanni.core.providers._fal_kling_o3 import KlingVideoO34kVideoToVideoReferenceConfig
from gevanni.core.providers.fal import FalProvider

SUPPORTED_APP_IDS = FalProvider.models
config_class_for_app_id = FalProvider.model_for
APP_ID = "fal-ai/kling-video/o3/4k/video-to-video/reference"


@pytest.mark.req("SP-GEVANNI-59")
def test_kling_o3_4k_video_to_video_reference_accepts_schema_defaults() -> None:
    """Kling o3 4k video to video reference accepts schema defaults."""
    config = KlingVideoO34kVideoToVideoReferenceConfig(
        prompt="Follow the watercolor style of the reference.",
        video_url="https://example.com/reference.mp4",
    )
    assert config.model_dump() == {
        "enable_safety_checker": True,
        "prompt": "Follow the watercolor style of the reference.",
        "video_url": "https://example.com/reference.mp4",
        "shot_type": "customize",
        "elements": None,
        "keep_audio": True,
        "image_urls": None,
        "aspect_ratio": "auto",
        "duration": None,
    }


@pytest.mark.req("SP-GEVANNI-59")
def test_kling_o3_4k_video_to_video_reference_accepts_all_fields() -> None:
    """Kling o3 4k video to video reference accepts all fields."""
    config = KlingVideoO34kVideoToVideoReferenceConfig(
        prompt="Integrate @Element1 and follow @Image1 styling.",
        video_url="https://example.com/reference.mov",
        elements=[{"frontal_image_url": "https://example.com/front.png"}],
        keep_audio=False,
        image_urls=["https://example.com/style.png"],
        aspect_ratio="9:16",
        duration="15",
    )
    assert config.keep_audio is False
    assert config.aspect_ratio == "9:16"
    assert config.duration == "15"


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("aspect_ratio", ["auto", "16:9", "9:16", "1:1"])
def test_kling_o3_4k_video_to_video_reference_accepts_aspect_ratio_enum(aspect_ratio: str) -> None:
    """Kling o3 4k video to video reference accepts aspect ratio enum."""
    config = KlingVideoO34kVideoToVideoReferenceConfig(
        prompt="Restyle the clip.",
        video_url="https://example.com/reference.mp4",
        aspect_ratio=aspect_ratio,
    )
    assert config.aspect_ratio == aspect_ratio


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("duration", [None, *[str(value) for value in range(3, 16)]])
def test_kling_o3_4k_video_to_video_reference_accepts_duration_enum(duration: str | None) -> None:
    """Kling o3 4k video to video reference accepts duration enum."""
    config = KlingVideoO34kVideoToVideoReferenceConfig(
        prompt="Restyle the clip.", video_url="https://example.com/reference.mp4", duration=duration
    )
    assert config.duration == duration


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("parameters", "needle"),
    [
        ({"video_url": "https://example.com/reference.mp4"}, "prompt"),
        ({"prompt": "Restyle the clip."}, "video_url"),
        (
            {
                "prompt": "Restyle the clip.",
                "video_url": "https://example.com/reference.mp4",
                "aspect_ratio": "4:3",
            },
            "aspect_ratio",
        ),
        (
            {
                "prompt": "Restyle the clip.",
                "video_url": "https://example.com/reference.mp4",
                "duration": "2",
            },
            "duration",
        ),
        (
            {
                "prompt": "Restyle the clip.",
                "video_url": "https://example.com/reference.mp4",
                "duration": 3,
            },
            "duration",
        ),
        (
            {
                "prompt": "Restyle the clip.",
                "video_url": "https://example.com/reference.mp4",
                "elements": [{"frontal_image_url": "https://example.com/front.png"}],
                "image_urls": [
                    f"https://example.com/ref-{index}https://input.test/.png" for index in range(4)
                ],
            },
            "at most 4 references",
        ),
        (
            {
                "prompt": "Restyle the clip.",
                "video_url": "https://example.com/reference.mp4",
                "unexpected": True,
            },
            "unexpected",
        ),
    ],
)
def test_kling_o3_4k_video_to_video_reference_rejects_invalid_payloads(
    parameters: dict[str, object], needle: str
) -> None:
    """Kling o3 4k video to video reference rejects invalid payloads."""
    with pytest.raises(ValidationError, match=needle):
        KlingVideoO34kVideoToVideoReferenceConfig.model_validate({**parameters})


@pytest.mark.req("SP-GEVANNI-59")
def test_kling_o3_4k_video_to_video_reference_is_registered() -> None:
    """Kling o3 4k video to video reference is registered."""
    assert APP_ID in SUPPORTED_APP_IDS
    assert config_class_for_app_id(APP_ID) is KlingVideoO34kVideoToVideoReferenceConfig
    assert KlingVideoO34kVideoToVideoReferenceConfig.seed_field is None
