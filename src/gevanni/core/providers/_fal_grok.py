"""Grok endpoint parameters migrated from falx 00425e8."""

from __future__ import annotations

from typing import ClassVar, Literal, Self

from pydantic import ConfigDict, Field, model_validator

from gevanni.core.inputs import FileURLFields
from gevanni.core.providers._fal_models import FalModel

GrokImagineImageV20AspectRatio = Literal[
    "2:1",
    "20:9",
    "19.5:9",
    "16:9",
    "4:3",
    "3:2",
    "1:1",
    "2:3",
    "3:4",
    "9:16",
    "9:19.5",
    "9:20",
    "1:2",
    "auto",
    "21:9",
    "5:2",
]


class GrokImagineImageV20BaseConfig(FalModel):
    seed_field: ClassVar[str | None] = None

    prompt: str = Field(
        ...,
        max_length=8000,
        description="Text description of the desired image.",
    )
    aspect_ratio: GrokImagineImageV20AspectRatio = Field(
        default="1:1",
        description="Aspect ratio of the generated image. Use auto to let the provider choose.",
    )
    resolution: Literal["1k", "1.5k", "2k"] = Field(
        default="1k",
        description="Resolution of the generated image: 1k, 1.5k, or 2k.",
    )
    quality: Literal["low", "medium", "auto"] = Field(
        default="medium",
        description=(
            "Quality level of the generated image. `auto` lets xAI choose; "
            "it currently uses `low` for generation."
        ),
    )
    num_images: int = Field(
        default=1,
        ge=1,
        le=10,
        description="Number of images to generate.",
    )
    output_format: Literal["jpeg", "png", "webp"] = Field(
        default="jpeg",
        description="The format of the generated image.",
    )
    sync_mode: bool = Field(
        default=False,
        description=(
            "If `True`, the media will be returned as a data URI and the output data "
            "won't be available in the request history."
        ),
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )


class GrokImagineImageV20TextToImageConfig(GrokImagineImageV20BaseConfig):
    app_id: ClassVar[str] = "xai/grok-imagine-image/v2.0/text-to-image"


GrokImagineImageV20EditAspectRatio = GrokImagineImageV20AspectRatio


class GrokImagineImageV20EditConfig(GrokImagineImageV20BaseConfig):
    app_id: ClassVar[str] = "xai/grok-imagine-image/v2.0/edit"
    quality: Literal["low", "medium", "auto"] = Field(
        default="medium",
        description=(
            "Quality level of the edited image. `auto` lets xAI choose; "
            "it currently uses `medium` for editing."
        ),
    )
    aspect_ratio: GrokImagineImageV20EditAspectRatio = Field(
        default="auto",
        description=(
            "Aspect ratio of the edited image. Standard auto uses the nearest "
            "supported ratio of the first reference."
        ),
    )
    image_urls: list[str] | None = Field(
        default=None,
        max_length=5,
        description="List of URLs of the images to edit. A maximum of 5 images are supported.",
    )


GrokImagineVideoV15AspectRatio = Literal[
    "16:9", "4:3", "3:2", "1:1", "2:3", "3:4", "9:16", "21:9", "5:2"
]


GrokImagineVideoV15Resolution = Literal["480p", "720p", "1080p"]


class GrokImagineVideoV15TextToVideoConfig(FalModel):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "xai/grok-imagine-video/v1.5/text-to-video"
    prompt: str = Field(
        ...,
        max_length=4096,
        description="Text description of the desired video.",
    )
    duration: int = Field(
        default=6,
        ge=1,
        le=15,
        description="Video duration in seconds.",
    )
    resolution: GrokImagineVideoV15Resolution = Field(
        default="720p",
        description="Resolution of the output video.",
    )
    aspect_ratio: GrokImagineVideoV15AspectRatio = Field(
        default="16:9",
        description="Aspect ratio of the generated video.",
    )
    generate_audio: bool | None = Field(
        default=None,
        description=(
            "Whether to generate audio. When unset, xAI's default applies (audio included)."
        ),
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )


class GrokImagineVideoV15LiteBaseConfig(FalModel):
    seed_field: ClassVar[str | None] = None

    prompt: str = Field(
        ...,
        max_length=4096,
        description="Text description of the desired video.",
    )
    duration: int = Field(
        default=6,
        ge=1,
        le=15,
        description="Video duration in seconds.",
    )
    resolution: GrokImagineVideoV15Resolution = Field(
        default="720p",
        description="Resolution of the output video.",
    )
    generate_audio: bool | None = Field(
        default=None,
        description=(
            "Whether to generate audio. When unset, xAI's default applies (audio included)."
        ),
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )


class GrokImagineVideoV15LiteKeyframe(FileURLFields):
    model_config = ConfigDict(extra="forbid")

    image_url: str = Field(
        ...,
        description="URL of the image to pin at `timestamp`.",
    )
    timestamp: float = Field(
        ...,
        gt=0,
        description=(
            "Time in seconds at which the image is pinned. "
            "Must be strictly between 0 and the video duration."
        ),
    )


class GrokImagineVideoV15LiteImageToVideoConfig(GrokImagineVideoV15LiteBaseConfig):
    """``grok-imagine-video-1.5`` image-to-video (no ``aspect_ratio``).

    Widens ``resolution`` to add the 1080p tier supported by the 1.5 model
    (the standard model remains 480p/720p only).
    """

    app_id: ClassVar[str] = "xai/grok-imagine-video/v1.5/lite/image-to-video"
    prompt: str = Field(
        ...,
        max_length=4096,
        description="Text description of desired changes or motion in the video.",
    )
    image_url: str = Field(
        ...,
        description="URL of the input image for video generation.",
    )
    end_image_url: str | None = Field(
        default=None,
        description=(
            "URL of an image to pin as the exact last frame. Supported on Grok Imagine "
            "Video 1.5 (not Lite). Billed as an additional input image."
        ),
    )
    keyframes: list[GrokImagineVideoV15LiteKeyframe] | None = Field(
        default=None,
        max_length=4,
        description=(
            "Up to 4 images pinned at exact times strictly inside the clip. Supported on "
            "Grok Imagine Video 1.5 (not Lite). Each is billed as an additional input image."
        ),
    )

    @model_validator(mode="after")
    def validate_keyframe_timestamps(self) -> Self:
        if self.keyframes is not None and any(
            keyframe.timestamp >= self.duration for keyframe in self.keyframes
        ):
            raise ValueError("keyframe timestamp must be strictly less than duration")
        return self


class GrokImagineVideoV15ImageToVideoConfig(GrokImagineVideoV15LiteImageToVideoConfig):
    app_id: ClassVar[str] = "xai/grok-imagine-video/v1.5/image-to-video"


class GrokImagineVideoV15LiteTextToVideoConfig(GrokImagineVideoV15LiteBaseConfig):
    app_id: ClassVar[str] = "xai/grok-imagine-video/v1.5/lite/text-to-video"
    aspect_ratio: Literal["16:9", "4:3", "3:2", "1:1", "2:3", "3:4", "9:16", "21:9", "5:2"] = Field(
        default="16:9",
        description="Aspect ratio of the generated video.",
    )


GrokImagineVideoV15ReferenceResolution = Literal["480p", "720p"]


class GrokImagineVideoV15ReferenceToVideoConfig(GrokImagineVideoV15TextToVideoConfig):
    app_id: ClassVar[str] = "xai/grok-imagine-video/v1.5/reference-to-video"
    prompt: str = Field(
        ...,
        max_length=4096,
        description=(
            "Text prompt describing the video. Tag references as <IMAGE_0>, <IMAGE_1>, etc."
        ),
    )
    reference_image_urls: list[str] = Field(
        ...,
        min_length=1,
        max_length=7,
        description=(
            "One or more reference image URLs to guide the video generation as style and "
            "content references. Reference in prompt as <IMAGE_0>, <IMAGE_1>, etc. "
            "Maximum 7 images."
        ),
    )
    duration: int = Field(
        default=8,
        ge=1,
        le=15,
        description="Video duration in seconds.",
    )
    resolution: GrokImagineVideoV15ReferenceResolution = Field(
        default="480p",
        description="Resolution of the output video.",
    )
