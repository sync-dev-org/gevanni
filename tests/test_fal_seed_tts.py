from __future__ import annotations

import pytest
from pydantic import ValidationError

from gevanni.core.providers.fal import FalProvider
from gevanni.server import Job


def _config_class(app_id):
    return FalProvider.model_for(app_id)


def _config(app_id, **parameters):
    return FalProvider.validate(Job(app_id=app_id, parameters=parameters))


SEED_APP_ID = "bytedance/seed-tts/v3"
SAMPLE_RATES = [8000, 16000, 22050, 24000, 32000, 44100, 48000]


@pytest.mark.req("SP-GEVANNI-59")
def test_seed_tts_v3_defaults() -> None:
    """Seed tts v3 defaults."""
    assert _config(SEED_APP_ID, text="Hello.").model_dump() == {
        "text": "Hello.",
        "voice": "stokie_en",
        "language": None,
        "voice_instruction": None,
        "speed": 1,
        "volume": 1,
        "pitch": 0,
        "output_format": "mp3",
        "sample_rate": None,
    }


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("bound", [0, 1])
def test_seed_tts_v3_accepts_text_and_numeric_boundaries(bound: int) -> None:
    """Seed tts v3 accepts text and numeric boundaries."""
    parameters = {
        "text": ["x", "x" * 10000][bound],
        "voice": "saki_ja",
        "language": "ja",
        "voice_instruction": "Warm and natural",
        "speed": [0.5, 2][bound],
        "volume": [0.5, 2][bound],
        "pitch": [-12, 12][bound],
        "output_format": "opus",
        "sample_rate": 48000,
    }
    assert _config(SEED_APP_ID, **parameters).model_dump() == {**parameters}


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("sample_rate", [*SAMPLE_RATES, None])
def test_seed_tts_v3_accepts_documented_sample_rates(sample_rate: int | None) -> None:
    """Seed tts v3 accepts documented sample rates."""
    config = _config(SEED_APP_ID, text="Hello.", sample_rate=sample_rate)
    assert config.model_dump()["sample_rate"] == sample_rate


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("voice", "language"),
    [
        ("owen_en", "en"),
        ("pigsy_zh", "zh-CN-x-sichuan"),
        ("kenta_ja", "ja"),
        ("jiwoo_ko", "ko"),
        ("rania_ar", "ar"),
        ("stokie_en", "zu"),
    ],
)
def test_seed_tts_v3_accepts_multilingual_voices(voice: str, language: str) -> None:
    """Seed tts v3 accepts multilingual voices."""
    config = _config(SEED_APP_ID, text="Hello.", voice=voice, language=language)
    assert config.model_dump()["voice"] == voice
    assert config.model_dump()["language"] == language


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("text", ""),
        ("text", "x" * 10001),
        ("text", None),
        ("voice", "unknown"),
        ("voice", None),
        ("language", "invalid"),
        ("voice_instruction", ""),
        ("speed", 0.49),
        ("speed", 2.01),
        ("speed", None),
        ("volume", 0.49),
        ("volume", 2.01),
        ("volume", None),
        ("pitch", -13),
        ("pitch", 13),
        ("pitch", 0.5),
        ("pitch", None),
        ("output_format", "wav"),
        ("output_format", None),
        ("sample_rate", 12345),
    ],
)
def test_seed_tts_v3_rejects_invalid_parameters(field: str, value: object) -> None:
    """Seed tts v3 rejects invalid parameters."""
    with pytest.raises(ValidationError, match=field):
        _config(SEED_APP_ID, **{"text": "Hello.", field: value})


@pytest.mark.req("SP-GEVANNI-59")
def test_seed_tts_v3_schema_preserves_api_constraints() -> None:
    """Seed tts v3 schema preserves api constraints."""
    schema = _config_class(SEED_APP_ID).model_json_schema()
    assert schema["required"] == ["text"]
    properties = schema["properties"]
    assert properties["text"]["minLength"] == 1
    assert properties["text"]["maxLength"] == 10000
    assert len(properties["voice"]["enum"]) == 520
    assert len(properties["language"]["anyOf"][0]["enum"]) == 119
    assert properties["voice_instruction"]["anyOf"][0]["minLength"] == 1
    assert properties["sample_rate"]["anyOf"][0]["enum"] == SAMPLE_RATES
    assert properties["output_format"]["enum"] == ["mp3", "opus"]
    for name in ("speed", "volume"):
        assert properties[name]["minimum"] == 0.5
        assert properties[name]["maximum"] == 2
    assert properties["pitch"]["minimum"] == -12
    assert properties["pitch"]["maximum"] == 12
