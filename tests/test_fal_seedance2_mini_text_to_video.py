"""Parameter validation cases adapted from falx test_seedance2_mini_text_to_video.py (00425e8)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from gevanni.core.providers._fal_seedance import Seedance2MiniTextToVideoConfig


@pytest.mark.req("SP-GEVANNI-59")
def test_seedance2_mini_text_to_video_config_accepts_minimal_required_fields() -> None:
    """Seedance2 mini text to video config accepts minimal required fields."""
    config = Seedance2MiniTextToVideoConfig(
        prompt="The camera slowly pushes in as clouds drift across the city skyline."
    )
    assert config.prompt == "The camera slowly pushes in as clouds drift across the city skyline."
    assert config.resolution == "720p"
    assert config.duration == "auto"
    assert config.aspect_ratio == "auto"
    assert config.generate_audio is True
    assert config.codec == "auto"
    assert config.return_last_frame is False
    assert config.end_user_id is None


@pytest.mark.req("SP-GEVANNI-59")
def test_seedance2_mini_text_to_video_config_accepts_all_mini_tier_fields() -> None:
    """Seedance2 mini text to video config accepts all mini tier fields."""
    config = Seedance2MiniTextToVideoConfig(
        prompt="The sun sets behind the mountains, sky shifting from gold to deep purple.",
        resolution="720p",
        duration="8",
        aspect_ratio="16:9",
        generate_audio=False,
        codec="H265",
        return_last_frame=True,
        end_user_id="user-123",
    )
    assert config.model_dump() == {
        "prompt": "The sun sets behind the mountains, sky shifting from gold to deep purple.",
        "resolution": "720p",
        "duration": "8",
        "aspect_ratio": "16:9",
        "generate_audio": False,
        "codec": "H265",
        "return_last_frame": True,
        "end_user_id": "user-123",
    }


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("resolution", ["480p", "720p"])
def test_seedance2_mini_text_to_video_config_accepts_mini_tier_resolutions(resolution: str) -> None:
    """Seedance2 mini text to video config accepts mini tier resolutions."""
    config = Seedance2MiniTextToVideoConfig.model_validate(
        {
            "prompt": "A cinematic city street slowly fills with morning light.",
            "resolution": resolution,
        }
    )
    assert config.resolution == resolution


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("duration", ["auto", *(str(value) for value in range(4, 16))])
def test_seedance2_mini_text_to_video_config_accepts_duration_enum(duration: str) -> None:
    """Seedance2 mini text to video config accepts duration enum."""
    config = Seedance2MiniTextToVideoConfig.model_validate(
        {"prompt": "A dancer moves through a neon-lit rainstorm.", "duration": duration}
    )
    assert config.duration == duration


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("payload", "needle"),
    [
        ({}, "prompt"),
        (
            {"prompt": "A glowing train crosses a bridge at night.", "resolution": "1080p"},
            "resolution",
        ),
        (
            {"prompt": "A glowing train crosses a bridge at night.", "resolution": "4k"},
            "resolution",
        ),
        ({"prompt": "A glowing train crosses a bridge at night.", "duration": "3"}, "duration"),
        ({"prompt": "A glowing train crosses a bridge at night.", "duration": "16"}, "duration"),
        (
            {"prompt": "A glowing train crosses a bridge at night.", "aspect_ratio": "2:1"},
            "aspect_ratio",
        ),
        (
            {"prompt": "A glowing train crosses a bridge at night.", "bitrate_mode": "high"},
            "bitrate_mode",
        ),
        (
            {"prompt": "A glowing train crosses a bridge at night.", "unexpected": True},
            "unexpected",
        ),
    ],
)
def test_seedance2_mini_text_to_video_config_rejects_invalid_payloads(
    payload: dict[str, object], needle: str
) -> None:
    """Seedance2 mini text to video config rejects invalid payloads."""
    with pytest.raises(ValidationError, match=needle):
        Seedance2MiniTextToVideoConfig.model_validate(payload)
