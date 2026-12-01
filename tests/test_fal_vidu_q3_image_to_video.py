from __future__ import annotations

import pytest
from _fal_video_support import (
    parameter_values,
)
from pydantic import ValidationError

from gevanni.core.providers._fal_vidu import ViduQ3ImageToVideoConfig


@pytest.mark.req("SP-GEVANNI-59")
def test_vidu_q3_image_to_video_accepts_schema_defaults() -> None:
    """Vidu q3 image to video accepts schema defaults."""
    config = ViduQ3ImageToVideoConfig(image_url="https://example.com/start.png")
    assert config.model_dump() == parameter_values(
        {
            "app_id": "fal-ai/vidu/q3/image-to-video",
            "prompt": "",
            "image_url": "https://example.com/start.png",
            "end_image_url": None,
            "duration": 5,
            "seed": None,
            "resolution": "720p",
            "audio": True,
            "enable_safety_checker": True,
        }
    )


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("enable_safety_checker", [True, False, None])
def test_vidu_q3_image_to_video_accepts_nullable_safety_checker(
    enable_safety_checker: bool | None,
) -> None:
    """Vidu q3 image to video accepts nullable safety checker."""
    config = ViduQ3ImageToVideoConfig(
        image_url="https://example.com/start.png", enable_safety_checker=enable_safety_checker
    )
    assert config.model_dump()["enable_safety_checker"] is enable_safety_checker


@pytest.mark.req("SP-GEVANNI-59")
def test_vidu_q3_image_to_video_accepts_all_fields() -> None:
    """Vidu q3 image to video accepts all fields."""
    config = ViduQ3ImageToVideoConfig(
        prompt="The product rotates on a polished table.",
        image_url="https://example.com/start.png",
        end_image_url="https://example.com/end.png",
        duration=12,
        seed=42,
        resolution="1080p",
        audio=False,
    )
    assert config.prompt == "The product rotates on a polished table."
    assert config.end_image_url == "https://example.com/end.png"
    assert config.duration == 12
    assert config.seed == 42
    assert config.resolution == "1080p"
    assert config.audio is False


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("duration", [1, 16])
def test_vidu_q3_image_to_video_accepts_duration_boundaries(duration: int) -> None:
    """Vidu q3 image to video accepts duration boundaries."""
    config = ViduQ3ImageToVideoConfig(image_url="https://example.com/start.png", duration=duration)
    assert config.duration == duration


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("resolution", ["360p", "540p", "720p", "1080p"])
def test_vidu_q3_image_to_video_accepts_resolution_values(resolution: str) -> None:
    """Vidu q3 image to video accepts resolution values."""
    config = ViduQ3ImageToVideoConfig(
        image_url="https://example.com/start.png", resolution=resolution
    )
    assert config.resolution == resolution


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("payload", "needle"),
    [
        ({"app_id": "fal-ai/vidu/q3/image-to-video"}, "image_url"),
        (
            {
                "app_id": "fal-ai/vidu/q3/image-to-video",
                "prompt": "x" * 2001,
                "image_url": "https://example.com/start.png",
            },
            "prompt",
        ),
        (
            {
                "app_id": "fal-ai/vidu/q3/image-to-video",
                "image_url": "https://example.com/start.png",
                "duration": 0,
            },
            "duration",
        ),
        (
            {
                "app_id": "fal-ai/vidu/q3/image-to-video",
                "image_url": "https://example.com/start.png",
                "duration": 17,
            },
            "duration",
        ),
        (
            {
                "app_id": "fal-ai/vidu/q3/image-to-video",
                "image_url": "https://example.com/start.png",
                "resolution": "4k",
            },
            "resolution",
        ),
        (
            {
                "app_id": "fal-ai/vidu/q3/image-to-video",
                "image_url": "https://example.com/start.png",
                "end_image_url": "https://example.com/end.png",
                "resolution": "360p",
            },
            "360p",
        ),
    ],
)
def test_vidu_q3_image_to_video_rejects_invalid_payloads(
    payload: dict[str, object], needle: str
) -> None:
    """Vidu q3 image to video rejects invalid payloads."""
    with pytest.raises(ValidationError, match=needle):
        ViduQ3ImageToVideoConfig.model_validate(parameter_values(payload))
