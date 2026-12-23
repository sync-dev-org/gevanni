"""Krea endpoint parameters migrated from falx (00425e8)."""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import Any, ClassVar, Literal, Self
from urllib.parse import urlparse

from pydantic import Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.providers._fal_models import FalModel, Omittable, limit_image_size

Krea3ImageSizePreset = Literal[
    "square_hd",
    "square",
    "portrait_4_3",
    "portrait_16_9",
    "landscape_4_3",
    "landscape_16_9",
    "auto",
]


KREA3_IMAGE_SIZE_LIMITS = {
    "min_width": 256,
    "multiple_of": 16,
    "max_height": 3200,
    "max_area": 4220160,
    "max_width": 3200,
    "min_height": 256,
}


class Krea3ImageSize(FalModel):
    width: int = Field(
        default=512,
        ge=256,
        le=3200,
        description="The width of the generated image.",
    )
    height: int = Field(
        default=512,
        ge=256,
        le=3200,
        description="The height of the generated image.",
    )


class Krea3LoRAInput(FalModel):
    path: str = Field(
        ...,
        description="HTTPS URL of the LoRA weights. Only .safetensors files are accepted.",
    )
    scale: float = Field(
        default=1.0,
        ge=0,
        le=4,
        description="Scale factor for LoRA application (0.0 to 4.0).",
    )


class Krea3LoraConfig(FalModel):
    loras: list[Krea3LoRAInput] = Field(
        default_factory=list,
        max_length=3,
        description=(
            "LoRA weights to apply (maximum 3), in the Krea 3 trainer, PEFT or kohya format. "
            "A file without alpha tensors is applied with alpha equal to its rank, "
            "as diffusers does."
        ),
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_safetensors_paths(self) -> Self:
        # The description: "Only .safetensors files are accepted." Only a URL that names
        # another file type is refused; a URL without an extension may still serve one.
        for index, lora in enumerate(self.loras):
            suffix = PurePosixPath(urlparse(lora.path).path).suffix.lower()
            if suffix and suffix != ".safetensors":
                raise FieldRuleError(
                    '{0} names a "{suffix}" file, but only .safetensors files are accepted. '
                    "Write the URL of a .safetensors file in {0}.",
                    ("loras", index, "path"),
                    suffix=suffix,
                )
        return self


class Krea3Common(FalModel):
    output_modalities = ("image",)
    seed_field: ClassVar[str | None] = "seed"

    negative_prompt: str = Field(
        default="",
        max_length=1024,
        description="What to keep out of the image.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    output_format: Literal["png", "jpeg"] = Field(
        default="png",
        description="Output image format.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description=(
            "Check output images for unsafe content. Disabling requires account authorization."
        ),
    )
    sync_mode: bool = Field(
        default=False,
        description="Return images as data URIs instead of saving them in request history.",
    )
    seed: int | None = Field(
        default=None,
        description="Latent noise seed. Use a new seed when editing a previous output again.",
    )
    image_size: Krea3ImageSize | Krea3ImageSizePreset = Field(
        default="auto",
        description=(
            "Output size, rounded up to multiples of 16, at most 4,220,160 total pixels "
            "(1680×2512). auto lets the prompt expander pick the aspect ratio at about 2048×2048."
        ),
        json_schema_extra={"x-fal": KREA3_IMAGE_SIZE_LIMITS, "ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_custom_image_size(self) -> Self:
        # The description and fal's page state at most 4,220,160 pixels (1680x2512).
        limit_image_size(self, max_area=4220160)
        return self


class Krea3EditRegion(FalModel):
    image_idx: int = Field(
        ...,
        ge=0,
        description="Zero-based index into image_urls.",
    )
    x: float = Field(
        ...,
        ge=0,
        lt=1,
        description="Left edge as a fraction of image width.",
    )
    y: float = Field(
        ...,
        ge=0,
        lt=1,
        description="Top edge as a fraction of image height.",
    )
    width: float = Field(
        ...,
        gt=0,
        le=1,
        description="Width as a fraction of image width.",
    )
    height: float = Field(
        ...,
        gt=0,
        le=1,
        description="Height as a fraction of image height.",
    )
    label: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        pattern=r"^[^\s@]+$",
        description="Refer to this region as @label. Defaults to its one-based position.",
    )
    note: str = Field(
        default="",
        max_length=5000,
        description="Edit instruction for this region; may reference other @labels.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )


class Krea3EditConfig(Krea3Common):
    schema_example_parameters: ClassVar[dict[str, Any]] = {"prompt": "<your prompt here>"}

    app_id: ClassVar[str] = "krea/v3/edit"
    prompt: str = Field(
        default="",
        max_length=5000,
        description=(
            "Edit instruction. Refer to images as <image-1>, <image-2>, ... and regions as @label. "
            "May be omitted when a region has a note."
        ),
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    reasoning_level: Literal["medium", "high", "ultra"] = Field(
        default="medium",
        description=(
            "How much effort the prompt expander spends reasoning about the given editing task. "
            "Higher reasoning effort means slower generation time. `medium` is Krea's fast mode, "
            "`high` is Krea's high mode and `ultra` is Krea's ultra mode."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    image_urls: list[str] = Field(
        ...,
        min_length=1,
        max_length=8,
        description="Reference images to edit or combine (1-8). Order sets the <image-N> tags.",
    )
    regions: Omittable[list[Krea3EditRegion]] = Field(
        max_length=24,
        description=(
            "Bounding boxes on reference images, with optional labels and editing notes. "
            "Requires high or ultra reasoning."
        ),
    )
    regional_edit: bool | None = Field(
        default=None,
        description=(
            "With high or ultra reasoning, true preserves pixels outside the edit regions on the "
            "chosen canvas; false disables automatic region cropping and preservation. Omit to "
            "retain automatic preservation. With image_size=auto, keeps the canvas dimensions; "
            "an explicit image_size preserves the resized input. Billing uses the generated "
            "render dimensions. Use PNG for lossless output."
        ),
    )

    @model_validator(mode="after")
    def validate_edit_instructions(self) -> Self:
        count = len(self.image_urls)
        for index, region in enumerate(self.regions or []):
            if region.image_idx >= count:
                raise FieldRuleError(
                    "{0} is {image}, but {1} holds {count} {images}, counted from 0. "
                    "Use an index below {count} in {0}, or add images to {1}.",
                    ("regions", index, "image_idx"),
                    "image_urls",
                    image=region.image_idx,
                    count=count,
                    images="image" if count == 1 else "images",
                )
        if self.regions and self.reasoning_level == "medium":
            raise FieldRuleError(
                '{0} require {1} "high" or "ultra", but {1} is "medium". '
                'Set {1} to "high" or "ultra", or leave {0} empty.',
                "regions",
                "reasoning_level",
            )
        if not self.prompt and not any(region.note for region in self.regions or []):
            raise FieldRuleError(
                "{0} or a note in {1} is required. "
                "Write a value in {0}, or write a note in an entry of {1}.",
                "prompt",
                "regions",
            )
        return self


class Krea3EditLoraConfig(Krea3EditConfig, Krea3LoraConfig):
    app_id: ClassVar[str] = "krea/v3/edit/lora"


class Krea3TextToImageConfig(Krea3Common):
    app_id: ClassVar[str] = "krea/v3/text-to-image"
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=5000,
        description="Description of the image to generate.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    reasoning_level: Literal["medium", "high"] = Field(
        default="medium",
        description=(
            "How much effort the prompt expander spends reasoning about the given prompt. "
            "Higher reasoning effort means slower generation time. `medium` is Krea's fast mode "
            "and `high` is Krea's high mode."
        ),
        json_schema_extra={"ui": {"important": True}},
    )


class Krea3TextToImageLoraConfig(Krea3TextToImageConfig, Krea3LoraConfig):
    app_id: ClassVar[str] = "krea/v3/text-to-image/lora"
