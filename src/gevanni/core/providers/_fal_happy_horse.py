"""Fal happy horse parameter definitions migrated from falx 00425e8."""

from __future__ import annotations

import re
from typing import ClassVar, Literal, Self

from pydantic import Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.providers._fal_models import FalModel


class HappyHorseImageToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "alibaba/happy-horse/image-to-video"
    image_url: str = Field(
        ...,
        description=(
            "URL of the first frame image. Supported formats are JPEG, JPG, PNG, BMP, and WEBP."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    prompt: str | None = Field(
        default=None,
        max_length=2500,
        description="Optional text prompt guiding the animation.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    resolution: Literal["720p", "1080p"] = Field(
        default="1080p",
        description="Output video resolution tier.",
        json_schema_extra={"ui": {"important": True}},
    )
    duration: Literal[3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15] = Field(
        default=5,
        description=(
            "Output video duration in seconds. "
            "Allowed values: 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15 (int)."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    seed: int | None = Field(
        default=None,
        ge=0,
        le=2_147_483_647,
        description="Random seed for reproducibility.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Enable content moderation for input and output.",
    )


_CHARACTER_REFERENCE_PATTERN = re.compile(r"\bcharacter(\d+)\b")


class HappyHorseReferenceToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "alibaba/happy-horse/reference-to-video"
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=2500,
        description=(
            "Text prompt describing the desired video. Refer to subjects from "
            "image_urls as character1, character2, and so on."
        ),
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    image_urls: list[str] = Field(
        ...,
        min_length=1,
        max_length=9,
        description=(
            "Reference images for subject consistency. The order matches character1 "
            "through character9 prompt references."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: Literal["16:9", "9:16", "1:1", "4:3", "3:4"] = Field(
        default="16:9",
        description="Aspect ratio of the generated video.",
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: Literal["720p", "1080p"] = Field(
        default="1080p",
        description="Output video resolution tier.",
        json_schema_extra={"ui": {"important": True}},
    )
    duration: Literal[3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15] = Field(
        default=5,
        description=(
            "Output video duration in seconds. "
            "Allowed values: 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15 (int)."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    seed: int | None = Field(
        default=None,
        ge=0,
        le=2_147_483_647,
        description="Random seed for reproducibility.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Enable content moderation for input and output.",
    )

    @model_validator(mode="after")
    def validate_prompt_character_references(self) -> Self:
        image_count = len(self.image_urls)

        for match in _CHARACTER_REFERENCE_PATTERN.finditer(self.prompt):
            character_index = int(match.group(1))
            if character_index < 1 or character_index > image_count:
                raise FieldRuleError(
                    "{0} refers to character{index}, but {1} holds {count} images. "
                    "Add images to {1}, or change character{index} in {0}.",
                    "prompt",
                    "image_urls",
                    index=character_index,
                    count=image_count,
                )
        return self


class HappyHorseTextToVideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "alibaba/happy-horse/text-to-video"
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=2500,
        description="Text prompt describing the desired video.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    aspect_ratio: Literal["16:9", "9:16", "1:1", "4:3", "3:4"] = Field(
        default="16:9",
        description="Aspect ratio of the generated video.",
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: Literal["720p", "1080p"] = Field(
        default="1080p",
        description="Output video resolution tier.",
        json_schema_extra={"ui": {"important": True}},
    )
    duration: Literal[3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15] = Field(
        default=5,
        description=(
            "Output video duration in seconds. "
            "Allowed values: 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15 (int)."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    seed: int | None = Field(
        default=None,
        ge=0,
        le=2_147_483_647,
        description="Random seed for reproducibility.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Enable content moderation for input and output.",
    )


_IMAGE_REFERENCE_PATTERN = re.compile(r"@Image(\d+)\b")


class HappyHorseVideoEditConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "alibaba/happy-horse/video-edit"
    video_url: str = Field(
        ...,
        description=("URL of the source video to edit. Supported formats are MP4 and MOV."),
        json_schema_extra={"ui": {"important": True}},
    )
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=2500,
        description=(
            "Text prompt describing the desired edit. Refer to supplied reference "
            "images as @Image1, @Image2, and so on."
        ),
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    reference_image_urls: list[str] | None = Field(
        default=None,
        max_length=5,
        description="Optional reference images used to guide the edit.",
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: Literal["720p", "1080p"] = Field(
        default="1080p",
        description="Output video resolution tier.",
        json_schema_extra={"ui": {"important": True}},
    )
    audio_setting: Literal["auto", "origin"] = Field(
        default="auto",
        description=(
            "Audio handling. auto lets the model decide whether to regenerate audio; "
            "origin preserves the original input audio."
        ),
    )
    seed: int | None = Field(
        default=None,
        ge=0,
        le=2_147_483_647,
        description="Random seed for reproducibility.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Enable content moderation for input and output.",
    )

    @model_validator(mode="after")
    def validate_prompt_image_references(self) -> Self:
        reference_count = len(self.reference_image_urls or [])

        for match in _IMAGE_REFERENCE_PATTERN.finditer(self.prompt):
            image_index = int(match.group(1))
            if image_index < 1 or image_index > reference_count:
                raise FieldRuleError(
                    "{0} refers to @Image{index}, but {1} holds {count} images. "
                    "Add images to {1}, or change @Image{index} in {0}.",
                    "prompt",
                    "reference_image_urls",
                    index=image_index,
                    count=reference_count,
                )
        return self
