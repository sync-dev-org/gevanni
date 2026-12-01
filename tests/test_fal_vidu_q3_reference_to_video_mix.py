from __future__ import annotations

import pytest
from _fal_video_support import (
    parameter_values,
)
from pydantic import ValidationError

from gevanni.core.providers._fal_vidu import ViduQ3ReferenceToVideoMixConfig


@pytest.mark.req("SP-GEVANNI-59")
def test_vidu_q3_reference_to_video_mix_accepts_schema_defaults() -> None:
    """Vidu q3 reference to video mix accepts schema defaults."""
    config = ViduQ3ReferenceToVideoMixConfig(
        prompt="A character walks across a beach while catching an apple.",
        reference_image_urls=["https://example.com/ref-1.png", "https://example.com/ref-2.png"],
    )
    assert config.model_dump() == parameter_values(
        {
            "app_id": "fal-ai/vidu/q3/reference-to-video/mix",
            "prompt": "A character walks across a beach while catching an apple.",
            "reference_image_urls": [
                "https://example.com/ref-1.png",
                "https://example.com/ref-2.png",
            ],
            "duration": 5,
            "seed": None,
            "aspect_ratio": "16:9",
            "resolution": "720p",
            "audio": True,
            "enable_safety_checker": True,
        }
    )


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("enable_safety_checker", [True, False, None])
def test_vidu_q3_reference_to_video_mix_accepts_nullable_safety_checker(
    enable_safety_checker: bool | None,
) -> None:
    """Vidu q3 reference to video mix accepts nullable safety checker."""
    config = ViduQ3ReferenceToVideoMixConfig(
        prompt="Animate the references.",
        reference_image_urls=["https://example.com/ref.png"],
        enable_safety_checker=enable_safety_checker,
    )
    assert config.model_dump()["enable_safety_checker"] is enable_safety_checker


@pytest.mark.req("SP-GEVANNI-59")
def test_vidu_q3_reference_to_video_mix_accepts_all_fields() -> None:
    """Vidu q3 reference to video mix accepts all fields."""
    config = ViduQ3ReferenceToVideoMixConfig(
        prompt="Preserve the character identity across a studio camera move.",
        reference_image_urls=[
            "https://example.com/ref-1.png",
            "https://example.com/ref-2.png",
            "https://example.com/ref-3.png",
            "https://example.com/ref-4.png",
        ],
        duration=16,
        seed=777,
        aspect_ratio="1:1",
        resolution="540p",
        audio=False,
    )
    assert config.duration == 16
    assert config.seed == 777
    assert config.aspect_ratio == "1:1"
    assert config.resolution == "540p"
    assert config.audio is False


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("duration", [1, 16])
def test_vidu_q3_reference_to_video_mix_accepts_duration_boundaries(duration: int) -> None:
    """Vidu q3 reference to video mix accepts duration boundaries."""
    config = ViduQ3ReferenceToVideoMixConfig(
        prompt="Animate the references.",
        reference_image_urls=["https://example.com/ref.png"],
        duration=duration,
    )
    assert config.duration == duration


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("count", [1, 4])
def test_vidu_q3_reference_to_video_mix_accepts_reference_image_count_boundaries(
    count: int,
) -> None:
    """Vidu q3 reference to video mix accepts reference image count boundaries."""
    config = ViduQ3ReferenceToVideoMixConfig(
        prompt="Animate the references.",
        reference_image_urls=[
            f"https://example.com/ref-{index}.png" for index in range(1, count + 1)
        ],
    )
    assert len(config.reference_image_urls) == count


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("payload", "needle"),
    [
        (
            {
                "app_id": "fal-ai/vidu/q3/reference-to-video/mix",
                "reference_image_urls": ["https://example.com/ref.png"],
            },
            "prompt",
        ),
        (
            {
                "app_id": "fal-ai/vidu/q3/reference-to-video/mix",
                "prompt": "Animate the references.",
            },
            "reference_image_urls",
        ),
        (
            {
                "app_id": "fal-ai/vidu/q3/reference-to-video/mix",
                "prompt": "Animate the references.",
                "reference_image_urls": [],
            },
            "reference_image_urls",
        ),
        (
            {
                "app_id": "fal-ai/vidu/q3/reference-to-video/mix",
                "prompt": "Animate the references.",
                "reference_image_urls": [
                    "https://example.com/ref-1.png",
                    "https://example.com/ref-2.png",
                    "https://example.com/ref-3.png",
                    "https://example.com/ref-4.png",
                    "https://example.com/ref-5.png",
                ],
            },
            "reference_image_urls",
        ),
        (
            {
                "app_id": "fal-ai/vidu/q3/reference-to-video/mix",
                "prompt": "Animate the references.",
                "reference_image_urls": ["https://example.com/ref.png"],
                "duration": 0,
            },
            "duration",
        ),
        (
            {
                "app_id": "fal-ai/vidu/q3/reference-to-video/mix",
                "prompt": "Animate the references.",
                "reference_image_urls": ["https://example.com/ref.png"],
                "aspect_ratio": "auto",
            },
            "aspect_ratio",
        ),
    ],
)
def test_vidu_q3_reference_to_video_mix_rejects_invalid_payloads(
    payload: dict[str, object], needle: str
) -> None:
    """Vidu q3 reference to video mix rejects invalid payloads."""
    with pytest.raises(ValidationError, match=needle):
        ViduQ3ReferenceToVideoMixConfig.model_validate(parameter_values(payload))
