"""Fal happy horse parameter definitions migrated from falx 00425e8."""

from __future__ import annotations

import re
from typing import ClassVar, Literal, Self

from pydantic import Field, model_validator

from gevanni.core.providers._fal_models import FalModel


class HappyHorseImageToVideoConfig(FalModel):
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "alibaba/happy-horse/image-to-video"
    image_url: str = Field(
        ...,
        description=(
            "URL of the first frame image. Supported formats are JPEG, JPG, PNG, BMP, and WEBP."
        ),
    )
    prompt: str | None = Field(
        default=None,
        max_length=2500,
        description="Optional text prompt guiding the animation.",
    )
    resolution: Literal["720p", "1080p"] = Field(
        default="1080p",
        description="Output video resolution tier.",
    )
    duration: Literal[3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15] = Field(
        default=5,
        description=(
            "Output video duration in seconds. "
            "Allowed values: 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15 (int)."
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


_CHARACTER_REFERENCE_PATTERN = re.compile(r"\bcharacter(\d+)\b")


class HappyHorseReferenceToVideoConfig(FalModel):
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
    )
    image_urls: list[str] = Field(
        ...,
        min_length=1,
        max_length=9,
        description=(
            "Reference images for subject consistency. The order matches character1 "
            "through character9 prompt references."
        ),
    )
    aspect_ratio: Literal["16:9", "9:16", "1:1", "4:3", "3:4"] = Field(
        default="16:9",
        description="Aspect ratio of the generated video.",
    )
    resolution: Literal["720p", "1080p"] = Field(
        default="1080p",
        description="Output video resolution tier.",
    )
    duration: Literal[3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15] = Field(
        default=5,
        description=(
            "Output video duration in seconds. "
            "Allowed values: 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15 (int)."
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
    def validate_prompt_character_references(self) -> Self:
        image_count = len(self.image_urls)

        for match in _CHARACTER_REFERENCE_PATTERN.finditer(self.prompt):
            character_index = int(match.group(1))
            if character_index < 1 or character_index > image_count:
                raise ValueError(
                    f"prompt references character{character_index}, "
                    f"but image_urls has {image_count} images"
                )
        return self


class HappyHorseTextToVideoConfig(FalModel):
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "alibaba/happy-horse/text-to-video"
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=2500,
        description="Text prompt describing the desired video.",
    )
    aspect_ratio: Literal["16:9", "9:16", "1:1", "4:3", "3:4"] = Field(
        default="16:9",
        description="Aspect ratio of the generated video.",
    )
    resolution: Literal["720p", "1080p"] = Field(
        default="1080p",
        description="Output video resolution tier.",
    )
    duration: Literal[3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15] = Field(
        default=5,
        description=(
            "Output video duration in seconds. "
            "Allowed values: 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15 (int)."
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


_IMAGE_REFERENCE_PATTERN = re.compile(r"@Image(\d+)\b")


class HappyHorseVideoEditConfig(FalModel):
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "alibaba/happy-horse/video-edit"
    video_url: str = Field(
        ...,
        description=("URL of the source video to edit. Supported formats are MP4 and MOV."),
    )
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=2500,
        description=(
            "Text prompt describing the desired edit. Refer to supplied reference "
            "images as @Image1, @Image2, and so on."
        ),
    )
    reference_image_urls: list[str] | None = Field(
        default=None,
        max_length=5,
        description="Optional reference images used to guide the edit.",
    )
    resolution: Literal["720p", "1080p"] = Field(
        default="1080p",
        description="Output video resolution tier.",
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
                raise ValueError(
                    f"prompt references @Image{image_index}, "
                    f"but reference_image_urls has {reference_count} images"
                )
        return self
