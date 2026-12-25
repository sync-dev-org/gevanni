"""Higgsfield model definitions for Muse Image 2.0."""

from typing import Literal

from pydantic import Field

from gevanni.core.providers._higgs_models import HiggsfieldModel, HiggsfieldURL


class _MuseImage2(HiggsfieldModel):
    output_modalities = ("image",)

    prompt: str = Field(
        min_length=1,
        max_length=600_000,
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    resolution: Literal["1k", "2k"] = "2k"
    aspect_ratio: Literal[
        "auto", "1:1", "16:9", "9:16", "4:3", "3:4", "3:2", "2:3", "4:5", "5:4", "21:9"
    ] = "9:16"


class MuseImage2TextToImage(_MuseImage2):
    """Muse Image 2.0 — Text to image."""

    app_id = "meta/muse-image-2.0/text-to-image"


class MuseImage2Edit(_MuseImage2):
    """Muse Image 2.0 — Edit image."""

    app_id = "meta/muse-image-2.0/edit"

    image_urls: list[HiggsfieldURL] = Field(
        min_length=1,
        max_length=10,
        description="Images to edit.",
        json_schema_extra={"ui": {"important": True}},
    )
