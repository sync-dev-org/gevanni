"""Kling V4 IMAGE parameters migrated from falx model definitions."""

from __future__ import annotations

from typing import Annotated, ClassVar, Literal, Self

from pydantic import ConfigDict, Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.inputs import FileURLFields
from gevanni.core.providers._fal_models import FalModel, limit_total

KlingV4ImageAspectRatio = Literal["auto", "16:9", "9:16", "1:1", "4:3", "3:4", "3:2", "2:3", "21:9"]
KlingV4SeriesAmount = Annotated[int, Field(ge=2, le=10)] | Literal["auto"]


class KlingV4ImageElement(FileURLFields):
    model_config = ConfigDict(extra="forbid")

    frontal_image_url: str = Field(
        ...,
        description=(
            "The frontal image of the element (main view).\n\n"
            "Max file size: 30.0MB, Min width: 300px, Min height: 300px, "
            "Min aspect ratio: 0.40, Max aspect ratio: 2.50, Timeout: 20.0s"
        ),
    )
    reference_image_urls: list[str] = Field(
        ...,
        min_length=1,
        max_length=3,
        description="Additional views of the element from different angles (1-3).",
    )


class KlingV4ImageCommon(FalModel):
    output_modalities = ("image",)
    seed_field: ClassVar[str | None] = None

    prompt: str = Field(
        ...,
        min_length=1,
        max_length=50000,
        description="Text prompt for image generation.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    result_type: Literal["single", "series"] = Field(
        default="single",
        description=(
            "'single' returns independent images; "
            "'series' returns a coherent set of related images."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    num_images: int = Field(
        default=1,
        ge=1,
        le=9,
        description=(
            "Number of independent images to generate (1-9). "
            "Only used when result_type is 'single'."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    series_amount: KlingV4SeriesAmount = Field(
        default=4,
        description=(
            "Number of images in the series (2-10), or 'auto' to let the model choose. "
            "Only used when result_type is 'series'."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: Literal["2K", "4K", "8K"] = Field(
        default="2K",
        description="Output resolution.",
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: KlingV4ImageAspectRatio = Field(
        default="auto",
        description="Aspect ratio of generated images. 'auto' picks one from the input content.",
        json_schema_extra={"ui": {"important": True}},
    )
    sync_mode: bool = Field(
        default=False,
        description="If `True`, the media will be returned as a data URI.",
    )


class KlingV4ImageToImageConfig(KlingV4ImageCommon):
    app_id: ClassVar[str] = "kling/v4/image-to-image"
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=50000,
        description=(
            "Text prompt. Reference images as @Image1, @Image2, ... "
            "and elements as @Element1, @Element2, ..."
        ),
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    image_urls: list[str] = Field(
        ...,
        min_length=1,
        max_length=10,
        description="Reference images (1-10).",
        json_schema_extra={"ui": {"important": True}},
    )
    elements: list[KlingV4ImageElement] | None = Field(
        default=None,
        max_length=7,
        description=(
            "Elements, referenced as @Element1, @Element2, ... (max 7). "
            "Images and elements combined must not exceed 10."
        ),
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_combined_reference_count(self) -> Self:
        limit_total(self, 10, "image_urls", "elements", unit="references")
        # fal's OpenAPI: "With 8 or more images and elements combined, the limit drops to
        # 10,000 English (4,200 non-English) characters." fal's backend refused 4,500 Japanese
        # characters with "English characters / 10000 + other characters / 4200 must not exceed
        # 1" and took 4,500 English characters with an em dash (2026-12-10). ASCII characters
        # are counted as English.
        references = len(self.image_urls) + len(self.elements or [])
        english = sum(character.isascii() for character in self.prompt)
        other = len(self.prompt) - english
        if references >= 8 and english * 4200 + other * 10000 > 10000 * 4200:
            raise FieldRuleError(
                "{0} has {english} English and {other} other characters, but with {references} "
                "references in {1} and {2}, English characters / 10000 + other characters / 4200 "
                "must be at most 1. Shorten {0}, or remove references from {1} or {2} to keep "
                "fewer than 8.",
                "prompt",
                "image_urls",
                "elements",
                english=english,
                other=other,
                references=references,
            )
        return self


class KlingV4LongImageConfig(FalModel):
    output_modalities = ("image",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "kling/v4/long-image"
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=166000,
        description="Text prompt for the long image. Reference images as @Image1, @Image2, ...",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    skill: Literal["ecommerce", "webpage"] = Field(
        default="webpage",
        description=(
            "'ecommerce' designs a product detail page and requires 1-3 product images; "
            "'webpage' designs a website."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    image_urls: list[str] | None = Field(
        default=None,
        min_length=1,
        max_length=3,
        description=(
            "Product reference images (1-3) for 'ecommerce', referenced as "
            "@Image1, @Image2, ... Not supported for 'webpage'."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    style_image_url: str | None = Field(
        default=None,
        description=(
            "Optional 'webpage' style reference: the design follows its visual and layout style. "
            "Referenced as @StyleImage. Not supported for 'ecommerce'."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    subject_image_url: str | None = Field(
        default=None,
        description=(
            "Optional 'webpage' subject reference: "
            "the design is built around the subject it shows. "
            "Referenced as @SubjectImage. Not supported for 'ecommerce'."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    length: Literal["short", "medium", "long"] = Field(
        default="medium",
        description=(
            "Page length for 'ecommerce': short (~2-5 sections), medium (~6-10) "
            "or long (~11-18). Ignored for 'webpage'."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: Literal["1K", "2K"] = Field(
        default="1K",
        description="Output resolution.",
        json_schema_extra={"ui": {"important": True}},
    )
    sync_mode: bool = Field(
        default=False,
        description="If `True`, the media will be returned as a data URI.",
    )

    @model_validator(mode="after")
    def validate_skill_inputs(self) -> Self:
        if self.skill == "ecommerce":
            if not self.image_urls:
                raise FieldRuleError(
                    '{0} is required when {1} is "ecommerce". '
                    "Write values in {0}, or choose another {1}.",
                    "image_urls",
                    "skill",
                )
            unavailable = ("style_image_url", "subject_image_url")
        else:
            unavailable = ("image_urls",)
        for field in unavailable:
            if getattr(self, field) is not None:
                raise FieldRuleError(
                    '{0} is not available when {1} is "{skill}". '
                    "Leave {0} empty, or choose another {1}.",
                    field,
                    "skill",
                    skill=self.skill,
                )
        return self


class KlingV4TextToImageConfig(KlingV4ImageCommon):
    app_id: ClassVar[str] = "kling/v4/text-to-image"
