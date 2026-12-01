"""Gemini Tts endpoint parameters migrated from falx 00425e8."""

from __future__ import annotations

from typing import Annotated, ClassVar, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from gevanni.core.providers._fal_models import FalModel

GeminiTtsVoice = Literal[
    "Achernar",
    "Achird",
    "Algenib",
    "Algieba",
    "Alnilam",
    "Aoede",
    "Autonoe",
    "Callirrhoe",
    "Charon",
    "Despina",
    "Enceladus",
    "Erinome",
    "Fenrir",
    "Gacrux",
    "Iapetus",
    "Kore",
    "Laomedeia",
    "Leda",
    "Orus",
    "Pulcherrima",
    "Puck",
    "Rasalgethi",
    "Sadachbia",
    "Sadaltager",
    "Schedar",
    "Sulafat",
    "Umbriel",
    "Vindemiatrix",
    "Zephyr",
    "Zubenelgenubi",
]


GeminiTtsLanguage = Literal[
    "Arabic (Egypt)",
    "Bangla (Bangladesh)",
    "Dutch (Netherlands)",
    "English (India)",
    "English (US)",
    "French (France)",
    "German (Germany)",
    "Hindi (India)",
    "Indonesian (Indonesia)",
    "Italian (Italy)",
    "Japanese (Japan)",
    "Korean (South Korea)",
    "Marathi (India)",
    "Polish (Poland)",
    "Portuguese (Brazil)",
    "Romanian (Romania)",
    "Russian (Russia)",
    "Spanish (Spain)",
    "Tamil (India)",
    "Telugu (India)",
    "Thai (Thailand)",
    "Turkish (Turkey)",
    "Ukrainian (Ukraine)",
    "Vietnamese (Vietnam)",
    "Afrikaans (South Africa)",
    "Albanian (Albania)",
    "Amharic (Ethiopia)",
    "Arabic (World)",
    "Armenian (Armenia)",
    "Azerbaijani (Azerbaijan)",
    "Basque (Spain)",
    "Belarusian (Belarus)",
    "Bulgarian (Bulgaria)",
    "Burmese (Myanmar)",
    "Catalan (Spain)",
    "Cebuano (Philippines)",
    "Chinese Mandarin (China)",
    "Chinese Mandarin (Taiwan)",
    "Croatian (Croatia)",
    "Czech (Czech Republic)",
    "Danish (Denmark)",
    "English (Australia)",
    "English (UK)",
    "Estonian (Estonia)",
    "Filipino (Philippines)",
    "Finnish (Finland)",
    "French (Canada)",
    "Galician (Spain)",
    "Georgian (Georgia)",
    "Greek (Greece)",
    "Gujarati (India)",
    "Haitian Creole (Haiti)",
    "Hebrew (Israel)",
    "Hungarian (Hungary)",
    "Icelandic (Iceland)",
    "Javanese (Java)",
    "Kannada (India)",
    "Konkani (India)",
    "Lao (Laos)",
    "Latin (Vatican City)",
    "Latvian (Latvia)",
    "Lithuanian (Lithuania)",
    "Luxembourgish (Luxembourg)",
    "Macedonian (North Macedonia)",
    "Maithili (India)",
    "Malagasy (Madagascar)",
    "Malay (Malaysia)",
    "Malayalam (India)",
    "Mongolian (Mongolia)",
    "Nepali (Nepal)",
    "Norwegian Bokmal (Norway)",
    "Norwegian Nynorsk (Norway)",
    "Odia (India)",
    "Pashto (Afghanistan)",
    "Persian (Iran)",
    "Portuguese (Portugal)",
    "Punjabi (India)",
    "Serbian (Serbia)",
    "Sindhi (India)",
    "Sinhala (Sri Lanka)",
    "Slovak (Slovakia)",
    "Slovenian (Slovenia)",
    "Spanish (Latin America)",
    "Spanish (Mexico)",
    "Swahili (Kenya)",
    "Swedish (Sweden)",
    "Urdu (Pakistan)",
]


class GeminiTtsSpeaker(BaseModel):
    """Voice configuration for a single speaker in multi-speaker synthesis."""

    model_config = ConfigDict(extra="forbid")

    voice: GeminiTtsVoice = Field(
        ...,
        description="Voice preset for this speaker.",
    )
    speaker_id: str = Field(
        ...,
        pattern="^\\w+$",
        description=(
            "Alias used to identify this speaker in the prompt. Use this alias as a prefix in "
            "the prompt field, e.g. 'Alice: Hello! Bob: Hi there!'. Must be alphanumeric with "
            "no whitespace."
        ),
    )


class Gemini38TtsSpeaker(BaseModel):
    model_config = ConfigDict(extra="forbid")
    speaker_id: str = Field(
        ...,
        min_length=1,
        description="Speaker alias used in each turn.",
    )
    voice: GeminiTtsVoice = Field(
        ...,
        description="Prebuilt voice for this speaker.",
    )


class Gemini38SpeechTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    speaker_id: str = Field(
        ...,
        min_length=1,
        description="Alias of a configured speaker.",
    )
    text: str = Field(
        ...,
        min_length=1,
        description="Verbatim transcript for this turn.",
    )
    style_instructions: str | None = Field(
        default=None,
        description="Optional delivery style for this turn.",
    )


class GeminiTtsCommon(FalModel):
    seed_field: ClassVar[str | None] = None

    style_instructions: str | None = Field(
        default=None,
        max_length=4000,
        description=(
            "Optional style and delivery instructions prepended to the prompt. Controls "
            "expressiveness, accent, pace, tone, and emotional expression using natural "
            "language. Use this to separate style control from the text content. Examples: "
            "'Speak warmly and slowly', 'Read this as a dramatic newscast', 'Use a British "
            "accent with a cheerful tone', 'Whisper mysteriously'."
        ),
    )
    voice: GeminiTtsVoice = Field(
        default="Kore",
        description=(
            "Voice preset for single-speaker synthesis. 30 distinct voices are available. "
            "Ignored when speakers is set. Popular choices: Kore (strong, firm female), Puck "
            "(upbeat, lively male), Charon (calm, professional male), Zephyr (bright, clear "
            "female), Aoede (warm, melodic female)."
        ),
    )
    language_code: GeminiTtsLanguage | None = Field(
        default=None,
        description=(
            "Language for multilingual synthesis. When set, steers the model to speak in the "
            "specified language. Supports 24 GA languages and 60+ Preview languages. If not "
            "set, the model auto-detects the language from the text."
        ),
    )
    temperature: float = Field(
        default=1,
        ge=0,
        le=2,
        description=(
            "Controls the randomness of the speech output. Higher values produce more creative "
            "and varied delivery, while lower values make the output more predictable and "
            "focused."
        ),
    )
    output_format: Literal["wav", "mp3", "ogg_opus"] = Field(
        default="mp3",
        description=(
            "Audio output format. mp3: compressed, small file size (recommended). wav: "
            "uncompressed PCM wrapped in WAV (24 kHz, 16-bit mono). ogg_opus: Ogg container "
            "with Opus codec, good quality-to-size ratio."
        ),
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Check input content for safety. Disabling requires account authorization.",
    )


class Gemini31FlashTtsConfig(GeminiTtsCommon):
    app_id: ClassVar[str] = "fal-ai/gemini-3.1-flash-tts"
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=50000,
        description=(
            "The text to convert to speech. Gemini 3.1 Flash TTS supports natural-language "
            "prompting for style, pace, accent, and emotional expression — include delivery "
            "instructions inline with the text (e.g. 'Say cheerfully: Have a wonderful day!'). "
            "Supports expressive audio tags like [sigh], [laughing], [whispering], [short "
            "pause] for fine-grained control over delivery. For multi-speaker synthesis, prefix"
            " lines with speaker aliases defined in the speakers field (e.g. 'Alice: "
            "Hello!\\nBob: Hi!')."
        ),
    )
    speakers: (
        Annotated[list[GeminiTtsSpeaker], Field(min_length=2, max_length=10)]
        | Annotated[list[GeminiTtsSpeaker], Field(min_length=0, max_length=0)]
        | None
    ) = Field(
        default=None,
        description=(
            "Multi-speaker voice configuration. When set, enables multi-speaker synthesis where"
            " different parts of the text are spoken by different voices. Each speaker needs a "
            "voice and a speaker_id (alias) that matches prefixes in the prompt."
        ),
    )
    language_code: GeminiTtsLanguage | None = Field(
        default=None,
        description=(
            "Language for multilingual synthesis. When set, steers the model to speak in the "
            "specified language. If not set, the model auto-detects the language from the text."
        ),
    )


class Gemini38FlashTtsConfig(FalModel):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "google/gemini-3.8-flash-tts"
    prompt: str | None = Field(
        default=None,
        description=(
            "Verbatim text for single-speaker speech. Put delivery directions in "
            "style_instructions; inline vocal events may use <laugh> or <sigh>. For dialogue, "
            "omit prompt and provide speakers and turns instead. The provider limits the "
            "complete input to 8,192 tokens."
        ),
    )
    style_instructions: str | None = Field(
        default=None,
        description=(
            "Delivery style, separate from the spoken transcript. Applies to all turns unless "
            "overridden."
        ),
    )
    voice: GeminiTtsVoice = Field(
        default="Kore",
        description="Prebuilt voice for single-speaker speech.",
    )
    speakers: list[Gemini38TtsSpeaker] | None = Field(
        default=None,
        min_length=2,
        max_length=2,
        description=(
            "Exactly two distinct speaker aliases and their prebuilt voices for dialogue."
        ),
    )
    turns: list[Gemini38SpeechTurn] | None = Field(
        default=None,
        min_length=1,
        description="Ordered dialogue turns, each identifying a configured speaker.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )

    @model_validator(mode="after")
    def validate_speech_input(self) -> Self:
        if self.speakers is None and self.turns is None:
            if self.prompt is None:
                raise ValueError("prompt or speakers and turns are required")
            return self
        if self.speakers is None or self.turns is None:
            raise ValueError("speakers and turns must be provided together")
        aliases = {speaker.speaker_id for speaker in self.speakers}
        if len(aliases) != len(self.speakers):
            raise ValueError("speakers must have distinct speaker_id aliases")
        if any(turn.speaker_id not in aliases for turn in self.turns):
            raise ValueError("each turn speaker_id must identify a configured speaker")
        return self


class Gemini38FlashLiteTtsConfig(Gemini38FlashTtsConfig):
    app_id: ClassVar[str] = "google/gemini-3.8-flash-lite-tts"


class GeminiTtsConfig(GeminiTtsCommon):
    app_id: ClassVar[str] = "fal-ai/gemini-tts"
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=50000,
        description=(
            "The text to convert to speech. Gemini TTS supports natural-language prompting for "
            "style, pace, accent, and emotional expression — include delivery instructions "
            "inline with the text (e.g. 'Say cheerfully: Have a wonderful day!'). For "
            "multi-speaker synthesis, prefix lines with speaker aliases defined in the speakers"
            " field (e.g. 'Alice: Hello!\\nBob: Hi!'). Supports inline pace/style markers like "
            "[slowly], [whispering], [excited], [extremely fast]."
        ),
    )
    model: Literal["gemini-2.5-flash-tts", "gemini-2.5-pro-tts"] = Field(
        default="gemini-2.5-flash-tts",
        description=(
            "Which Gemini TTS model to use. gemini-2.5-flash-tts: low latency, cost-efficient "
            "for everyday applications (recommended). gemini-2.5-pro-tts: highest quality, best"
            " for structured workflows like podcasts, audiobooks, and customer support."
        ),
    )
    speakers: list[GeminiTtsSpeaker] | None = Field(
        default=None,
        min_length=2,
        max_length=10,
        description=(
            "Multi-speaker voice configuration. When set, enables multi-speaker synthesis where"
            " different parts of the text are spoken by different voices. Each speaker needs a "
            "voice and a speaker_id (alias) that matches prefixes in the prompt. Requires "
            "gemini-2.5-pro-tts or gemini-2.5-flash-tts model. Not supported with "
            "gemini-2.5-flash-lite-preview-tts."
        ),
    )
