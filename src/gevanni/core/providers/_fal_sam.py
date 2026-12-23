"""Fal sam parameter definitions migrated from falx 00425e8."""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field

from gevanni.core.providers._fal_models import FalModel

Sam31Label = Literal[0, 1]
Sam31ImageOutputFormat = Literal["jpeg", "png", "webp"]
Sam31VideoOutputType = Literal["X264 (.mp4)", "VP9 (.webm)"]


class Sam31PointPromptBase(BaseModel):
    """Point prompt without frame index (video endpoint)."""

    model_config = ConfigDict(extra="forbid")

    x: int | None = Field(
        default=None,
        description="X coordinate of the prompt.",
    )
    y: int | None = Field(
        default=None,
        description="Y coordinate of the prompt.",
    )
    label: Sam31Label | None = Field(
        default=None,
        description="1 for foreground, 0 for background.",
    )
    object_id: int | None = Field(
        default=None,
        description=(
            "Optional object identifier. Prompts sharing an object id refine the same object."
        ),
    )


class Sam31PointPrompt(Sam31PointPromptBase):
    """Point prompt with frame index (image / image-rle / video-rle)."""

    frame_index: int | None = Field(
        default=None,
        description="The frame index to interact with.",
    )


class Sam31BoxPromptBase(BaseModel):
    """Box prompt without frame index (video endpoint)."""

    model_config = ConfigDict(extra="forbid")

    x_min: int | None = Field(
        default=None,
        description="X min coordinate of the box.",
    )
    y_min: int | None = Field(
        default=None,
        description="Y min coordinate of the box.",
    )
    x_max: int | None = Field(
        default=None,
        description="X max coordinate of the box.",
    )
    y_max: int | None = Field(
        default=None,
        description="Y max coordinate of the box.",
    )
    object_id: int | None = Field(
        default=None,
        description=(
            "Optional object identifier. Boxes sharing an object id refine the same object."
        ),
    )


class Sam31BoxPrompt(Sam31BoxPromptBase):
    """Box prompt with frame index (image / image-rle / video-rle)."""

    frame_index: int | None = Field(
        default=None,
        description="The frame index to interact with.",
    )


class Sam31ImageConfig(FalModel):
    output_modalities = ("image",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "fal-ai/sam-3-1/image"
    image_url: str = Field(
        ...,
        description="URL of the image to be segmented.",
    )
    prompt: str = Field(
        default="wheel",
        description="Text prompt for segmentation.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    # The fal API accepts explicit null for point prompts on this endpoint.
    point_prompts: list[Sam31PointPrompt] | None = Field(
        default_factory=list,
        description="List of point prompts.",
    )
    box_prompts: list[Sam31BoxPrompt] = Field(
        default_factory=list,
        description=(
            "Box prompt coordinates (x_min, y_min, x_max, y_max). Multiple boxes supported; "
            "use object_id to group boxes for the same object or leave empty for separate objects."
        ),
    )
    apply_mask: bool = Field(
        default=True,
        description="Apply the mask on the image.",
    )
    sync_mode: bool = Field(
        default=False,
        description="If True, the media will be returned as a data URI.",
    )
    output_format: Sam31ImageOutputFormat = Field(
        default="png",
        description="The format of the generated image.",
    )
    return_multiple_masks: bool = Field(
        default=False,
        description="If True, return multiple generated masks as defined by `max_masks`.",
    )
    max_masks: int = Field(
        default=3,
        ge=1,
        le=32,
        description="Maximum number of masks to return when `return_multiple_masks` is enabled.",
    )
    include_scores: bool = Field(
        default=False,
        description="Whether to include mask confidence scores.",
    )
    include_boxes: bool = Field(
        default=False,
        description="Whether to include bounding boxes for each mask (when available).",
    )


class Sam31VideoConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "fal-ai/sam-3-1/video"
    video_url: str = Field(
        ...,
        description="The URL of the video to be segmented.",
    )
    prompt: str = Field(
        default="",
        description=(
            "Text prompt for segmentation. "
            "Use commas to track multiple objects (e.g., 'person, cloth')."
        ),
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    point_prompts: list[Sam31PointPromptBase] = Field(
        default_factory=list,
        description="List of point prompts.",
    )
    box_prompts: list[Sam31BoxPromptBase] = Field(
        default_factory=list,
        description="List of box prompt coordinates (x_min, y_min, x_max, y_max).",
    )
    apply_mask: bool = Field(
        default=True,
        description="Apply the mask on the video.",
    )
    video_output_type: Sam31VideoOutputType = Field(
        default="X264 (.mp4)",
        description="The output type of the generated video.",
    )
    detection_threshold: float = Field(
        default=0.5,
        ge=0.1,
        le=1.0,
        description=(
            "Detection confidence threshold (0.1-1.0). Lower = more detections but less precise."
        ),
    )
    max_num_objects: int = Field(
        default=16,
        ge=1,
        le=128,
        description="Maximum number of objects to track in the video.",
    )


class Sam31VideoRleConfig(FalModel):
    output_modalities = ("data",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "fal-ai/sam-3-1/video-rle"
    video_url: str = Field(
        ...,
        description="The URL of the video to be segmented.",
    )
    prompt: str = Field(
        default="",
        description=(
            "Text prompt for segmentation. "
            "Use commas to track multiple objects (e.g., 'person, cloth')."
        ),
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    point_prompts: list[Sam31PointPrompt] = Field(
        default_factory=list,
        description="List of point prompts with frame indices.",
    )
    box_prompts: list[Sam31BoxPrompt] = Field(
        default_factory=list,
        description="List of box prompts with optional frame_index.",
    )
    apply_mask: bool = Field(
        default=False,
        description="Apply the mask on the video.",
    )
    detection_threshold: float = Field(
        default=0.5,
        ge=0.01,
        le=1.0,
        description=(
            "Detection confidence threshold (0.01-1.0). "
            "Lower = more detections but less precise. "
            "Defaults: 0.5 for existing, 0.7 for new objects. "
            "Try 0.2-0.3 if text prompts fail."
        ),
    )
    max_num_objects: int = Field(
        default=16,
        ge=1,
        le=128,
        description="Maximum number of objects to track in the video.",
    )
    mask_url: str | None = Field(
        default=None,
        description="Optional initial mask URL.",
    )
    frame_index: int = Field(
        default=0,
        description="Frame index used for initial interaction when mask_url is provided.",
    )
    boundingbox_zip: bool = Field(
        default=False,
        description="Return per-frame bounding box overlays as a zip archive.",
    )
    return_object_rles: bool = Field(
        default=False,
        description=(
            "Also return every tracked object's own mask in each frame, with an id "
            "the object keeps for the whole video. The merged rle is returned as before."
        ),
    )


class Sam31ImageRleConfig(Sam31ImageConfig):
    output_modalities = ("data",)
    app_id: ClassVar[str] = "fal-ai/sam-3-1/image-rle"
    point_prompts: list[Sam31PointPrompt] = Field(
        default_factory=list,
        description="List of point prompts.",
    )
