"""Grok endpoint parameters migrated from falx 00425e8."""

from __future__ import annotations

from typing import ClassVar, Literal, Self

from pydantic import Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.inputs import FileURLFields
from gevanni.core.providers._fal_models import FalModel, FalParameterFields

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
    output_modalities = ("image",)
    seed_field: ClassVar[str | None] = None

    prompt: str = Field(
        ...,
        max_length=8000,
        description="Text description of the desired image.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    aspect_ratio: GrokImagineImageV20AspectRatio = Field(
        default="1:1",
        description="Aspect ratio of the generated image. Use auto to let the provider choose.",
    )
    resolution: Literal["1k", "1.5k", "2k"] = Field(
        default="1k",
        description="Resolution of the generated image: 1k, 1.5k, or 2k.",
        json_schema_extra={"ui": {"important": True}},
    )
    quality: Literal["low", "medium", "auto"] = Field(
        default="medium",
        description=(
            "Quality level of the generated image. `auto` lets xAI choose; "
            "it currently uses `low` for generation."
        ),
        json_schema_extra={"ui": {"important": True}},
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
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: GrokImagineImageV20EditAspectRatio = Field(
        default="auto",
        description=(
            "Aspect ratio of the edited image. Standard auto uses the nearest "
            "supported ratio of the first reference."
        ),
    )
    image_urls: list[str] = Field(
        min_length=1,
        max_length=5,
        description="URLs of one to five reference images to edit.",
        json_schema_extra={"ui": {"important": True}},
    )


GrokImagineVideoV15AspectRatio = Literal[
    "16:9", "4:3", "3:2", "1:1", "2:3", "3:4", "9:16", "21:9", "5:2"
]


GrokImagineVideoV15Resolution = Literal["480p", "720p", "1080p"]


class GrokImagineVideoV15TextToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "xai/grok-imagine-video/v1.5/text-to-video"
    prompt: str = Field(
        ...,
        max_length=4096,
        description="Text description of the desired video.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    duration: int = Field(
        default=6,
        ge=1,
        le=15,
        description="Video duration in seconds.",
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: GrokImagineVideoV15Resolution = Field(
        default="720p",
        description="Resolution of the output video.",
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: GrokImagineVideoV15AspectRatio = Field(
        default="16:9",
        description="Aspect ratio of the generated video.",
        json_schema_extra={"ui": {"important": True}},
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
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    prompt: str = Field(
        ...,
        max_length=4096,
        description="Text description of the desired video.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    duration: int = Field(
        default=6,
        ge=1,
        le=15,
        description="Video duration in seconds.",
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: GrokImagineVideoV15Resolution = Field(
        default="720p",
        description="Resolution of the output video.",
        json_schema_extra={"ui": {"important": True}},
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


class GrokImagineVideoV15LiteKeyframe(FalParameterFields, FileURLFields):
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

    # fal's backend refused these on Lite with a 422 (called directly on 2026-12-10).
    takes_anchors: ClassVar[bool] = False

    app_id: ClassVar[str] = "xai/grok-imagine-video/v1.5/lite/image-to-video"
    prompt: str = Field(
        ...,
        max_length=4096,
        description="Text description of desired changes or motion in the video.",
        json_schema_extra={"ui": {"field": "textarea"}},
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
        if not self.takes_anchors:
            for field in ("end_image_url", "keyframes"):
                if getattr(self, field) is not None:
                    raise FieldRuleError(
                        "{0} is not supported by Grok Imagine Video 1.5 Lite. Leave {0} empty, "
                        "or use xai/grok-imagine-video/v1.5/image-to-video.",
                        field,
                    )
        for index, keyframe in enumerate(self.keyframes or []):
            if keyframe.timestamp >= self.duration:
                raise FieldRuleError(
                    "{0} is {timestamp}, but a keyframe must come before the end of the video "
                    "({1} is {duration}). Lower {0} below {duration}, or raise {1}.",
                    ("keyframes", index, "timestamp"),
                    "duration",
                    timestamp=keyframe.timestamp,
                    duration=self.duration,
                )
        return self


class GrokImagineVideoV15ImageToVideoConfig(GrokImagineVideoV15LiteImageToVideoConfig):
    takes_anchors: ClassVar[bool] = True
    app_id: ClassVar[str] = "xai/grok-imagine-video/v1.5/image-to-video"


class GrokImagineVideoV15LiteTextToVideoConfig(GrokImagineVideoV15LiteBaseConfig):
    app_id: ClassVar[str] = "xai/grok-imagine-video/v1.5/lite/text-to-video"
    aspect_ratio: Literal["16:9", "4:3", "3:2", "1:1", "2:3", "3:4", "9:16", "21:9", "5:2"] = Field(
        default="16:9",
        description="Aspect ratio of the generated video.",
        json_schema_extra={"ui": {"important": True}},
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
        json_schema_extra={"ui": {"field": "textarea"}},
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
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: GrokImagineVideoV15ReferenceResolution = Field(
        default="480p",
        description="Resolution of the output video.",
        json_schema_extra={"ui": {"important": True}},
    )
