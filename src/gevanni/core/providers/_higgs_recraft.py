"""Recraft V4.1 image generation with palette and background controls."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field

from gevanni.core.providers._higgs_models import HiggsfieldModel


class _RGBColor(BaseModel):
    model_config = HiggsfieldModel.model_config

    rgb: list[Annotated[int, Field(ge=0, le=255)]] = Field(min_length=3, max_length=3)


class _RecraftV41(HiggsfieldModel):
    output_modalities = ("image",)
    prompt: str = Field(
        min_length=1,
        max_length=10000,
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    colors: list[_RGBColor] = Field(
        default_factory=lambda: None,
        description="Preferred palette for the generated image.",
    )
    aspect_ratio: Literal[
        "1:1",
        "2:1",
        "1:2",
        "3:2",
        "2:3",
        "4:3",
        "3:4",
        "5:4",
        "4:5",
        "6:10",
        "14:10",
        "10:14",
        "16:9",
        "9:16",
    ] = Field(default="1:1", json_schema_extra={"ui": {"important": True}})
    output_format: Literal["jpg", "png", "webp"] = "jpg"
    background_color: _RGBColor = Field(
        default_factory=lambda: None,
        description="Preferred background color.",
    )


class RecraftV41(_RecraftV41):
    """Generate a 1K image with Recraft V4.1."""

    app_id = "recraft/v4.1/text-to-image"

    resolution: Literal["1k"] = "1k"


class RecraftV41Pro(_RecraftV41):
    """Generate a 2K image with Recraft V4.1 Pro."""

    app_id = "recraft/v4.1/pro/text-to-image"

    resolution: Literal["2k"] = "2k"


class RecraftV41Utility(_RecraftV41):
    """Generate a 1K image with Recraft V4.1 Utility."""

    app_id = "recraft/v4.1/utility/text-to-image"

    resolution: Literal["1k"] = "1k"


class RecraftV41UtilityPro(_RecraftV41):
    """Generate a 2K image with Recraft V4.1 Utility Pro."""

    app_id = "recraft/v4.1/utility/pro/text-to-image"

    resolution: Literal["2k"] = "2k"
