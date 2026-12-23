"""Fal sonilo parameter definitions migrated from falx 00425e8."""

from __future__ import annotations

import itertools
from typing import ClassVar, Literal, Self

from pydantic import Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.providers._fal_models import FalModel, FalParameterFields


class SoniloV11SfxSegment(FalParameterFields):
    start: float = Field(
        default=0.0,
        ge=0,
        description=(
            "Segment start time in seconds (from video start). The FIRST segment's start must be 0."
        ),
    )
    end: float = Field(
        default=0.0,
        ge=0,
        description=(
            "Segment end time in seconds. Must equal the next segment's start "
            "(contiguous; no gaps/overlaps); the last segment's end must be <= the "
            "video duration."
        ),
    )
    prompt: str = Field(
        default="",
        description="SFX / foley description for this segment.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )


class SoniloV11VideoToSoundEffectsConfig(FalModel):
    output_modalities = ("audio",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "sonilo/v1.1/video-to-sound-effects"
    video_url: str = Field(
        ...,
        description=(
            "The video to add sound to (public URL, or upload a file). The generated "
            "audio matches the video's length."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    prompt: str | None = Field(
        default=None,
        description=(
            "Optional. Describe the kind of sound you want; it steers the generated "
            "audio for every scene. Leave empty to caption the video automatically."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    segments: list[SoniloV11SfxSegment] | None = Field(
        default=None,
        description=(
            "Optional. Split the video into time ranges, each with its own sound "
            "description. Leave empty to split into scenes automatically."
        ),
    )
    audio_format: Literal["wav", "mp3", "aac", "flac"] = Field(
        default="aac",
        description=(
            "Format of the returned audio file: aac (default), mp3, wav, or flac. "
            "(The video with sound is always AAC.)"
        ),
    )
    keep_speech_vocal: bool = Field(
        default=False,
        description=(
            "Keep the original video's speech/vocals. When on, the source audio is "
            "separated (music source separation) and the isolated vocals are kept as "
            "recorded, with the generated sound mixed in at a level matched to the "
            "voice; the rest of the original soundtrack (music, ambience) is dropped. "
            "Applies to the returned audio and video. When off (default), the result "
            "carries only the generated sound."
        ),
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_contiguous_segments(self) -> Self:
        segments = self.segments or []
        if segments and segments[0].start != 0:
            raise FieldRuleError(
                "{0} is {start:g}, but the first segment must start at 0. Set {0} to 0.",
                ("segments", 0, "start"),
                start=segments[0].start,
            )
        for index, (segment, following) in enumerate(itertools.pairwise(segments)):
            if segment.end != following.start:
                raise FieldRuleError(
                    "{0} is {end:g} and {1} is {start:g}, but each segment must end where "
                    "the next one starts, without a gap or an overlap. Make {0} and {1} equal.",
                    ("segments", index, "end"),
                    ("segments", index + 1, "start"),
                    end=segment.end,
                    start=following.start,
                )
        return self


class SoniloV11TextToMusicConfig(FalModel):
    output_modalities = ("audio",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "sonilo/v1.1/text-to-music"
    prompt: str = Field(
        ...,
        description="Text prompt describing the music to generate.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    duration: int = Field(
        default=90,
        ge=1,
        le=600,
        description=(
            "Requested output duration in seconds (max 600). Also used for billing "
            "(one billable unit per second per sample, rounded up; each sample under "
            "10s bills as 10s)."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    num_samples: int = Field(
        default=1,
        ge=1,
        le=3,
        description="How many distinct music tracks to generate.",
        json_schema_extra={"ui": {"important": True}},
    )


class SoniloV11TextToSoundEffectsConfig(FalModel):
    output_modalities = ("audio",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "sonilo/v1.1/text-to-sound-effects"
    prompt: str = Field(
        ...,
        description="Describe the sound you want to create.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    duration: float = Field(
        default=8.0,
        ge=0.5,
        le=180,
        description="How long the audio should be, in seconds (0.5 to 180).",
    )
    audio_format: Literal["wav", "mp3", "aac", "flac"] = Field(
        default="aac",
        description="Audio file format: aac (default), mp3, wav, or flac.",
    )


class SoniloV11VideoToMusicConfig(FalModel):
    output_modalities = ("audio",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "sonilo/v1.1/video-to-music"
    video_url: str = Field(
        ...,
        description="Public http(s) URL of the source video to score.",
    )
    num_samples: int = Field(
        default=1,
        ge=1,
        le=3,
        description="How many distinct music tracks to generate for the video.",
        json_schema_extra={"ui": {"important": True}},
    )
    prompt: str | None = Field(
        default=None,
        description=(
            "Optional text prompt steering the music style. If omitted, a prompt "
            "is generated automatically from the video."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    prompt_influence: float = Field(
        default=0.5,
        ge=0,
        le=1,
        description="Turn it up to match the text prompt",
    )
    start_offset: float | None = Field(
        default=None,
        ge=0,
        le=600,
        description=(
            "Optional. Start scoring from this offset (seconds) into the video. "
            "Requires Start Offset + Duration <= Video Duration."
        ),
    )
    duration: float | None = Field(
        default=None,
        ge=1,
        le=600,
        description=(
            "Optional. Length (seconds) of the video segment to score. When set, "
            "scores a segment of this length starting at Start Offset (or from the "
            "beginning if Start Offset is unset). Defaults (None) to the rest of "
            "the video: the whole video when Start Offset is unset, or from Start "
            "Offset to the end when it is set."
        ),
    )


class SoniloV11VideoToVideoMusicConfig(SoniloV11VideoToMusicConfig):
    output_modalities = ("video",)
    app_id: ClassVar[str] = "sonilo/v1.1/video-to-video-music"
    keep_speech_vocal: bool = Field(
        default=False,
        description=(
            "Keep the original video's speech/vocals. When on, the source audio is "
            "separated (music source separation), and only the isolated vocals are "
            "blended over the generated music with automatic ducking (the music dips "
            "under speech). When off (default), the original soundtrack is dropped "
            "and the video carries only the generated music."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    num_samples: int = Field(
        default=1,
        ge=1,
        le=3,
        description="How many distinct scored videos to generate.",
        json_schema_extra={"ui": {"important": True}},
    )
    duration: float | None = Field(
        default=None,
        ge=1,
        le=600,
        description=(
            "Optional. Length (seconds) of the video segment to score. When set, "
            "scores a segment of this length starting at Start Offset (or from the "
            "beginning if Start Offset is unset). Defaults (None) to the rest of the video."
        ),
    )


class SoniloV11VideoToVideoSoundEffectsConfig(SoniloV11VideoToSoundEffectsConfig):
    output_modalities = ("video", "audio")
    app_id: ClassVar[str] = "sonilo/v1.1/video-to-video-sound-effects"
    keep_speech_vocal: bool = Field(
        default=False,
        description=(
            "Keep the original video's speech/vocals. When on, the source audio is "
            "separated (music source separation) and the isolated vocals are kept as "
            "recorded, with the generated sound mixed in at a level matched to the "
            "voice; the rest of the original soundtrack (music, ambience) is dropped. "
            "Applies to the returned audio and video. When off (default), the result "
            "carries only the generated sound."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
