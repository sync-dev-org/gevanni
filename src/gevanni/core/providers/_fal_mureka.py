"""Fal mureka parameter definitions migrated from falx 00425e8."""

from __future__ import annotations

from typing import ClassVar, Literal, Self

from pydantic import Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.providers._fal_models import FalModel

_MurekaStyle = Literal[
    "pop",
    "rock",
    "jazz",
    "r&b",
    "edm",
    "ambient",
    "folk",
    "latin",
    "k-pop",
    "j-pop",
    "house",
    "gospel",
    "lo-fi",
]


class _MurekaBaseConfig(FalModel):
    output_modalities = ("audio",)
    seed_field: ClassVar[str | None] = None

    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )


class MurekaInstrumentalConfig(_MurekaBaseConfig):
    app_id: ClassVar[str] = "mureka/v8/generate/instrumental"
    _source_fields: ClassVar = ("prompt", "instrumental_id")
    _input_choices = (("exactly_one_of", _source_fields),)

    prompt: str | None = Field(
        default=None,
        min_length=1,
        max_length=1024,
        description=(
            "Description of the desired instrumental. "
            "Provide exactly one of prompt or instrumental_id."
        ),
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    instrumental_id: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "Instrumental ID returned by /files/upload with purpose='instrumental'. "
            "Provide exactly one of instrumental_id or prompt."
        ),
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_instrumental_source(self) -> Self:
        if (self.prompt is None) == (self.instrumental_id is None):
            raise FieldRuleError.exactly_one_of(*self._source_fields)
        return self


class MurekaSongConfig(_MurekaBaseConfig):
    app_id: ClassVar[str] = "mureka/v8/generate/song"
    _source_fields: ClassVar = ("prompt", "lyrics")
    _input_choices = (("at_least_one_of", _source_fields),)

    lyrics: str | None = Field(
        default=None,
        min_length=1,
        max_length=5000,
        description=(
            "Lyrics to sing, up to 5,000 characters. Provide this for lyrics-to-song "
            "generation; otherwise provide prompt for prompt-to-song generation."
        ),
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    melody_id: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "Melody ID returned by /files/upload with purpose='melody'. "
            "This cannot be combined with prompt, reference_id, or vocal_id."
        ),
    )
    vocal_id: str | None = Field(
        default=None,
        min_length=1,
        description="Voice ID returned by /voice/clone.",
    )
    styles: list[_MurekaStyle] | None = Field(
        default=None,
        min_length=1,
        description=(
            "One or more music genres for prompt-to-song generation. "
            "This cannot be used when lyrics is provided."
        ),
    )
    reference_id: str | None = Field(
        default=None,
        min_length=1,
        description="Reference-music ID returned by /files/upload with purpose='reference'.",
    )
    prompt: str | None = Field(
        default=None,
        min_length=1,
        max_length=2000,
        description=(
            "Describe the desired song, mood, instrumentation, and vocals. Required when "
            "lyrics is omitted, up to 2,000 characters. With lyrics, it acts as a "
            "music-style control and supports up to 1,024 characters."
        ),
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    gender: Literal["female", "male"] | None = Field(
        default=None,
        description=(
            "Preferred vocal gender for lyrics-to-song generation. "
            "An uploaded or cloned voice takes precedence."
        ),
    )

    @model_validator(mode="after")
    def validate_song_inputs(self) -> Self:
        if self.lyrics is None and self.prompt is None:
            raise FieldRuleError.one_of(*self._source_fields)
        if self.lyrics is not None:
            if self.prompt is not None and len(self.prompt) > 1024:
                raise FieldRuleError(
                    "{0} allows at most 1024 characters when {1} is set, but it has {length}. "
                    "Shorten {0}, or leave {1} empty.",
                    "prompt",
                    "lyrics",
                    length=len(self.prompt),
                )
            if self.styles:
                raise FieldRuleError.conflict("styles", "lyrics")
        if self.melody_id is not None:
            for source in ("prompt", "reference_id", "vocal_id"):
                if getattr(self, source) is not None:
                    raise FieldRuleError.conflict("melody_id", source)
        return self


class _Mureka96Options(FalModel):
    output_format: Literal["mp3", "wav", "flac"] = Field(
        default="mp3", description="Audio format of the generated files."
    )
    num_outputs: int = Field(
        default=1, ge=1, le=3, description="Number of tracks to generate. Billed per track."
    )
    duration: int | None = Field(
        default=None, ge=120, le=300, description="Target duration in seconds."
    )


class Mureka96InstrumentalConfig(MurekaInstrumentalConfig, _Mureka96Options):
    app_id: ClassVar[str] = "mureka/v9.6/generate/instrumental"

    @model_validator(mode="after")
    def validate_instrumental_duration(self) -> Self:
        if self.duration is not None and self.instrumental_id is not None:
            raise FieldRuleError.conflict("duration", "instrumental_id")
        return self


class Mureka96SongConfig(MurekaSongConfig, _Mureka96Options):
    app_id: ClassVar[str] = "mureka/v9.6/generate/song"

    styles: list[_MurekaStyle] | None = Field(
        default=None,
        description=(
            "Genres for prompt-to-song generation. Use with a prompt or leave empty. "
            "An empty list has no effect."
        ),
    )


class MurekaSoundtrackConfig(_MurekaBaseConfig):
    app_id: ClassVar[str] = "mureka/v8/generate/soundtrack"
    _source_fields: ClassVar = ("image_id", "video_id")
    _input_choices = (("exactly_one_of", _source_fields),)

    video_id: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "Video ID returned by /files/upload with purpose='soundtrack'. "
            "Provide exactly one of image_id or video_id."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    audio_start: int | None = Field(
        default=None,
        description=(
            "Start time of the soundtrack audio in milliseconds. If only audio_start is "
            "specified, generation starts there and continues for the video duration, "
            "stopping at the end of the song if the remaining audio is shorter. The "
            "soundtrack audio segment must be at least 3 seconds long, and a 1-second "
            "fade-in is added at the beginning."
        ),
    )
    prompt: str | None = Field(
        default=None,
        min_length=1,
        max_length=1024,
        description="Optional description of the desired soundtrack style and mood.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    image_id: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "Image ID returned by /files/upload with purpose='soundtrack'. "
            "Provide exactly one of image_id or video_id."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    audio_end: int | None = Field(
        default=None,
        description=(
            "End time of the soundtrack audio in milliseconds. If both audio_start and "
            "audio_end are specified, generation uses those times. If audio_end exceeds "
            "the song duration, generation stops at the end of the song. The soundtrack "
            "audio segment must be at least 3 seconds long, and a 1-second fade-out is "
            "added at the end."
        ),
    )

    @model_validator(mode="after")
    def validate_soundtrack_inputs(self) -> Self:
        if (self.image_id is None) == (self.video_id is None):
            raise FieldRuleError.exactly_one_of(*self._source_fields)
        if (
            self.audio_start is not None
            and self.audio_end is not None
            and self.audio_end - self.audio_start < 3000
        ):
            raise FieldRuleError(
                "{1} must be at least 3000 milliseconds after {0}, but it is {gap} "
                "milliseconds after. Lower {0}, or raise {1}.",
                "audio_start",
                "audio_end",
                gap=self.audio_end - self.audio_start,
            )
        return self


class _MurekaSongSourceConfig(_MurekaBaseConfig):
    _source_fields: ClassVar = ("song_id", "upload_audio_id")
    _input_choices = (("exactly_one_of", _source_fields),)

    song_id: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "Generated song ID from song_id in a /generate/song response. "
            "Provide exactly one of song_id or upload_audio_id."
        ),
    )
    upload_audio_id: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "Audio ID returned by /files/upload with purpose='audio'. "
            "Provide exactly one of song_id or upload_audio_id."
        ),
    )

    @model_validator(mode="after")
    def validate_song_source(self) -> Self:
        if (self.song_id is None) == (self.upload_audio_id is None):
            raise FieldRuleError.exactly_one_of(*self._source_fields)
        return self


class MurekaTrackConfig(_MurekaSongSourceConfig):
    app_id: ClassVar[str] = "mureka/v8/generate/track"

    lyrics: str | None = Field(
        default=None,
        min_length=1,
        max_length=5000,
        description="Lyrics for a generated vocal track, up to 5,000 characters.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    generate_start: int | None = Field(
        default=None,
        ge=0,
        description="Optional start of the generation region in milliseconds.",
    )
    generate_end: int | None = Field(
        default=None,
        ge=0,
        description=(
            "Optional end of the generation region in milliseconds. "
            "Requires generate_start and must be greater than it."
        ),
    )
    vocal_gender: Literal["female", "male"] | None = Field(
        default=None,
        description="Preferred vocal gender; only valid when generate_type is Vocals.",
    )
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=1024,
        description="Description of the track's music style and performance.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    generate_type: Literal[
        "Vocals",
        "Instrumental",
        "Drums",
        "Bass",
        "Guitar",
        "Keyboard",
        "Percussion",
        "Strings",
        "Synth",
        "FX",
        "Brass",
        "Woodwinds",
    ] = Field(
        ...,
        description="Type of music or vocal track to generate.",
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_track_inputs(self) -> Self:
        if self.generate_end is not None:
            if self.generate_start is None:
                raise FieldRuleError(
                    "{0} requires {1}. Set a nonnegative {1} below {0} "
                    "(raise {0} if it is zero), or leave {0} empty.",
                    "generate_end",
                    "generate_start",
                )
            if self.generate_end <= self.generate_start:
                raise FieldRuleError(
                    "{1} must be greater than {0}, but {1} is {end} and {0} is {start}. "
                    "Raise {1}, or lower {0}.",
                    "generate_start",
                    "generate_end",
                    end=self.generate_end,
                    start=self.generate_start,
                )
        if self.vocal_gender is not None and self.generate_type != "Vocals":
            raise FieldRuleError(
                '{0} works only when {1} is "Vocals". Leave {0} empty, or set {1} to "Vocals".',
                "vocal_gender",
                "generate_type",
            )
        return self


class MurekaSongExtendConfig(_MurekaSongSourceConfig):
    app_id: ClassVar[str] = "mureka/v8/song/extend"

    song_id: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "Generated song ID from song_id in a /generate/song response. "
            "Provide exactly one of song_id or upload_audio_id."
        ),
        json_schema_extra={"ui": {"important": True}},
    )

    upload_audio_id: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "Audio ID returned by /files/upload with purpose='audio'. "
            "Provide exactly one of song_id or upload_audio_id."
        ),
        json_schema_extra={"ui": {"important": True}},
    )

    lyrics: str = Field(
        ...,
        min_length=1,
        max_length=3000,
        description="Lyrics for the extended section, up to 3,000 characters.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    extend_type: Literal["tail", "head"] = Field(
        default="tail",
        description="Direction of extension: append to the tail or prepend to the head.",
    )
    extend_at: int = Field(
        ...,
        ge=0,
        description="Timestamp in milliseconds where extension begins.",
        json_schema_extra={"ui": {"important": True}},
    )


class MurekaSongRemixConfig(_MurekaSongSourceConfig):
    app_id: ClassVar[str] = "mureka/v8/song/remix"

    song_id: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "Generated song ID from song_id in a /generate/song response. "
            "Provide exactly one of song_id or upload_audio_id."
        ),
        json_schema_extra={"ui": {"important": True}},
    )

    upload_audio_id: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "Audio ID returned by /files/upload with purpose='remix'. "
            "Provide exactly one of song_id or upload_audio_id."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=1024,
        description=(
            "Control the remix's genre, mood, instrumentation, and arrangement with a "
            "prompt, up to 1,024 characters."
        ),
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    lyrics: str = Field(
        ...,
        min_length=1,
        max_length=5000,
        description="Complete lyrics for the remixed song, up to 5,000 characters.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )


class MurekaFilesUploadConfig(FalModel):
    output_modalities = ("data",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "mureka/api/files/upload"
    file_url: str = Field(
        ...,
        description=(
            "Public HTTPS URL or data URI of the file to upload. Files must be 10 MB "
            "(10,485,760 bytes) or smaller, except for purpose='soundtrack', which accepts "
            "videos up to 100 MB (104,857,600 bytes) and images up to 50 MB (52,428,800 bytes)."
        ),
        json_schema_extra={"ui": {"important": True, "media": ["audio", "image", "video"]}},
    )
    purpose: Literal[
        "reference",
        "melody",
        "instrumental",
        "voice",
        "audio",
        "remix",
        "soundtrack",
        "lyrics-video",
    ] = Field(
        ...,
        description=(
            "Intended use of the uploaded file. "
            "The returned ID can only be used in parameters that accept this purpose."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
