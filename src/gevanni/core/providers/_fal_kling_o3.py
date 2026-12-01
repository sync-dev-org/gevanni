"""Kling O3 parameters migrated from falx model definitions."""

from __future__ import annotations

import re
from typing import ClassVar, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from gevanni.core.inputs import FileURLFields
from gevanni.core.providers._fal_models import FalModel

KlingO3Duration = Literal[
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
KlingO3ShotDuration = Literal[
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
KlingO3AspectRatio = Literal["16:9", "9:16", "1:1"]
KlingO3ShotType = Literal["customize", "intelligent"]

_ELEMENT_REFERENCE_PATTERN = re.compile(r"@Element(\d+)")
_IMAGE_REFERENCE_PATTERN = re.compile(r"@Image(\d+)")


class KlingO3MultiPromptElement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt: str = Field(..., description="The prompt for this shot.")
    duration: KlingO3ShotDuration = Field(
        default="5",
        description=(
            "The duration of this shot in seconds. "
            "Allowed values: '1', '2', '3', '4', '5', '6', '7', '8', '9', '10', "
            "'11', '12', '13', '14', '15' (string)."
        ),
    )


class KlingO3ComboElementInput(FileURLFields):
    model_config = ConfigDict(extra="forbid")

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
    frontal_image_url: str | None = Field(
        default=None,
        description="The frontal image of the element (main view).",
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


class KlingO3ImageElementInput(FileURLFields):
    model_config = ConfigDict(extra="forbid")

    reference_image_urls: list[str] | None = Field(
        default=None,
        min_length=1,
        max_length=3,
        description=(
            "Additional reference images from different angles. 1-3 images supported. "
            "At least one image is required."
        ),
    )
    frontal_image_url: str | None = Field(
        default=None,
        description="The frontal image of the element (main view).",
    )

    @model_validator(mode="after")
    def validate_at_least_one_image(self) -> Self:
        if self.frontal_image_url is None and self.reference_image_urls is None:
            raise ValueError("frontal_image_url or reference_image_urls is required")
        return self


def validate_prompt_choice(
    prompt: str | None,
    multi_prompt: list[KlingO3MultiPromptElement] | None,
) -> None:
    if prompt is None and multi_prompt is None:
        raise ValueError("prompt or multi_prompt is required")
    if prompt is not None and multi_prompt is not None:
        raise ValueError("provide prompt or multi_prompt, not both")


def validate_reference_indices(
    prompt: str | None,
    multi_prompt: list[KlingO3MultiPromptElement] | None,
    element_count: int,
    image_count: int,
) -> None:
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

        for match in _IMAGE_REFERENCE_PATTERN.finditer(prompt_text):
            image_index = int(match.group(1))
            if image_index < 1 or image_index > image_count:
                raise ValueError(f"@Image{image_index} is outside the image_urls range")


def validate_combo_video_count(elements: list[KlingO3ComboElementInput] | None) -> int:
    if elements is None:
        return 0

    video_element_count = sum(1 for element in elements if element.video_url is not None)
    if video_element_count > 1:
        raise ValueError("a request can only have one element with a video")
    return video_element_count


class KlingVideoO3ProImageToVideoConfig(FalModel):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "fal-ai/kling-video/o3/pro/image-to-video"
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
    image_url: str = Field(
        ...,
        description="URL of the start frame image.",
    )
    shot_type: KlingO3ShotType = Field(
        default="customize",
        description=(
            "The type of multi-shot video generation. intelligent lets the model "
            "automatically determine shot structure."
        ),
    )
    end_image_url: str | None = Field(
        default=None,
        description="URL of the end frame image (optional).",
    )
    multi_prompt: list[KlingO3MultiPromptElement] | None = Field(
        default=None,
        description="List of prompts for multi-shot video generation.",
    )
    duration: KlingO3Duration = Field(
        default="5",
        description=(
            "Video duration in seconds. "
            "Allowed values: '3', '4', '5', '6', '7', '8', '9', '10', '11', '12', "
            "'13', '14', '15' (string)."
        ),
    )
    generate_audio: bool = Field(
        default=False,
        description="Whether to generate native audio for the video.",
    )

    @model_validator(mode="after")
    def validate_kling_o3_i2v_constraints(self) -> Self:
        validate_prompt_choice(self.prompt, self.multi_prompt)
        return self


class KlingVideoO34kImageToVideoConfig(KlingVideoO3ProImageToVideoConfig):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "fal-ai/kling-video/o3/4k/image-to-video"


class KlingVideoO3ProReferenceToVideoConfig(FalModel):
    max_total_references_when_using_video: ClassVar[int] = 4
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "fal-ai/kling-video/o3/pro/reference-to-video"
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
    start_image_url: str | None = Field(
        default=None,
        description="Image to use as the first frame of the video.",
    )
    duration: KlingO3Duration = Field(
        default="5",
        description=(
            "Video duration in seconds. "
            "Allowed values: '3', '4', '5', '6', '7', '8', '9', '10', '11', '12', "
            "'13', '14', '15' (string)."
        ),
    )
    end_image_url: str | None = Field(
        default=None,
        description="Image to use as the last frame of the video.",
    )
    generate_audio: bool = Field(
        default=False,
        description="Whether to generate native audio for the video.",
    )
    aspect_ratio: KlingO3AspectRatio = Field(
        default="16:9",
        description="The aspect ratio of the generated video frame.",
    )
    shot_type: KlingO3ShotType = Field(
        default="customize",
        description=(
            "The type of multi-shot video generation. intelligent lets the model "
            "automatically determine shot structure."
        ),
    )
    elements: list[KlingO3ComboElementInput] | None = Field(
        default=None,
        description=(
            "Elements (characters/objects) to include. Reference in prompt as @Element1, @Element2."
        ),
    )
    image_urls: list[str] | None = Field(
        default=None,
        description=(
            "Reference images for style/appearance. Reference in prompt as @Image1, "
            "@Image2, etc. Maximum 4 total (elements + reference images) when using video."
        ),
    )
    multi_prompt: list[KlingO3MultiPromptElement] | None = Field(
        default=None,
        description="List of prompts for multi-shot video generation.",
    )

    @model_validator(mode="after")
    def validate_kling_o3_r2v_constraints(self) -> Self:
        validate_prompt_choice(self.prompt, self.multi_prompt)

        element_count = len(self.elements or [])
        image_count = len(self.image_urls or [])
        video_element_count = validate_combo_video_count(self.elements)

        if video_element_count and (
            element_count + image_count > self.max_total_references_when_using_video
        ):
            raise ValueError(
                f"Maximum {self.max_total_references_when_using_video} total "
                "elements + image_urls is allowed when using video"
            )

        validate_reference_indices(
            self.prompt,
            self.multi_prompt,
            element_count=element_count,
            image_count=image_count,
        )
        return self


class KlingVideoO34kReferenceToVideoConfig(KlingVideoO3ProReferenceToVideoConfig):
    max_total_references_when_using_video: ClassVar[int] = 7
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "fal-ai/kling-video/o3/4k/reference-to-video"
    elements: list[KlingO3ComboElementInput] | None = Field(
        default=None,
        description=(
            "Elements (characters/objects) to include. Reference in prompt as @Element1, @Element2."
        ),
    )
    image_urls: list[str] | None = Field(
        default=None,
        description=(
            "Reference images for style/appearance. Reference in prompt as @Image1, "
            "@Image2, etc. Maximum 7 total (elements + reference images) is allowed."
        ),
    )

    @model_validator(mode="after")
    def validate_kling_o3_4k_r2v_constraints(self) -> Self:
        element_count = len(self.elements or [])
        image_count = len(self.image_urls or [])
        total_references = element_count + image_count

        if total_references > 7:
            raise ValueError("Maximum 7 total elements + image_urls is allowed")

        validate_reference_indices(
            self.prompt,
            self.multi_prompt,
            element_count=element_count,
            image_count=image_count,
        )
        return self


class KlingVideoO3ProTextToVideoConfig(FalModel):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "fal-ai/kling-video/o3/pro/text-to-video"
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
        description="Text prompt for video generation. Required unless multi_prompt is provided.",
    )
    aspect_ratio: KlingO3AspectRatio = Field(
        default="16:9",
        description="Aspect ratio of the generated video.",
    )
    shot_type: KlingO3ShotType = Field(
        default="customize",
        description=(
            "The type of multi-shot video generation. intelligent lets the model "
            "automatically determine shot structure."
        ),
    )
    duration: KlingO3Duration = Field(
        default="5",
        description=(
            "Video duration in seconds. "
            "Allowed values: '3', '4', '5', '6', '7', '8', '9', '10', '11', '12', "
            "'13', '14', '15' (string)."
        ),
    )
    generate_audio: bool = Field(
        default=False,
        description="Whether to generate native audio for the video.",
    )
    multi_prompt: list[KlingO3MultiPromptElement] | None = Field(
        default=None,
        description="List of prompts for multi-shot video generation.",
    )

    @model_validator(mode="after")
    def validate_kling_o3_t2v_constraints(self) -> Self:
        validate_prompt_choice(self.prompt, self.multi_prompt)
        return self


class KlingVideoO34kTextToVideoConfig(KlingVideoO3ProTextToVideoConfig):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "fal-ai/kling-video/o3/4k/text-to-video"


class KlingVideoO3ProVideoToVideoEditConfig(FalModel):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "fal-ai/kling-video/o3/pro/video-to-video/edit"
    enable_safety_checker: bool = Field(
        default=True,
        description=(
            "Disabling safety checks requires account authorization; "
            "unauthorized requests are always checked."
        ),
    )
    prompt: str = Field(
        ...,
        max_length=2500,
        description="Text prompt for video generation. Reference video as @Video1.",
    )
    video_url: str = Field(
        ...,
        description=(
            "Reference video URL. Only .mp4/.mov formats, 3-10s duration, "
            "720-2160px resolution, max 200MB."
        ),
    )
    shot_type: Literal["customize"] = Field(
        default="customize",
        description="The type of multi-shot video generation.",
    )
    elements: list[KlingO3ImageElementInput] | None = Field(
        default=None,
        description=(
            "Elements (characters/objects) to include. Reference in prompt as @Element1, @Element2."
        ),
    )
    keep_audio: bool = Field(
        default=True,
        description="Whether to keep the original audio from the reference video.",
    )
    image_urls: list[str] | None = Field(
        default=None,
        description=(
            "Reference images for style/appearance. Reference in prompt as @Image1, "
            "@Image2, etc. Maximum 4 total (elements + reference images) when using video."
        ),
    )

    @model_validator(mode="after")
    def validate_kling_o3_edit_constraints(self) -> Self:
        element_count = len(self.elements or [])
        image_count = len(self.image_urls or [])
        if element_count + image_count > 4:
            raise ValueError("Maximum 4 total elements + image_urls is allowed")

        validate_reference_indices(
            self.prompt,
            None,
            element_count=element_count,
            image_count=image_count,
        )
        return self


class KlingVideoO34kVideoToVideoEditConfig(KlingVideoO3ProVideoToVideoEditConfig):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "fal-ai/kling-video/o3/4k/video-to-video/edit"
    video_url: str = Field(
        ...,
        description=(
            "Reference video URL. Only .mp4/.mov formats, 3-15s duration, "
            "720-3840px resolution, max 200MB."
        ),
    )


KlingO34kVideoToVideoAspectRatio = Literal["auto", "16:9", "9:16", "1:1"]


class KlingVideoO34kVideoToVideoReferenceConfig(KlingVideoO34kVideoToVideoEditConfig):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "fal-ai/kling-video/o3/4k/video-to-video/reference"
    aspect_ratio: KlingO34kVideoToVideoAspectRatio = Field(
        default="auto",
        description="Aspect ratio.",
    )
    duration: KlingO3Duration | None = Field(
        default=None,
        description="Video duration in seconds (3-15s for reference video).",
    )


class KlingVideoO3StandardImageToVideoConfig(KlingVideoO3ProImageToVideoConfig):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "fal-ai/kling-video/o3/standard/image-to-video"
    enable_safety_checker: bool = Field(
        default=True,
        description=(
            "Disabling safety checks requires account authorization; "
            "unauthorized requests are always checked."
        ),
    )


class KlingVideoO3StandardReferenceToVideoConfig(KlingVideoO3ProReferenceToVideoConfig):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "fal-ai/kling-video/o3/standard/reference-to-video"
    enable_safety_checker: bool = Field(
        default=True,
        description=(
            "Disabling safety checks requires account authorization; "
            "unauthorized requests are always checked."
        ),
    )


class KlingVideoO3StandardTextToVideoConfig(KlingVideoO3ProTextToVideoConfig):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "fal-ai/kling-video/o3/standard/text-to-video"
    enable_safety_checker: bool = Field(
        default=True,
        description=(
            "Disabling safety checks requires account authorization; "
            "unauthorized requests are always checked."
        ),
    )


class KlingVideoO3StandardVideoToVideoEditConfig(KlingVideoO34kVideoToVideoEditConfig):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "fal-ai/kling-video/o3/standard/video-to-video/edit"
    enable_safety_checker: bool = Field(
        default=True,
        description=(
            "Disabling safety checks requires account authorization; "
            "unauthorized requests are always checked."
        ),
    )


class KlingVideoO3VideoToVideoReferenceConfig(KlingVideoO34kVideoToVideoReferenceConfig):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "fal-ai/kling-video/o3/standard/video-to-video/reference"
    enable_safety_checker: bool = Field(
        default=True,
        description=(
            "Disabling safety checks requires account authorization; "
            "unauthorized requests are always checked."
        ),
    )
