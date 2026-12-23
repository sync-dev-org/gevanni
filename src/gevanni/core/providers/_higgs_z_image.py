"""Z-Image Turbo text-to-image generation."""

from typing import Literal

from pydantic import Field

from gevanni.core.providers._higgs_models import HiggsfieldModel


class ZImageTurbo(HiggsfieldModel):
    """Generate a Z-Image Turbo image from a text prompt."""

    output_modalities = ("image",)
    app_id = "z-image/turbo"
    seed_field = "seed"

    seed: int = Field(default_factory=lambda: None, ge=0, le=2147483647)
    prompt: str = Field(
        min_length=1,
        max_length=800,
        pattern=r"\S",
        description="Describe the image content, style, and composition.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    resolution: Literal["1k", "2k"] = Field(
        default="1k", json_schema_extra={"ui": {"important": True}}
    )
    aspect_ratio: Literal[
        "1:1", "2:3", "3:2", "3:4", "4:3", "7:9", "9:7", "9:16", "16:9", "21:9"
    ] = Field(default="1:1", json_schema_extra={"ui": {"important": True}})
    prompt_extend: bool = Field(default=False, description="Enhance the prompt before generation.")
