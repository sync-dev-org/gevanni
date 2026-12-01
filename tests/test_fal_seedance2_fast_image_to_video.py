"""Parameter validation cases adapted from falx test_seedance2_fast_image_to_video.py (00425e8)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from gevanni.core.providers._fal_seedance import Seedance2FastImageToVideoConfig


@pytest.mark.req("SP-GEVANNI-59")
def test_seedance2_fast_image_to_video_config_accepts_minimal_required_fields() -> None:
    """Seedance2 fast image to video config accepts minimal required fields."""
    config = Seedance2FastImageToVideoConfig(
        prompt="The camera slowly pushes in as clouds drift across the city skyline.",
        image_url="https://example.com/start.png",
    )
    assert config.prompt == "The camera slowly pushes in as clouds drift across the city skyline."
    assert config.image_url == "https://example.com/start.png"
    assert config.end_image_url is None
    assert config.resolution == "720p"
    assert config.duration == "auto"
    assert config.aspect_ratio == "auto"
    assert config.generate_audio is True
    assert config.bitrate_mode == "standard"
    assert config.codec == "auto"
    assert config.return_last_frame is False
    assert config.end_user_id is None


@pytest.mark.req("SP-GEVANNI-59")
def test_seedance2_fast_image_to_video_config_accepts_all_fast_tier_fields() -> None:
    """Seedance2 fast image to video config accepts all fast tier fields."""
    config = Seedance2FastImageToVideoConfig(
        prompt="The sun sets behind the mountains, sky shifting from gold to deep purple.",
        image_url="https://example.com/start.webp",
        end_image_url="https://example.com/end.webp",
        resolution="720p",
        duration="8",
        aspect_ratio="16:9",
        generate_audio=False,
        bitrate_mode="high",
        codec="H265",
        return_last_frame=True,
        end_user_id="user-123",
    )
    assert config.model_dump() == {
        "prompt": "The sun sets behind the mountains, sky shifting from gold to deep purple.",
        "image_url": "https://example.com/start.webp",
        "end_image_url": "https://example.com/end.webp",
        "resolution": "720p",
        "duration": "8",
        "aspect_ratio": "16:9",
        "generate_audio": False,
        "bitrate_mode": "high",
        "codec": "H265",
        "return_last_frame": True,
        "end_user_id": "user-123",
    }


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("resolution", ["480p", "720p"])
def test_seedance2_fast_image_to_video_config_accepts_fast_tier_resolutions(
    resolution: str,
) -> None:
    """Seedance2 fast image to video config accepts fast tier resolutions."""
    config = Seedance2FastImageToVideoConfig.model_validate(
        {
            "prompt": "Animate the still image with a slow dolly move.",
            "image_url": "https://example.com/start.jpg",
            "resolution": resolution,
        }
    )
    assert config.resolution == resolution


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("duration", ["auto", *(str(value) for value in range(4, 16))])
def test_seedance2_fast_image_to_video_config_accepts_duration_enum(duration: str) -> None:
    """Seedance2 fast image to video config accepts duration enum."""
    config = Seedance2FastImageToVideoConfig.model_validate(
        {
            "prompt": "Animate the still image with a slow tracking shot.",
            "image_url": "https://example.com/start.jpg",
            "duration": duration,
        }
    )
    assert config.duration == duration


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("bitrate_mode", ["standard", "high"])
def test_seedance2_fast_image_to_video_config_accepts_bitrate_mode_enum(bitrate_mode: str) -> None:
    """Seedance2 fast image to video config accepts bitrate mode enum."""
    config = Seedance2FastImageToVideoConfig.model_validate(
        {
            "prompt": "Animate the still image with a slow tracking shot.",
            "image_url": "https://example.com/start.jpg",
            "bitrate_mode": bitrate_mode,
        }
    )
    assert config.bitrate_mode == bitrate_mode


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("payload", "needle"),
    [
        ({"image_url": "https://example.com/start.jpg"}, "prompt"),
        ({"prompt": "Animate the image."}, "image_url"),
        (
            {
                "prompt": "Animate the image.",
                "image_url": "https://example.com/start.jpg",
                "resolution": "1080p",
            },
            "resolution",
        ),
        (
            {
                "prompt": "Animate the image.",
                "image_url": "https://example.com/start.jpg",
                "resolution": "4k",
            },
            "resolution",
        ),
        (
            {
                "prompt": "Animate the image.",
                "image_url": "https://example.com/start.jpg",
                "duration": "3",
            },
            "duration",
        ),
        (
            {
                "prompt": "Animate the image.",
                "image_url": "https://example.com/start.jpg",
                "duration": "16",
            },
            "duration",
        ),
        (
            {
                "prompt": "Animate the image.",
                "image_url": "https://example.com/start.jpg",
                "aspect_ratio": "2:1",
            },
            "aspect_ratio",
        ),
        (
            {
                "prompt": "Animate the image.",
                "image_url": "https://example.com/start.jpg",
                "bitrate_mode": "lossless",
            },
            "bitrate_mode",
        ),
        (
            {
                "prompt": "Animate the image.",
                "image_url": "https://example.com/start.jpg",
                "unexpected": True,
            },
            "unexpected",
        ),
    ],
)
def test_seedance2_fast_image_to_video_config_rejects_invalid_payloads(
    payload: dict[str, object], needle: str
) -> None:
    """Seedance2 fast image to video config rejects invalid payloads."""
    with pytest.raises(ValidationError, match=needle):
        Seedance2FastImageToVideoConfig.model_validate(payload)
