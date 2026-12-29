"""Parameters for the Kling 4.5 Preview endpoints on fal."""

from __future__ import annotations

from typing import Annotated, ClassVar, Literal, Self

from pydantic import Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.providers._fal_models import FalModel, validate_prompt_references

KlingV45PreviewDuration = Annotated[int, Field(ge=3, le=45)]


def _validate_prompt_length(prompt: str) -> None:
    # fal counts ASCII as English and all other code points as other characters.
    # Integer arithmetic preserves the exact boundary of the weighted limit.
    english = sum(character.isascii() for character in prompt)
    other = len(prompt) - english
    if english * 22_000 + other * 52_000 > 52_000 * 22_000:
        raise FieldRuleError(
            "{0} has {english} English and {other} other characters. English characters / "
            "52000 + other characters / 22000 must be at most 1. Shorten {0}.",
            "prompt",
            english=english,
            other=other,
        )


class KlingV45PreviewVideoConfig(FalModel):
    output_modalities = ("video",)
    duration: KlingV45PreviewDuration | None = Field(
        default=10,
        description="Video duration in seconds (3-45). Null recognizes duration from the prompt "
        "and defaults to 30 seconds if none is recognized.",
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: Literal["480p", "1080p"] = Field(
        default="1080p",
        description="Output resolution. 480p is Draft Mode: pass the returned draft_id to "
        "draft-to-video before draft_expires_at to convert the draft to 1080p.",
        json_schema_extra={"ui": {"important": True}},
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Disabling safety checks requires account authorization.",
    )


class KlingV45PreviewTextToVideoConfig(KlingV45PreviewVideoConfig):
    app_id: ClassVar[str] = "kling/v4.5-preview/text-to-video"
    prompt: str = Field(
        max_length=52_000,
        description="Text prompt. English characters / 52000 + other characters / 22000 "
        "must not exceed 1.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    aspect_ratio: Literal["auto", "16:9", "9:16", "1:1", "4:3", "3:4", "21:9"] = Field(
        default="16:9",
        description="Output aspect ratio. Auto recognizes the ratio from the prompt and "
        "defaults to 16:9 if none is recognized.",
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_prompt(self) -> Self:
        if not self.prompt.strip():
            raise FieldRuleError("{0} is blank. Write a non-blank {0}.", "prompt")
        _validate_prompt_length(self.prompt)
        return self


class KlingV45PreviewImageToVideoConfig(KlingV45PreviewVideoConfig):
    app_id: ClassVar[str] = "kling/v4.5-preview/image-to-video"
    prompt: str | None = Field(
        default_factory=lambda: None,
        max_length=52_000,
        description="Required when end_image_url is set, otherwise optional. Refer to the "
        "start image as @image_1 and the end image as @image_2. English characters / 52000 + "
        "other characters / 22000 must not exceed 1.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    start_image_url: str | None = Field(
        default_factory=lambda: None,
        description="Required first frame for the generated video. At least 300 px per side, up to "
        "30 MB, aspect ratio between 2:5 and 5:2. The output aspect ratio follows this image.",
        json_schema_extra={"ui": {"important": True}},
    )
    end_image_url: str | None = Field(
        default_factory=lambda: None,
        description="Last frame for the generated video. Same limits as the start image. "
        "Requires a prompt.",
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_frames_and_prompt(self) -> Self:
        if not self.start_image_url:
            raise FieldRuleError("{0} is required. Write a value in {0}.", "start_image_url")
        if self.end_image_url is not None and not (self.prompt or "").strip():
            raise FieldRuleError(
                "{0} requires a non-blank {1}. Write a non-blank {1}, or leave {0} empty.",
                "end_image_url",
                "prompt",
            )
        if self.prompt is not None:
            _validate_prompt_length(self.prompt)
        return self


class KlingV45PreviewReferenceToVideoConfig(KlingV45PreviewVideoConfig):
    app_id: ClassVar[str] = "kling/v4.5-preview/reference-to-video"
    prompt: str = Field(
        min_length=1,
        max_length=52_000,
        description="Describe the scene, action, and the role of each image. Use @Image1 "
        "or @image_1 for the first image. English characters / 52000 + other characters "
        "/ 22000 must not exceed 1.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    image_urls: list[str] = Field(
        min_length=1,
        max_length=9,
        description="One to nine reference images, in the order used in the prompt.",
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: Literal["auto", "16:9", "9:16", "1:1", "4:3", "3:4", "21:9"] = Field(
        default="auto",
        description="Output aspect ratio. Auto recognizes the ratio from the prompt and "
        "defaults to 16:9 if none is recognized.",
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_prompt(self) -> Self:
        _validate_prompt_length(self.prompt)
        validate_prompt_references(self, "image_urls", alternate_tags={"image_urls": "@image_"})
        return self


class KlingV45PreviewDraftToVideoConfig(FalModel):
    output_modalities = ("video",)
    app_id: ClassVar[str] = "kling/v4.5-preview/draft-to-video"
    draft_id: str = Field(
        description="Draft ID returned by a 480p request of the same account. Convert before "
        "draft_expires_at.",
        json_schema_extra={"ui": {"important": True}},
    )
