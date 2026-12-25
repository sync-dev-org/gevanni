"""Kling O3 parameters migrated from falx model definitions."""

from __future__ import annotations

from typing import ClassVar, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from gevanni.core.inputs import FileURLFields
from gevanni.core.providers._fal_models import (
    FalModel,
    limit_total,
    limit_video_elements,
    validate_kling_combo_element,
    validate_kling_image_element,
    validate_kling_storyboard,
    validate_prompt_choice,
    validate_prompt_references,
)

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


class KlingO3MultiPromptElement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt: str = Field(
        ...,
        max_length=512,
        description="The prompt for this shot.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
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
        validate_kling_combo_element(self)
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
        validate_kling_image_element(self)
        return self


class KlingVideoO3ProImageToVideoConfig(FalModel):
    output_modalities = ("video",)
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
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    image_url: str = Field(
        ...,
        description="URL of the start frame image.",
    )
    shot_type: KlingO3ShotType = Field(
        default="customize",
        description=(
            "The type of multi-shot video generation. customize uses the shots in "
            "multi_prompt and is required with it. intelligent lets the model determine "
            "the shot structure from a single prompt."
        ),
    )
    end_image_url: str | None = Field(
        default=None,
        description="URL of the end frame image (optional). Not supported with multi_prompt.",
        json_schema_extra={"ui": {"important": True}},
    )
    multi_prompt: list[KlingO3MultiPromptElement] | None = Field(
        default=None,
        description=(
            "Multi-shot storyboard. Each shot has its own prompt (at most 512 characters) and "
            "duration; the total duration must not exceed 15 seconds. Cannot be combined with "
            "prompt or end_image_url, and requires shot_type customize."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    duration: KlingO3Duration = Field(
        default="5",
        description=(
            "Video duration in seconds. "
            "Allowed values: '3', '4', '5', '6', '7', '8', '9', '10', '11', '12', "
            "'13', '14', '15' (string)."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    generate_audio: bool = Field(
        default=False,
        description="Whether to generate native audio for the video.",
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_kling_o3_i2v_constraints(self) -> Self:
        validate_prompt_choice(self)
        validate_kling_storyboard(self)
        return self


class KlingVideoO34kImageToVideoConfig(KlingVideoO3ProImageToVideoConfig):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "fal-ai/kling-video/o3/4k/image-to-video"


class KlingVideoO3ProReferenceToVideoConfig(FalModel):
    output_modalities = ("video",)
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
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    start_image_url: str | None = Field(
        default=None,
        description="Image to use as the first frame of the video.",
        json_schema_extra={"ui": {"important": True}},
    )
    duration: KlingO3Duration = Field(
        default="5",
        description=(
            "Video duration in seconds. "
            "Allowed values: '3', '4', '5', '6', '7', '8', '9', '10', '11', '12', "
            "'13', '14', '15' (string)."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    end_image_url: str | None = Field(
        default=None,
        description="Image to use as the last frame of the video. Not supported with multi_prompt.",
        json_schema_extra={"ui": {"important": True}},
    )
    generate_audio: bool = Field(
        default=False,
        description="Whether to generate native audio for the video.",
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: KlingO3AspectRatio = Field(
        default="16:9",
        description="The aspect ratio of the generated video frame.",
    )
    shot_type: KlingO3ShotType = Field(
        default="customize",
        description=(
            "The type of multi-shot video generation. customize uses the shots in "
            "multi_prompt and is required with it. intelligent lets the model determine "
            "the shot structure from a single prompt."
        ),
    )
    elements: list[KlingO3ComboElementInput] | None = Field(
        default=None,
        description=(
            "Elements (characters/objects) to include. Reference in prompt as @Element1, @Element2."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    image_urls: list[str] | None = Field(
        default=None,
        description=(
            "Reference images for style/appearance. Reference in prompt as @Image1, "
            "@Image2, etc. Maximum 4 total (elements + reference images) when using video."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    multi_prompt: list[KlingO3MultiPromptElement] | None = Field(
        default=None,
        description=(
            "Multi-shot storyboard. Each shot has its own prompt (at most 512 characters) and "
            "duration; the total duration must not exceed 15 seconds. Cannot be combined with "
            "prompt or end_image_url, and requires shot_type customize."
        ),
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_kling_o3_r2v_constraints(self) -> Self:
        validate_prompt_choice(self)
        validate_kling_storyboard(self)
        if limit_video_elements(self.elements, 1):
            limit_total(
                self,
                self.max_total_references_when_using_video,
                "elements",
                "image_urls",
                unit="references",
                when=" when an element has a video",
            )
        validate_prompt_references(self, "elements", "image_urls")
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
        json_schema_extra={"ui": {"important": True}},
    )
    image_urls: list[str] | None = Field(
        default=None,
        description=(
            "Reference images for style/appearance. Reference in prompt as @Image1, "
            "@Image2, etc. Maximum 7 total (elements + reference images) is allowed."
        ),
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_kling_o3_4k_r2v_constraints(self) -> Self:
        # The prompt tags are checked by validate_kling_o3_r2v_constraints, which 4K inherits.
        limit_total(self, 7, "elements", "image_urls", unit="references")
        return self


class KlingVideoO3ProTextToVideoConfig(FalModel):
    output_modalities = ("video",)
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
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    aspect_ratio: KlingO3AspectRatio = Field(
        default="16:9",
        description="Aspect ratio of the generated video.",
    )
    shot_type: KlingO3ShotType = Field(
        default="customize",
        description=(
            "The type of multi-shot video generation. customize uses the shots in "
            "multi_prompt and is required with it. intelligent lets the model determine "
            "the shot structure from a single prompt."
        ),
    )
    duration: KlingO3Duration = Field(
        default="5",
        description=(
            "Video duration in seconds. "
            "Allowed values: '3', '4', '5', '6', '7', '8', '9', '10', '11', '12', "
            "'13', '14', '15' (string)."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    generate_audio: bool = Field(
        default=False,
        description="Whether to generate native audio for the video.",
        json_schema_extra={"ui": {"important": True}},
    )
    multi_prompt: list[KlingO3MultiPromptElement] | None = Field(
        default=None,
        description=(
            "Multi-shot storyboard. Each shot has its own prompt (at most 512 characters) and "
            "duration; the total duration must not exceed 15 seconds. Cannot be combined with "
            "prompt, and requires shot_type customize."
        ),
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_kling_o3_t2v_constraints(self) -> Self:
        validate_prompt_choice(self)
        validate_kling_storyboard(self)
        return self


class KlingVideoO34kTextToVideoConfig(KlingVideoO3ProTextToVideoConfig):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "fal-ai/kling-video/o3/4k/text-to-video"


class KlingVideoO3ProVideoToVideoEditConfig(FalModel):
    output_modalities = ("video",)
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
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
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
        json_schema_extra={"ui": {"important": True}},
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
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_kling_o3_edit_constraints(self) -> Self:
        limit_total(self, 4, "elements", "image_urls", unit="references")
        validate_prompt_references(self, "elements", "image_urls")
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
