"""Gpt Image endpoint parameters migrated from falx 00425e8."""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from gevanni.core.providers._fal_models import FalModel

ImageSizePreset = Literal[
    "square_hd",
    "square",
    "portrait_4_3",
    "portrait_16_9",
    "landscape_4_3",
    "landscape_16_9",
    "auto",
]


class ImageSize(BaseModel):
    model_config = ConfigDict(extra="forbid")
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


class GptImage2Common(FalModel):
    """Shared parameters for GPT-Image-2 text and edit endpoints."""

    prompt: str = Field(
        ...,
        min_length=1,
        max_length=32000,
        description="Prompt for image generation.",
    )
    image_size: ImageSizePreset | ImageSize = Field(
        default="landscape_4_3",
        description=(
            "The size of the generated image. Supports preset names, explicit {width, height}, "
            "or 'auto' to let the model pick the best size. Concrete sizes must have both "
            "dimensions as multiples of 16, max edge 3840px, aspect ratio <= 3:1, total pixels "
            "between 655,360 and 8,294,400."
        ),
    )
    quality: Literal["auto", "low", "medium", "high"] = Field(
        default="high",
        description=(
            "Quality setting for generated images. Use auto to let the model choose "
            "the best quality for the prompt."
        ),
    )
    num_images: int = Field(
        default=1,
        ge=1,
        le=10,
        description="Number of images to generate.",
    )
    output_format: Literal["jpeg", "png", "webp"] = Field(
        default="png",
        description="Output file format for generated images.",
    )
    background: Literal["auto", "transparent", "opaque"] = Field(
        default="auto",
        description="Background for the generated image",
    )
    output_compression: int | None = Field(
        default=None,
        ge=0,
        le=100,
        description=(
            "Compression level from 0 to 100. Only supported when output_format is "
            "'jpeg' or 'webp'."
        ),
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )
    sync_mode: bool = Field(
        default=False,
        description=(
            "When true, generated media is returned as a data URI and is not available "
            "in request history."
        ),
    )


class GptImage2Config(GptImage2Common):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "openai/gpt-image-2"


class GptImage25Common(FalModel):
    """Shared parameters for GPT Image 2.5 text-to-image and edit endpoints."""

    seed_field: ClassVar[str | None] = None

    prompt: str = Field(
        ...,
        min_length=1,
        max_length=32_000,
        description="The prompt for image generation.",
    )
    image_size: ImageSizePreset | ImageSize = Field(
        default="landscape_4_3",
        description=(
            "The size of the generated image. Supports preset names, explicit {width, height}, "
            "or 'auto' to let the model pick the best size. Concrete sizes must have both "
            "dimensions as multiples of 16, max edge 3840px, aspect ratio <= 3:1, total pixels "
            "between 655,360 and 8,294,400."
        ),
    )
    quality: Literal["auto", "low", "medium", "high", "xhigh", "max"] = Field(
        default="high",
        description=(
            "Quality for the generated image. Higher settings increase detail, "
            "latency, and token usage. Use auto to let the model choose."
        ),
    )
    num_images: int = Field(
        default=1,
        ge=1,
        le=10,
        description="Number of images to generate.",
    )
    output_format: Literal["jpeg", "png", "webp"] = Field(
        default="png",
        description="Output format for the images.",
    )
    background: Literal["auto", "transparent", "opaque"] = Field(
        default="auto",
        description="Background for the generated image.",
    )
    output_compression: int | None = Field(
        default=None,
        ge=0,
        le=100,
        description=(
            "Compression level from 0 to 100. Only supported when output_format is jpeg or webp."
        ),
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )
    sync_mode: bool = Field(
        default=False,
        description=(
            "When true, generated media is returned as a data URI and is not available "
            "in request history."
        ),
    )


class GptImage25FlareTextToImageConfig(GptImage25Common):
    app_id: ClassVar[str] = "openai/gpt-image-2.5/flare/text-to-image"


class GptImage25SunburstTextToImageConfig(GptImage25Common):
    app_id: ClassVar[str] = "openai/gpt-image-2.5/sunburst/text-to-image"


class GptImage25EditCommon(GptImage25Common):
    """Shared parameters for GPT Image 2.5 edit endpoints."""

    image_size: ImageSizePreset | ImageSize = Field(
        default="auto",
        description="The size of the generated image. Use auto to infer from input images.",
    )
    image_urls: list[str] = Field(
        ...,
        max_length=16,
        description=(
            "The URLs of the images to use as a reference for the generation. A maximum "
            "of 16 images are allowed."
        ),
    )
    mask_url: str | None = Field(
        default=None,
        description=(
            "The URL of the mask image to use for the generation. This indicates what "
            "part of the image to edit."
        ),
    )


class GptImage25FlareEditConfig(GptImage25EditCommon):
    app_id: ClassVar[str] = "openai/gpt-image-2.5/flare/edit"


class GptImage25SunburstEditConfig(GptImage25EditCommon):
    app_id: ClassVar[str] = "openai/gpt-image-2.5/sunburst/edit"


class GptImage26Common(FalModel):
    """Shared parameters for GPT Image 2.6 generation and edit endpoints."""

    seed_field: ClassVar[str | None] = None

    prompt: str = Field(
        ...,
        min_length=1,
        max_length=32_000,
        description="The prompt for image generation",
    )
    image_size: ImageSizePreset | ImageSize = Field(
        default="landscape_4_3",
        description=(
            "The size of the generated image. Supports preset names, explicit {width, height}, "
            "or 'auto' to let the model pick the best size. Concrete sizes must have both "
            "dimensions as multiples of 16, max edge 3840px, aspect ratio <= 3:1, total pixels "
            "between 655,360 and 8,294,400."
        ),
    )
    quality: Literal["auto", "low", "medium", "high", "xhigh", "max"] = Field(
        default="high",
        description=(
            "Rendering quality for the generated image. For SVG output it controls the "
            "reference image used to create the vector."
        ),
    )
    reasoning_effort: Literal["low", "medium", "high"] = Field(
        default="high",
        description=(
            "How much the model plans before rendering, independently of quality "
            "(OpenAI `complexity`). Higher levels can help with dense text and complex "
            "layouts but add latency."
        ),
    )
    num_images: int = Field(
        default=1,
        ge=1,
        le=10,
        title="Number of Images",
        description=(
            "Number of images to generate. Must be 1 for SVG output. For GIF output, "
            "all frames of all outputs share the request's pixel budget."
        ),
    )
    background: Literal["auto", "transparent", "opaque"] = Field(
        default="auto",
        description="Background for the generated image",
    )
    output_compression: int | None = Field(
        default=None,
        ge=0,
        le=100,
        description=(
            "Compression level from 0 to 100. Only supported when output_format is "
            "'jpeg' or 'webp'."
        ),
    )
    frame_count: int = Field(
        default=9,
        ge=2,
        le=16,
        description=(
            "GIF only: number of frames. image_size applies to each frame; reduce size "
            "or count if the request exceeds the pixel budget."
        ),
    )
    frame_duration_ms: int = Field(
        default=200,
        ge=20,
        le=2000,
        description="GIF only: milliseconds per frame, rounded to 10 ms.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )
    sync_mode: bool = Field(
        default=False,
        description=(
            "If `True`, the media will be returned as a data URI and the output data "
            "won't be available in the request history."
        ),
    )


class GptImage26TextToImageCommon(GptImage26Common):
    """Shared text-to-image parameters, including SVG output options."""

    output_format: Literal["jpeg", "png", "webp", "gif", "svg"] = Field(
        default="png",
        description=(
            "Output format for the images. 'gif' returns an animation and 'svg' a vector image."
        ),
    )
    svg_model: Literal[
        "gpt-6-astra", "gpt-5.5", "gpt-5.4", "gpt-5.6-terra", "gpt-6-luna", "gpt-6-sol"
    ] = Field(
        default="gpt-6-astra",
        description=(
            "SVG only: the model that converts the generated reference image into vector "
            "paths. Larger models produce more accurate shapes."
        ),
    )

    @model_validator(mode="after")
    def validate_svg_image_count(self) -> GptImage26TextToImageCommon:
        if self.output_format == "svg" and self.num_images != 1:
            raise ValueError("num_images must be 1 for SVG output")
        return self


class GptImage26FlareTextToImageConfig(GptImage26TextToImageCommon):
    app_id: ClassVar[str] = "openai/gpt-image-2.6/flare/text-to-image"


class GptImage26SunburstTextToImageConfig(GptImage26TextToImageCommon):
    app_id: ClassVar[str] = "openai/gpt-image-2.6/sunburst/text-to-image"


class GptImage26EditCommon(GptImage26Common):
    """Shared parameters for GPT Image 2.6 edit endpoints."""

    image_size: ImageSizePreset | ImageSize = Field(
        default="auto",
        description="The size of the generated image. Use 'auto' to infer from input images.",
    )
    image_urls: list[str] = Field(
        ...,
        max_length=16,
        title="Image URLs",
        description=(
            "The URLs of the images to use as a reference for the generation. A maximum "
            "of 16 images are allowed."
        ),
    )
    mask_url: str | None = Field(
        default=None,
        title="Mask URL",
        description=(
            "Mask image URL. White marks regions to edit and black marks regions to keep."
        ),
    )
    markup_image_url: str | None = Field(
        default=None,
        title="Markup Image URL",
        description=(
            "Transparent PNG containing only annotations (circles, arrows, notes) that "
            "guide the edit of the first image. Must match the first image's dimensions. "
            "Cannot be combined with mask_url. Reference images are sent unmodified when set."
        ),
    )
    output_format: Literal["jpeg", "png", "webp", "gif"] = Field(
        default="png",
        description="Output format for the images. 'gif' returns an animation.",
    )

    @model_validator(mode="after")
    def validate_edit_guidance(self) -> GptImage26EditCommon:
        if self.markup_image_url is not None and self.mask_url is not None:
            raise ValueError("markup_image_url cannot be combined with mask_url")
        return self


class GptImage26FlareEditConfig(GptImage26EditCommon):
    app_id: ClassVar[str] = "openai/gpt-image-2.6/flare/edit"


class GptImage26SunburstEditConfig(GptImage26EditCommon):
    app_id: ClassVar[str] = "openai/gpt-image-2.6/sunburst/edit"


class GptImage2EditConfig(GptImage2Common):
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "openai/gpt-image-2/edit"
    image_size: ImageSizePreset | ImageSize = Field(
        default="auto",
        description=(
            "Size of the generated image. Use auto to infer the size from the input "
            "images, or provide a preset name or explicit width and height object."
        ),
    )
    image_urls: list[str] = Field(
        ...,
        max_length=16,
        description=(
            "The URLs of the images to use as a reference for the generation. A maximum "
            "of 16 images are allowed."
        ),
    )
    mask_url: str | None = Field(
        default=None,
        description="URL of a mask image that indicates which part of the image to edit.",
    )
