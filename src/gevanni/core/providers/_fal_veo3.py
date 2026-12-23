"""Veo3 endpoint parameters migrated from falx 00425e8."""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import Field

from gevanni.core.providers._fal_models import FalModel

Veo31AspectRatio = Literal["16:9", "9:16"]


Veo31AutoAspectRatio = Literal["auto", "16:9", "9:16"]


Veo31Duration = Literal["4s", "6s", "8s"]


Veo31Resolution = Literal["720p", "1080p", "4k"]


Veo31SafetyTolerance = Literal["1", "2", "3", "4", "5", "6"]


VEO31_ASPECT_RATIO_DESCRIPTION = "Aspect ratio of the generated video"


VEO31_AUTO_ASPECT_RATIO_DESCRIPTION = "The aspect ratio of the generated video."


VEO31_DURATION_DESCRIPTION = "The duration of the generated video."


VEO31_RESOLUTION_DESCRIPTION = "The resolution of the generated video."


VEO31_SAFETY_TOLERANCE_DESCRIPTION = (
    "The safety tolerance level for content moderation. "
    "1 is the most strict (blocks most content), 6 is the least strict."
)


class Veo31TextToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "fal-ai/veo3.1"
    prompt: str = Field(
        ...,
        max_length=20_000,
        description="The text prompt describing the video you want to generate",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    aspect_ratio: Veo31AspectRatio = Field(
        default="16:9",
        description=VEO31_ASPECT_RATIO_DESCRIPTION,
    )
    duration: Veo31Duration = Field(
        default="8s",
        description=VEO31_DURATION_DESCRIPTION,
    )
    negative_prompt: str | None = Field(
        default=None,
        description="A negative prompt to guide the video generation.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    resolution: Veo31Resolution = Field(
        default="720p",
        description=VEO31_RESOLUTION_DESCRIPTION,
    )
    generate_audio: bool = Field(
        default=True,
        description="Whether to generate audio for the video.",
    )
    seed: int | None = Field(
        default=None,
        description="The seed for the random number generator.",
    )
    auto_fix: bool = Field(
        default=True,
        description=(
            "Whether to automatically attempt to fix prompts that fail content policy "
            "or other validation checks by rewriting them."
        ),
    )
    safety_tolerance: Veo31SafetyTolerance = Field(
        default="4",
        description=VEO31_SAFETY_TOLERANCE_DESCRIPTION,
    )


class Veo31ExtendVideoConfig(Veo31TextToVideoConfig):
    app_id: ClassVar[str] = "fal-ai/veo3.1/extend-video"
    prompt: str = Field(
        ...,
        max_length=20_000,
        description="The text prompt describing how the video should be extended",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    aspect_ratio: Veo31AutoAspectRatio = Field(
        default="auto",
        description=VEO31_AUTO_ASPECT_RATIO_DESCRIPTION,
        json_schema_extra={"ui": {"important": True}},
    )
    duration: Literal["7s"] = Field(
        default="7s",
        description=VEO31_DURATION_DESCRIPTION,
    )
    resolution: Literal["720p"] = Field(
        default="720p",
        description=VEO31_RESOLUTION_DESCRIPTION,
    )
    auto_fix: bool = Field(
        default=False,
        description=(
            "Whether to automatically attempt to fix prompts that fail content policy "
            "or other validation checks by rewriting them."
        ),
    )
    video_url: str = Field(
        ...,
        description=(
            "URL of the video to extend. The video should be 720p or 1080p resolution "
            "in 16:9 or 9:16 aspect ratio."
        ),
    )


class Veo31FirstLastFrameToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "fal-ai/veo3.1/first-last-frame-to-video"
    prompt: str = Field(
        ...,
        max_length=20_000,
        description="The text prompt describing the video you want to generate",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    aspect_ratio: Veo31AutoAspectRatio = Field(
        default="auto",
        description=VEO31_AUTO_ASPECT_RATIO_DESCRIPTION,
        json_schema_extra={"ui": {"important": True}},
    )
    duration: Veo31Duration = Field(
        default="8s",
        description=VEO31_DURATION_DESCRIPTION,
    )
    negative_prompt: str | None = Field(
        default=None,
        description="A negative prompt to guide the video generation.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    resolution: Veo31Resolution = Field(
        default="720p",
        description=VEO31_RESOLUTION_DESCRIPTION,
    )
    generate_audio: bool = Field(
        default=True,
        description="Whether to generate audio for the video.",
    )
    seed: int | None = Field(
        default=None,
        description="The seed for the random number generator.",
    )
    auto_fix: bool = Field(
        default=False,
        description=(
            "Whether to automatically attempt to fix prompts that fail content policy "
            "or other validation checks by rewriting them."
        ),
    )
    safety_tolerance: Veo31SafetyTolerance = Field(
        default="4",
        description=VEO31_SAFETY_TOLERANCE_DESCRIPTION,
    )
    first_frame_url: str = Field(
        ...,
        description="URL of the first frame of the video",
        json_schema_extra={"ui": {"important": True}},
    )
    last_frame_url: str = Field(
        ...,
        description="URL of the last frame of the video",
        json_schema_extra={"ui": {"important": True}},
    )


class Veo31ImageToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "fal-ai/veo3.1/image-to-video"
    prompt: str = Field(
        ...,
        max_length=20_000,
        description="The text prompt describing the video you want to generate",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    aspect_ratio: Veo31AutoAspectRatio = Field(
        default="auto",
        description=("The aspect ratio of the generated video. Only 16:9 and 9:16 are supported."),
        json_schema_extra={"ui": {"important": True}},
    )
    duration: Veo31Duration = Field(
        default="8s",
        description=VEO31_DURATION_DESCRIPTION,
    )
    negative_prompt: str | None = Field(
        default=None,
        description="A negative prompt to guide the video generation.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    resolution: Veo31Resolution = Field(
        default="720p",
        description=VEO31_RESOLUTION_DESCRIPTION,
    )
    generate_audio: bool = Field(
        default=True,
        description="Whether to generate audio for the video.",
    )
    seed: int | None = Field(
        default=None,
        description="The seed for the random number generator.",
    )
    auto_fix: bool = Field(
        default=False,
        description=(
            "Whether to automatically attempt to fix prompts that fail content policy "
            "or other validation checks by rewriting them."
        ),
    )
    safety_tolerance: Veo31SafetyTolerance = Field(
        default="4",
        description=VEO31_SAFETY_TOLERANCE_DESCRIPTION,
    )
    image_url: str = Field(
        ...,
        description=(
            "URL of the input image to animate. Should be 720p or higher resolution "
            "in 16:9 or 9:16 aspect ratio. If the image is not in 16:9 or 9:16 aspect ratio, "
            "it will be cropped to fit."
        ),
    )


class Veo31LiteFirstLastFrameToVideoConfig(Veo31FirstLastFrameToVideoConfig):
    app_id: ClassVar[str] = "fal-ai/veo3.1/lite/first-last-frame-to-video"
    resolution: Literal["720p", "1080p"] = Field(
        default="720p",
        description=VEO31_RESOLUTION_DESCRIPTION,
    )


class Veo31LiteImageToVideoConfig(Veo31ImageToVideoConfig):
    app_id: ClassVar[str] = "fal-ai/veo3.1/lite/image-to-video"
    prompt: str = Field(
        ...,
        max_length=20_000,
        description="The text prompt describing how the image should be animated",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    aspect_ratio: Veo31AutoAspectRatio = Field(
        default="auto",
        description=VEO31_AUTO_ASPECT_RATIO_DESCRIPTION,
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: Literal["720p", "1080p"] = Field(
        default="720p",
        description=VEO31_RESOLUTION_DESCRIPTION,
    )
    image_url: str = Field(
        ...,
        description=(
            "URL of the input image to animate. Should be 720p or higher resolution "
            "in 16:9 or 9:16 aspect ratio."
        ),
    )


class Veo31LiteTextToVideoConfig(Veo31TextToVideoConfig):
    app_id: ClassVar[str] = "fal-ai/veo3.1/lite"
    resolution: Literal["720p", "1080p"] = Field(
        default="720p",
        description=VEO31_RESOLUTION_DESCRIPTION,
    )


class Veo31ReferenceToVideoConfig(FalModel):
    output_modalities = ("video",)
    app_id: ClassVar[str] = "fal-ai/veo3.1/reference-to-video"
    prompt: str = Field(
        ...,
        max_length=20_000,
        description="The text prompt describing the video you want to generate",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    aspect_ratio: Veo31AspectRatio = Field(
        default="16:9",
        description="The aspect ratio of the generated video.",
    )
    duration: Literal["8s"] = Field(
        default="8s",
        description="The duration of the generated video.",
    )
    resolution: Veo31Resolution = Field(
        default="720p",
        description=VEO31_RESOLUTION_DESCRIPTION,
    )
    generate_audio: bool = Field(
        default=True,
        description="Whether to generate audio for the video.",
    )
    auto_fix: bool = Field(
        default=False,
        description=(
            "Whether to automatically attempt to fix prompts that fail content policy "
            "or other validation checks by rewriting them."
        ),
    )
    safety_tolerance: Veo31SafetyTolerance = Field(
        default="4",
        description=VEO31_SAFETY_TOLERANCE_DESCRIPTION,
    )
    image_urls: list[str] = Field(
        ...,
        description="URLs of the reference images to use for consistent subject appearance",
    )


class Veo3Common(FalModel):
    """Shared parameters for Veo 3 regular and fast video generation."""

    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = "seed"

    prompt: str = Field(
        ...,
        max_length=20_000,
        description="The text prompt describing the video you want to generate",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    aspect_ratio: Literal["16:9", "9:16"] = Field(
        default="16:9",
        description="The aspect ratio of the generated video.",
        json_schema_extra={"ui": {"important": True}},
    )
    duration: Literal["4s", "6s", "8s"] = Field(
        default="8s",
        description="The duration of the generated video.",
    )
    negative_prompt: str | None = Field(
        default=None,
        description="A negative prompt to guide the video generation.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    resolution: Literal["720p", "1080p"] = Field(
        default="720p",
        description="The resolution of the generated video.",
    )
    generate_audio: bool = Field(
        default=True,
        description="Whether to generate audio for the video.",
    )
    seed: int | None = Field(
        default=None,
        description="The seed for the random number generator.",
    )
    auto_fix: bool = Field(
        default=True,
        description=(
            "Whether to automatically attempt to fix prompts that fail content policy "
            "or other validation checks by rewriting them."
        ),
    )
    safety_tolerance: Literal["1", "2", "3", "4", "5", "6"] = Field(
        default="4",
        description=(
            "The safety tolerance level for content moderation. 1 is the most strict "
            "(blocks most content), 6 is the least strict."
        ),
    )


class Veo3ImageToVideoConfig(Veo3Common):
    app_id: ClassVar[str] = "fal-ai/veo3/image-to-video"
    prompt: str = Field(
        ...,
        max_length=20_000,
        description="The text prompt describing how the image should be animated",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    aspect_ratio: Literal["auto", "16:9", "9:16"] = Field(
        default="auto",
        description="The aspect ratio of the generated video.",
        json_schema_extra={"ui": {"important": True}},
    )
    auto_fix: bool = Field(
        default=False,
        description=(
            "Whether to automatically attempt to fix prompts that fail content policy "
            "or other validation checks by rewriting them."
        ),
    )
    image_url: str = Field(
        ...,
        description=(
            "URL of the input image to animate. Should be 720p or higher resolution "
            "in 16:9 or 9:16 aspect ratio. If the image is not in 16:9 or 9:16 aspect "
            "ratio, it will be cropped to fit."
        ),
    )


class Veo3TextToVideoConfig(Veo3Common):
    app_id: ClassVar[str] = "fal-ai/veo3"
