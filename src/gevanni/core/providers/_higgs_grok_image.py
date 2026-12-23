"""Grok Image 2.0 generation and editing."""

from typing import Literal

from pydantic import Field

from gevanni.core.providers._higgs_models import HiggsfieldModel, HiggsfieldURL


class GrokImage2(HiggsfieldModel):
    """Generate an image from text or edit using up to ten reference images."""

    output_modalities = ("image",)
    app_id = "xai/grok-imagine-image-2.0"

    prompt: str = Field(
        description="Write your prompt here",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    quality: Literal["low", "medium"] = "medium"
    image_urls: list[HiggsfieldURL] = Field(
        default_factory=list,
        min_length=0,
        max_length=10,
        description="Ordered image references.",
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: Literal["1k", "2k"] = "1k"
    aspect_ratio: Literal[
        "auto", "1:1", "1:2", "2:1", "3:2", "2:3", "4:3", "3:4", "16:9", "9:16"
    ] = "auto"
