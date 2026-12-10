from __future__ import annotations

import pytest
from pydantic import ValidationError

from gevanni.core.providers._fal_kling_o3 import (
    KlingO3MultiPromptElement,
    KlingVideoO3ProTextToVideoConfig,
    KlingVideoO34kTextToVideoConfig,
)


@pytest.mark.req("SP-GEVANNI-59")
def test_kling_o3_pro_text_to_video_accepts_schema_defaults() -> None:
    """Kling o3 pro text to video accepts schema defaults."""
    config = KlingVideoO3ProTextToVideoConfig(
        prompt='A mecha lands on the ground and says "I am here".'
    )
    assert config.model_dump() == {
        "enable_safety_checker": True,
        "prompt": 'A mecha lands on the ground and says "I am here".',
        "aspect_ratio": "16:9",
        "shot_type": "customize",
        "duration": "5",
        "generate_audio": False,
        "multi_prompt": None,
    }


@pytest.mark.req("SP-GEVANNI-59")
def test_kling_o3_4k_text_to_video_accepts_multi_prompt() -> None:
    """Kling o3 4k text to video accepts multi prompt."""
    config = KlingVideoO34kTextToVideoConfig(
        multi_prompt=[
            KlingO3MultiPromptElement(prompt="Wide establishing shot.", duration="4"),
            KlingO3MultiPromptElement(prompt="Close-up of the pilot.", duration="6"),
        ],
        aspect_ratio="9:16",
        shot_type="intelligent",
        duration="10",
        generate_audio=True,
    )
    assert config.prompt is None
    assert config.app_id == "fal-ai/kling-video/o3/4k/text-to-video"
    assert config.aspect_ratio == "9:16"
    assert config.shot_type == "intelligent"
    assert config.duration == "10"
    assert config.generate_audio is True


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("payload", "needle"),
    [
        ({}, "prompt or multi_prompt"),
        (
            {"prompt": "Wide shot.", "multi_prompt": [{"prompt": "Close-up."}]},
            "cannot be combined with multi_prompt",
        ),
        ({"prompt": "x" * 2501}, "prompt"),
        ({"prompt": "Wide shot.", "duration": "2"}, "duration"),
        ({"prompt": "Wide shot.", "aspect_ratio": "4:3"}, "aspect_ratio"),
        ({"multi_prompt": [{"duration": "5"}]}, "prompt"),
    ],
)
def test_kling_o3_text_to_video_rejects_invalid_payloads(
    payload: dict[str, object], needle: str
) -> None:
    """Kling o3 text to video rejects invalid payloads."""
    with pytest.raises(ValidationError, match=needle):
        KlingVideoO3ProTextToVideoConfig.model_validate(payload)
