"""Parameter contracts adapted from falx 00425e8: test_google_audio_and_try_on.py."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from gevanni.core.providers.fal import FalProvider
from gevanni.server import Job

SUPPORTED_APP_IDS = FalProvider.models
config_class_for_app_id = FalProvider.model_for


def validate_parameters(app_id, parameters):
    return FalProvider.validate(Job(app_id=app_id, parameters=parameters))


GEMINI_TTS = "fal-ai/gemini-tts"
GEMINI_38 = ("google/gemini-3.8-flash-tts", "google/gemini-3.8-flash-lite-tts")
LYRIA = ("fal-ai/lyria2", "fal-ai/lyria3", "fal-ai/lyria3/pro", "google/lyria-3.5")
APP_IDS = (GEMINI_TTS, *GEMINI_38, *LYRIA)
PROMPT = "A warm welcome."
SPEAKERS = [{"speaker_id": "Alice", "voice": "Kore"}, {"speaker_id": "Bob", "voice": "Puck"}]


def validate(app_id: str, **parameters: object):
    assert config_class_for_app_id(app_id) is not None
    return validate_parameters(app_id, {**parameters})


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", APP_IDS)
def test_google_audio_endpoints_are_registered(app_id: str) -> None:
    """Google speech and music endpoints are registered."""
    assert app_id in SUPPORTED_APP_IDS
    assert config_class_for_app_id(app_id) is not None


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", (GEMINI_TTS, *GEMINI_38))
def test_gemini_tts_accepts_single_speaker_defaults(app_id: str) -> None:
    """Gemini tts accepts single speaker defaults."""
    config = validate(app_id, prompt=PROMPT)
    expected = {
        "prompt": PROMPT,
        "style_instructions": None,
        "voice": "Kore",
        "speakers": None,
        "enable_safety_checker": True,
    }
    if app_id in GEMINI_38:
        expected["turns"] = None
    else:
        expected.update(
            language_code=None, temperature=1, output_format="mp3", model="gemini-2.5-flash-tts"
        )
    assert config.model_dump() == expected


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("temperature", [0, 2])
@pytest.mark.parametrize("output_format", ["wav", "mp3", "ogg_opus"])
def test_gemini_tts_accepts_prompt_style_and_temperature_boundaries(
    temperature: int, output_format: str
) -> None:
    """Gemini tts accepts prompt style and temperature boundaries."""
    config = validate(
        GEMINI_TTS,
        prompt="x" * 50000,
        style_instructions="x" * 4000,
        voice="Zubenelgenubi",
        language_code="Japanese (Japan)",
        speakers=SPEAKERS * 5,
        temperature=temperature,
        output_format=output_format,
        enable_safety_checker=False,
    )
    assert len(config.prompt) == 50000
    assert len(config.style_instructions) == 4000
    assert config.temperature == temperature
    assert config.output_format == output_format
    assert config.model_dump()["speakers"] == SPEAKERS * 5


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("model", ["gemini-2.5-flash-tts", "gemini-2.5-pro-tts"])
def test_gemini_tts_accepts_both_model_choices(model: str) -> None:
    """Gemini tts accepts both model choices."""
    assert validate(GEMINI_TTS, prompt="x", model=model).model == model


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize(
    ("parameters", "field"),
    [
        ({}, "prompt"),
        ({"prompt": None}, "prompt"),
        ({"prompt": ""}, "prompt"),
        ({"prompt": "x" * 50001}, "prompt"),
        ({"prompt": "x", "style_instructions": "x" * 4001}, "style_instructions"),
        ({"prompt": "x", "temperature": -0.01}, "temperature"),
        ({"prompt": "x", "temperature": 2.01}, "temperature"),
        ({"prompt": "x", "language_code": "xx"}, "language_code"),
        ({"prompt": "x", "voice": "unknown"}, "voice"),
        ({"prompt": "x", "output_format": "aac"}, "output_format"),
        ({"prompt": "x", "speakers": SPEAKERS[:1]}, "speakers"),
        ({"prompt": "x", "speakers": SPEAKERS * 6}, "speakers"),
        ({"prompt": "x", "speakers": [*SPEAKERS[:1], {"voice": "Kore"}]}, "speaker_id"),
        ({"prompt": "x", "speakers": [{"speaker_id": "Alice"}, SPEAKERS[1]]}, "voice"),
        (
            {
                "prompt": "x",
                "speakers": [{"speaker_id": "bad alias", "voice": "Kore"}, SPEAKERS[1]],
            },
            "speaker_id",
        ),
        (
            {"prompt": "x", "speakers": [{"speaker_id": "Alice", "voice": "unknown"}, SPEAKERS[1]]},
            "voice",
        ),
    ],
)
def test_gemini_tts_rejects_invalid_speech_inputs(
    parameters: dict[str, object], field: str
) -> None:
    """Gemini tts rejects invalid speech inputs."""
    with pytest.raises(ValidationError, match=field):
        validate(GEMINI_TTS, **parameters)


@pytest.mark.req("SP-GEVANNI-59")
def test_gemini_tts_rejects_empty_speaker_list() -> None:
    """Gemini TTS rejects an empty speaker list."""
    with pytest.raises(ValidationError, match="speakers"):
        validate(GEMINI_TTS, prompt="x", speakers=[])


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", GEMINI_38)
def test_gemini_38_accepts_dialogue_and_preserves_turns(app_id: str) -> None:
    """Gemini 38 accepts dialogue and preserves turns."""
    turns = [
        {"speaker_id": "Alice", "text": "Hello!", "style_instructions": "cheerful"},
        {"speaker_id": "Bob", "text": "Welcome!"},
    ]
    config = validate(app_id, speakers=SPEAKERS, turns=turns)
    assert config.model_dump()["speakers"] == SPEAKERS
    assert config.model_dump()["turns"] == [turns[0], {**turns[1], "style_instructions": None}]


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", GEMINI_38)
@pytest.mark.parametrize(
    ("parameters", "field"),
    [
        ({"prompt": "x", "voice": "unknown"}, "voice"),
        ({"speakers": SPEAKERS[:1]}, "speakers"),
        ({"speakers": SPEAKERS + SPEAKERS[:1]}, "speakers"),
        ({"speakers": SPEAKERS, "turns": []}, "turns"),
        (
            {
                "speakers": [{"speaker_id": "", "voice": "Kore"}, SPEAKERS[1]],
                "turns": [{"speaker_id": "Bob", "text": "Hello"}],
            },
            "speaker_id",
        ),
        (
            {
                "speakers": [{"voice": "Kore"}, SPEAKERS[1]],
                "turns": [{"speaker_id": "Bob", "text": "Hello"}],
            },
            "speaker_id",
        ),
        (
            {
                "speakers": [{"speaker_id": "Alice"}, SPEAKERS[1]],
                "turns": [{"speaker_id": "Bob", "text": "Hello"}],
            },
            "voice",
        ),
        (
            {
                "speakers": [{"speaker_id": "Alice", "voice": "unknown"}, SPEAKERS[1]],
                "turns": [{"speaker_id": "Bob", "text": "Hello"}],
            },
            "voice",
        ),
        ({"speakers": SPEAKERS, "turns": [{"speaker_id": "Alice", "text": ""}]}, "text"),
        ({"speakers": SPEAKERS, "turns": [{"speaker_id": "", "text": "Hello"}]}, "speaker_id"),
        ({"speakers": SPEAKERS, "turns": [{"speaker_id": "Alice"}]}, "text"),
    ],
)
def test_gemini_38_rejects_invalid_dialogue_fields(
    app_id: str, parameters: dict[str, object], field: str
) -> None:
    """Gemini 38 rejects invalid dialogue fields."""
    with pytest.raises(ValidationError, match=field):
        validate(app_id, **parameters)


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", GEMINI_38)
@pytest.mark.parametrize(
    "parameters",
    [
        {},
        {"prompt": None},
        {"speakers": SPEAKERS},
        {"turns": [{"speaker_id": "Alice", "text": "Hello"}]},
        {"prompt": "Hello", "speakers": SPEAKERS},
        {
            "speakers": [SPEAKERS[0], SPEAKERS[0]],
            "turns": [{"speaker_id": "Alice", "text": "Hello"}],
        },
        {"speakers": SPEAKERS, "turns": [{"speaker_id": "Charlie", "text": "Hello"}]},
    ],
)
def test_gemini_38_requires_speech_or_complete_dialogue(
    app_id: str, parameters: dict[str, object]
) -> None:
    """Gemini 38 requires speech or complete dialogue."""
    with pytest.raises(ValidationError):
        validate(app_id, **parameters)


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", GEMINI_38)
def test_gemini_38_refuses_prompt_alongside_complete_dialogue(app_id: str) -> None:
    """Gemini 38 refuses prompt with dialogue, as its description says to omit prompt."""
    turns = [{"speaker_id": "Alice", "text": "Hello"}]
    with pytest.raises(ValidationError, match="prompt cannot be combined"):
        validate(app_id, prompt="Hello", speakers=SPEAKERS, turns=turns)
    assert validate(app_id, speakers=SPEAKERS, turns=turns).turns[0].speaker_id == "Alice"


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", GEMINI_38)
def test_gemini_38_does_not_add_unpublished_string_length_limits(app_id: str) -> None:
    """Gemini 38 does not add unpublished string length limits."""
    config = validate(app_id, prompt="", style_instructions="x" * 5001)
    assert config.prompt == ""
    assert len(config.style_instructions) == 5001


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", LYRIA)
def test_lyria_accepts_schema_defaults(app_id: str) -> None:
    """Lyria accepts schema defaults."""
    config = validate(app_id, prompt=PROMPT)
    expected = {
        "prompt": PROMPT,
        "negative_prompt": "low quality" if app_id == "fal-ai/lyria2" else "",
        "enable_safety_checker": True,
    }
    expected["seed" if app_id == "fal-ai/lyria2" else "image_url"] = None
    assert config.model_dump() == expected


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", LYRIA)
@pytest.mark.parametrize("use_maximum_length", [False, True])
def test_lyria_accepts_prompt_boundaries_and_optional_fields(
    app_id: str, use_maximum_length: bool
) -> None:
    """Lyria accepts prompt boundaries and optional fields."""
    maximum = 2000 if app_id == "fal-ai/lyria2" else 5000
    parameters = {
        "prompt": "x" * (maximum if use_maximum_length else 1),
        "enable_safety_checker": False,
    }
    if app_id == "fal-ai/lyria2":
        parameters.update(seed=42, negative_prompt="vocals")
    else:
        # Lyria 3 and 3.5 refuse a negative prompt, as their description says.
        parameters.update(image_url="https://example.com/inspiration.png", negative_prompt="")
    config = validate(app_id, **parameters)
    assert config.model_dump() == {**parameters}


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", LYRIA)
@pytest.mark.parametrize("prompt", [None, "", "x" * 5001])
def test_lyria_rejects_invalid_prompt(app_id: str, prompt: str | None) -> None:
    """Lyria rejects invalid prompt."""
    with pytest.raises(ValidationError, match="prompt"):
        validate(app_id, prompt=prompt)


@pytest.mark.req("SP-GEVANNI-59")
def test_lyria2_rejects_prompt_above_its_own_limit() -> None:
    """Lyria2 rejects prompt above its own limit."""
    with pytest.raises(ValidationError, match="prompt"):
        validate("fal-ai/lyria2", prompt="x" * 2001)


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", LYRIA)
def test_lyria_requires_prompt(app_id: str) -> None:
    """Lyria requires prompt."""
    with pytest.raises(ValidationError, match="prompt"):
        validate(app_id)


@pytest.mark.req("SP-GEVANNI-59")
@pytest.mark.parametrize("app_id", APP_IDS)
def test_google_audio_reject_unknown_parameters(app_id: str) -> None:
    """Google speech and music endpoints reject unknown parameters."""
    parameters = {"prompt": PROMPT}
    with pytest.raises(ValidationError, match="unknown_parameter"):
        validate(app_id, **parameters, unknown_parameter=True)
