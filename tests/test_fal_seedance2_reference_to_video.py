"""Parameter validation cases adapted from falx test_seedance2_reference_to_video.py (00425e8)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from gevanni.core.providers._fal_seedance import Seedance2ReferenceToVideoConfig
from gevanni.core.providers.fal import FalProvider
from gevanni.server import Job


def validate_parameters(app_id, parameters):
    return FalProvider.validate(Job(app_id=app_id, parameters=parameters))


@pytest.mark.req("SP-GEVANNI-59")
def test_seedance2_reference_to_video_config_accepts_full_config() -> None:
    """Seedance2 reference to video config accepts full config."""
    config = Seedance2ReferenceToVideoConfig(
        prompt="Use @Image1 as the hero and @Video1 as the movement reference.",
        image_urls=["https://example.com/hero.png"],
        video_urls=["https://example.com/motion.mp4"],
        audio_urls=["https://example.com/music.mp3"],
        resolution="1080p",
        duration="8",
        aspect_ratio="16:9",
        generate_audio=False,
        bitrate_mode="high",
        codec="H265",
        return_last_frame=True,
        end_user_id="user-123",
    )
    assert config.model_dump() == {
        "prompt": "Use @Image1 as the hero and @Video1 as the movement reference.",
        "image_urls": ["https://example.com/hero.png"],
        "video_urls": ["https://example.com/motion.mp4"],
        "audio_urls": ["https://example.com/music.mp3"],
        "resolution": "1080p",
        "duration": "8",
        "aspect_ratio": "16:9",
        "generate_audio": False,
        "bitrate_mode": "high",
        "codec": "H265",
        "return_last_frame": True,
        "end_user_id": "user-123",
    }


@pytest.mark.req("SP-GEVANNI-59")
def test_seedance2_reference_to_video_config_routes_through_registered_validator() -> None:
    """Seedance2 reference to video config routes through registered validator."""
    validated = validate_parameters(
        "bytedance/seedance-2.0/reference-to-video",
        {
            "prompt": "Animate @Image1 with the camera rhythm from @Video1.",
            "image_urls": ["https://example.com/hero.png"],
            "video_urls": ["https://example.com/motion.mp4"],
        },
    )
    assert isinstance(validated, Seedance2ReferenceToVideoConfig)


@pytest.mark.req("SP-GEVANNI-59")
def test_seedance2_reference_to_video_config_accepts_reference_url_lists() -> None:
    """Seedance2 reference to video config accepts reference url lists."""
    config = Seedance2ReferenceToVideoConfig.model_validate(
        {
            "prompt": "Blend @Image1 and @Image2, then time the edit to @Audio1.",
            "image_urls": ["https://example.com/hero.png", "https://example.com/style.png"],
            "video_urls": ["https://example.com/motion.mp4"],
            "audio_urls": ["https://example.com/music.mp3"],
        }
    )
    assert config.image_urls == ["https://example.com/hero.png", "https://example.com/style.png"]
    assert config.video_urls == ["https://example.com/motion.mp4"]
    assert config.audio_urls == ["https://example.com/music.mp3"]


@pytest.mark.req("SP-GEVANNI-59")
def test_seedance2_reference_to_video_config_uses_documented_defaults() -> None:
    """Seedance2 reference to video config uses documented defaults."""
    config = Seedance2ReferenceToVideoConfig(
        prompt="Generate a cinematic transition from the references."
    )
    assert config.image_urls == []
    assert config.video_urls == []
    assert config.audio_urls == []
    assert config.resolution == "720p"
    assert config.duration == "auto"
    assert config.aspect_ratio == "auto"
    assert config.generate_audio is True
    assert config.bitrate_mode == "standard"
    assert config.codec == "auto"
    assert config.return_last_frame is False
    assert config.end_user_id is None


@pytest.mark.req("SP-GEVANNI-59")
def test_seedance2_reference_to_video_config_defaults_reference_lists_to_empty_lists() -> None:
    """Seedance2 reference to video config defaults reference lists to empty lists."""
    config = Seedance2ReferenceToVideoConfig(
        prompt="Generate a cinematic transition from omitted references."
    )
    assert config.model_dump(include={"image_urls", "video_urls", "audio_urls"}) == {
        "image_urls": [],
        "video_urls": [],
        "audio_urls": [],
    }


@pytest.mark.req("SP-GEVANNI-59")
def test_seedance2_reference_to_video_config_accepts_explicit_empty_reference_lists() -> None:
    """Seedance2 reference to video config accepts explicit empty reference lists."""
    config = Seedance2ReferenceToVideoConfig.model_validate(
        {
            "prompt": "Generate a scene without external references.",
            "image_urls": [],
            "video_urls": [],
            "audio_urls": [],
        }
    )
    assert config.image_urls == []
    assert config.video_urls == []
    assert config.audio_urls == []


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("bitrate_mode", ["standard", "high"])
def test_seedance2_reference_to_video_config_accepts_bitrate_mode_enum(bitrate_mode: str) -> None:
    """Seedance2 reference to video config accepts bitrate mode enum."""
    config = Seedance2ReferenceToVideoConfig.model_validate(
        {
            "prompt": "Animate @Image1 through a smooth push-in.",
            "image_urls": ["https://example.com/image.png"],
            "bitrate_mode": bitrate_mode,
        }
    )
    assert config.bitrate_mode == bitrate_mode


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("payload", "needle"),
    [
        ({}, "prompt"),
        ({"prompt": "Animate the references.", "unexpected": True}, "unexpected"),
        (
            {
                "prompt": "Animate @Image1 through @Image10.",
                "image_urls": [f"https://example.com/image-{index}.png" for index in range(10)],
            },
            "image_urls",
        ),
        (
            {
                "prompt": "Animate with too many video references.",
                "video_urls": [f"https://example.com/video-{index}.mp4" for index in range(4)],
            },
            "video_urls",
        ),
        (
            {
                "prompt": "Animate with too many audio references.",
                "image_urls": ["https://example.com/image.png"],
                "audio_urls": [f"https://example.com/audio-{index}.mp3" for index in range(4)],
            },
            "audio_urls",
        ),
        (
            {
                "prompt": "Animate with too many total references.",
                "image_urls": [f"https://example.com/image-{index}.png" for index in range(9)],
                "video_urls": [f"https://example.com/video-{index}.mp4" for index in range(3)],
                "audio_urls": ["https://example.com/audio.mp3"],
            },
            "together allow at most 12 files",
        ),
        (
            {
                "prompt": "Generate audio-only reference motion.",
                "audio_urls": ["https://example.com/audio.mp3"],
            },
            "audio_urls requires image_urls or video_urls",
        ),
        (
            {"prompt": "Reject null image references before submit.", "image_urls": None},
            "image_urls",
        ),
        (
            {"prompt": "Reject null video references before submit.", "video_urls": None},
            "video_urls",
        ),
        (
            {"prompt": "Reject null audio references before submit.", "audio_urls": None},
            "audio_urls",
        ),
        (
            {"prompt": "Reject unsupported bitrate modes.", "bitrate_mode": "lossless"},
            "bitrate_mode",
        ),
    ],
)
def test_seedance2_reference_to_video_config_rejects_invalid_payloads(
    payload: dict[str, object], needle: str
) -> None:
    """Seedance2 reference to video config rejects invalid payloads."""
    with pytest.raises(ValidationError, match=needle):
        Seedance2ReferenceToVideoConfig.model_validate(payload)


@pytest.mark.req("SP-GEVANNI-59")
def test_seedance2_reference_to_video_config_accepts_reference_boundaries() -> None:
    """Seedance2 reference to video config accepts reference boundaries."""
    config = Seedance2ReferenceToVideoConfig.model_validate(
        {
            "prompt": "Use the full supported reference budget.",
            "image_urls": [f"https://example.com/image-{index}.png" for index in range(9)],
            "video_urls": [f"https://example.com/video-{index}.mp4" for index in range(3)],
        }
    )
    assert len(config.image_urls or []) == 9
    assert len(config.video_urls or []) == 3


@pytest.mark.req("SP-GEVANNI-59")
def test_seedance2_reference_to_video_config_accepts_audio_with_visual_reference() -> None:
    """Seedance2 reference to video config accepts audio with visual reference."""
    config = Seedance2ReferenceToVideoConfig.model_validate(
        {
            "prompt": "Use @Image1 and pace the movement to @Audio1.",
            "image_urls": ["https://example.com/image.png"],
            "audio_urls": ["https://example.com/audio.mp3"],
        }
    )
    assert config.audio_urls == ["https://example.com/audio.mp3"]
