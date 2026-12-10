from __future__ import annotations

import pytest
from pydantic import ValidationError

from gevanni.core.providers._fal_kling_o3 import (
    KlingO3ImageElementInput,
    KlingVideoO3ProVideoToVideoEditConfig,
)


@pytest.mark.req("SP-GEVANNI-59")
def test_kling_o3_pro_video_to_video_edit_accepts_schema_defaults() -> None:
    """Kling o3 pro video to video edit accepts schema defaults."""
    config = KlingVideoO3ProVideoToVideoEditConfig(
        prompt="Change environment to snow.", video_url="https://example.com/reference.mp4"
    )
    assert config.model_dump() == {
        "enable_safety_checker": True,
        "prompt": "Change environment to snow.",
        "video_url": "https://example.com/reference.mp4",
        "shot_type": "customize",
        "elements": None,
        "keep_audio": True,
        "image_urls": None,
    }


@pytest.mark.req("SP-GEVANNI-59")
def test_kling_o3_pro_video_to_video_edit_accepts_elements_and_image_refs() -> None:
    """Kling o3 pro video to video edit accepts elements and image refs."""
    config = KlingVideoO3ProVideoToVideoEditConfig(
        prompt="Replace animal with @Element1 and match @Image2.",
        video_url="https://example.com/reference.mov",
        elements=[
            KlingO3ImageElementInput(
                frontal_image_url="https://example.com/front.png",
                reference_image_urls=["https://example.com/side.png"],
            )
        ],
        keep_audio=False,
        image_urls=["https://example.com/ref-1.png", "https://example.com/ref-2.png"],
    )
    assert config.keep_audio is False
    assert len(config.elements or []) == 1
    assert len(config.image_urls or []) == 2


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("payload", "needle"),
    [
        ({"video_url": "https://example.com/reference.mp4"}, "prompt"),
        ({"prompt": "Edit the clip."}, "video_url"),
        (
            {
                "prompt": "Edit the clip.",
                "video_url": "https://example.com/reference.mp4",
                "shot_type": "intelligent",
            },
            "customize",
        ),
        (
            {
                "prompt": "Show @Element1.",
                "video_url": "https://example.com/reference.mp4",
                "elements": [{}],
            },
            "frontal_image_url or reference_image_urls",
        ),
        (
            {
                "prompt": "Show @Element2.",
                "video_url": "https://example.com/reference.mp4",
                "elements": [{"frontal_image_url": "https://example.com/front.png"}],
            },
            "@Element2",
        ),
        (
            {
                "prompt": "Show @Image2.",
                "video_url": "https://example.com/reference.mp4",
                "image_urls": ["https://example.com/ref-1.png"],
            },
            "@Image2",
        ),
        (
            {
                "prompt": "Edit the clip.",
                "video_url": "https://example.com/reference.mp4",
                "elements": [{"frontal_image_url": "https://example.com/front.png"}],
                "image_urls": [
                    "https://example.com/ref-1.png",
                    "https://example.com/ref-2.png",
                    "https://example.com/ref-3.png",
                    "https://example.com/ref-4.png",
                ],
            },
            "at most 4 references",
        ),
    ],
)
def test_kling_o3_pro_video_to_video_edit_rejects_invalid_payloads(
    payload: dict[str, object], needle: str
) -> None:
    """Kling o3 pro video to video edit rejects invalid payloads."""
    with pytest.raises(ValidationError, match=needle):
        KlingVideoO3ProVideoToVideoEditConfig.model_validate(payload)
