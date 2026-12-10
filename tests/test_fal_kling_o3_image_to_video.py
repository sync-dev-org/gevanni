from __future__ import annotations

import pytest
from pydantic import ValidationError

from gevanni.core.providers._fal_kling_o3 import (
    KlingO3MultiPromptElement,
    KlingVideoO3ProImageToVideoConfig,
    KlingVideoO34kImageToVideoConfig,
)


@pytest.mark.req("SP-GEVANNI-59")
def test_kling_o3_pro_image_to_video_accepts_schema_defaults() -> None:
    """Kling o3 pro image to video accepts schema defaults."""
    config = KlingVideoO3ProImageToVideoConfig(
        prompt="The character walks forward slowly.", image_url="https://example.com/start.png"
    )
    assert config.model_dump() == {
        "enable_safety_checker": True,
        "prompt": "The character walks forward slowly.",
        "image_url": "https://example.com/start.png",
        "shot_type": "customize",
        "end_image_url": None,
        "multi_prompt": None,
        "duration": "5",
        "generate_audio": False,
    }


@pytest.mark.req("SP-GEVANNI-59")
def test_kling_o3_4k_image_to_video_accepts_end_frame_and_multi_prompt() -> None:
    """Kling o3 4k image to video accepts end frame and multi prompt."""
    config = KlingVideoO34kImageToVideoConfig(
        image_url="https://example.com/start.png",
        end_image_url="https://example.com/end.png",
        multi_prompt=[
            KlingO3MultiPromptElement(prompt="First shot.", duration="3"),
            KlingO3MultiPromptElement(prompt="Second shot.", duration="5"),
        ],
        duration="8",
        generate_audio=True,
        shot_type="intelligent",
    )
    assert config.app_id == "fal-ai/kling-video/o3/4k/image-to-video"
    assert config.prompt is None
    assert config.end_image_url == "https://example.com/end.png"
    assert config.duration == "8"
    assert config.generate_audio is True


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("payload", "needle"),
    [
        ({"prompt": "Move gently."}, "image_url"),
        ({"image_url": "https://example.com/start.png"}, "prompt or multi_prompt"),
        (
            {
                "prompt": "Move gently.",
                "multi_prompt": [{"prompt": "Second shot."}],
                "image_url": "https://example.com/start.png",
            },
            "cannot be combined with multi_prompt",
        ),
        (
            {
                "prompt": "Move gently.",
                "image_url": "https://example.com/start.png",
                "duration": "16",
            },
            "duration",
        ),
        (
            {
                "prompt": "Move gently.",
                "image_url": "https://example.com/start.png",
                "shot_type": "manual",
            },
            "shot_type",
        ),
    ],
)
def test_kling_o3_image_to_video_rejects_invalid_payloads(
    payload: dict[str, object], needle: str
) -> None:
    """Kling o3 image to video rejects invalid payloads."""
    with pytest.raises(ValidationError, match=needle):
        KlingVideoO3ProImageToVideoConfig.model_validate(payload)
