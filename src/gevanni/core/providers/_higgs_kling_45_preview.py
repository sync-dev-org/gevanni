"""Higgsfield model definitions for Kling 4.5 Preview."""

from typing import Literal

from pydantic import Field

from gevanni.core.providers._higgs_models import HiggsfieldModel, HiggsfieldURL


class Kling45PreviewTextToVideo(HiggsfieldModel):
    """Kling 4.5 Preview — Text to video."""

    output_modalities = ("video",)
    app_id = "kling-video/v4.5-preview/text-to-video"

    draft: bool = Field(default=False, description="Produce a 480p draft for later finalization.")
    prompt: str = Field(
        min_length=1,
        max_length=52000,
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    duration: int = Field(default=10, ge=3, le=45, json_schema_extra={"ui": {"important": True}})
    resolution: Literal["480p", "1080p"] = "1080p"
    aspect_ratio: Literal["21:9", "16:9", "4:3", "1:1", "3:4", "9:16"] = "16:9"


class Kling45PreviewImageToVideo(HiggsfieldModel):
    """Kling 4.5 Preview — Image to video."""

    output_modalities = ("video",)
    app_id = "kling-video/v4.5-preview/image-to-video"

    draft: bool = Field(default=False, description="Produce a 480p draft for later finalization.")
    prompt: str = Field(
        default_factory=lambda: None,
        min_length=1,
        max_length=52000,
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    duration: int = Field(default=10, ge=3, le=45, json_schema_extra={"ui": {"important": True}})
    image_url: HiggsfieldURL = Field(json_schema_extra={"minLength": 1, "ui": {"important": True}})
    resolution: Literal["480p", "1080p"] = "1080p"
    end_image_url: HiggsfieldURL = Field(
        default_factory=lambda: None,
        description="Public URL or local file for the closing frame.",
        json_schema_extra={"minLength": 1},
    )


class Kling45PreviewFinalizeDraft(HiggsfieldModel):
    """Kling 4.5 Preview — Finalize draft."""

    output_modalities = ("video",)
    app_id = "kling-video/v4.5-preview/finalize-draft"

    draft_id: str = Field(
        pattern="^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$",
        description="Request ID of a finished 480p draft from this account.",
        json_schema_extra={"format": "uuid", "ui": {"important": True}},
    )
