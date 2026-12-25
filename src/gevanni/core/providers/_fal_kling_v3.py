"""Kling V3 parameters migrated from falx model definitions."""

from __future__ import annotations

from typing import ClassVar, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.inputs import FileURLFields
from gevanni.core.providers._fal_models import (
    FalModel,
    limit_video_elements,
    validate_kling_combo_element,
    validate_kling_image_element,
    validate_kling_storyboard,
    validate_prompt_choice,
    validate_prompt_references,
)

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


class KlingV3MultiPromptElement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt: str = Field(
        ...,
        max_length=512,
        description="The prompt for this shot.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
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
        validate_kling_combo_element(self)
        return self


class KlingVideoV3ProImageToVideoConfig(FalModel):
    output_modalities = ("video",)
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
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    multi_prompt: list[KlingV3MultiPromptElement] | None = Field(
        default=None,
        description=(
            "Multi-shot storyboard. Each shot has its own prompt (at most 512 characters) and "
            "duration; the total duration must not exceed 15 seconds. Cannot be combined with "
            "prompt or end_image_url, and requires shot_type customize."
        ),
        json_schema_extra={"ui": {"important": True}},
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
        json_schema_extra={"ui": {"important": True}},
    )
    generate_audio: bool = Field(
        default=True,
        description=(
            "Whether to generate native audio for the video. Supports Chinese and "
            "English voice output."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    end_image_url: str | None = Field(
        default=None,
        description=(
            "URL of the image to be used for the end of the video. Not supported with multi_prompt."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    elements: list[KlingV3ComboElementInput] | None = Field(
        default=None,
        description=(
            "Elements to include in the video. Each element is either an image set "
            "or a video and may be referenced as @Element1, @Element2, etc."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    shot_type: KlingV3ShotType = Field(
        default="customize",
        description=(
            "The type of multi-shot video generation. customize uses the shots in "
            "multi_prompt and is required with it. intelligent lets the model determine "
            "the shot structure from a single prompt."
        ),
    )
    negative_prompt: str = Field(
        default="blur, distort, and low quality",
        max_length=2500,
        description="Negative prompt for video generation.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    cfg_scale: float = Field(
        default=0.5,
        ge=0,
        le=1,
        description="The CFG scale controls how closely the model follows the prompt.",
    )

    @model_validator(mode="after")
    def validate_kling_v3_i2v_constraints(self) -> Self:
        validate_prompt_choice(self)
        validate_kling_storyboard(self)
        limit_video_elements(self.elements, 1)
        # fal's backend refused @Element2 with one element, but took @Element1 with no
        # elements (2026-12-10), so the tags are checked only against given elements.
        if self.elements:
            validate_prompt_references(self, "elements")
        return self


class KlingVideoV34kImageToVideoConfig(KlingVideoV3ProImageToVideoConfig):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "fal-ai/kling-video/v3/4k/image-to-video"


class KlingVideoV3ProTextToVideoConfig(FalModel):
    output_modalities = ("video",)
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
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    duration: KlingV3Duration = Field(
        default="5",
        description=(
            "The duration of the generated video in seconds. "
            "Allowed values: '3', '4', '5', '6', '7', '8', '9', '10', '11', '12', "
            "'13', '14', '15' (string)."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    multi_prompt: list[KlingV3MultiPromptElement] | None = Field(
        default=None,
        description=(
            "Multi-shot storyboard. Each shot has its own prompt (at most 512 characters) and "
            "duration; the total duration must not exceed 15 seconds. Cannot be combined with "
            "prompt, and requires shot_type customize."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    generate_audio: bool = Field(
        default=True,
        description=(
            "Whether to generate native audio for the video. Supports Chinese and "
            "English voice output."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    shot_type: KlingV3ShotType = Field(
        default="customize",
        description=(
            "The type of multi-shot video generation. customize uses the shots in "
            "multi_prompt and is required with it. intelligent lets the model determine "
            "the shot structure from a single prompt."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: KlingV3AspectRatio = Field(
        default="16:9",
        description="The aspect ratio of the generated video frame.",
    )
    negative_prompt: str = Field(
        default="blur, distort, and low quality",
        max_length=2500,
        description="Negative prompt for video generation.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    cfg_scale: float = Field(
        default=0.5,
        ge=0,
        le=1,
        description="The CFG scale controls how closely the model follows the prompt.",
    )

    @model_validator(mode="after")
    def validate_kling_v3_t2v_constraints(self) -> Self:
        validate_prompt_choice(self)
        validate_kling_storyboard(self)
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
        validate_kling_image_element(self)
        return self


class KlingVideoV3ProMotionControlConfig(FalModel):
    output_modalities = ("video",)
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
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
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
            raise FieldRuleError(
                '{0} requires {1} to be "video", but {1} is "{orientation}". '
                'Set {1} to "video", or leave {0} empty.',
                "elements",
                "character_orientation",
                orientation=self.character_orientation,
            )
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
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    prompt: str | None = Field(
        default=None,
        max_length=3072,
        description=(
            "Text prompt to generate the video with. For best results keep the prompt "
            "under 2500 characters. Mutually exclusive with `multi_prompt`."
        ),
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    multi_prompt: list[KlingV3MultiPromptElement] | None = Field(
        default=None,
        min_length=1,
        max_length=6,
        description=(
            "Multi-shot storyboard (1-6 shots). Each shot has its own prompt (at most 512 "
            "characters) and duration; the total duration must not exceed 15s. Mutually "
            "exclusive with `prompt`."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    duration: KlingV3Duration = Field(
        default="5",
        description="Video length in seconds.",
        json_schema_extra={"ui": {"important": True}},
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
        validate_prompt_choice(self, required=False)
        validate_kling_storyboard(self)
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
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    image_url: str = Field(
        ...,
        description=(
            "First-frame reference image. Formats: .jpg/.jpeg/.png; max 50MB; "
            "min 300px per side; aspect ratio within 1:2.5 to 2.5:1."
        ),
        json_schema_extra={"ui": {"important": True}},
    )


class KlingVideoV3TurboTextToVideoConfig(KlingV3TurboConfig):
    app_id: ClassVar[str] = "fal-ai/kling-video/v3/turbo/standard/text-to-video"
    aspect_ratio: KlingV3AspectRatio = Field(
        default="16:9",
        description="The aspect ratio (width:height) of the generated video.",
    )
