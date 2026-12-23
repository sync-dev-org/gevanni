"""Input contracts for ElevenLabs speech, music, and sound effects on fal."""

from __future__ import annotations

from typing import ClassVar, Literal, Self

from pydantic import Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.inputs import FileURLFields
from gevanni.core.providers._fal_models import FalModel, FalParameterFields

ElevenLabsSpeechFormat = Literal[
    "mp3_22050_32",
    "mp3_44100_32",
    "mp3_44100_64",
    "mp3_44100_96",
    "mp3_44100_128",
    "mp3_44100_192",
    "pcm_8000",
    "pcm_16000",
    "pcm_22050",
    "pcm_24000",
    "pcm_44100",
    "pcm_48000",
    "ulaw_8000",
    "alaw_8000",
    "opus_48000_32",
    "opus_48000_64",
    "opus_48000_96",
    "opus_48000_128",
    "opus_48000_192",
]


class ElevenLabsSoundEffectsV3Config(FalModel):
    output_modalities = ("audio",)
    app_id: ClassVar[str] = "elevenlabs/sound-effects/v3"
    text: str = Field(
        ...,
        max_length=450,
        description="The text describing the sound effect to generate",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Check input content for safety. Disabling requires account authorization.",
    )
    duration_seconds: float | None = Field(
        default=None,
        ge=0.5,
        le=30,
        description=(
            "Duration in seconds (0.5-30). If None, optimal duration will be determined "
            "from prompt."
        ),
    )
    prompt_influence: float = Field(
        default=0.3,
        ge=0,
        le=1,
        description="How closely to follow the prompt (0-1). Higher values mean less variation.",
    )
    output_format: ElevenLabsSpeechFormat = Field(
        default="mp3_44100_128",
        description=(
            "Output format of the generated audio. Formatted as codec_sample_rate_bitrate."
        ),
    )
    loop: bool = Field(
        default=False,
        description="Whether to create a sound effect that loops smoothly.",
    )


class ElevenLabsTtsV4Config(FalModel):
    output_modalities = ("audio",)
    app_id: ClassVar[str] = "elevenlabs/tts/eleven-v4"
    seed_field = "seed"

    text: str = Field(
        min_length=1,
        max_length=5000,
        description="Text to speak. Supports audio tags and IPA pronunciation.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    voice: str = Field(
        default="Rachel",
        description="Preset voice name or an ElevenLabs voice ID.",
        json_schema_extra={"ui": {"important": True}},
    )
    stability: float = Field(
        default=0.5,
        ge=0,
        le=1,
        description="Higher stability makes delivery more consistent.",
        json_schema_extra={"ui": {"important": True}},
    )
    similarity_boost: float = Field(
        default=0.75,
        ge=0,
        le=1,
        description="Higher values make the speech more similar to the reference voice.",
        json_schema_extra={"ui": {"important": True}},
    )
    seed: int | None = Field(default=None, ge=0, le=4_294_967_295)
    language_code: str | None = Field(default=None, description="ISO 639-1 language code.")
    output_format: ElevenLabsSpeechFormat = "mp3_44100_128"
    enable_safety_checker: bool = True
    apply_text_normalization: Literal["auto", "on", "off"] = "auto"
    timestamps: bool = Field(default=False, description="Return timings for each character.")

    @model_validator(mode="after")
    def validate_voice(self) -> Self:
        if not self.voice.strip():
            raise FieldRuleError(
                "{0} cannot be blank. Write a preset name or an ElevenLabs voice ID in {0}.",
                "voice",
            )
        return self


class ElevenLabsTtsV4TurboConfig(ElevenLabsTtsV4Config):
    app_id: ClassVar[str] = "elevenlabs/tts/eleven-v4-turbo"


class ElevenLabsMusicAudioReference(FalParameterFields, FileURLFields):
    audio_url: str = Field(description="Audio clip to use as a musical style reference.")
    start_ms: int = Field(default=0, ge=0)
    end_ms: int | None = Field(default=None, gt=0)
    strength: Literal["low", "medium", "high", "xhigh"] | None = None

    @model_validator(mode="after")
    def validate_window(self) -> Self:
        if self.end_ms is not None and not 0 < self.end_ms - self.start_ms <= 30_000:
            raise FieldRuleError(
                "The interval from {0} to {1} must be greater than 0 and at most 30000 ms. "
                "Adjust {0} or {1}, or leave {1} empty.",
                "start_ms",
                "end_ms",
            )
        return self


class ElevenLabsMusicChunk(FalParameterFields):
    text: str = Field(
        description="Lyrics and optional bracketed section name or inline directions.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    duration_ms: int = Field(ge=3000, le=120_000)
    positive_styles: list[str]
    negative_styles: list[str] | None = None
    context_adherence: Literal["low", "medium", "high"] | None = None
    audio_reference: ElevenLabsMusicAudioReference | None = None

    @model_validator(mode="after")
    def validate_lyrics(self) -> Self:
        lyrics = self.text
        if lyrics.startswith("[") and "]" in lyrics:
            heading, lyrics = lyrics[1:].split("]", 1)
            if not 1 <= len(heading) <= 100:
                raise FieldRuleError(
                    "The section name in {0} must have 1 to 100 characters. "
                    "Write a name in that range in {0}, or omit the section name.",
                    "text",
                )
            lyrics = lyrics.removeprefix("\n")
        lines = lyrics.splitlines()
        if len(lines) > 30 or any(len(line) > 200 for line in lines):
            raise FieldRuleError(
                "{0} allows at most 30 lyric lines of at most 200 characters each. "
                "Shorten the lyrics in {0}.",
                "text",
            )
        return self


class ElevenLabsMusicCompositionPlan(FalParameterFields):
    chunks: list[ElevenLabsMusicChunk] = Field(min_length=1, max_length=30)

    @model_validator(mode="after")
    def validate_duration(self) -> Self:
        if sum(chunk.duration_ms for chunk in self.chunks) > 600_000:
            raise FieldRuleError(
                "{0} may total at most 600000 ms. Shorten the durations in {0} or remove chunks.",
                "chunks",
            )
        return self


class ElevenLabsMusicV25Config(FalModel):
    output_modalities = ("audio",)
    app_id: ClassVar[str] = "elevenlabs/music/v2.5"
    seed_field = "seed"

    prompt: str | None = Field(
        default=None,
        max_length=4100,
        description="Text describing the music to generate.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    enable_safety_checker: bool = True
    composition_plan: ElevenLabsMusicCompositionPlan | None = Field(
        default=None,
        description="An ordered plan of music chunks.",
        json_schema_extra={"ui": {"important": True}},
    )
    music_length_ms: int | None = Field(default=None, ge=3000, le=600_000)
    force_instrumental: bool = False
    seed: int | None = Field(
        default=None, description="Optional reproducibility seed for composition_plan mode."
    )
    output_format: Literal[
        "mp3_22050_32",
        "mp3_24000_48",
        "mp3_44100_32",
        "mp3_44100_64",
        "mp3_44100_96",
        "mp3_44100_128",
        "mp3_44100_192",
        "mp3_48000_128",
        "mp3_48000_192",
        "mp3_48000_240",
        "mp3_48000_320",
        "pcm_8000",
        "pcm_16000",
        "pcm_22050",
        "pcm_24000",
        "pcm_32000",
        "pcm_44100",
        "pcm_48000",
        "ulaw_8000",
        "alaw_8000",
        "opus_48000_32",
        "opus_48000_64",
        "opus_48000_96",
        "opus_48000_128",
        "opus_48000_192",
    ] = "mp3_48000_192"

    def accepts_automatic_seed(self) -> bool:
        return self.composition_plan is not None

    @model_validator(mode="after")
    def validate_mode(self) -> Self:
        if (self.prompt is None) == (self.composition_plan is None):
            raise FieldRuleError.exactly_one_of("prompt", "composition_plan")
        if self.seed is not None and not self.accepts_automatic_seed():
            raise FieldRuleError.requires("seed", "composition_plan")
        if self.prompt is None:
            if self.music_length_ms is not None:
                raise FieldRuleError.requires("music_length_ms", "prompt")
            if self.force_instrumental:
                raise FieldRuleError(
                    "{0} requires {1}. Write a value in {1}, or set {0} to false.",
                    "force_instrumental",
                    "prompt",
                )
        return self
