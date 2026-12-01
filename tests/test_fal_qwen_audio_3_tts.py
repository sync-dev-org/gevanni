"""Parameter behavior ported from falx test_qwen_audio_3_tts.py (00425e8)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from gevanni.core.providers._fal_qwen_audio import QwenAudio3TtsConfig

APP_ID = "alibaba/qwen-audio-3-tts"
VOICES = [
    "Cherry",
    "Serena",
    "Ethan",
    "Chelsie",
    "Momo",
    "Vivian",
    "Moon",
    "Maia",
    "Kai",
    "Nofish",
    "Bella",
    "Jennifer",
    "Ryan",
    "Katerina",
    "Aiden",
    "Mia",
    "Mochi",
    "Bellona",
    "Vincent",
    "Bunny",
    "Neil",
    "Elias",
    "Arthur",
    "Nini",
    "Seren",
    "Pip",
    "Stella",
    "Bodega",
    "Sonrisa",
    "Alek",
    "Dolce",
    "Sohee",
    "Lenn",
    "Emilien",
    "Andre",
    "Jada",
    "Dylan",
    "Li",
    "Marcus",
    "Roy",
    "Peter",
    "Sunny",
    "Eric",
    "Rocky",
    "Kiki",
]
LANGUAGES = [
    "Auto",
    "Chinese",
    "English",
    "Spanish",
    "Russian",
    "Italian",
    "French",
    "Korean",
    "Japanese",
    "German",
    "Portuguese",
]


@pytest.mark.req("SP-GEVANNI-59")
def test_qwen_audio_3_tts_accepts_schema_defaults() -> None:
    """Qwen audio 3 tts accepts schema defaults."""
    config = QwenAudio3TtsConfig(text="Hello from falx.")
    assert config.model_dump() == {
        "text": "Hello from falx.",
        "voice": "Cherry",
        "language": "Auto",
        "enable_safety_checker": True,
    }


@pytest.mark.req("SP-GEVANNI-59")
def test_qwen_audio_3_tts_accepts_all_fields() -> None:
    """Qwen audio 3 tts accepts all fields."""
    config = QwenAudio3TtsConfig(
        text="こんにちは。", voice="Kiki", language="Japanese", enable_safety_checker=False
    )
    assert config.model_dump() == {
        "text": "こんにちは。",
        "voice": "Kiki",
        "language": "Japanese",
        "enable_safety_checker": False,
    }


@pytest.mark.req("SP-GEVANNI-59")
def test_qwen_audio_3_tts_schema_matches_openapi_contract() -> None:
    """Qwen audio 3 tts schema matches openapi contract."""
    schema = QwenAudio3TtsConfig.model_json_schema()
    assert schema["required"] == ["text"]
    assert schema["properties"]["text"]["minLength"] == 1
    assert schema["properties"]["text"]["maxLength"] == 2000
    assert schema["properties"]["text"]["description"] == "The text to convert to speech."
    assert schema["properties"]["voice"]["default"] == "Cherry"
    assert schema["properties"]["voice"]["enum"] == VOICES
    assert (
        schema["properties"]["voice"]["description"]
        == "The voice used for speech synthesis. See the [Qwen-TTS voice list]"
        "(https://www.alibabacloud.com/help/en/model-studio/qwen-tts-voice-list) "
        "for each voice's language and dialect coverage."
    )
    assert schema["properties"]["language"]["default"] == "Auto"
    assert schema["properties"]["language"]["enum"] == LANGUAGES
    assert (
        schema["properties"]["language"]["description"]
        == "Language of the input text. `Auto` lets the model detect it; "
        "setting it explicitly improves pronunciation and intonation."
    )
    assert schema["properties"]["enable_safety_checker"]["type"] == "boolean"
    assert schema["properties"]["enable_safety_checker"]["default"] is True


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("voice", VOICES)
def test_qwen_audio_3_tts_accepts_voice_enum(voice: str) -> None:
    """Qwen audio 3 tts accepts voice enum."""
    config = QwenAudio3TtsConfig(text="Hello.", voice=voice)
    assert config.voice == voice


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("language", LANGUAGES)
def test_qwen_audio_3_tts_accepts_language_enum(language: str) -> None:
    """Qwen audio 3 tts accepts language enum."""
    config = QwenAudio3TtsConfig(text="Hello.", language=language)
    assert config.language == language


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("payload", "needle"),
    [
        ({}, "text"),
        ({"text": ""}, "text"),
        ({"text": "x" * 2001}, "text"),
        ({"text": "Hello.", "voice": "Unknown"}, "voice"),
        ({"text": "Hello.", "language": "Dutch"}, "language"),
        ({"text": "Hello.", "voice": None}, "voice"),
        ({"text": "Hello.", "language": None}, "language"),
        ({"text": "Hello.", "enable_safety_checker": None}, "enable_safety_checker"),
        ({"text": "Hello.", "enable_safety_checker": "invalid"}, "enable_safety_checker"),
        ({"text": "Hello.", "unexpected": True}, "unexpected"),
    ],
)
def test_qwen_audio_3_tts_rejects_invalid_payloads(payload: dict[str, object], needle: str) -> None:
    """Qwen audio 3 tts rejects invalid payloads."""
    with pytest.raises(ValidationError, match=needle):
        QwenAudio3TtsConfig.model_validate(payload)
