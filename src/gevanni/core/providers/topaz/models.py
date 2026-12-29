"""Topaz image and video model parameters and request mappings."""

from __future__ import annotations

import re
from os import PathLike
from pathlib import Path
from typing import Annotated, Any, ClassVar, Literal, Self, cast
from urllib.parse import urlsplit, urlunsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.inputs import (
    UNREADABLE_LOCAL_FILE_MESSAGE,
    InputFile,
    LocalFile,
    UnreadableLocalFileError,
    is_http_url,
    job_local_path,
    materialize,
    resolve_local_path,
)
from gevanni.core.models import Model, _ExcludeFromWriteback


class TopazModel(Model):
    api_family: ClassVar[Literal["image", "video"]]

    @field_validator("source_path", mode="before", check_fields=False)
    @classmethod
    def resolve_source_path(cls, value: Any, info: ValidationInfo) -> Any:
        # Only paths are resolved. The field type rejects other values at source_path.
        if not isinstance(value, str | PathLike):
            return value
        base_dir = Path((info.context or {}).get("base_dir", Path.cwd()))
        try:
            path = job_local_path(value, base_dir)
        except RuntimeError:
            raise ValueError(
                "Could not determine the home directory for the file in source_path. "
                "Correct the file path in source_path."
            ) from None
        return str(path.absolute())

    @model_validator(mode="after")
    def stored_media_type(self) -> Self:
        source = getattr(self, "source_path", None)
        if isinstance(source, InputFile) and not source.mime_type.startswith(f"{self.api_family}/"):
            raise FieldRuleError(
                '{0} is a stored "{mime}" file, but this model takes {family} files. '
                "Use a stored {family} file or a local {family} file in {0}.",
                "source_path",
                mime=source.mime_type,
                family=self.api_family,
            )
        return self


class ImageJobConfig(TopazModel):
    """Common wrapper and API fields for Topaz Image API jobs."""

    api_family = "image"
    output_modalities = (api_family,)
    poll_interval: ClassVar[float] = 2.0
    poll_timeout: ClassVar[float] = 1800.0
    create_endpoint: ClassVar[str] = "image/v1/enhance-gen/async"
    estimate_endpoint: ClassVar[str] = "image/v1/estimate-gen"
    form_parameter_names: ClassVar[tuple[str, ...]] = ()

    source_path: str | InputFile | None = Field(
        default=None,
        description="Local image path to upload as multipart form-data image.",
        json_schema_extra={"ui": {"important": True, "media": ["image"]}},
    )
    source_url: str | None = Field(
        default=None,
        description="Public URL of the source image.",
        json_schema_extra={"ui": {"important": True, "media": ["image"]}},
    )
    source_id: str | None = Field(
        default=None,
        description="Topaz source image identifier.",
        json_schema_extra={"ui": {"important": True}},
    )
    output_height: int | None = Field(
        default=None, ge=1, le=32000, json_schema_extra={"ui": {"important": True}}
    )
    output_width: int | None = Field(
        default=None, ge=1, le=32000, json_schema_extra={"ui": {"important": True}}
    )
    crop_to_fill: bool = False
    output_format: Literal["jpeg", "jpg", "png", "tiff", "tif"] = "jpeg"
    webhook_url: str | None = None

    @field_validator("source_path", mode="before")
    @classmethod
    def resolve_source_path(cls, value: Any, info: ValidationInfo) -> Any:
        if not isinstance(value, str | PathLike):
            return value
        base_dir = Path((info.context or {}).get("base_dir") or Path.cwd())
        try:
            resolved = resolve_local_path(value, base_dir)
        except UnreadableLocalFileError:
            raise ValueError(UNREADABLE_LOCAL_FILE_MESSAGE.format(info.field_name)) from None
        if resolved is None:
            field = info.field_name
            raise ValueError(
                f"{field} does not resolve to an existing local file. "
                f"Correct the file path in {field}. "
                f"For a public URL, leave {field} empty and fill in source_url."
            )
        return str(resolved)

    @model_validator(mode="after")
    def require_one_image_source(self) -> ImageJobConfig:
        sources = [self.source_path, self.source_url, self.source_id]
        if sum(value is not None for value in sources) != 1:
            raise FieldRuleError.exactly_one_of("source_path", "source_url", "source_id")
        return self

    @model_validator(mode="after")
    def validate_source_url(self) -> Self:
        if self.source_url is not None and not is_http_url(self.source_url):
            raise FieldRuleError(
                "{0} must be an HTTP or HTTPS URL. Write a valid URL in {0}. "
                "For a local file, leave {0} empty and fill in source_path.",
                "source_url",
            )
        return self

    @property
    def source_file(self) -> LocalFile | None:
        if self.source_path is None:
            return None
        return (
            self.source_path if isinstance(self.source_path, InputFile) else Path(self.source_path)
        )

    @staticmethod
    def _stringify(value: Any) -> str:
        if isinstance(value, bool):
            return "true" if value else "false"
        return str(value)

    def _base_form_fields(self) -> dict[str, str]:
        fields: dict[str, str] = {"model": self.model_name}
        for name in (
            "source_url",
            "source_id",
            "output_height",
            "output_width",
            "crop_to_fill",
            "output_format",
            "webhook_url",
        ):
            value = getattr(self, name)
            if value is not None:
                fields[name] = self._stringify(value)
        return fields

    def to_form_fields(self) -> dict[str, str]:
        fields = self._base_form_fields()
        for name in self.form_parameter_names:
            value: Any = getattr(self, name)
            if value is not None:
                fields[name] = self._stringify(value)
        return fields


class Bloom2(ImageJobConfig):
    """Bloom 2 image enhancement config.

    Raw source: developer.topazlabs.com/image-models/bloom/bloom-2.md
    The source overview gives creativity as 1..10, while its parameter table gives
    1..9; validation follows the parameter table.
    """

    app_id: ClassVar[str] = "topaz/bloom-2"
    seed_field = "seed"
    model_name: ClassVar[str] = "Bloom 2"
    form_parameter_names: ClassVar[tuple[str, ...]] = (
        "color_preservation",
        "creativity",
        "grain",
        "grain_density",
        "grain_model",
        "grain_size",
        "grain_strength",
        "input_height",
        "input_width",
        "prompt",
        "seed",
    )

    color_preservation: bool = True
    creativity: int = Field(default=3, ge=1, le=9, json_schema_extra={"ui": {"important": True}})
    grain: bool = False
    grain_density: float = Field(default=0.5, ge=0, le=1)
    grain_model: Literal["silver", "gaussian", "grey"] = "silver"
    grain_size: float = Field(default=1.0, ge=1, le=5)
    grain_strength: float = Field(default=0.5, ge=0, le=1)
    input_height: int | None = None
    input_width: int | None = None
    prompt: str = Field(
        default="",
        max_length=1024,
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    seed: int = Field(default_factory=lambda: None, ge=1, le=2000)


class UpscaleImageJobConfig(ImageJobConfig):
    """Image upscalers with a 256 MP output limit."""

    @model_validator(mode="after")
    def validate_output_pixels(self) -> Self:
        if (
            self.output_width is not None
            and self.output_height is not None
            and self.output_width * self.output_height > 256_000_000
        ):
            raise FieldRuleError(
                "The product of {0} and {1} exceeds 256 MP. "
                "Lower {0} or {1} to stay within this limit.",
                "output_width",
                "output_height",
            )
        return self


class Wonder4(UpscaleImageJobConfig):
    """Wonder 4 automatic image enhancement.

    Source (2026-12-21):
    https://developer.topazlabs.com/image-models/upscaling-and-enhancement/generative/wonder-4.md
    """

    app_id: ClassVar[str] = "topaz/wonder-4"
    model_name: ClassVar[str] = "Wonder 4"


class DenoiseMax(ImageJobConfig):
    """Denoise an image at its original resolution.

    Source (2026-12-29):
    https://developer.topazlabs.com/image-models/denoising/denoise-max.md
    """

    app_id: ClassVar[str] = "topaz/denoise-max"
    model_name: ClassVar[str] = "Denoise Max"
    create_endpoint: ClassVar[str] = "image/v1/denoise-gen/async"
    form_parameter_names: ClassVar[tuple[str, ...]] = ("strength",)
    output_width: ClassVar[None] = None
    output_height: ClassVar[None] = None
    crop_to_fill: ClassVar[None] = None

    strength: float = Field(
        default=1.0,
        ge=0.01,
        le=1,
        description="Noise removal strength. Lower values preserve more grain.",
        json_schema_extra={"ui": {"important": True}},
    )


class Standard2(UpscaleImageJobConfig):
    """Standard 2 precision image enhancement.

    Source (2026-12-25):
    https://developer.topazlabs.com/image-models/upscaling-and-enhancement/precision/standard-2.md
    """

    app_id: ClassVar[str] = "topaz/standard-2"
    model_name: ClassVar[str] = "Standard V2"
    create_endpoint: ClassVar[str] = "image/v1/enhance/async"
    estimate_endpoint: ClassVar[str] = "image/v1/estimate"
    form_parameter_names: ClassVar[tuple[str, ...]] = (
        "sharpen",
        "fix_compression",
        "denoise",
        "subject_detection",
        "face_enhancement",
        "face_enhancement_strength",
        "face_enhancement_creativity",
    )

    sharpen: float = Field(default=0.5, ge=0, le=1, json_schema_extra={"ui": {"important": True}})
    fix_compression: float = Field(
        default=0.5, ge=0, le=1, json_schema_extra={"ui": {"important": True}}
    )
    denoise: float = Field(default=0.5, ge=0, le=1, json_schema_extra={"ui": {"important": True}})
    subject_detection: Literal["All", "Foreground", "Background"] = "All"
    face_enhancement: bool = True
    face_enhancement_strength: float = Field(
        default=0.8, ge=0, le=1, description="Has no effect when face_enhancement is false."
    )
    face_enhancement_creativity: float = Field(
        default=0, ge=0, le=1, description="Has no effect when face_enhancement is false."
    )


SourceSize = Annotated[int, Field(ge=1)]
SourceContainer = Literal[
    "3gp",
    "avi",
    "dv",
    "flv",
    "m1v",
    "m2t",
    "m2ts",
    "m2v",
    "m4v",
    "mkv",
    "mov",
    "mp4",
    "mpeg",
    "mpg",
    "mts",
    "mxf",
    "ser",
    "ts",
    "vob",
    "webm",
    "wmv",
]
OutputContainer = Literal["mp4", "mov", "mkv", "avi", "webm"]
VideoEncoder = Literal["AV1", "H264", "H265", "ProRes", "VP9"]

_SUPPORTED_SOURCE_CONTAINERS: set[str] = {
    "3gp",
    "avi",
    "dv",
    "flv",
    "m1v",
    "m2t",
    "m2ts",
    "m2v",
    "m4v",
    "mkv",
    "mov",
    "mp4",
    "mpeg",
    "mpg",
    "mts",
    "mxf",
    "ser",
    "ts",
    "vob",
    "webm",
    "wmv",
}
_ENCODER_PROFILES: dict[str, tuple[str, ...]] = {
    "AV1": ("8-bit", "10-bit"),
    "H264": ("High",),
    "H265": ("Main", "Main10"),
    "ProRes": ("422 Proxy", "422 LT", "422 Std", "422 HQ"),
    "VP9": ("Good", "Best"),
}
_ENCODER_CONTAINERS: dict[str, tuple[OutputContainer, ...]] = {
    "AV1": ("mp4",),
    "H264": ("mp4", "mov", "mkv"),
    "H265": ("mp4", "mov", "mkv"),
    "ProRes": ("mov",),
    "VP9": ("mp4",),
}
_ENCODER_MAX_RESOLUTION: dict[str, tuple[int, int]] = {
    "AV1": (16384, 8704),
    "H264": (4096, 4096),
    "H265": (8192, 8192),
    "ProRes": (16386, 16386),
    "VP9": (8192, 8192),
}
_ENCODER_MAX_BITRATE_KBPS: dict[str, int | None] = {
    "AV1": 800_000,
    "H264": 2_000_000,
    "H265": 2_000_000,
    "ProRes": None,
    "VP9": 2_000_000,
}
_DYNAMIC_COMPRESSION_ENCODERS = {"AV1", "H264", "H265"}
_VIDEO_BITRATE_PATTERN = re.compile(r"([0-9]+)([km])")


class S3Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role_arn: Annotated[str, _ExcludeFromWriteback(("image",))]
    external_id: Annotated[str, _ExcludeFromWriteback(("image",))]
    duration: int | None = Field(default=None, ge=1)

    def to_api_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"roleArn": self.role_arn, "externalId": self.external_id}
        if self.duration is not None:
            payload["duration"] = self.duration
        return payload


class ExternalStorage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: Literal["s3"] = "s3"
    presigned_url: Annotated[str | None, _ExcludeFromWriteback(("record", "image"))] = None
    bucket_name: str | None = None
    key: str | None = None
    aws_credentials: S3Credentials | None = None

    @model_validator(mode="after")
    def validate_access_mode(self) -> ExternalStorage:
        has_presigned_url = self.presigned_url is not None
        role_fields = (self.bucket_name, self.key, self.aws_credentials)
        has_any_role_field = any(value is not None for value in role_fields)
        has_all_role_fields = all(value is not None for value in role_fields)
        if (has_presigned_url and has_any_role_field) or (
            not has_presigned_url and not has_all_role_fields
        ):
            raise FieldRuleError(
                "External storage takes {0} alone, or {1}, {2}, and {3} together. "
                "Write a value in {0} and leave {1}, {2}, and {3} empty, "
                "or write values in {1}, {2}, and {3} and leave {0} empty.",
                "presigned_url",
                "bucket_name",
                "key",
                "aws_credentials",
            )
        return self

    def to_api_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"provider": self.provider}
        if self.presigned_url is not None:
            payload["presignedUrl"] = self.presigned_url
            return payload

        if self.aws_credentials is not None:
            payload["awsCredentials"] = self.aws_credentials.to_api_payload()
        if self.bucket_name is not None:
            payload["bucketName"] = self.bucket_name
        if self.key is not None:
            payload["key"] = self.key
        return payload

    def public_descriptor(self) -> dict[str, Any]:
        descriptor: dict[str, Any] = {
            "kind": "external",
            "provider": self.provider,
            "access_mode": "presigned_url" if self.presigned_url is not None else "assume_role",
        }
        if self.presigned_url is None:
            descriptor["bucket_name"] = self.bucket_name
            descriptor["key"] = self.key
        return descriptor

    def destination_identity(self) -> tuple[str, ...]:
        if self.presigned_url is not None:
            return ("presigned_url", self.presigned_url)
        return ("assume_role", self.provider, self.bucket_name or "", self.key or "")


class VideoJobConfig(TopazModel):
    """Common wrapper and API fields for Topaz Video API jobs."""

    api_family = "video"
    output_modalities = (api_family,)
    poll_interval: ClassVar[float] = 15.0
    poll_timeout: ClassVar[float] = 64800.0

    express: ClassVar[bool] = False
    encoder_profiles: ClassVar[dict[str, tuple[str, ...]]] = _ENCODER_PROFILES
    encoder_containers: ClassVar[dict[str, tuple[OutputContainer, ...]]] = _ENCODER_CONTAINERS
    source_path: str | InputFile = Field(json_schema_extra={"ui": {"media": ["video"]}})
    destination_external: ExternalStorage | None = None
    source_container: SourceContainer | None = None
    source_size: SourceSize | None = None
    duration: float | None = Field(default=None, gt=0)
    frame_count: int | None = Field(default=None, ge=1)
    frame_rate: float | None = Field(default=None, gt=0)
    input_width: int | None = Field(default=None, ge=1)
    input_height: int | None = Field(default=None, ge=1)
    output_width: int = Field(ge=1)
    output_height: int = Field(ge=1)

    output_container: OutputContainer | None = None
    audio_codec: Literal["AAC", "AC3", "PCM"] = "AAC"
    audio_transfer: Literal["Copy", "Convert", "None"] = "Copy"
    audio_bitrate: str | None = None
    output_frame_rate: float | None = Field(
        default=None, gt=0, json_schema_extra={"ui": {"important": True}}
    )
    dynamic_compression_level: Literal["Low", "Mid", "High"] | None = "High"
    video_bitrate: Annotated[str, Field(pattern=r"^[0-9]+[km]$")] | None = Field(
        default=None, json_schema_extra=lambda schema: schema.pop("default", None)
    )
    video_encoder: VideoEncoder | None = None
    video_profile: str | None = None
    codec_id: str | None = None
    crop_to_fit: bool | None = None
    webhook_url: str | None = None

    def external_destination(self) -> str | None:
        external = self.destination_external
        if external is None:
            return None
        external = ExternalStorage.model_validate(external)
        if external.presigned_url is not None:
            url = urlsplit(external.presigned_url)
            host = url.hostname or ""
            if url.port is not None:
                host += f":{url.port}"
            return urlunsplit((url.scheme, host, url.path, "", ""))
        return f"s3://{external.bucket_name}/{external.key}"

    @property
    def source_file(self) -> LocalFile | None:
        if self.source_path is None:
            return None
        return (
            self.source_path if isinstance(self.source_path, InputFile) else Path(self.source_path)
        )

    def _validated_source_file(self) -> LocalFile | None:
        source = self.source_file
        if not isinstance(source, Path):
            return source
        try:
            resolved = resolve_local_path(source, Path.cwd())
        except UnreadableLocalFileError:
            raise FieldRuleError(UNREADABLE_LOCAL_FILE_MESSAGE, "source_path") from None
        if resolved is None:
            raise FieldRuleError(
                "{0} does not resolve to an existing local file. Correct the file path in {0}.",
                "source_path",
            )
        return resolved

    @model_validator(mode="after")
    def autofill_source_metadata(self) -> VideoJobConfig:
        source = self._validated_source_file()
        if source is None:
            raise ValueError("source_path is required")

        if not self._needs_source_metadata_autofill():
            return self

        if isinstance(source, InputFile) and not source.exists():
            raise ValueError(f"{source}: source_path does not exist")

        if self.source_container is None:
            object.__setattr__(self, "source_container", _container_from_path(source))
        if self.source_size is None:
            size = source.stat().st_size
            if size <= 0:
                raise FieldRuleError(
                    "The file in {0} is empty. Use a readable video in {0}.", "source_path"
                )
            object.__setattr__(self, "source_size", size)

        self._fill_capture_metadata(source)
        if self.duration is None:
            if self.frame_count is None:
                raise ValueError(f"{source}: frame_count is required to calculate duration")
            if self.frame_rate is None:
                raise ValueError(f"{source}: frame_rate is required to calculate duration")
            object.__setattr__(self, "duration", self.frame_count / self.frame_rate)

        return self

    def _fill_capture_metadata(self, source: LocalFile | None) -> None:
        required = ("frame_count", "frame_rate", "input_width", "input_height")
        missing = tuple(field for field in required if getattr(self, field) is None)
        if not missing:
            return
        if source is None:
            raise FieldRuleError(
                "This express model requires {all_fields} for an external video. "
                "Fill in the missing metadata, or use source_path.",
                "source_external",
                *missing,
            )
        try:
            metadata = _read_capture_metadata(source, missing)
        except (OSError, ValueError):
            raise FieldRuleError(
                "Could not read video metadata from {0}. Use a readable video with "
                "gevanni[media], or supply {metadata}.",
                "source_path",
                metadata=", ".join(missing),
            ) from None
        for field in missing:
            value = metadata[field]
            object.__setattr__(self, field, value if field == "frame_rate" else int(value))

    def _needs_source_metadata_autofill(self) -> bool:
        return any(
            value is None
            for value in (
                self.source_container,
                self.source_size,
                self.duration,
                self.frame_count,
                self.frame_rate,
                self.input_width,
                self.input_height,
            )
        )

    @model_validator(mode="after")
    def validate_output_settings(self) -> VideoJobConfig:
        encoder = self.video_encoder or "H265"
        allowed_profiles = self.encoder_profiles[encoder]
        if self.video_profile is not None and self.video_profile.casefold() not in {
            profile.casefold() for profile in allowed_profiles
        }:
            raise FieldRuleError(
                '{0} must be one of {allowed} when {1} is "{encoder}", but it is "{profile}". '
                "Choose one of them for {0}, or choose another {1}.",
                "video_profile",
                "video_encoder",
                allowed=", ".join(allowed_profiles),
                encoder=encoder,
                profile=self.video_profile,
            )

        allowed_containers = self.encoder_containers[encoder]
        if self.output_container is not None and self.output_container not in allowed_containers:
            if not allowed_containers:
                raise FieldRuleError(
                    '{0} must be empty when {1} is "{encoder}". Leave {0} empty or change {1}.',
                    "output_container",
                    "video_encoder",
                    encoder=encoder,
                )
            raise FieldRuleError(
                '{0} must be one of {allowed} when {1} is "{encoder}", but it is "{container}". '
                "Choose one of them for {0}, or choose another {1}.",
                "output_container",
                "video_encoder",
                allowed=", ".join(allowed_containers),
                encoder=encoder,
                container=self.output_container,
            )

        bitrate_is_explicit = "video_bitrate" in self.model_fields_set
        compression_is_explicit = "dynamic_compression_level" in self.model_fields_set
        if encoder not in _DYNAMIC_COMPRESSION_ENCODERS and compression_is_explicit:
            raise FieldRuleError(
                '{0} works only when {1} is one of {allowed}, but {1} is "{encoder}". '
                "Leave {0} empty, or choose one of them for {1}.",
                "dynamic_compression_level",
                "video_encoder",
                allowed=", ".join(sorted(_DYNAMIC_COMPRESSION_ENCODERS)),
                encoder=encoder,
            )
        if bitrate_is_explicit and compression_is_explicit:
            raise FieldRuleError.conflict("video_bitrate", "dynamic_compression_level")

        if encoder == "VP9" and self.video_bitrate is None:
            raise FieldRuleError(
                '{0} is required when {1} is "VP9". Write a value in {0}, or choose another {1}.',
                "video_bitrate",
                "video_encoder",
            )
        if self.video_bitrate is not None:
            bitrate_kbps = _parse_video_bitrate_kbps(self.video_bitrate)
            limit_kbps = _ENCODER_MAX_BITRATE_KBPS.get(encoder)
            if limit_kbps is not None and bitrate_kbps > limit_kbps:
                raise FieldRuleError(
                    '{0} must be at most {limit}m when {1} is "{encoder}", but it is '
                    '"{bitrate}". Lower {0}, or choose another {1}.',
                    "video_bitrate",
                    "video_encoder",
                    limit=limit_kbps // 1000,
                    encoder=encoder,
                    bitrate=self.video_bitrate,
                )

        encoder_resolution = _ENCODER_MAX_RESOLUTION.get(encoder)
        if encoder_resolution is not None:
            max_width, max_height = encoder_resolution
            actual_long, actual_short = sorted(
                (self.output_width, self.output_height), reverse=True
            )
            maximum_long, maximum_short = sorted(encoder_resolution, reverse=True)
            if actual_long > maximum_long or actual_short > maximum_short:
                raise FieldRuleError(
                    "{0} and {1} must fit within {maximum} in either orientation when {2} is "
                    '"{encoder}", but they are {actual}. Lower {0} and {1}, or choose another {2}.',
                    "output_width",
                    "output_height",
                    "video_encoder",
                    maximum=f"{max_width}x{max_height}",
                    encoder=encoder,
                    actual=f"{self.output_width}x{self.output_height}",
                )

        if self.audio_bitrate is not None and self.audio_transfer == "None":
            raise FieldRuleError(
                '{0} requires {1} "Copy" or "Convert", but {1} is "None". '
                'Set {1} to "Copy" or "Convert", or leave {0} empty.',
                "audio_bitrate",
                "audio_transfer",
            )
        return self

    def _source_payload(self) -> dict[str, Any]:
        return {
            "container": self.source_container,
            "size": self.source_size,
            "duration": self.duration,
            "frameCount": self.frame_count,
            "frameRate": self.frame_rate,
            "resolution": {"width": self.input_width, "height": self.input_height},
        }

    def _output_payload(self, *, include_source_frame_rate: bool = True) -> dict[str, Any]:
        encoder = self.video_encoder or "H265"
        payload: dict[str, Any] = {
            "resolution": {"width": self.output_width, "height": self.output_height},
        }
        if self.output_frame_rate is not None:
            payload["frameRate"] = self.output_frame_rate
        elif include_source_frame_rate:
            payload["frameRate"] = self.frame_rate
        payload.update(
            audioCodec=self.audio_codec,
            audioTransfer=self.audio_transfer,
        )
        optional_map = {
            "container": self._effective_output_container(),
            "audioBitrate": self.audio_bitrate,
            "videoBitrate": self.video_bitrate,
            "videoEncoder": self.video_encoder,
            "videoProfile": self.video_profile,
            "codecId": self.codec_id,
            "cropToFit": self.crop_to_fit,
        }
        payload.update({key: value for key, value in optional_map.items() if value is not None})
        if (
            encoder in _DYNAMIC_COMPRESSION_ENCODERS
            and "video_bitrate" not in self.model_fields_set
            and self.dynamic_compression_level is not None
        ):
            payload["dynamicCompressionLevel"] = self.dynamic_compression_level
        return payload

    def _with_destination(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self.destination_external is not None:
            payload["destination"] = {"external": self.destination_external.to_api_payload()}
        return payload

    def _effective_output_container(self) -> OutputContainer | None:
        if self.output_container is not None:
            return self.output_container
        if self.video_encoder == "ProRes":
            return "mov"
        return "mp4"


ExpressSourcePath = Annotated[
    str | InputFile | None, Field(json_schema_extra={"ui": {"important": True, "media": ["video"]}})
]
ExpressSourceContainer = Annotated[
    SourceContainer | None, Field(json_schema_extra={"ui": {"important": True}})
]


class ExpressVideoJobConfig(VideoJobConfig):
    """Express submission accepts a local upload or an external source without decoding it."""

    express: ClassVar[bool] = True
    _source_fields: ClassVar = ("source_path", "source_external")
    _input_choices = (("at_least_one_of", _source_fields),)

    source_path: ExpressSourcePath = None
    source_external: ExternalStorage | None = Field(
        default=None, json_schema_extra={"ui": {"important": True}}
    )
    source_container: ExpressSourceContainer = None

    @model_validator(mode="after")
    def autofill_source_metadata(self) -> ExpressVideoJobConfig:
        if self.source_external is not None:
            url = self.source_external.presigned_url
            if url is not None and not is_http_url(url):
                raise FieldRuleError(
                    "{0} must be an HTTP or HTTPS URL. Write a valid URL in {0}.",
                    ("source_external", "presigned_url"),
                )
            if self.source_container is None:
                raise FieldRuleError(
                    "{0} is required when {1} is set. Write a value in {0}, or leave {1} empty.",
                    "source_container",
                    "source_external",
                )
            return self
        source = self._validated_source_file()
        if source is None:
            raise FieldRuleError.one_of(*self._source_fields)
        if isinstance(source, InputFile) and not source.exists():
            raise ValueError(f"{source}: source_path does not exist")
        if self.source_container is None:
            object.__setattr__(self, "source_container", _container_from_path(source))
        return self

    def to_create_express_request_payload(self) -> dict[str, Any]:
        payload = self.to_create_request_payload()
        source: dict[str, Any] = {"container": self.source_container}
        if self.source_external is not None:
            source["external"] = self.source_external.to_api_payload()
        payload["source"] = source
        payload["output"] = self._output_payload(include_source_frame_rate=False)
        for filter_payload in payload["filters"]:
            filter_payload.pop("input_width", None)
            filter_payload.pop("input_height", None)
        return payload


class ExpressVideoWithMetadata(ExpressVideoJobConfig):
    """Express submission whose filter needs the source frame count, rate and dimensions."""

    @model_validator(mode="after")
    def autofill_source_metadata(self) -> Self:
        super().autofill_source_metadata()
        self._fill_capture_metadata(None if self.source_external is not None else self.source_file)
        return self

    def to_create_express_request_payload(self) -> dict[str, Any]:
        payload = super().to_create_express_request_payload()
        payload["source"].update(
            frameCount=self.frame_count,
            frameRate=self.frame_rate,
            resolution={"width": self.input_width, "height": self.input_height},
        )
        return payload


def _container_from_path(source: LocalFile) -> SourceContainer:
    container = source.suffix.removeprefix(".").lower()
    if container not in _SUPPORTED_SOURCE_CONTAINERS:
        raise FieldRuleError(
            "Cannot infer the video container from the file extension in {0}. "
            "Set source_container to the input video's container.",
            "source_path",
        )
    return cast(SourceContainer, container)


def _parse_video_bitrate_kbps(value: object) -> int:
    match = _VIDEO_BITRATE_PATTERN.fullmatch(value) if isinstance(value, str) else None
    if match is None:
        raise ValueError(
            "video_bitrate must use an integer followed by k or m; "
            "allowed formats: <integer>k, <integer>m"
        )
    amount = int(match.group(1))
    return amount * 1000 if match.group(2) == "m" else amount


def _read_capture_metadata(source: LocalFile, required_fields: tuple[str, ...]) -> dict[str, float]:
    cv2 = _opencv()
    with materialize(source) as path:
        return _capture_metadata(cv2, path, required_fields)


def _capture_metadata(cv2, source, required_fields):
    capture = cv2.VideoCapture(str(source))
    try:
        if not capture.isOpened():
            raise ValueError(f"{source}: could not open video source")

        metadata = {
            "frame_count": capture.get(cv2.CAP_PROP_FRAME_COUNT),
            "frame_rate": capture.get(cv2.CAP_PROP_FPS),
            "input_width": capture.get(cv2.CAP_PROP_FRAME_WIDTH),
            "input_height": capture.get(cv2.CAP_PROP_FRAME_HEIGHT),
        }
    finally:
        capture.release()

    for field in required_fields:
        if metadata[field] <= 0:
            raise ValueError(f"{source}: {field} has invalid cv2 value {metadata[field]!r}")
    return metadata


class Proteus(VideoJobConfig):
    """Proteus general-purpose video enhancement config.

    Raw source: developer.topazlabs.com/video-models/proteus/proteus.md
    """

    app_id: ClassVar[str] = "topaz/proteus"
    model_code: ClassVar[str] = "prob-4"

    video_type: Literal["Progressive", "Interlaced", "ProgressiveInterlaced"] | None = None
    auto: Literal["Auto", "Manual", "Relative"] | None = Field(
        default=None, json_schema_extra={"ui": {"important": True}}
    )
    field_order: Literal["TopFirst", "BottomFirst", "Auto"] | None = None
    focus_fix_level: Literal["None", "Normal", "Strong"] | None = None
    grain_type: Literal["silver_rich", "gaussian", "grey"] | None = None
    compression: float | None = Field(
        default=None, ge=-1, le=1, json_schema_extra={"ui": {"important": True}}
    )
    details: float | None = Field(
        default=None, ge=-1, le=1, json_schema_extra={"ui": {"important": True}}
    )
    noise: float | None = Field(
        default=None, ge=-1, le=1, json_schema_extra={"ui": {"important": True}}
    )
    halo: float | None = Field(default=None, ge=-1, le=1)
    preblur: float | None = Field(default=None, ge=-1, le=1)
    blur: float | None = Field(default=None, ge=-1, le=1)
    prenoise: float | None = Field(default=None, ge=0, le=0.1)
    grain: float | None = Field(default=None, ge=0, le=0.1)
    grain_sigma: float | None = Field(default=None, ge=0, le=1)
    recover_original_detail_value: float | None = Field(default=None, ge=0, le=1)
    grain_size: float | None = Field(default=None, ge=0, le=5)

    def to_create_request_payload(self) -> dict[str, Any]:
        filter_payload: dict[str, Any] = {"model": self.model_code}
        for name in (
            "video_type",
            "auto",
            "field_order",
            "focus_fix_level",
            "grain_type",
            "compression",
            "details",
            "noise",
            "halo",
            "preblur",
            "blur",
            "prenoise",
            "grain",
            "grain_sigma",
            "recover_original_detail_value",
            "grain_size",
        ):
            value = getattr(self, name)
            if value is not None:
                filter_payload[name] = value

        payload: dict[str, Any] = {
            "source": self._source_payload(),
            "filters": [filter_payload],
            "output": self._output_payload(),
        }
        if self.webhook_url is not None:
            payload["notifications"] = {"webhookUrl": self.webhook_url}
        return self._with_destination(payload)


def _opencv():
    try:
        import cv2
    except ModuleNotFoundError:
        raise ValueError("Install gevanni[media] to read local media metadata") from None
    return cv2


# Model parameters and mappings migrated from topazx d1ef1fe.


class BloomCommon(ImageJobConfig):
    """Shared Bloom generative image enhancement parameters."""

    model_name: ClassVar[str]
    seed_field = "seed"
    form_parameter_names: ClassVar[tuple[str, ...]] = (
        "face_enhancement",
        "face_enhancement_strength",
        "face_enhancement_creativity",
        "subject_detection",
        "prompt",
        "autoprompt",
        "creativity",
        "texture",
        "sharpen",
        "denoise",
        "detail",
        "detail_strength",
        "seed",
    )

    face_enhancement: bool = False
    face_enhancement_strength: float | None = Field(default=None, ge=0, le=1)
    face_enhancement_creativity: float | None = Field(default=None, ge=0, le=1)
    subject_detection: Literal["foreground", "background", "all"] | None = None
    prompt: str = Field(
        default="",
        max_length=1024,
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    autoprompt: bool = False
    creativity: int
    texture: int | None = Field(default=None, ge=1, le=5)
    sharpen: float | None = Field(default=None, ge=0, le=1)
    denoise: float | None = Field(default=None, ge=0, le=1)
    detail: bool = False
    detail_strength: float | None = Field(default=None, ge=0, le=10)

    seed: int = Field(default_factory=lambda: None, ge=1, le=2000)

    @model_validator(mode="after")
    def validate_dependent_fields(self) -> BloomCommon:
        if self.face_enhancement and (
            self.face_enhancement_strength is None or self.face_enhancement_creativity is None
        ):
            raise FieldRuleError(
                "{1} and {2} are required when {0} is true. "
                "Write values in {1} and {2}, or set {0} to false.",
                "face_enhancement",
                "face_enhancement_strength",
                "face_enhancement_creativity",
            )
        if self.detail and self.detail_strength is None:
            raise FieldRuleError(
                "{1} is required when {0} is true. Write a value in {1}, or set {0} to false.",
                "detail",
                "detail_strength",
            )
        return self

    def to_form_fields(self) -> dict[str, str]:
        fields = self._base_form_fields()
        for name in self.form_parameter_names:
            value: Any = getattr(self, name)
            if value is not None:
                fields[name] = self._stringify(value)
        return fields


class BloomCreative(BloomCommon):
    """Bloom Creative image enhancement config.

    Raw source: developer.topazlabs.com/image-models/bloom/bloom-creative.md
    """

    app_id: ClassVar[str] = "topaz/bloom-creative"
    model_name: ClassVar[str] = "Bloom"
    form_parameter_names: ClassVar[tuple[str, ...]] = BloomCommon.form_parameter_names + (
        "face_preservation",
        "color_preservation",
        "creativity_boost",
        "grain",
        "grain_model",
        "grain_strength",
        "grain_density",
        "grain_size",
        "mask_uri",
    )

    creativity: int = Field(default=3, ge=1, le=9, json_schema_extra={"ui": {"important": True}})
    face_preservation: bool = True
    color_preservation: bool = True
    creativity_boost: bool = False
    grain: bool = False
    grain_model: Literal["silver rich", "gaussian", "grey"] | None = None
    grain_strength: float | None = Field(default=None, ge=0, le=1)
    grain_density: float | None = Field(default=None, ge=0, le=1)
    grain_size: float | None = Field(default=None, ge=1, le=5)
    mask_uri: str | None = None

    @model_validator(mode="after")
    def validate_bloom_creative_dependent_fields(self) -> BloomCreative:
        if self.grain and (
            self.grain_model is None
            or self.grain_strength is None
            or self.grain_density is None
            or self.grain_size is None
        ):
            raise FieldRuleError(
                "{1}, {2}, {3}, and {4} are required when {0} is true. "
                "Write values in {1}, {2}, {3}, and {4}, or set {0} to false.",
                "grain",
                "grain_model",
                "grain_strength",
                "grain_density",
                "grain_size",
            )
        return self


class BloomRealism(BloomCommon):
    """Bloom Realism image enhancement config.

    Raw source: developer.topazlabs.com/image-models/bloom/bloom-realism.md
    """

    app_id: ClassVar[str] = "topaz/bloom-realism"
    model_name: ClassVar[str] = "Bloom Realism"
    creativity: int = Field(default=2, ge=1, le=4, json_schema_extra={"ui": {"important": True}})


class Astra2(VideoJobConfig):
    """Astra 2 creative video enhancement config.

    Raw source: developer.topazlabs.com/video-models/astra/astra-2.md
    """

    app_id: ClassVar[str] = "topaz/astra-2"
    model_code: ClassVar[str] = "ast-2"

    input_frame_count: int | None = Field(default=None, ge=1)
    input_frame_rate: float | None = Field(default=None, gt=0)
    video_bit_depth: int | None = Field(default=None, ge=1)
    video_codec: Literal["ffv1", "prores", "vp9"] | None = None
    astra_video_profile: Literal["420", "422", "444"] | None = None
    watermark: bool | None = None
    creativity: float | None = Field(
        default=None, ge=0, le=1, json_schema_extra={"ui": {"important": True}}
    )
    realism: float | None = Field(
        default=None, ge=0, le=1, json_schema_extra={"ui": {"important": True}}
    )
    sharp: float | None = Field(
        default=None, ge=0, le=1, json_schema_extra={"ui": {"important": True}}
    )
    prompt: str | None = Field(
        default=None, json_schema_extra={"ui": {"important": True, "field": "textarea"}}
    )

    def to_create_request_payload(self) -> dict[str, Any]:
        filter_payload: dict[str, Any] = {"model": self.model_code}
        for name in (
            "input_frame_count",
            "input_frame_rate",
            "input_height",
            "input_width",
            "output_height",
            "output_width",
            "video_bit_depth",
            "video_codec",
            "astra_video_profile",
            "watermark",
            "creativity",
            "realism",
            "sharp",
            "prompt",
        ):
            value = getattr(self, name)
            if value is None:
                continue
            api_name = "video_profile" if name == "astra_video_profile" else name
            filter_payload[api_name] = value

        payload: dict[str, Any] = {
            "source": self._source_payload(),
            "filters": [filter_payload],
            "output": self._output_payload(),
        }
        if self.webhook_url is not None:
            payload["notifications"] = {"webhookUrl": self.webhook_url}
        return self._with_destination(payload)


class SingleFilterVideoJobConfig(VideoJobConfig):
    """Video API mapping for a job that selects one fixed filter."""

    model_code: ClassVar[str]
    filter_parameter_names: ClassVar[tuple[str, ...]] = ()

    def _filter_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"model": self.model_code}
        for name in self.filter_parameter_names:
            value = getattr(self, name)
            if value is not None:
                payload[name] = value
        return payload

    def to_create_request_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "source": self._source_payload(),
            "filters": [self._filter_payload()],
            "output": self._output_payload(),
        }
        if self.webhook_url is not None:
            payload["notifications"] = {"webhookUrl": self.webhook_url}
        return self._with_destination(payload)


class StarlightCommon(SingleFilterVideoJobConfig):
    """Shared Starlight generative video enhancement parameters."""

    filter_parameter_names: ClassVar[tuple[str, ...]] = (
        "start_idx",
        "end_idx",
        "upscaling_factor",
        "ffmpeg_encoding",
        "ffmpeg_preproc_filters",
    )

    start_idx: int | None = Field(default=None, ge=0)
    end_idx: float | None = Field(default=None, ge=0)
    upscaling_factor: float | None = Field(
        default=None, gt=0, json_schema_extra={"ui": {"important": True}}
    )
    ffmpeg_encoding: str | None = None
    ffmpeg_preproc_filters: str | None = None


class StarlightPrecise25(StarlightCommon):
    """Starlight Precise 2.5 video enhancement config.

    Raw source: developer.topazlabs.com/video-models/starlight/starlight-precise-2.5.md
    """

    app_id: ClassVar[str] = "topaz/starlight-precise-2.5"
    model_code: ClassVar[str] = "slp-2.5"

    input_frame_count: int | None = Field(default=None, ge=1, le=9000)
    input_frame_rate: float | None = Field(default=None, gt=0)
    video_bit_depth: int | None = Field(default=None, ge=1)
    precise_video_profile: str | None = None
    video_codec: str | None = None

    def to_create_request_payload(self) -> dict[str, Any]:
        filter_payload = self._filter_payload()
        for name in (
            "input_frame_count",
            "input_frame_rate",
            "input_height",
            "input_width",
            "output_height",
            "output_width",
            "video_bit_depth",
            "precise_video_profile",
            "video_codec",
        ):
            value = getattr(self, name)
            if value is None:
                continue
            api_name = "video_profile" if name == "precise_video_profile" else name
            filter_payload[api_name] = value

        payload: dict[str, Any] = {
            "source": self._source_payload(),
            "filters": [filter_payload],
            "output": self._output_payload(),
        }
        if self.webhook_url is not None:
            payload["notifications"] = {"webhookUrl": self.webhook_url}
        return self._with_destination(payload)


class StarlightPrecise26(StarlightPrecise25):
    """Starlight Precise 2.6 video enhancement config.

    Raw source: developer.topazlabs.com/video-models/starlight/starlight-precise-2.6.md
    """

    app_id: ClassVar[str] = "topaz/starlight-precise-2.6"
    model_code: ClassVar[str] = "slp-2.6"

    sharpness: float | None = Field(
        default=None, ge=1, le=5, json_schema_extra={"ui": {"important": True}}
    )

    def to_create_request_payload(self) -> dict[str, Any]:
        payload = super().to_create_request_payload()
        if self.sharpness is not None:
            payload["filters"][0]["sharpness"] = self.sharpness
        return payload


class SourceFrameRateVideo(SingleFilterVideoJobConfig):
    """Enhancement filters that preserve the input frame rate on both video endpoints."""

    codec_id: ClassVar[None] = None
    encoder_profiles: ClassVar[dict[str, tuple[str, ...]]] = {
        **_ENCODER_PROFILES,
        "ProRes": (*_ENCODER_PROFILES["ProRes"], "422"),
    }
    source_size: SourceSize | None = Field(default=None, lt=100_000_000_000)
    output_container: Literal["mp4", "mov", "mkv"] | None = None
    video_encoder: VideoEncoder | None = "H265"

    @model_validator(mode="after")
    def validate_output_frame_rate(self) -> Self:
        if self.output_frame_rate is not None and self.output_frame_rate != self.frame_rate:
            raise FieldRuleError(
                "This model keeps the source frame rate. Leave {0} empty or set it "
                "to match {1} ({rate} fps).",
                "output_frame_rate",
                "frame_rate",
                rate=self.frame_rate,
            )
        return self


class Starlight27(SourceFrameRateVideo):
    """Starlight 2.7 video enhancement.

    Source (2026-12-21):
    https://developer.topazlabs.com/video-models/upscaling-and-enhancement/generative/starlight-2.7.md
    """

    app_id: ClassVar[str] = "topaz/starlight-2.7"
    model_code: ClassVar[str] = "sl-2.7"
    filter_parameter_names: ClassVar[tuple[str, ...]] = ("sharpness",)
    encoder_profiles: ClassVar[dict[str, tuple[str, ...]]] = {
        **SourceFrameRateVideo.encoder_profiles,
        "AV1": ("8-bit",),
    }
    output_width: int = Field(ge=1, le=4096)
    output_height: int = Field(ge=1, le=4096)
    output_frame_rate: float | None = Field(
        default=None, gt=0, description="Starlight 2.7 keeps the source frame rate."
    )
    crop_to_fit: Literal[False] | None = None
    sharpness: int = Field(
        default=5,
        ge=1,
        le=5,
        description="Sharpening strength from 1 (softest) to 5 (sharpest).",
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_audio_conversion(self) -> Self:
        if self.audio_codec == "AC3" and self.audio_transfer == "Convert":
            raise FieldRuleError(
                '{0} cannot be "AC3" when {1} is "Convert" for Starlight 2.7. '
                'Set {0} to "AAC" or change {1}.',
                "audio_codec",
                "audio_transfer",
            )
        return self


class StarlightFast2(StarlightCommon):
    """Starlight Fast 2 video enhancement config.

    Raw source: developer.topazlabs.com/video-models/starlight/starlight-fast-2.md
    """

    app_id: ClassVar[str] = "topaz/starlight-fast-2"
    model_code: ClassVar[str] = "slf-2"
    filter_parameter_names: ClassVar[tuple[str, ...]] = (
        "input_frame_count",
        "start_idx",
        "end_idx",
        "upscaling_factor",
        "low_sharpness",
        "keep_original",
        "ffmpeg_encoding",
        "wm_path",
        "ffmpeg_preproc_filters",
    )

    input_frame_count: int | None = Field(default=None, ge=1, le=9000)
    start_idx: int = Field(default=0, ge=0)
    end_idx: float = Field(default=1000000.0, ge=0)
    upscaling_factor: float = Field(
        default=1.0, gt=0, json_schema_extra={"ui": {"important": True}}
    )
    low_sharpness: bool = False
    keep_original: bool = False
    ffmpeg_preproc_filters: str = ""
    wm_path: str | None = None


class StarlightFast3(SourceFrameRateVideo):
    """Starlight Fast 3 video enhancement.

    Source (2026-12-21):
    https://developer.topazlabs.com/video-models/upscaling-and-enhancement/generative/starlight-fast-3.md
    """

    app_id: ClassVar[str] = "topaz/starlight-fast-3"
    model_code: ClassVar[str] = "slf-3"


class StarlightMini(StarlightCommon):
    """Starlight Mini video enhancement config.

    Raw source: developer.topazlabs.com/video-models/starlight/starlight-mini.md
    """

    app_id: ClassVar[str] = "topaz/starlight-mini"
    model_code: ClassVar[str] = "slm-1"

    start_idx: int = Field(default=0, ge=0)
    # The Topaz docs describe the API default as infinity. Omitting it lets the
    # API apply that default without serializing a non-finite JSON number.
    end_idx: float | None = Field(default=None, ge=0)
    upscaling_factor: float = Field(
        default=1.0, gt=0, json_schema_extra={"ui": {"important": True}}
    )
    ffmpeg_preproc_filters: str = ""


class _HyperionVideo(SourceFrameRateVideo):
    """Hyperion filters preserve source dimensions and emit EXR without a video container."""

    model_label: ClassVar[str]
    encoder_profiles: ClassVar[dict[str, tuple[str, ...]]] = {
        "H265": ("Main10",),
        "ProRes": (*SourceFrameRateVideo.encoder_profiles["ProRes"], "4444 XQ"),
        "EXR": ("Rec2020",),
    }
    encoder_containers: ClassVar[dict[str, tuple[OutputContainer, ...]]] = {
        "H265": _ENCODER_CONTAINERS["H265"],
        "ProRes": _ENCODER_CONTAINERS["ProRes"],
        "EXR": (),
    }

    @model_validator(mode="after")
    def validate_output_dimensions(self) -> Self:
        fields = []
        if self.output_width != self.input_width:
            fields.extend(("output_width", "input_width"))
        if self.output_height != self.input_height:
            fields.extend(("output_height", "input_height"))
        if fields:
            raise FieldRuleError(
                "{model} keeps the source resolution, but {all_fields} disagree. "
                "Set the output dimensions to the input size ({width}x{height}).",
                *fields,
                model=self.model_label,
                width=self.input_width,
                height=self.input_height,
            )
        return self

    def _effective_output_container(self) -> OutputContainer | None:
        if self.video_encoder == "EXR":
            return None
        return super()._effective_output_container()


class Hyperion3Hdr(_HyperionVideo):
    """Hyperion 3 SDR to HDR conversion.

    Source (2026-12-21):
    https://developer.topazlabs.com/video-models/other-utilities/hyperion-3-hdr-sdr-to-hdr.md
    """

    app_id: ClassVar[str] = "topaz/hyperion-3-hdr"
    model_label: ClassVar[str] = "Hyperion 3 HDR"
    model_code: ClassVar[str] = "hyp-3"
    video_encoder: Literal["H265", "ProRes", "EXR"] | None = Field(
        default="H265", json_schema_extra={"ui": {"important": True}}
    )
    output_frame_rate: float | None = Field(
        default=None, gt=0, description="Hyperion 3 HDR keeps the source frame rate."
    )


class Hyperion3BitDepth(_HyperionVideo):
    """Convert SDR video to a higher bit depth at the source resolution and frame rate.

    Source (2026-12-29):
    https://developer.topazlabs.com/video-models/other-utilities/hyperion-3-bit-depth.md
    """

    app_id: ClassVar[str] = "topaz/hyperion-3-bit-depth"
    model_label: ClassVar[str] = "Hyperion 3 Bit-Depth"
    model_code: ClassVar[str] = "hbd-1"
    encoder_profiles: ClassVar[dict[str, tuple[str, ...]]] = {
        **_ENCODER_PROFILES,
        **_HyperionVideo.encoder_profiles,
        "EXR": ("ACEScg", *_HyperionVideo.encoder_profiles["EXR"]),
    }
    encoder_containers: ClassVar[dict[str, tuple[OutputContainer, ...]]] = {
        **_ENCODER_CONTAINERS,
        **_HyperionVideo.encoder_containers,
    }
    filter_parameter_names: ClassVar[tuple[str, ...]] = (
        "quant_strength",
        "noise_strength",
        "compression_strength",
        "max_value_increase",
        "min_value_decrease",
    )

    video_encoder: Literal["AV1", "H264", "H265", "ProRes", "VP9", "EXR"] | None = Field(
        default="H265",
        description=(
            "Use H.265, ProRes, or EXR for higher bit depth. "
            "H.264, AV1, and VP9 output 8-bit video."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    dynamic_compression_level: Literal["Low", "Mid", "High"] | None = Field(
        default="High",
        description="Defaults to High with H.264, H.265, or AV1 when no video bitrate is set.",
        json_schema_extra=lambda schema: schema.pop("default", None),
    )
    output_frame_rate: float | None = Field(
        default=None, gt=0, description="Hyperion 3 Bit-Depth keeps the source frame rate."
    )
    quant_strength: float = Field(
        default=0.5,
        ge=0,
        le=1,
        description="Banding reduction.",
        json_schema_extra={"ui": {"important": True}},
    )
    noise_strength: float = Field(default=0, ge=0, le=1, description="Noise and grain removal.")
    compression_strength: float = Field(default=0.5, ge=0, le=1, description="Artifact removal.")
    max_value_increase: float = Field(default=0, ge=0, le=1, description="Highlight expansion.")
    min_value_decrease: float = Field(default=0, ge=0, le=1, description="Shadow expansion.")


class ProteusExpress(ExpressVideoJobConfig, Proteus):
    """Proteus on the video/express endpoint."""

    app_id: ClassVar[str] = "topaz/proteus/express"


class Astra2Express(ExpressVideoJobConfig, Astra2):
    """Astra 2 on the video/express endpoint."""

    app_id: ClassVar[str] = "topaz/astra-2/express"


class StarlightPrecise25Express(ExpressVideoJobConfig, StarlightPrecise25):
    """Starlight Precise 2.5 on the video/express endpoint."""

    app_id: ClassVar[str] = "topaz/starlight-precise-2.5/express"


class StarlightPrecise26Express(ExpressVideoJobConfig, StarlightPrecise26):
    """Starlight Precise 2.6 on the video/express endpoint."""

    app_id: ClassVar[str] = "topaz/starlight-precise-2.6/express"


class StarlightFast2Express(ExpressVideoJobConfig, StarlightFast2):
    """Starlight Fast 2 on the video/express endpoint."""

    app_id: ClassVar[str] = "topaz/starlight-fast-2/express"


class Starlight27Express(Starlight27, ExpressVideoWithMetadata):
    """Starlight 2.7 on the video/express endpoint."""

    app_id: ClassVar[str] = "topaz/starlight-2.7/express"
    source_path: ExpressSourcePath = None
    source_container: ExpressSourceContainer = None
    source_size: SourceSize | None = None
    audio_transfer: Literal["Copy", "Convert", "None"] = "None"


class StarlightFast3Express(StarlightFast3, ExpressVideoWithMetadata):
    """Starlight Fast 3 on the video/express endpoint."""

    app_id: ClassVar[str] = "topaz/starlight-fast-3/express"
    source_path: ExpressSourcePath = None
    source_container: ExpressSourceContainer = None
    source_size: SourceSize | None = None
    audio_transfer: Literal["Copy", "Convert", "None"] = "None"


class StarlightMiniExpress(ExpressVideoJobConfig, StarlightMini):
    """Starlight Mini on the video/express endpoint."""

    app_id: ClassVar[str] = "topaz/starlight-mini/express"


class Hyperion3HdrExpress(Hyperion3Hdr, ExpressVideoWithMetadata):
    """Hyperion 3 HDR on the video/express endpoint."""

    app_id: ClassVar[str] = "topaz/hyperion-3-hdr/express"
    source_path: ExpressSourcePath = None
    source_container: ExpressSourceContainer = None
    source_size: SourceSize | None = None
    audio_transfer: Literal["Copy", "Convert", "None"] = "None"


class Hyperion3BitDepthExpress(Hyperion3BitDepth, ExpressVideoWithMetadata):
    """Hyperion 3 Bit-Depth on the video/express endpoint."""

    app_id: ClassVar[str] = "topaz/hyperion-3-bit-depth/express"
    _input_choices = ()
    source_path: ExpressSourcePath = None
    source_container: ExpressSourceContainer = None
    source_size: SourceSize | None = None
    audio_transfer: Literal["Copy", "Convert", "None"] = "None"
