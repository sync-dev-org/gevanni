"""Parameter validation cases adapted from falx test_seedance25_text_to_video.py (00425e8)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from gevanni.core.providers._fal_seedance import Seedance25TextToVideoConfig
from gevanni.core.providers.fal import FalProvider
from gevanni.server import Job


def validate_parameters(app_id, parameters):
    return FalProvider.validate(Job(app_id=app_id, parameters=parameters))


APP_ID = "bytedance/seedance-2.5/text-to-video"
DOCUMENTED_DURATIONS = ["auto", *(str(value) for value in range(4, 31))]


@pytest.mark.req("SP-GEVANNI-59")
def test_seedance25_text_to_video_accepts_documented_defaults() -> None:
    """Seedance25 text to video accepts documented defaults."""
    config = Seedance25TextToVideoConfig(
        prompt="A continuous tracking shot through a lantern-lit market."
    )
    assert config.model_dump() == {
        "prompt": "A continuous tracking shot through a lantern-lit market.",
        "aspect_ratio": "auto",
        "duration": "auto",
        "bitrate_mode": "standard",
        "codec": "auto",
        "output_format": "mp4",
        "draft": False,
        "return_last_frame": False,
        "end_user_id": None,
        "generate_audio": True,
        "resolution": "720p",
    }


@pytest.mark.req("SP-GEVANNI-59")
def test_seedance25_text_to_video_accepts_all_documented_fields() -> None:
    """Seedance25 text to video accepts all documented fields."""
    config = Seedance25TextToVideoConfig(
        prompt="A wide landscape slowly changes from winter to spring.",
        aspect_ratio="21:9",
        duration="30",
        bitrate_mode="high",
        end_user_id="user-123",
        generate_audio=False,
        resolution="1080p",
    )
    assert config.duration == "30"
    assert config.aspect_ratio == "21:9"
    assert config.bitrate_mode == "high"
    assert config.end_user_id == "user-123"
    assert config.generate_audio is False
    assert config.resolution == "1080p"


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("duration", DOCUMENTED_DURATIONS)
def test_seedance25_text_to_video_accepts_duration_string_enum(duration: str) -> None:
    """Seedance25 text to video accepts duration string enum."""
    config = Seedance25TextToVideoConfig(
        prompt="A single-shot dance performance.", duration=duration
    )
    assert config.duration == duration


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("duration", 4),
        ("duration", "3"),
        ("duration", "31"),
        ("aspect_ratio", "2:1"),
        ("bitrate_mode", "lossless"),
        ("resolution", "8k"),
    ],
)
def test_seedance25_text_to_video_rejects_undocumented_enum_values(
    field: str, value: object
) -> None:
    """Seedance25 text to video rejects undocumented enum values."""
    payload: dict[str, object] = {"prompt": "A single-shot dance performance.", field: value}
    with pytest.raises(ValidationError, match=field):
        Seedance25TextToVideoConfig.model_validate(payload)


@pytest.mark.req("SP-GEVANNI-59")
def test_seedance25_text_to_video_requires_prompt() -> None:
    """Seedance25 text to video requires prompt."""
    with pytest.raises(ValidationError, match="prompt"):
        Seedance25TextToVideoConfig.model_validate({})


@pytest.mark.req("SP-GEVANNI-59")
def test_seedance25_text_to_video_is_registered() -> None:
    """Seedance25 text to video is registered."""
    validated = validate_parameters(
        APP_ID, {"prompt": "A camera circles a sculpture as the light changes."}
    )
    assert APP_ID in FalProvider.models
    assert isinstance(validated, Seedance25TextToVideoConfig)
