"""Ideogram 4.0 generation and remixing."""

from typing import Literal, Self

from pydantic import Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.providers._higgs_models import HiggsfieldModel, HiggsfieldURL


class Ideogram4(HiggsfieldModel):
    """Generate an image from a prompt or remix a reference image."""

    output_modalities = ("image",)
    app_id = "ideogram/v4.0"

    prompt: str = Field(
        min_length=2,
        max_length=2048,
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    image_url: HiggsfieldURL = Field(
        default_factory=lambda: None,
        description="Reference image for a remix.",
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: Literal[
        "1:1",
        "1:2",
        "2:1",
        "2:3",
        "3:2",
        "4:5",
        "5:4",
        "9:16",
        "16:9",
        "5:8",
        "8:5",
        "3:4",
        "4:3",
        "9:22",
        "22:9",
        "9:23",
        "23:9",
        "3:8",
        "8:3",
        "5:12",
        "12:5",
        "1:3",
        "3:1",
    ] = Field(default="1:1", json_schema_extra={"ui": {"important": True}})
    image_weight: int = Field(
        default_factory=lambda: None,
        ge=1,
        le=100,
        description="How closely a remix should preserve the reference image.",
    )
    rendering_speed: Literal["TURBO", "DEFAULT", "QUALITY"] = "DEFAULT"

    @model_validator(mode="after")
    def _require_remix_reference(self) -> Self:
        if self.image_weight is not None and self.image_url is None:
            raise FieldRuleError.requires("image_weight", "image_url")
        return self
