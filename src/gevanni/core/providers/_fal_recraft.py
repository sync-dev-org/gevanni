"""Recraft endpoint parameters migrated from falx (00425e8)."""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import Field

from gevanni.core.providers._fal_models import FalModel

RecraftV41FlashV2ImageSizePreset = Literal[
    "square_hd",
    "square",
    "portrait_4_3",
    "portrait_16_9",
    "landscape_4_3",
    "landscape_16_9",
]


class RecraftV41FlashV2ImageSize(FalModel):
    width: int = Field(
        default=512,
        gt=0,
        le=14142,
        description="The width of the generated image.",
    )
    height: int = Field(
        default=512,
        gt=0,
        le=14142,
        description="The height of the generated image.",
    )


class RecraftV41FlashV2RGBColor(FalModel):
    r: int = Field(default=0, ge=0, le=255, description="Red color value")
    g: int = Field(default=0, ge=0, le=255, description="Green color value")
    b: int = Field(default=0, ge=0, le=255, description="Blue color value")


class RecraftV41FlashV2TextToImageConfig(FalModel):
    output_modalities = ("image",)
    app_id: ClassVar[str] = "recraft/v4.1/flash/v2/text-to-image"
    prompt: str = Field(
        ..., min_length=1, max_length=10000, json_schema_extra={"ui": {"field": "textarea"}}
    )
    image_size: RecraftV41FlashV2ImageSizePreset | RecraftV41FlashV2ImageSize = Field(
        default="square_hd",
    )
    colors: list[RecraftV41FlashV2RGBColor] = Field(
        default_factory=list,
        description="An array of preferable colors",
    )
    background_color: RecraftV41FlashV2RGBColor | None = Field(
        default=None,
        description="The preferable background color of the generated images.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description=(
            "If set to true, the safety checker will be enabled. Disabling it requires "
            "account authorization; unauthorized requests are always checked."
        ),
    )


class RecraftVectorizeProConfig(FalModel):
    output_modalities = ("image",)
    app_id: ClassVar[str] = "recraft/vectorize/pro"
    image_url: str = Field(
        ...,
        description=(
            "The URL of the image to be vectorized. Must be in PNG, JPG or WEBP format, "
            "less than 5 MB in size, have resolution less than 16 MP and max dimension "
            "less than 4096 pixels, min dimension more than 256 pixels."
        ),
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )
    shape_stacking: Literal["hierarchical", "cut_out"] = Field(
        default="hierarchical",
        description=(
            "How shapes are layered in the SVG. `hierarchical` stacks shapes so lower "
            "shapes stay whole and are partly covered by the ones above. `cut_out` "
            "makes shapes not overlap, so each visible region belongs to one shape, "
            "which suits plotters, vinyl cutters and screen printing."
        ),
    )
