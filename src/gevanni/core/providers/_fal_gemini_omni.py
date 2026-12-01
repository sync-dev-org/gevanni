"""Gemini Omni endpoint parameters migrated from falx 00425e8."""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import Field, model_validator

from gevanni.core.providers._fal_models import FalModel

GeminiOmniFlashAspectRatio = Literal["16:9", "9:16"]


class GeminiOmniFlashEditConfig(FalModel):
    app_id: ClassVar[str] = "google/gemini-omni-flash/edit"
    prompt: str = Field(
        ...,
        max_length=20_000,
        description=(
            'A simple instruction describing the edit. Simple prompts work best; add "Keep '
            'everything else the same." to preserve the rest of the scene. Voice editing is '
            "not supported."
        ),
    )
    video_url: str = Field(
        ...,
        description=(
            "URL of the video to edit. Note: editing uploaded videos is not available for "
            "users in the European Economic Area (EEA), Switzerland, and the United Kingdom."
        ),
    )


class GeminiOmniFlashImageToVideoConfig(FalModel):
    app_id: ClassVar[str] = "google/gemini-omni-flash/image-to-video"
    prompt: str = Field(
        ...,
        max_length=20_000,
        description="The text prompt describing how the image should be animated.",
    )
    image_url: str = Field(
        ...,
        description="URL of the input image to animate.",
    )
    aspect_ratio: GeminiOmniFlashAspectRatio = Field(
        default="16:9",
        description="The aspect ratio of the generated video.",
    )
    duration: int = Field(
        default=8,
        ge=3,
        le=10,
        description="The duration of the generated video, in seconds.",
    )


class GeminiOmniFlashReferenceToVideoConfig(FalModel):
    app_id: ClassVar[str] = "google/gemini-omni-flash/reference-to-video"
    prompt: str = Field(
        ...,
        max_length=20_000,
        description=(
            "The text prompt describing the video. You can bind reference images to roles "
            "inline using tags like ``<IMAGE_REF_0>`` (see the Omni Flash prompt guide)."
        ),
    )
    image_urls: list[str] = Field(
        ...,
        min_length=1,
        max_length=10,
        description="URLs of the reference images to incorporate into the video.",
    )
    aspect_ratio: GeminiOmniFlashAspectRatio = Field(
        default="16:9",
        description="The aspect ratio of the generated video.",
    )
    duration: int = Field(
        default=8,
        ge=3,
        le=10,
        description="The duration of the generated video, in seconds.",
    )


class GeminiOmniFlashTextToVideoConfig(FalModel):
    app_id: ClassVar[str] = "google/gemini-omni-flash"
    prompt: str = Field(
        ...,
        max_length=20_000,
        description="The text prompt describing the video you want to generate.",
    )
    aspect_ratio: GeminiOmniFlashAspectRatio = Field(
        default="16:9",
        description="The aspect ratio of the generated video.",
    )
    duration: int = Field(
        default=8,
        ge=3,
        le=10,
        description="The duration of the generated video, in seconds.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )


GeminiOmniFlashV11Resolution = Literal["360p", "720p", "1080p", "4k"]


GeminiOmniFlashV11AspectRatio = Literal["16:9", "9:16"]


class GeminiOmniFlashV11EditConfig(FalModel):
    app_id: ClassVar[str] = "google/gemini-omni-flash/v1.1/edit"
    prompt: str = Field(
        ...,
        max_length=20_000,
        description="A simple instruction describing the edit.",
    )
    video_url: str = Field(..., description="URL of the video to edit.")
    resolution: GeminiOmniFlashV11Resolution = Field(
        default="720p",
        description="The resolution of the edited video.",
    )


class GeminiOmniFlashV11ImageToVideoConfig(FalModel):
    app_id: ClassVar[str] = "google/gemini-omni-flash/v1.1/image-to-video"
    prompt: str = Field(
        ...,
        max_length=20_000,
        description=(
            "The text prompt describing how the first image should be animated or "
            "interpolated into the optional end image."
        ),
    )
    image_url: str = Field(..., description="URL of the first frame to animate.")
    end_image_url: str | None = Field(
        default=None,
        description=(
            "Optional URL of the end frame. When provided, the model interpolates "
            "between the two images in their listed order."
        ),
    )
    aspect_ratio: GeminiOmniFlashV11AspectRatio = Field(
        default="16:9",
        description="The aspect ratio of the generated video.",
    )
    resolution: GeminiOmniFlashV11Resolution = Field(
        default="720p",
        description="The resolution of the generated video.",
    )
    duration: int = Field(
        default=8,
        ge=3,
        le=10,
        description="The duration of the generated video, in seconds.",
    )


class GeminiOmniFlashV11ReferenceToVideoConfig(FalModel):
    app_id: ClassVar[str] = "google/gemini-omni-flash/v1.1/reference-to-video"
    prompt: str = Field(
        ...,
        max_length=20_000,
        description=(
            "The text prompt describing the video. Reference media is sent in list order "
            "before the prompt."
        ),
    )
    image_urls: list[str] | None = Field(
        default=None,
        max_length=10,
        description="URLs of reference images to incorporate into the video.",
    )
    reference_video_urls: list[str] | None = Field(
        default=None,
        max_length=3,
        description=(
            "URLs of up to three reference videos. Each video must be at most ten seconds long."
        ),
    )
    aspect_ratio: GeminiOmniFlashV11AspectRatio = Field(
        default="16:9",
        description="The aspect ratio of the generated video.",
    )
    resolution: GeminiOmniFlashV11Resolution = Field(
        default="720p",
        description="The resolution of the generated video.",
    )
    duration: int = Field(
        default=8,
        ge=3,
        le=10,
        description="The duration of the generated video, in seconds.",
    )


class GeminiOmniFlashV11TextToVideoConfig(FalModel):
    app_id: ClassVar[str] = "google/gemini-omni-flash/v1.1/text-to-video"
    prompt: str = Field(
        ...,
        max_length=20_000,
        description="The text prompt describing the video you want to generate.",
    )
    aspect_ratio: GeminiOmniFlashV11AspectRatio = Field(
        default="16:9",
        description="The aspect ratio of the generated video.",
    )
    resolution: GeminiOmniFlashV11Resolution = Field(
        default="720p",
        description="The resolution of the generated video.",
    )
    duration: int = Field(
        default=8,
        ge=3,
        le=10,
        description="The duration of the generated video, in seconds.",
    )


GeminiOmniFlashV12Resolution = Literal["360p", "720p", "1080p", "4k"]


GeminiOmniFlashV12AspectRatio = Literal["16:9", "9:16"]


class GeminiOmniFlashV12EditConfig(FalModel):
    app_id: ClassVar[str] = "google/gemini-omni-flash/v1.2/edit"
    prompt: str = Field(
        ...,
        max_length=20_000,
        description="A simple instruction describing the edit.",
    )
    video_url: str = Field(
        ...,
        description="URL of the video to edit. Must be at most 15 seconds long.",
    )
    resolution: GeminiOmniFlashV12Resolution = Field(
        default="720p",
        description="The resolution of the edited video.",
    )


class GeminiOmniFlashV12ExtendConfig(FalModel):
    app_id: ClassVar[str] = "google/gemini-omni-flash/v1.2/extend"
    prompt: str = Field(
        ...,
        max_length=20_000,
        description="The text prompt describing how the video should continue.",
    )
    video_url: str = Field(
        ...,
        description=(
            "URL of the video to extend. Any length is accepted; the model conditions on the "
            "last 10 seconds and appends the continuation."
        ),
    )
    resolution: GeminiOmniFlashV12Resolution = Field(
        default="720p",
        description="The resolution of the extended video.",
    )
    duration: int = Field(
        default=8,
        ge=3,
        le=10,
        description="The duration of the continuation, in seconds.",
    )


class GeminiOmniFlashV12ImageToVideoConfig(FalModel):
    app_id: ClassVar[str] = "google/gemini-omni-flash/v1.2/image-to-video"
    prompt: str = Field(
        ...,
        max_length=20_000,
        description=(
            "The text prompt describing how the first image should be animated or "
            "interpolated into the optional end image."
        ),
    )
    image_url: str = Field(
        ...,
        description="URL of the first frame to animate.",
    )
    end_image_url: str | None = Field(
        default=None,
        description=(
            "Optional URL of the end frame. When provided, the model interpolates between the "
            "two images in their listed order and the duration is capped at 10 seconds."
        ),
    )
    aspect_ratio: GeminiOmniFlashV12AspectRatio = Field(
        default="16:9",
        description="The aspect ratio of the generated video.",
    )
    resolution: GeminiOmniFlashV12Resolution = Field(
        default="720p",
        description="The resolution of the generated video.",
    )
    duration: int = Field(
        default=8,
        ge=3,
        le=15,
        description=(
            "The duration of the generated video, in seconds. At most 10 seconds when an end "
            "image is provided."
        ),
    )

    @model_validator(mode="after")
    def validate_interpolation_duration(self) -> GeminiOmniFlashV12ImageToVideoConfig:
        if self.end_image_url is not None and self.duration > 10:
            raise ValueError("duration must be at most 10 seconds when end_image_url is provided")
        return self


class GeminiOmniFlashV12ReferenceToVideoConfig(FalModel):
    app_id: ClassVar[str] = "google/gemini-omni-flash/v1.2/reference-to-video"
    prompt: str = Field(
        ...,
        max_length=20_000,
        description=(
            "The text prompt describing the video. Reference media is sent in list order "
            "before the prompt."
        ),
    )
    image_urls: list[str] | None = Field(
        default=None,
        max_length=10,
        description="URLs of up to ten reference images to incorporate.",
    )
    reference_video_urls: list[str] | None = Field(
        default=None,
        max_length=3,
        description=(
            "URLs of up to three reference videos. Each video must be at most 15 seconds long."
        ),
    )
    aspect_ratio: GeminiOmniFlashV12AspectRatio = Field(
        default="16:9",
        description="The aspect ratio of the generated video.",
    )
    resolution: GeminiOmniFlashV12Resolution = Field(
        default="720p",
        description="The resolution of the generated video.",
    )
    duration: int = Field(
        default=8,
        ge=3,
        le=15,
        description="The duration of the generated video, in seconds.",
    )


class GeminiOmniFlashV12TextToVideoConfig(FalModel):
    app_id: ClassVar[str] = "google/gemini-omni-flash/v1.2/text-to-video"
    prompt: str = Field(
        ...,
        max_length=20_000,
        description="The text prompt describing the video you want to generate.",
    )
    aspect_ratio: GeminiOmniFlashV12AspectRatio = Field(
        default="16:9",
        description="The aspect ratio of the generated video.",
    )
    resolution: GeminiOmniFlashV12Resolution = Field(
        default="720p",
        description="The resolution of the generated video.",
    )
    duration: int = Field(
        default=8,
        ge=3,
        le=15,
        description="The duration of the generated video, in seconds.",
    )


class GeminiOmniFlashV12UpscaleConfig(FalModel):
    app_id: ClassVar[str] = "google/gemini-omni-flash/v1.2/upscale"
    video_url: str = Field(
        ...,
        description="URL of the video to upscale. Must be at most 15 seconds long.",
    )
    resolution: Literal["720p", "1080p", "4k"] = Field(
        default="1080p",
        description=(
            "The target resolution of the upscaled video. Must be higher than the source "
            "video's resolution."
        ),
    )
