"""Ideogram endpoint parameters migrated from falx (00425e8)."""

from __future__ import annotations

import math
from typing import Annotated, ClassVar, Literal, Self

from pydantic import Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.providers._fal_models import FalModel, Omittable

IdeogramV4ImageSizePreset = Literal[
    "square_hd",
    "square",
    "portrait_4_3",
    "portrait_16_9",
    "landscape_4_3",
    "landscape_16_9",
]


class IdeogramV4ImageSize(FalModel):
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


# The custom size fal's page states for Ideogram 4 and its LoRA endpoint.
class IdeogramV4StandardImageSize(FalModel):
    width: int = Field(
        default=512,
        ge=512,
        le=3840,
        multiple_of=16,
        description="The width of the generated image.",
    )
    height: int = Field(
        default=512,
        ge=512,
        le=3840,
        multiple_of=16,
        description="The height of the generated image.",
    )


# The custom size fal's page states for Ideogram 4 Fast and Instant.
class IdeogramV4FastImageSize(FalModel):
    width: int = Field(
        default=512,
        ge=512,
        le=2048,
        multiple_of=16,
        description="The width of the generated image.",
    )
    height: int = Field(
        default=512,
        ge=512,
        le=2048,
        multiple_of=16,
        description="The height of the generated image.",
    )


class IdeogramV4Config(FalModel):
    output_modalities = ("image",)
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "ideogram/v4"
    prompt: str = Field(
        ...,
        description="The prompt to generate an image from.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    expansion_model: Literal["None", "Medium", "Large"] = Field(
        default="Medium",
        description=(
            "Which model expands the prompt. 'None' disables prompt expansion and skips "
            "its fee; 'Medium' is fast; 'Large' uses Ideogram's Magic Prompt for the "
            "highest quality."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    image_size: IdeogramV4ImageSizePreset | IdeogramV4StandardImageSize = Field(
        default="square_hd",
        description="The resolution of the generated image.",
        json_schema_extra={"ui": {"important": True}},
    )
    rendering_speed: Literal["TURBO", "BALANCED", "QUALITY"] = Field(
        default="BALANCED",
        description="The rendering speed to use. Faster speeds use fewer denoising steps.",
        json_schema_extra={"ui": {"important": True}},
    )
    acceleration: Literal["none", "low", "regular", "high"] = Field(
        default="none",
        description="The acceleration level to use for the image generation.",
    )
    num_images: int = Field(
        default=1,
        ge=1,
        le=4,
        description="Number of images to generate.",
    )
    seed: int | None = Field(
        default=None,
        description="The seed to use for generation. A random seed is used when omitted.",
    )
    sync_mode: bool = Field(
        default=False,
        description="When true, the image is returned as a data URI and is not stored.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description=(
            "Enable the safety checker. Disabling it requires account authorization; "
            "unauthorized requests are always checked."
        ),
    )
    output_format: Literal["jpeg", "png"] = Field(
        default="jpeg",
        description="The format of the generated image.",
    )


class IdeogramV46ImageSize(FalModel):
    """A custom size; fal's backend refused others with a 422 (called directly, 2026-12-10)."""

    width: int = Field(
        default=512,
        ge=256,
        le=4096,
        multiple_of=32,
        description="The width of the generated image.",
    )
    height: int = Field(
        default=512,
        ge=256,
        le=4096,
        multiple_of=32,
        description="The height of the generated image.",
    )


class IdeogramV46ContextWindowBox(FalModel):
    x_min: int = Field(..., ge=0, description="Left edge in source pixels (inclusive).")
    y_min: int = Field(..., ge=0, description="Top edge in source pixels (inclusive).")
    x_max: int = Field(..., ge=0, description="Right edge in source pixels (exclusive).")
    y_max: int = Field(..., ge=0, description="Bottom edge in source pixels (exclusive).")


class _IdeogramV46BaseConfig(FalModel):
    output_modalities = ("image",)
    seed_field: ClassVar[str | None] = "seed"

    prompt: str = Field(
        ...,
        min_length=1,
        max_length=10000,
        description="The generation or editing prompt.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    image_size: IdeogramV46ImageSize | Literal["auto"] | IdeogramV4ImageSizePreset = Field(
        default="auto",
        description=(
            "Output size. auto lets the model pick a size of about 2K. Named presets use "
            "standard fal dimensions. Explicit dimensions must be at least 256 per side, "
            "multiples of 32, at most 4096 per side, with an aspect ratio within 1:6 and 6:1. "
            "Outputs larger than 2048x2048 in area are billed at the 4K price."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    quality: Literal["very_low", "low", "medium", "high"] = Field(
        default="medium",
        description=(
            "Text-to-image quality. very_low renders at most 2K, so it rejects an explicit "
            "image_size larger than 2048x2048 in area."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    background: Literal["transparent", "opaque"] | None = Field(
        default=None,
        description=(
            "transparent returns an image with an alpha channel; opaque forces a solid "
            "background. Leave unset for the model default."
        ),
    )
    num_images: int = Field(default=1, ge=1, le=8, description="Number of images to generate.")
    seed: int | None = Field(default=None, description="Random seed. Omit to choose automatically.")
    sync_mode: bool = Field(
        default=False, description="Return image data directly in the response."
    )
    enable_safety_checker: bool = Field(
        default=True, description="Authorized callers may set false to request relaxed screening."
    )

    @model_validator(mode="after")
    def validate_custom_aspect_ratio(self) -> Self:
        # On the model, not the size, so the union's other members add no issues.
        size = self.image_size
        if (
            self.quality == "very_low"
            and isinstance(size, IdeogramV46ImageSize)
            and size.width * size.height > 4194304
        ):
            raise FieldRuleError(
                '{0} "very_low" takes a custom {1} of at most 4194304 pixels, but it is {area}. '
                "Choose another {0}, or make {1} smaller.",
                "quality",
                "image_size",
                area=size.width * size.height,
            )
        if isinstance(size, IdeogramV46ImageSize) and max(size.width, size.height) > 6 * min(
            size.width, size.height
        ):
            divisor = math.gcd(size.width, size.height)
            raise FieldRuleError(
                "{0} and {1} give an aspect ratio of {ratio}, but it must be within 1:6 and "
                "6:1. Change {0} or {1}.",
                ("image_size", "width"),
                ("image_size", "height"),
                ratio=f"{size.width // divisor}:{size.height // divisor}",
            )
        return self


class IdeogramV46Config(_IdeogramV46BaseConfig):
    app_id: ClassVar[str] = "ideogram/v4.6"
    enable_prompt_expansion: bool = Field(
        default=True, description="Enable partner prompt expansion."
    )


class IdeogramV46LayerizeConfig(FalModel):
    output_modalities = ("image",)
    app_id: ClassVar[str] = "ideogram/v4.6/layerize"
    image_url: str = Field(description="The flat image to split into layers.")
    prompt: str | None = Field(
        default_factory=lambda: None,
        min_length=1,
        max_length=2048,
        description="Describe what to separate into layers. Omit to separate distinct objects.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    editable_text: bool = Field(
        default=False, description="Return lettering as editable text layers with style and font."
    )
    resolution: Literal["auto", "1K", "2K"] = Field(
        default="auto", description="Layer resolution tier. Auto lets the model choose."
    )
    sync_mode: bool = Field(
        default=False, description="Return media as data URLs and omit it from request history."
    )
    enable_safety_checker: bool = Field(
        default=True, description="Disabling safety checks requires account authorization."
    )


class IdeogramV46EditConfig(_IdeogramV46BaseConfig):
    app_id: ClassVar[str] = "ideogram/v4.6/edit"
    image_url: str = Field(..., description="Primary source image to edit.")
    reference_image_urls: Omittable[list[str]] = Field(
        max_length=4,
        description=(
            "Up to four references plus the primary source, or three references plus the "
            "primary source and mask."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    mask_url: str | None = Field(
        default=None,
        description=(
            "Mask matching the source dimensions. Black edits, white preserves. Must contain "
            "both regions after rounding."
        ),
    )
    edit_precision: Literal["regular", "high"] = Field(
        default="regular",
        description=(
            "regular uses Generate; high uses Precise Edit with unchanged-pixel restoration. "
            "Both always prepare structured edit instructions."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    context_window: Literal["none", "auto"] = Field(
        default="none",
        description=(
            "Region to edit with high edit_precision. none edits the whole image, downscaled "
            "to at most 4194304 pixels. auto requires mask_url and fits the region around the "
            "mask; an oversized mask falls back to whole-image editing. Set context_window_box "
            "instead to pick the region yourself. Localized edits preserve the original image "
            "resolution and every pixel outside the region."
        ),
    )
    context_window_box: IdeogramV46ContextWindowBox | None = Field(
        default=None,
        description=(
            "Explicit region to edit with high edit_precision, in source pixels with exclusive "
            "x_max/y_max. Must lie inside the image, measure at least 256 pixels per side, "
            "cover at most 4194304 pixels, and have an aspect ratio within 1:6 and 6:1. A mask "
            "may select only pixels inside it. Cannot be combined with context_window auto. "
            "Leave unset to edit the whole image."
        ),
    )
    quality: Literal["very_low", "low", "medium", "high"] = Field(
        default="medium",
        description="Quality tier for either edit precision. Defaults to medium.",
        json_schema_extra={"ui": {"important": True}},
    )
    image_size: IdeogramV46ImageSize | Literal["auto"] | IdeogramV4ImageSizePreset = Field(
        default="auto",
        description=(
            "auto preserves source geometry. Only unmasked regular edits accept named presets "
            "or custom sizes: dimensions >=256, multiples of 32, at most 4096 per side, ratio "
            "<=6:1. very_low quality rejects a custom size larger than 2048x2048 in area. Named "
            "presets use standard fal dimensions. Outputs larger than 2048x2048 in area are "
            "billed at the 4K price."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    background: Literal["transparent", "opaque"] | None = Field(
        default=None,
        description=(
            "Regular edits only. transparent returns an image with an alpha channel; opaque "
            "forces a solid background. Leave unset for the model default."
        ),
    )

    @model_validator(mode="after")
    def validate_edit_options(self) -> IdeogramV46EditConfig:
        if self.mask_url is not None and len(self.reference_image_urls or []) > 3:
            raise FieldRuleError(
                "{0} allows at most 3 images when {1} is set, but it has {count}. "
                "Remove images from {0}, or leave {1} empty.",
                "reference_image_urls",
                "mask_url",
                count=len(self.reference_image_urls or []),
            )
        if self.context_window == "auto":
            if self.mask_url is None:
                raise FieldRuleError(
                    '{0} "auto" requires {1}. Write a value in {1}, or choose another {0}.',
                    "context_window",
                    "mask_url",
                )
            if self.context_window_box is not None:
                raise FieldRuleError(
                    '{0} cannot be combined with {1} "auto". '
                    "Leave {0} empty, or choose another {1}.",
                    "context_window_box",
                    "context_window",
                )
        if self.image_size != "auto" and (
            self.mask_url is not None or self.edit_precision != "regular"
        ):
            raise FieldRuleError(
                '{0} must be "auto" when {1} is set or {2} is not "regular". '
                'Set {0} to "auto", or leave {1} empty and set {2} to "regular".',
                "image_size",
                "mask_url",
                "edit_precision",
            )
        if self.background is not None and self.edit_precision != "regular":
            raise FieldRuleError(
                '{0} works only when {1} is "regular". Leave {0} empty, or set {1} to "regular".',
                "background",
                "edit_precision",
            )
        return self

    @model_validator(mode="after")
    def validate_context_window_box(self) -> Self:
        box = self.context_window_box
        if box is None:
            return self
        width, height = box.x_max - box.x_min, box.y_max - box.y_min
        problem = (
            "each side must be at least 256 pixels"
            if min(width, height) < 256
            else "it may cover at most 4194304 pixels"
            if width * height > 4194304
            else "its aspect ratio must be within 1:6 and 6:1"
            if max(width, height) > 6 * min(width, height)
            else None
        )
        if problem:
            raise FieldRuleError(
                "{0} is {width}x{height} pixels, but {problem}. Change the edges of {0}.",
                "context_window_box",
                width=width,
                height=height,
                problem=problem,
            )
        return self


class IdeogramV4InstantConfig(FalModel):
    output_modalities = ("image",)
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "ideogram/v4/instant"
    prompt: str = Field(
        ...,
        description="The prompt to generate an image from.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    expansion_model: Literal["None", "Medium"] = Field(
        default="Medium",
        description=(
            "Which model expands the prompt. 'None' disables expansion; "
            "'Medium' uses the fast magic prompt model."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    image_size: IdeogramV4ImageSizePreset | IdeogramV4FastImageSize = Field(
        default="square_hd",
        description="The resolution of the generated image.",
        json_schema_extra={"ui": {"important": True}},
    )
    num_images: int = Field(
        default=1,
        ge=1,
        le=4,
        description="Number of images to generate.",
    )
    seed: int | None = Field(
        default=None,
        description=(
            "The seed to use for generation. If not provided, a random seed will be used."
        ),
    )
    sync_mode: bool = Field(
        default=False,
        description="If `True`, the image is returned as a data URI and is not stored.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description=(
            "If set to true, the safety checker will be enabled. Disabling it requires "
            "account authorization; unauthorized requests are always checked."
        ),
    )
    output_format: Literal["jpeg", "png"] = Field(
        default="jpeg",
        description="The format of the generated image.",
    )


class IdeogramV4FastConfig(IdeogramV4InstantConfig):
    app_id: ClassVar[str] = "ideogram/v4/fast"
    rendering_speed: Literal["TURBO", "BALANCED", "QUALITY"] = Field(
        default="BALANCED",
        description="The rendering speed to use. Faster speeds use fewer denoising steps.",
        json_schema_extra={"ui": {"important": True}},
    )


class _IdeogramV4StandardConfig(IdeogramV4Config):
    seed: int | None = Field(
        default=None,
        description=(
            "The seed to use for generation. If not provided, a random seed will be used."
        ),
    )
    sync_mode: bool = Field(
        default=False,
        description="If `True`, the image is returned as a data URI and is not stored.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description=(
            "If set to true, the safety checker will be enabled. Disabling it requires "
            "account authorization; unauthorized requests are always checked."
        ),
    )


class IdeogramV4LoRAInput(FalModel):
    path: str = Field(
        ...,
        description="URL to an Ideogram V4 LoRA weights file (.safetensors).",
    )
    scale: float = Field(
        default=1.0,
        ge=0,
        le=4,
        description="Scale factor for the LoRA weights.",
    )


IdeogramV4LoRAWeights = Annotated[
    list[IdeogramV4LoRAInput],
    Field(max_length=3, description="List of LoRA weights to apply (maximum 3)."),
]


class IdeogramV4LoraConfig(_IdeogramV4StandardConfig):
    app_id: ClassVar[str] = "ideogram/v4/lora"
    loras: IdeogramV4LoRAWeights = Field(
        default_factory=list,
        json_schema_extra={"ui": {"important": True}},
    )


class IdeogramV4ImageToImageConfig(_IdeogramV4StandardConfig):
    app_id: ClassVar[str] = "ideogram/v4/image-to-image"
    image_size: IdeogramV4ImageSizePreset | Literal["auto"] | IdeogramV4ImageSize = Field(
        default="auto",
        description=(
            "The output image size. Use 'auto' to match the input image size "
            "(capped at ~25MP, up to 8192px per side)."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    image_url: str = Field(
        ...,
        description="URL of the input image for image-to-image generation.",
    )
    strength: float = Field(
        default=0.8,
        ge=0,
        le=1,
        description=(
            "How much to transform the input image. 1.0 ignores the input image entirely; "
            "lower values stay closer to it."
        ),
        json_schema_extra={"ui": {"important": True}},
    )


class IdeogramV4ImageToImageLoraConfig(IdeogramV4ImageToImageConfig):
    app_id: ClassVar[str] = "ideogram/v4/image-to-image/lora"
    loras: IdeogramV4LoRAWeights = Field(
        default_factory=list,
        json_schema_extra={"ui": {"important": True}},
    )


class IdeogramV4TilingConfig(_IdeogramV4StandardConfig):
    app_id: ClassVar[str] = "ideogram/v4/tiling"
    image_size: IdeogramV4ImageSizePreset | IdeogramV4ImageSize = Field(
        default="square_hd",
        description="The resolution of the generated seamlessly tileable image.",
        json_schema_extra={"ui": {"important": True}},
    )
    image_url: str | None = Field(
        default=None,
        description=(
            "Optional URL of an image. When provided without `mask_url`, performs "
            "image-to-image tiling; with `mask_url`, performs inpainting tiling."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    mask_url: str | None = Field(
        default=None,
        description=(
            "Optional URL of a mask image for inpainting tiling. White regions are "
            "regenerated, black regions are preserved. Requires `image_url`."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    strength: float = Field(
        default=0.8,
        ge=0,
        le=1,
        description=(
            "How much to transform the input image. Only used when `image_url` is provided."
        ),
    )
    tiling_mode: Literal["both", "horizontal", "vertical"] = Field(
        default="both",
        description=(
            "Tiling direction: 'both' (omnidirectional), 'horizontal' (left-right only), "
            "or 'vertical' (top-bottom only)."
        ),
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_mask_source(self) -> IdeogramV4TilingConfig:
        if self.mask_url is not None and self.image_url is None:
            raise FieldRuleError.requires("mask_url", "image_url")
        return self


class IdeogramV4TilingLoraConfig(IdeogramV4TilingConfig):
    app_id: ClassVar[str] = "ideogram/v4/tiling/lora"
    loras: IdeogramV4LoRAWeights = Field(
        default_factory=list,
        json_schema_extra={"ui": {"important": True}},
    )


class IdeogramVectorImageToVectorConfig(FalModel):
    output_modalities = ("image",)
    app_id: ClassVar[str] = "ideogram/vector/image-to-vector"
    image_url: str = Field(
        ..., description="The image to convert to SVG. JPEG, PNG or WebP, max 50MB."
    )
    mode: Literal["default", "simple"] = Field(
        default="default",
        description="`default` preserves finer details; `simple` uses fewer, simpler shapes.",
    )


class IdeogramVectorTextToVectorConfig(FalModel):
    output_modalities = ("image",)
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "ideogram/vector/text-to-vector"
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=9500,
        description="A text description of the SVG to generate.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    quality: Literal["low", "medium", "high"] = Field(
        default="medium",
        description="Generation quality. `low` is fastest, `high` is highest quality.",
    )
    num_images: int = Field(default=1, ge=1, le=8, description="Number of SVGs to generate.")
    aspect_ratio: Literal[
        "auto",
        "1:1",
        "1:4",
        "1:3",
        "1:2",
        "9:16",
        "10:16",
        "2:3",
        "3:4",
        "4:5",
        "5:4",
        "4:3",
        "3:2",
        "16:10",
        "16:9",
        "2:1",
        "3:1",
        "4:1",
    ] = Field(default="auto", description="The aspect ratio of the generated SVG.")
    seed: int | None = Field(
        default=None, ge=0, le=2147483647, description="Seed for reproducible generation."
    )
    image_urls: list[str] | None = Field(
        default=None,
        max_length=5,
        description=(
            "Optional reference images (up to 5, max 10MB each). The first image is the primary "
            "source; the others are additional references."
        ),
    )
