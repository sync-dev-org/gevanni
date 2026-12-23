"""Vidu parameters migrated from falx model definitions (00425e8)."""

from __future__ import annotations

from typing import ClassVar, Literal, Self

from pydantic import Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.providers._fal_models import FalModel

ViduQ3AspectRatio = Literal["16:9", "9:16", "4:3", "3:4", "1:1"]


ViduQ3Resolution = Literal["360p", "540p", "720p", "1080p"]


VIDU_Q3_ASPECT_RATIO_DESCRIPTION = (
    "The aspect ratio of the output video. Allowed values: '16:9', '9:16', '4:3', "
    "'3:4', '1:1' (string)."
)


VIDU_Q3_DURATION_DESCRIPTION = (
    "Duration of the video in seconds. Allowed values: integers from 1 to 16."
)


VIDU_Q3_RESOLUTION_DESCRIPTION = (
    "Output video resolution. Allowed values: '360p', '540p', '720p', '1080p' (string)."
)


class ViduQ3ImageToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "fal-ai/vidu/q3/image-to-video"
    prompt: str = Field(
        default="",
        max_length=2000,
        description="Text prompt for video generation, max 2000 characters.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    image_url: str = Field(
        ...,
        description="URL or base64 image to use as the starting frame.",
    )
    end_image_url: str | None = Field(
        default=None,
        description=(
            "URL of the image to use as the ending frame. When provided, generates "
            "a transition video between start and end frames."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    duration: int = Field(
        default=5,
        ge=1,
        le=16,
        description=VIDU_Q3_DURATION_DESCRIPTION,
    )
    seed: int | None = Field(
        default=None,
        description="Random seed for reproducibility. If None, a random seed is chosen.",
    )
    resolution: ViduQ3Resolution = Field(
        default="720p",
        description=(
            f"{VIDU_Q3_RESOLUTION_DESCRIPTION} 360p is not available when "
            "end_image_url is provided."
        ),
    )
    audio: bool = Field(
        default=True,
        description=(
            "Whether to use direct audio-video generation. When true, outputs video "
            "with sound, including dialogue and sound effects."
        ),
    )
    enable_safety_checker: bool | None = Field(
        default=True,
        description="Enable safety checks; disabling requires authorization.",
    )

    @model_validator(mode="after")
    def validate_transition_resolution(self) -> Self:
        if self.end_image_url is not None and self.resolution == "360p":
            raise FieldRuleError(
                '{0} "360p" is not available when {1} is set. '
                "Choose a higher {0}, or leave {1} empty.",
                "resolution",
                "end_image_url",
            )
        return self


class ViduQ3ImageToVideoTurboConfig(ViduQ3ImageToVideoConfig):
    app_id: ClassVar[str] = "fal-ai/vidu/q3/image-to-video/turbo"
    enable_safety_checker: bool | None = Field(
        default=True,
        description="Enable safety checks; disabling requires authorization.",
    )


class ViduQ3ReferenceToVideoBase(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = "seed"

    prompt: str = Field(
        ...,
        max_length=2000,
        description="Text prompt for video generation, max 2000 characters.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    reference_image_urls: list[str] = Field(
        ...,
        min_length=1,
        max_length=4,
        description="URLs of 1 to 4 reference images used to keep subjects or scenes consistent.",
    )
    duration: int = Field(
        default=5,
        ge=1,
        le=16,
        description=VIDU_Q3_DURATION_DESCRIPTION,
    )
    seed: int | None = Field(
        default=None,
        description="Random seed for reproducibility. If None, a random seed is chosen.",
    )
    aspect_ratio: ViduQ3AspectRatio = Field(
        default="16:9",
        description=VIDU_Q3_ASPECT_RATIO_DESCRIPTION,
    )
    resolution: ViduQ3Resolution = Field(
        default="720p",
        description=VIDU_Q3_RESOLUTION_DESCRIPTION,
    )
    audio: bool = Field(
        default=True,
        description=(
            "Whether to use direct audio-video generation. When true, outputs video with sound."
        ),
    )
    enable_safety_checker: bool | None = Field(
        default=True,
        description="Enable safety checks; disabling requires authorization.",
    )


class ViduQ3ReferenceToVideoConfig(ViduQ3ReferenceToVideoBase):
    app_id: ClassVar[str] = "fal-ai/vidu/q3/reference-to-video"


class ViduQ3ReferenceToVideoMixConfig(ViduQ3ReferenceToVideoBase):
    app_id: ClassVar[str] = "fal-ai/vidu/q3/reference-to-video/mix"


class ViduQ3TextToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "fal-ai/vidu/q3/text-to-video"
    prompt: str = Field(
        ...,
        max_length=2000,
        description="Text prompt for video generation, max 2000 characters.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    duration: int = Field(
        default=5,
        ge=1,
        le=16,
        description=VIDU_Q3_DURATION_DESCRIPTION,
    )
    seed: int | None = Field(
        default=None,
        description="Random seed for reproducibility. If None, a random seed is chosen.",
    )
    aspect_ratio: ViduQ3AspectRatio = Field(
        default="16:9",
        description=VIDU_Q3_ASPECT_RATIO_DESCRIPTION,
    )
    resolution: ViduQ3Resolution = Field(
        default="720p",
        description=VIDU_Q3_RESOLUTION_DESCRIPTION,
    )
    audio: bool = Field(
        default=True,
        description=(
            "Whether to use direct audio-video generation. When true, outputs video with sound."
        ),
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )


class ViduQ3TextToVideoTurboConfig(ViduQ3TextToVideoConfig):
    app_id: ClassVar[str] = "fal-ai/vidu/q3/text-to-video/turbo"
    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )


class ViduQ4BaseConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = "seed"

    duration: int = Field(
        default=5,
        ge=3,
        le=16,
        description="Duration of the video in seconds (3-16)",
    )
    seed: int | None = Field(
        default=None,
        description="Random seed for reproducibility. If None, a random seed is chosen.",
    )
    resolution: Literal["540p", "720p", "1080p", "2K", "4K"] = Field(
        default="720p",
        description="Output video resolution",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )


class ViduQ4ImageToVideoConfig(ViduQ4BaseConfig):
    app_id: ClassVar[str] = "fal-ai/vidu/q4/image-to-video"
    prompt: str = Field(
        default="",
        max_length=5000,
        description="Text prompt for video generation, max 5000 characters",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    image_url: str = Field(
        ...,
        description=(
            "URL or base64 data URI of the image to use as the first frame. "
            "Supports png, jpeg, jpg and webp up to 50 MB."
        ),
    )


class ViduQ4ReferenceToVideoConfig(ViduQ4BaseConfig):
    app_id: ClassVar[str] = "fal-ai/vidu/q4/reference-to-video"
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=5000,
        description=(
            "Text prompt for video generation, max 5000 characters. Refer to references "
            "by their position in the lists: [@reference_image_1], [@reference_image_2], "
            "... for images and [reference_audio_1], [reference_audio_2], ... for audio clips."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    reference_image_urls: list[str] = Field(
        default_factory=list,
        max_length=12,
        description=(
            "URLs or base64 data URIs of up to 12 reference images (png, jpeg, jpg, webp) "
            "used to keep subjects consistent."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    reference_audio_urls: list[str] = Field(
        default_factory=list,
        max_length=3,
        description=(
            "URLs or base64 data URIs of up to 3 mp3 reference audio clips "
            "(3-12 seconds each, max 50 MB) used to keep voices consistent."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: Literal["16:9", "9:16", "4:3", "3:4", "1:1"] = Field(
        default="16:9",
        description="The aspect ratio of the output video",
    )
    audio: bool = Field(
        default=False,
        description=(
            "Whether to generate audio (dialogue and sound effects) with the video. "
            "When false, the output video is silent."
        ),
    )
