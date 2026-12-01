"""Kling V3 parameters migrated from falx model definitions."""

from __future__ import annotations

import re
from typing import ClassVar, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from gevanni.core.inputs import FileURLFields
from gevanni.core.providers._fal_models import FalModel

KlingV3Duration = Literal[
    "3",
    "4",
    "5",
    "6",
    "7",
    "8",
    "9",
    "10",
    "11",
    "12",
    "13",
    "14",
    "15",
]
KlingV3ShotDuration = Literal[
    "1",
    "2",
    "3",
    "4",
    "5",
    "6",
    "7",
    "8",
    "9",
    "10",
    "11",
    "12",
    "13",
    "14",
    "15",
]
KlingV3ShotType = Literal["customize", "intelligent"]
KlingV3AspectRatio = Literal["16:9", "9:16", "1:1"]

_ELEMENT_REFERENCE_PATTERN = re.compile(r"@Element(\d+)")


class KlingV3MultiPromptElement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt: str = Field(..., description="The prompt for this shot.")
    duration: KlingV3ShotDuration = Field(
        default="5",
        description=(
            "The duration of this shot in seconds. "
            "Allowed values: '1', '2', '3', '4', '5', '6', '7', '8', '9', '10', "
            "'11', '12', '13', '14', '15' (string)."
        ),
    )


class KlingV3ComboElementInput(FileURLFields):
    model_config = ConfigDict(extra="forbid")

    frontal_image_url: str | None = Field(
        default=None,
        description="The frontal image of the element (main view).",
    )
    reference_image_urls: list[str] | None = Field(
        default=None,
        min_length=1,
        max_length=3,
        description=(
            "Additional reference images from different angles. 1-3 images supported. "
            "At least one image is required."
        ),
    )
    video_url: str | None = Field(
        default=None,
        description=(
            "The video URL of the element. A request can only have one element with a video."
        ),
    )
    voice_id: str | None = Field(
        default=None,
        description=(
            "Voice ID bound to this element. Voice binding is supported only for "
            "video elements and cannot be used with image elements."
        ),
    )

    @model_validator(mode="after")
    def validate_element_kind(self) -> Self:
        has_image_fields = (
            self.frontal_image_url is not None or self.reference_image_urls is not None
        )
        has_video = self.video_url is not None

        if not has_image_fields and not has_video:
            raise ValueError("frontal_image_url or reference_image_urls or video_url is required")
        if has_image_fields and has_video:
            raise ValueError("elements must use either image fields or video_url")
        if self.voice_id is not None and not has_video:
            raise ValueError("voice_id requires video_url")
        return self


def validate_prompt_choice(
    prompt: str | None,
    multi_prompt: list[KlingV3MultiPromptElement] | None,
) -> None:
    if prompt is None and multi_prompt is None:
        raise ValueError("prompt or multi_prompt is required")
    if prompt is not None and multi_prompt is not None:
        raise ValueError("provide prompt or multi_prompt, not both")


def validate_combo_elements(
    prompt: str | None,
    multi_prompt: list[KlingV3MultiPromptElement] | None,
    elements: list[KlingV3ComboElementInput] | None,
) -> None:
    if elements is None:
        element_count = 0
        video_element_count = 0
    else:
        element_count = len(elements)
        video_element_count = sum(1 for element in elements if element.video_url is not None)

    if video_element_count > 1:
        raise ValueError("a request can only have one element with a video")

    prompts = []
    if prompt is not None:
        prompts.append(prompt)
    if multi_prompt is not None:
        prompts.extend(element.prompt for element in multi_prompt)

    for prompt_text in prompts:
        for match in _ELEMENT_REFERENCE_PATTERN.finditer(prompt_text):
            element_index = int(match.group(1))
            if element_index < 1 or element_index > element_count:
                raise ValueError(f"@Element{element_index} is outside the elements range")


class KlingVideoV3ProImageToVideoConfig(FalModel):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "fal-ai/kling-video/v3/pro/image-to-video"
    enable_safety_checker: bool = Field(
        default=True,
        description=(
            "Disabling safety checks requires account authorization; "
            "unauthorized requests are always checked."
        ),
    )
    prompt: str | None = Field(
        default=None,
        max_length=2500,
        description=(
            "Text prompt for video generation. Either prompt or multi_prompt must "
            "be provided, but not both."
        ),
    )
    multi_prompt: list[KlingV3MultiPromptElement] | None = Field(
        default=None,
        description="List of prompts for multi-shot video generation.",
    )
    start_image_url: str = Field(
        ...,
        description="URL of the image to be used for the video.",
    )
    duration: KlingV3Duration = Field(
        default="5",
        description=(
            "The duration of the generated video in seconds. "
            "Allowed values: '3', '4', '5', '6', '7', '8', '9', '10', '11', '12', "
            "'13', '14', '15' (string)."
        ),
    )
    generate_audio: bool = Field(
        default=True,
        description=(
            "Whether to generate native audio for the video. Supports Chinese and "
            "English voice output."
        ),
    )
    end_image_url: str | None = Field(
        default=None,
        description="URL of the image to be used for the end of the video.",
    )
    elements: list[KlingV3ComboElementInput] | None = Field(
        default=None,
        description=(
            "Elements to include in the video. Each element is either an image set "
            "or a video and may be referenced as @Element1, @Element2, etc."
        ),
    )
    shot_type: KlingV3ShotType = Field(
        default="customize",
        description=(
            "The type of multi-shot video generation. intelligent lets the model "
            "automatically determine shot structure."
        ),
    )
    negative_prompt: str = Field(
        default="blur, distort, and low quality",
        max_length=2500,
        description="Negative prompt for video generation.",
    )
    cfg_scale: float = Field(
        default=0.5,
        ge=0,
        le=1,
        description="The CFG scale controls how closely the model follows the prompt.",
    )

    @model_validator(mode="after")
    def validate_kling_v3_i2v_constraints(self) -> Self:
        validate_prompt_choice(self.prompt, self.multi_prompt)
        validate_combo_elements(self.prompt, self.multi_prompt, self.elements)
        return self


class KlingVideoV34kImageToVideoConfig(KlingVideoV3ProImageToVideoConfig):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "fal-ai/kling-video/v3/4k/image-to-video"


class KlingVideoV3ProTextToVideoConfig(FalModel):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "fal-ai/kling-video/v3/pro/text-to-video"
    enable_safety_checker: bool = Field(
        default=True,
        description=(
            "Disabling safety checks requires account authorization; "
            "unauthorized requests are always checked."
        ),
    )
    prompt: str | None = Field(
        default=None,
        max_length=2500,
        description=(
            "Text prompt for video generation. Either prompt or multi_prompt must "
            "be provided, but not both."
        ),
    )
    duration: KlingV3Duration = Field(
        default="5",
        description=(
            "The duration of the generated video in seconds. "
            "Allowed values: '3', '4', '5', '6', '7', '8', '9', '10', '11', '12', "
            "'13', '14', '15' (string)."
        ),
    )
    multi_prompt: list[KlingV3MultiPromptElement] | None = Field(
        default=None,
        description=(
            "List of prompts for multi-shot video generation. If provided, it divides "
            "the video into multiple shots with specified prompts and durations."
        ),
    )
    generate_audio: bool = Field(
        default=True,
        description=(
            "Whether to generate native audio for the video. Supports Chinese and "
            "English voice output."
        ),
    )
    shot_type: KlingV3ShotType = Field(
        default="customize",
        description=(
            "The type of multi-shot video generation. intelligent lets the model "
            "automatically determine shot structure."
        ),
    )
    aspect_ratio: KlingV3AspectRatio = Field(
        default="16:9",
        description="The aspect ratio of the generated video frame.",
    )
    negative_prompt: str = Field(
        default="blur, distort, and low quality",
        max_length=2500,
        description="Negative prompt for video generation.",
    )
    cfg_scale: float = Field(
        default=0.5,
        ge=0,
        le=1,
        description="The CFG scale controls how closely the model follows the prompt.",
    )

    @model_validator(mode="after")
    def validate_kling_v3_t2v_constraints(self) -> Self:
        validate_prompt_choice(self.prompt, self.multi_prompt)
        return self


class KlingVideoV34kTextToVideoConfig(KlingVideoV3ProTextToVideoConfig):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "fal-ai/kling-video/v3/4k/text-to-video"


class KlingV3ImageElementInput(FileURLFields):
    model_config = ConfigDict(extra="forbid")

    frontal_image_url: str | None = Field(
        default=None,
        description=("Frontal facial element image URL used for identity preservation binding."),
    )
    reference_image_urls: list[str] | None = Field(
        default=None,
        min_length=1,
        max_length=3,
        description=(
            "Additional facial element reference image URLs used for identity preservation binding."
        ),
    )

    @model_validator(mode="after")
    def validate_at_least_one_image(self) -> Self:
        if self.frontal_image_url is None and self.reference_image_urls is None:
            raise ValueError("frontal_image_url or reference_image_urls is required")
        return self


class KlingVideoV3ProMotionControlConfig(FalModel):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "fal-ai/kling-video/v3/pro/motion-control"
    enable_safety_checker: bool = Field(
        default=True,
        description=(
            "Disabling safety checks requires account authorization; "
            "unauthorized requests are always checked."
        ),
    )
    prompt: str | None = Field(
        default=None,
        max_length=2500,
        description="Optional text prompt for video generation.",
    )
    image_url: str = Field(
        ...,
        description=(
            "Reference image URL that provides the characters, backgrounds, and other "
            "elements for the generated video."
        ),
    )
    video_url: str = Field(
        ...,
        description=(
            "Reference video URL whose character actions should be followed. Duration "
            "limit depends on character_orientation: image allows up to 10s, video up "
            "to 30s."
        ),
    )
    character_orientation: Literal["image", "video"] = Field(
        ...,
        description=(
            "Controls how the reference video's motion is applied to the output "
            "character. image matches the reference image orientation and is better "
            "for camera movement; video matches the reference video orientation and "
            "is better for complex motion."
        ),
    )
    elements: list[KlingV3ImageElementInput] | None = Field(
        default=None,
        max_length=1,
        description=(
            "Optional facial consistency element to bind identity in the generated "
            "video. Reference it in the prompt as @Element1; supported only when "
            "character_orientation is video."
        ),
    )
    keep_original_sound: bool = Field(
        default=True,
        description="Whether to keep the original sound from the reference video.",
    )

    @model_validator(mode="after")
    def validate_elements_require_video_orientation(self) -> Self:
        if self.elements is not None and self.character_orientation != "video":
            raise ValueError("elements require character_orientation='video'")
        return self


class KlingVideoV3StandardImageToVideoConfig(KlingVideoV3ProImageToVideoConfig):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "fal-ai/kling-video/v3/standard/image-to-video"
    enable_safety_checker: bool = Field(
        default=True,
        description=(
            "Disabling safety checks requires account authorization; "
            "unauthorized requests are always checked."
        ),
    )


class KlingVideoV3StandardMotionControlConfig(KlingVideoV3ProMotionControlConfig):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "fal-ai/kling-video/v3/standard/motion-control"
    enable_safety_checker: bool = Field(
        default=True,
        description=(
            "Disabling safety checks requires account authorization; "
            "unauthorized requests are always checked."
        ),
    )


class KlingVideoV3StandardTextToVideoConfig(KlingVideoV3ProTextToVideoConfig):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "fal-ai/kling-video/v3/standard/text-to-video"
    enable_safety_checker: bool = Field(
        default=True,
        description=(
            "Disabling safety checks requires account authorization; "
            "unauthorized requests are always checked."
        ),
    )


class KlingV3TurboConfig(FalModel):
    seed_field: ClassVar[str | None] = None

    prompt: str | None = Field(
        default=None,
        max_length=3072,
        description=(
            "Text prompt to generate the video with. For best results keep the prompt "
            "under 2500 characters. Mutually exclusive with `multi_prompt`."
        ),
    )
    multi_prompt: list[KlingV3MultiPromptElement] | None = Field(
        default=None,
        min_length=1,
        max_length=6,
        description=(
            "Multi-shot storyboard (1-6 shots). Each shot has its own prompt and duration; "
            "the total duration must not exceed 15s. Mutually exclusive with `prompt`."
        ),
    )
    duration: KlingV3Duration = Field(
        default="5",
        description="Video length in seconds.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description=(
            "Disabling safety checks requires account authorization; "
            "unauthorized requests are always checked."
        ),
    )

    @model_validator(mode="after")
    def validate_kling_v3_turbo_storyboard(self) -> Self:
        if self.prompt is not None and self.multi_prompt is not None:
            raise ValueError("prompt and multi_prompt are mutually exclusive")
        if (
            self.multi_prompt is not None
            and sum(int(shot.duration) for shot in self.multi_prompt) > 15
        ):
            raise ValueError("multi_prompt total duration must not exceed 15 seconds")
        return self


class KlingVideoV3TurboImageToVideoConfig(KlingV3TurboConfig):
    app_id: ClassVar[str] = "fal-ai/kling-video/v3/turbo/standard/image-to-video"
    prompt: str | None = Field(
        default=None,
        max_length=3072,
        description=(
            "Optional text prompt. For best results keep the prompt under 2500 characters. "
            "Mutually exclusive with `multi_prompt`."
        ),
    )
    image_url: str = Field(
        ...,
        description=(
            "First-frame reference image. Formats: .jpg/.jpeg/.png; max 50MB; "
            "min 300px per side; aspect ratio within 1:2.5 to 2.5:1."
        ),
    )


class KlingVideoV3TurboTextToVideoConfig(KlingV3TurboConfig):
    app_id: ClassVar[str] = "fal-ai/kling-video/v3/turbo/standard/text-to-video"
    aspect_ratio: KlingV3AspectRatio = Field(
        default="16:9",
        description="The aspect ratio (width:height) of the generated video.",
    )
