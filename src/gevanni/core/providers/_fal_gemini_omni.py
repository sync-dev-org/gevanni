"""Gemini Omni endpoint parameters migrated from falx 00425e8."""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.providers._fal_models import FalModel, Omittable

GeminiOmniFlashAspectRatio = Literal["16:9", "9:16"]


class GeminiOmniFlashEditConfig(FalModel):
    output_modalities = ("video",)
    app_id: ClassVar[str] = "google/gemini-omni-flash/edit"
    prompt: str = Field(
        ...,
        max_length=20_000,
        description=(
            'A simple instruction describing the edit. Simple prompts work best; add "Keep '
            'everything else the same." to preserve the rest of the scene. Voice editing is '
            "not supported."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    video_url: str = Field(
        ...,
        description=(
            "URL of the video to edit. Note: editing uploaded videos is not available for "
            "users in the European Economic Area (EEA), Switzerland, and the United Kingdom."
        ),
        json_schema_extra={"ui": {"important": True}},
    )


class GeminiOmniFlashImageToVideoConfig(FalModel):
    output_modalities = ("video",)
    app_id: ClassVar[str] = "google/gemini-omni-flash/image-to-video"
    prompt: str = Field(
        ...,
        max_length=20_000,
        description="The text prompt describing how the image should be animated.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    image_url: str = Field(
        ...,
        description="URL of the input image to animate.",
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: GeminiOmniFlashAspectRatio = Field(
        default="16:9",
        description="The aspect ratio of the generated video.",
        json_schema_extra={"ui": {"important": True}},
    )
    duration: int = Field(
        default=8,
        ge=3,
        le=10,
        description="The duration of the generated video, in seconds.",
        json_schema_extra={"ui": {"important": True}},
    )


class GeminiOmniFlashReferenceToVideoConfig(FalModel):
    output_modalities = ("video",)
    app_id: ClassVar[str] = "google/gemini-omni-flash/reference-to-video"
    prompt: str = Field(
        ...,
        max_length=20_000,
        description=(
            "The text prompt describing the video. You can bind reference images to roles "
            "inline using tags like ``<IMAGE_REF_0>`` (see the Omni Flash prompt guide)."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    image_urls: list[str] = Field(
        ...,
        min_length=1,
        max_length=10,
        description="URLs of the reference images to incorporate into the video.",
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: GeminiOmniFlashAspectRatio = Field(
        default="16:9",
        description="The aspect ratio of the generated video.",
        json_schema_extra={"ui": {"important": True}},
    )
    duration: int = Field(
        default=8,
        ge=3,
        le=10,
        description="The duration of the generated video, in seconds.",
        json_schema_extra={"ui": {"important": True}},
    )


class GeminiOmniFlashTextToVideoConfig(FalModel):
    output_modalities = ("video",)
    app_id: ClassVar[str] = "google/gemini-omni-flash"
    prompt: str = Field(
        ...,
        max_length=20_000,
        description="The text prompt describing the video you want to generate.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    aspect_ratio: GeminiOmniFlashAspectRatio = Field(
        default="16:9",
        description="The aspect ratio of the generated video.",
        json_schema_extra={"ui": {"important": True}},
    )
    duration: int = Field(
        default=8,
        ge=3,
        le=10,
        description="The duration of the generated video, in seconds.",
        json_schema_extra={"ui": {"important": True}},
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )


GeminiOmniFlashV11Resolution = Literal["360p", "720p", "1080p", "4k"]


GeminiOmniFlashV11AspectRatio = Literal["16:9", "9:16"]


class GeminiOmniFlashV11EditConfig(FalModel):
    output_modalities = ("video",)
    app_id: ClassVar[str] = "google/gemini-omni-flash/v1.1/edit"
    prompt: str = Field(
        ...,
        max_length=20_000,
        description="A simple instruction describing the edit.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    video_url: str = Field(
        ...,
        description="URL of the video to edit.",
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: GeminiOmniFlashV11Resolution = Field(
        default="720p",
        description="The resolution of the edited video.",
        json_schema_extra={"ui": {"important": True}},
    )


class GeminiOmniFlashV11ImageToVideoConfig(FalModel):
    output_modalities = ("video",)
    app_id: ClassVar[str] = "google/gemini-omni-flash/v1.1/image-to-video"
    prompt: str = Field(
        ...,
        max_length=20_000,
        description=(
            "The text prompt describing how the first image should be animated or "
            "interpolated into the optional end image."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    image_url: str = Field(
        ...,
        description="URL of the first frame to animate.",
        json_schema_extra={"ui": {"important": True}},
    )
    end_image_url: str | None = Field(
        default=None,
        description=(
            "Optional URL of the end frame. When provided, the model interpolates "
            "between the two images in their listed order."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: GeminiOmniFlashV11AspectRatio = Field(
        default="16:9",
        description="The aspect ratio of the generated video.",
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: GeminiOmniFlashV11Resolution = Field(
        default="720p",
        description="The resolution of the generated video.",
        json_schema_extra={"ui": {"important": True}},
    )
    duration: int = Field(
        default=8,
        ge=3,
        le=10,
        description="The duration of the generated video, in seconds.",
        json_schema_extra={"ui": {"important": True}},
    )


class GeminiOmniFlashV11ReferenceToVideoConfig(FalModel):
    output_modalities = ("video",)
    app_id: ClassVar[str] = "google/gemini-omni-flash/v1.1/reference-to-video"
    prompt: str = Field(
        ...,
        max_length=20_000,
        description=(
            "The text prompt describing the video. Reference media is sent in list order "
            "before the prompt."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    image_urls: Omittable[list[str]] = Field(
        max_length=10,
        description="URLs of reference images to incorporate into the video.",
        json_schema_extra={"ui": {"important": True}},
    )
    reference_video_urls: Omittable[list[str]] = Field(
        max_length=3,
        description=(
            "URLs of up to three reference videos. Each video must be at most ten seconds long."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: GeminiOmniFlashV11AspectRatio = Field(
        default="16:9",
        description="The aspect ratio of the generated video.",
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: GeminiOmniFlashV11Resolution = Field(
        default="720p",
        description="The resolution of the generated video.",
        json_schema_extra={"ui": {"important": True}},
    )
    duration: int = Field(
        default=8,
        ge=3,
        le=10,
        description="The duration of the generated video, in seconds.",
        json_schema_extra={"ui": {"important": True}},
    )


class GeminiOmniFlashV11TextToVideoConfig(FalModel):
    output_modalities = ("video",)
    app_id: ClassVar[str] = "google/gemini-omni-flash/v1.1/text-to-video"
    prompt: str = Field(
        ...,
        max_length=20_000,
        description="The text prompt describing the video you want to generate.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    aspect_ratio: GeminiOmniFlashV11AspectRatio = Field(
        default="16:9",
        description="The aspect ratio of the generated video.",
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: GeminiOmniFlashV11Resolution = Field(
        default="720p",
        description="The resolution of the generated video.",
        json_schema_extra={"ui": {"important": True}},
    )
    duration: int = Field(
        default=8,
        ge=3,
        le=10,
        description="The duration of the generated video, in seconds.",
        json_schema_extra={"ui": {"important": True}},
    )


GeminiOmniFlashV12Resolution = Literal["360p", "720p", "1080p", "4k"]


GeminiOmniFlashV12AspectRatio = Literal["16:9", "9:16"]


class GeminiOmniFlashV12EditConfig(FalModel):
    output_modalities = ("video",)
    app_id: ClassVar[str] = "google/gemini-omni-flash/v1.2/edit"
    prompt: str = Field(
        ...,
        max_length=20_000,
        description="A simple instruction describing the edit.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    video_url: str = Field(
        ...,
        description="URL of the video to edit. Must be at most 15 seconds long.",
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: GeminiOmniFlashV12Resolution = Field(
        default="720p",
        description="The resolution of the edited video.",
        json_schema_extra={"ui": {"important": True}},
    )


class GeminiOmniFlashV12ExtendConfig(FalModel):
    output_modalities = ("video",)
    app_id: ClassVar[str] = "google/gemini-omni-flash/v1.2/extend"
    prompt: str = Field(
        ...,
        max_length=20_000,
        description="The text prompt describing how the video should continue.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    video_url: str = Field(
        ...,
        description=(
            "URL of the video to extend. Any length is accepted; the model conditions on the "
            "last 10 seconds and appends the continuation."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: GeminiOmniFlashV12Resolution = Field(
        default="720p",
        description="The resolution of the extended video.",
        json_schema_extra={"ui": {"important": True}},
    )
    duration: int = Field(
        default=8,
        ge=3,
        le=10,
        description="The duration of the continuation, in seconds.",
        json_schema_extra={"ui": {"important": True}},
    )


class GeminiOmniFlashV12ImageToVideoConfig(FalModel):
    output_modalities = ("video",)
    app_id: ClassVar[str] = "google/gemini-omni-flash/v1.2/image-to-video"
    prompt: str = Field(
        ...,
        max_length=20_000,
        description=(
            "The text prompt describing how the first image should be animated or "
            "interpolated into the optional end image."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    image_url: str = Field(
        ...,
        description="URL of the first frame to animate.",
        json_schema_extra={"ui": {"important": True}},
    )
    end_image_url: str | None = Field(
        default=None,
        description=(
            "Optional URL of the end frame. When provided, the model interpolates between the "
            "two images in their listed order and the duration is capped at 10 seconds."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: GeminiOmniFlashV12AspectRatio = Field(
        default="16:9",
        description="The aspect ratio of the generated video.",
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: GeminiOmniFlashV12Resolution = Field(
        default="720p",
        description="The resolution of the generated video.",
        json_schema_extra={"ui": {"important": True}},
    )
    duration: int = Field(
        default=8,
        ge=3,
        le=15,
        description=(
            "The duration of the generated video, in seconds. At most 10 seconds when an end "
            "image is provided."
        ),
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_interpolation_duration(self) -> GeminiOmniFlashV12ImageToVideoConfig:
        if self.end_image_url is not None and self.duration > 10:
            raise FieldRuleError(
                "{0} must be at most 10 seconds when {1} is set, but it is {duration}. "
                "Set {0} to 10 or less, or leave {1} empty.",
                "duration",
                "end_image_url",
                duration=self.duration,
            )
        return self


class GeminiOmniFlashV12ReferenceToVideoConfig(FalModel):
    output_modalities = ("video",)
    app_id: ClassVar[str] = "google/gemini-omni-flash/v1.2/reference-to-video"
    prompt: str = Field(
        ...,
        max_length=20_000,
        description=(
            "The text prompt describing the video. Reference media is sent in list order "
            "before the prompt."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    image_urls: Omittable[list[str]] = Field(
        max_length=10,
        description="URLs of up to ten reference images to incorporate.",
        json_schema_extra={"ui": {"important": True}},
    )
    reference_video_urls: Omittable[list[str]] = Field(
        max_length=3,
        description=(
            "URLs of up to three reference videos. Each video must be at most 15 seconds long."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: GeminiOmniFlashV12AspectRatio = Field(
        default="16:9",
        description="The aspect ratio of the generated video.",
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: GeminiOmniFlashV12Resolution = Field(
        default="720p",
        description="The resolution of the generated video.",
        json_schema_extra={"ui": {"important": True}},
    )
    duration: int = Field(
        default=8,
        ge=3,
        le=15,
        description="The duration of the generated video, in seconds.",
        json_schema_extra={"ui": {"important": True}},
    )


class GeminiOmniFlashV12TextToVideoConfig(FalModel):
    output_modalities = ("video",)
    app_id: ClassVar[str] = "google/gemini-omni-flash/v1.2/text-to-video"
    prompt: str = Field(
        ...,
        max_length=20_000,
        description="The text prompt describing the video you want to generate.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    aspect_ratio: GeminiOmniFlashV12AspectRatio = Field(
        default="16:9",
        description="The aspect ratio of the generated video.",
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: GeminiOmniFlashV12Resolution = Field(
        default="720p",
        description="The resolution of the generated video.",
        json_schema_extra={"ui": {"important": True}},
    )
    duration: int = Field(
        default=8,
        ge=3,
        le=15,
        description="The duration of the generated video, in seconds.",
        json_schema_extra={"ui": {"important": True}},
    )


class GeminiOmniFlashV12UpscaleConfig(FalModel):
    output_modalities = ("video",)
    app_id: ClassVar[str] = "google/gemini-omni-flash/v1.2/upscale"
    video_url: str = Field(
        ...,
        description="URL of the video to upscale. Must be at most 15 seconds long.",
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: Literal["720p", "1080p", "4k"] = Field(
        default="1080p",
        description=(
            "The target resolution of the upscaled video. Must be higher than the source "
            "video's resolution."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
