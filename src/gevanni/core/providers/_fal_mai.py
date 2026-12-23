"""Mai endpoint parameters migrated from falx (00425e8)."""

from __future__ import annotations

from typing import ClassVar, Literal, Self

from pydantic import Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.providers._fal_models import FalModel, limit_image_size

MaiImage27ImageSizePreset = Literal[
    "square_hd",
    "portrait_4_3",
    "landscape_4_3",
    "portrait_3_2",
    "landscape_3_2",
    "portrait_16_9",
    "landscape_16_9",
]


class MaiImage27ImageSize(FalModel):
    # fal's backend refused a side under 768 with a 422 (called directly on 2026-12-10).
    width: int = Field(
        default=1024,
        ge=768,
        le=14142,
        description="The width of the generated image.",
    )
    height: int = Field(
        default=1024,
        ge=768,
        le=14142,
        description="The height of the generated image.",
    )


class MaiImage27Common(FalModel):
    """Shared parameters for MAI Image 2.7 and Flash endpoints."""

    output_modalities = ("image",)
    seed_field: ClassVar[str | None] = None

    prompt: str = Field(
        ...,
        min_length=1,
        max_length=20000,
        description="The text prompt to generate an image from.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    background: Literal["opaque", "transparent"] = Field(
        default="opaque",
        description='Use "transparent" for a transparent background (requires png or webp output).',
    )
    image_size: MaiImage27ImageSize | MaiImage27ImageSizePreset = Field(
        default="square_hd",
        description=(
            "The size of the generated image. Each side must be at least 768 pixels and the "
            "total pixel count at most 4,194,304 (2048x2048). Custom sizes are rounded down "
            "to a multiple of 16."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    output_format: Literal["jpeg", "png", "webp"] = Field(
        default="png",
        description="The format of the generated image.",
    )
    sync_mode: bool = Field(
        default=False,
        description=(
            "If `True`, the media will be returned as a data URI and the output data "
            "won't be available in the request history."
        ),
    )
    resolution: Literal["1K", "2K"] = Field(
        default="1K",
        description=(
            'Resolution of preset image sizes: "1K" (about 1 megapixel) or "2K" '
            "(each side doubled). Ignored for custom sizes."
        ),
    )

    @model_validator(mode="after")
    def validate_background_output_format(self) -> Self:
        if self.background == "transparent" and self.output_format == "jpeg":
            raise FieldRuleError(
                '{0} "transparent" requires {1} "png" or "webp", but {1} is "jpeg". '
                'Set {1} to "png" or "webp", or choose another {0}.',
                "background",
                "output_format",
            )
        return self

    @model_validator(mode="after")
    def validate_custom_image_size(self) -> Self:
        # The description states at most 4,194,304 pixels (2048x2048).
        limit_image_size(self, max_area=4194304)
        return self


class MaiImage27TextToImageConfig(MaiImage27Common):
    app_id: ClassVar[str] = "microsoft/mai-image-2.7/text-to-image"


class MaiImage27FlashTextToImageConfig(MaiImage27Common):
    app_id: ClassVar[str] = "microsoft/mai-image-2.7/flash/text-to-image"


class MaiImage27EditCommon(MaiImage27Common):
    """Shared parameters for MAI Image 2.7 and Flash edit endpoints."""

    prompt: str = Field(
        ...,
        min_length=1,
        max_length=20000,
        description="The instruction describing how to edit the input images.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    image_size: MaiImage27ImageSize | MaiImage27ImageSizePreset | None = Field(
        default=None,
        description=(
            "The size of the edited image. If not set, the model picks a size close to the "
            "input. Each side must be at least 768 pixels and the total pixel count at most "
            "4,194,304 (2048x2048). Custom sizes are rounded down to a multiple of 16."
        ),
    )
    output_format: Literal["jpeg", "png", "webp"] = Field(
        default="png",
        description="The format of the edited image.",
    )
    image_urls: list[str] = Field(
        ...,
        min_length=1,
        max_length=5,
        description="The URLs of the images to edit or reference (up to 5).",
    )


class MaiImage27EditConfig(MaiImage27EditCommon):
    app_id: ClassVar[str] = "microsoft/mai-image-2.7/edit"


class MaiImage27FlashEditConfig(MaiImage27EditCommon):
    app_id: ClassVar[str] = "microsoft/mai-image-2.7/flash/edit"
