"""Seedream parameters migrated from falx model definitions (00425e8)."""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.providers._fal_models import FalModel, limit_image_size

SeedreamV45ImageSizePreset = Literal[
    "square_hd",
    "square",
    "portrait_4_3",
    "portrait_16_9",
    "landscape_4_3",
    "landscape_16_9",
    "auto_2K",
    "auto_4K",
]


def require_png_for_transparency(model: BaseModel) -> None:
    """A transparent background keeps its alpha channel only in PNG output."""
    if model.background == "transparent" and model.output_format != "png":
        raise FieldRuleError(
            '{0} "transparent" requires {1} "png", but {1} is "{format}". '
            'Set {1} to "png", or choose another {0}.',
            "background",
            "output_format",
            format=model.output_format,
        )


class SeedreamV45ImageSize(BaseModel):
    model_config = ConfigDict(extra="forbid")

    width: int = Field(
        default=512,
        gt=0,
        le=14142,
        description="Custom generated image width in pixels.",
    )
    height: int = Field(
        default=512,
        gt=0,
        le=14142,
        description="Custom generated image height in pixels.",
    )


class SeedreamV45Common(FalModel):
    """Shared parameters for Seedream 4.5 text and edit endpoints."""

    seed_field: ClassVar[str | None] = "seed"

    prompt: str = Field(
        ...,
        description="Text prompt used to generate or edit the image.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    image_size: SeedreamV45ImageSizePreset | SeedreamV45ImageSize = Field(
        default_factory=lambda: {"width": 2048, "height": 2048},
        validate_default=True,
        description=(
            "Size of the generated image. Use a preset name or explicit width and height object."
        ),
    )
    num_images: int = Field(
        default=1,
        ge=1,
        le=6,
        description="Number of separate model generations to run with the prompt.",
    )
    max_images: int = Field(
        default=1,
        ge=1,
        le=6,
        description="Maximum images the model may return for each generation.",
    )
    seed: int | None = Field(
        default=None,
        description="Random seed to control image generation stochasticity.",
    )
    sync_mode: bool = Field(
        default=False,
        description=(
            "When true, generated media is returned as a data URI and is not available "
            "in request history."
        ),
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Enables the safety checker for the request.",
    )

    @model_validator(mode="after")
    def validate_custom_image_size(self) -> SeedreamV45Common:
        # fal's OpenAPI: "Width and height must be between 1920 and 4096, or total number of
        # pixels must be between 2560*1440 and 4096*4096."
        size = self.image_size
        if not isinstance(size, SeedreamV45ImageSize):
            return self
        sides = all(1920 <= side <= 4096 for side in (size.width, size.height))
        if not sides and not 2560 * 1440 <= size.width * size.height <= 4096 * 4096:
            raise FieldRuleError(
                "{0} and {1} are {width}x{height} pixels, but both must be between 1920 and "
                "4096, or they must give between 3686400 and 16777216 pixels. Change {0} or {1}.",
                ("image_size", "width"),
                ("image_size", "height"),
                width=size.width,
                height=size.height,
            )
        return self


class SeedreamV45TextToImageConfig(SeedreamV45Common):
    app_id: ClassVar[str] = "fal-ai/bytedance/seedream/v4.5/text-to-image"


class SeedreamV45EditConfig(SeedreamV45Common):
    app_id: ClassVar[str] = "fal-ai/bytedance/seedream/v4.5/edit"
    prompt: str = Field(
        ...,
        description="Text prompt used to edit the input images.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    image_urls: list[str] = Field(
        ...,
        description=(
            "List of URLs of input images for editing. Presently, up to 10 image inputs "
            "are allowed. If over 10 images are sent, only the last 10 will be used."
        ),
    )

    @model_validator(mode="after")
    def validate_total_input_and_output_images(self) -> SeedreamV45EditConfig:
        total_images = len(self.image_urls) + self.num_images * self.max_images
        if total_images > 15:
            raise FieldRuleError(
                "The images in {0} and the output images ({1} times {2}) must total at most 15, "
                "but they total {total}. Remove images from {0}, or lower {1} or {2}.",
                "image_urls",
                "num_images",
                "max_images",
                total=total_images,
            )
        return self


SeedreamV5ProImageSizePreset = Literal[
    "square_hd",
    "square",
    "portrait_4_3",
    "portrait_16_9",
    "landscape_4_3",
    "landscape_16_9",
    "auto_1K",
    "auto_1.5K",
    "auto_2K",
]


class SeedreamV5ProImageSize(BaseModel):
    model_config = ConfigDict(extra="forbid")

    width: int = Field(
        default=1024,
        gt=0,
        le=14142,
        description="The width of the generated image.",
    )
    height: int = Field(
        default=1024,
        gt=0,
        le=14142,
        description="The height of the generated image.",
    )


class SeedreamV5ProCommon(FalModel):
    """Shared parameters for Seedream 5.0 Pro text and edit endpoints."""

    # The stated total pixels; Seedream 5.5 allows more.
    max_image_area: ClassVar[int] = 4624220

    prompt: str = Field(
        ...,
        description="Text prompt used to generate or edit the image.",
    )
    image_size: SeedreamV5ProImageSize | SeedreamV5ProImageSizePreset = Field(
        default="auto_2K",
        description=(
            "The size of the generated image. Total pixels must be between "
            "921600 and 4624220, with aspect ratio between 1/16 and 16."
        ),
    )
    num_images: int = Field(
        default=1,
        ge=1,
        le=6,
        description="Number of separate model generations to run with the prompt.",
    )
    output_format: Literal["jpeg", "png"] = Field(
        default="jpeg",
        description="The file format of the generated image.",
    )
    sync_mode: bool = Field(
        default=False,
        description=(
            "When true, generated media is returned as a data URI and is not available "
            "in request history."
        ),
    )
    enable_safety_checker: bool = Field(
        default=True,
        description=(
            "Enables the safety checker. Disabling it requires account authorization; "
            "unauthorized requests are always checked."
        ),
    )

    @model_validator(mode="after")
    def validate_custom_image_size(self) -> SeedreamV5ProCommon:
        limit_image_size(self, min_area=921600, max_area=self.max_image_area, max_ratio=16)
        return self


class SeedreamV5ProGenerationCommon(SeedreamV5ProCommon):
    """Additional generation options for Seedream 5 Pro text and edit endpoints."""

    watermark: bool = Field(
        default=False,
        description="Whether to add the provider's visible watermark.",
    )
    enhance_prompt_mode: Literal["standard", "fast"] = Field(
        default="standard",
        description=(
            "Prompt optimization mode. `standard` prioritizes image quality; `fast` reduces "
            "generation time."
        ),
    )


SeedreamV5FlashImageSizePreset = Literal[
    "square_hd",
    "square",
    "portrait_4_3",
    "portrait_16_9",
    "landscape_4_3",
    "landscape_16_9",
    "auto_1K",
    "auto_1.5K",
    "auto_2K",
]


class SeedreamV5FlashCommon(SeedreamV5ProCommon):
    """Shared generation parameters for Seedream 5 Flash and Pro US."""

    image_size: SeedreamV5ProImageSize | SeedreamV5FlashImageSizePreset = Field(
        default="auto_2K",
        description=(
            "The size of the generated image. Total pixels must be between "
            "921600 and 4624220, with aspect ratio between 1/16 and 16."
        ),
    )
    watermark: bool = Field(
        default=False,
        description="Whether to add the provider's visible watermark.",
    )


class SeedreamV55Common(SeedreamV5FlashCommon):
    """Shared generation parameters for Seedream 5.5 text and edit endpoints."""

    max_image_area: ClassVar[int] = 8294400

    image_size: SeedreamV5ProImageSize | SeedreamV5FlashImageSizePreset = Field(
        default="auto_2K",
        description=(
            "The size of the generated image. Total pixels must be between "
            "921600 and 8294400, with aspect ratio between 1/16 and 16."
        ),
    )

    output_format: Literal["jpeg", "png"] = Field(
        default="png",
        description="The file format of the generated image.",
    )
    background: Literal["auto", "opaque", "transparent"] = Field(
        default="auto",
        description=(
            "`auto` lets the model choose from the prompt and output format. "
            "`transparent` returns an RGBA image and requires `output_format=png`."
        ),
    )
    sync_mode: bool = Field(
        default=False,
        description=(
            "If `True`, the media will be returned as a data URI and the output data "
            "won't be available in the request history."
        ),
    )
    enable_safety_checker: bool = Field(
        default=True,
        description=(
            "If set to true, the safety checker will be enabled. Disabling it requires "
            "account authorization; unauthorized requests are always checked."
        ),
    )

    @model_validator(mode="after")
    def validate_transparent_output(self) -> SeedreamV55Common:
        require_png_for_transparency(self)
        return self


class SeedreamV55EditConfig(SeedreamV55Common):
    app_id: ClassVar[str] = "bytedance/seedream/v5.5/edit"
    prompt: str = Field(
        ...,
        description="The text prompt used to edit the image.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    image_urls: list[str] = Field(
        ...,
        description=(
            "List of URLs of input reference images. Up to 10 images are supported; "
            "if more are sent, only the last 10 are used."
        ),
    )


class SeedreamV5FlashLayerizeConfig(FalModel):
    app_id: ClassVar[str] = "bytedance/seedream/v5/flash/layerize"
    prompt: str = Field(
        default="",
        description=(
            "Optional instructions describing which elements to separate. When empty, "
            "the model automatically separates the major elements. Normalized "
            "<bbox>left top right bottom</bbox> tags may be used for precise coordinate "
            "targeting."
        ),
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    image_url: str = Field(
        ...,
        description=(
            "URL of the image to decompose into a base image and independently editable "
            "layers. The image must contain between 512x512 and 6000x6000 total pixels, "
            "have an aspect ratio between 1/16 and 16, and be no larger than 30 MB."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    image_size: Literal["auto", "auto_1K", "auto_1.5K", "auto_2K"] = Field(
        default="auto",
        description=(
            "Resolution tier for the output base image and layers. auto adapts to the "
            "input image while preserving each element's aspect ratio."
        ),
    )
    output_format: Literal["jpeg", "png"] = Field(
        default="png",
        description="Format of the base image. Separated layers always use PNG.",
    )
    watermark: bool = Field(
        default=False,
        description="Whether to add the provider's visible watermark.",
    )
    sync_mode: bool = Field(
        default=False,
        description=(
            "When true, generated media is returned as a data URI and is not available "
            "in request history."
        ),
    )
    enable_safety_checker: bool = Field(
        default=True,
        description=(
            "Enables the safety checker. Disabling it requires account authorization; "
            "unauthorized requests are always checked."
        ),
    )


class SeedreamV55LayerizeConfig(SeedreamV5FlashLayerizeConfig):
    app_id: ClassVar[str] = "bytedance/seedream/v5.5/layerize"
    prompt: str = Field(
        default="",
        description=(
            "Optional instructions describing which elements to separate. When empty, "
            "the model automatically separates the major elements. Normalized "
            "`<bbox>left top right bottom</bbox>` tags may be used for precise "
            "coordinate targeting."
        ),
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    image_size: Literal["auto", "auto_1K", "auto_1.5K", "auto_2K"] = Field(
        default="auto",
        description=(
            "Resolution tier for the output base image and layers. `auto` adapts to "
            "the input image while preserving each element's aspect ratio."
        ),
    )
    max_images: int = Field(
        default=30,
        ge=2,
        le=100,
        description=(
            "Maximum number of output images, including the base image. Higher values "
            "usually produce a finer decomposition. Above 30, images are always "
            "returned as URLs and `sync_mode` is ignored."
        ),
    )
    enable_text_recognition: bool = Field(
        default=False,
        description=(
            "If `True`, formatted text layers include a rich-text OCR result in `text_recognition`."
        ),
    )
    sync_mode: bool = Field(
        default=False,
        description=(
            "If `True`, the media will be returned as a data URI and the output data "
            "won't be available in the request history."
        ),
    )
    enable_safety_checker: bool = Field(
        default=True,
        description=(
            "If set to true, the safety checker will be enabled. Disabling it requires "
            "account authorization; unauthorized requests are always checked."
        ),
    )


class SeedreamV55TextToImageConfig(SeedreamV55Common):
    app_id: ClassVar[str] = "bytedance/seedream/v5.5/text-to-image"
    prompt: str = Field(
        ...,
        description="The text prompt used to generate the image.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )


class SeedreamV5FlashEditConfig(SeedreamV5FlashCommon):
    app_id: ClassVar[str] = "bytedance/seedream/v5/flash/edit"
    prompt: str = Field(
        ...,
        description="The text prompt used to edit the image.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    background: Literal["opaque", "transparent"] = Field(
        default="opaque",
        description=(
            "Use `transparent` with exactly one alpha-channel reference and PNG output "
            "to preserve transparency."
        ),
    )
    image_urls: list[str] = Field(
        ...,
        description=(
            "List of URLs of input reference images. Up to 10 images are supported; "
            "if more are sent, only the last 10 are used."
        ),
    )

    @model_validator(mode="after")
    def validate_transparent_output(self) -> SeedreamV5FlashEditConfig:
        require_png_for_transparency(self)
        return self


class SeedreamV5FlashTextToImageConfig(SeedreamV5FlashCommon):
    app_id: ClassVar[str] = "bytedance/seedream/v5/flash/text-to-image"
    prompt: str = Field(
        ...,
        description="The text prompt used to generate the image.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )


SeedreamV5LiteImageSizePreset = Literal[
    "square_hd",
    "square",
    "portrait_4_3",
    "portrait_16_9",
    "landscape_4_3",
    "landscape_16_9",
    "auto_2K",
    "auto_3K",
    "auto_4K",
]


class SeedreamV5LiteImageSize(BaseModel):
    model_config = ConfigDict(extra="forbid")

    width: int = Field(
        default=512,
        gt=0,
        le=16384,
        description="Custom generated image width in pixels.",
    )
    height: int = Field(
        default=512,
        gt=0,
        le=16384,
        description="Custom generated image height in pixels.",
    )


class SeedreamV5LiteCommon(FalModel):
    """Shared parameters for Seedream 5.0 Lite text and edit endpoints."""

    prompt: str = Field(
        ...,
        description="Text prompt used to generate or edit the image.",
    )
    image_size: SeedreamV5LiteImageSizePreset | SeedreamV5LiteImageSize = Field(
        default="auto_2K",
        description=(
            "The size of the generated image. Custom dimensions within the provider's "
            "pixel and aspect limits are sent unchanged. Other sizes use compatible "
            "scaling. The provider's native pixel range is 2560x1440 to 4096x4096, "
            "with aspect ratio between 1/16 and 16."
        ),
    )
    num_images: int = Field(
        default=1,
        ge=1,
        le=6,
        description="Number of separate model generations to run with the prompt.",
    )
    max_images: int = Field(
        default=1,
        ge=1,
        le=15,
        description=(
            "Maximum images per generation in sequential mode. Ignored when sequential "
            "generation is disabled. Combined input references and outputs per generation "
            "cannot exceed 15."
        ),
    )
    sync_mode: bool = Field(
        default=False,
        description=(
            "When true, generated media is returned as a data URI and is not available "
            "in request history."
        ),
    )
    enable_safety_checker: bool = Field(
        default=True,
        description=(
            "Enables the safety checker. Disabling it requires account authorization; "
            "unauthorized requests are always checked."
        ),
    )
    output_format: Literal["jpeg", "png"] = Field(
        default="jpeg",
        description="The file format of the generated images.",
    )
    watermark: bool = Field(
        default=False,
        description="Whether to add the provider's visible watermark.",
    )
    sequential_image_generation: Literal["auto", "disabled"] | None = Field(
        default=None,
        description=(
            "Generate related images with auto, or one image per generation with disabled. "
            "When omitted, values of max_images above one enable auto."
        ),
    )


class SeedreamV5LiteTextToImageConfig(SeedreamV5LiteCommon):
    app_id: ClassVar[str] = "fal-ai/bytedance/seedream/v5/lite/text-to-image"
    prompt: str = Field(
        ...,
        description="Text prompt used to generate the image.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    return_byteplus_urls: bool = Field(
        default=False,
        description=(
            "When true, return BytePlus trusted URLs for generated images. fal notes these "
            "URLs expire in 24 hours."
        ),
    )


class SeedreamV5LiteEditConfig(SeedreamV5LiteCommon):
    app_id: ClassVar[str] = "fal-ai/bytedance/seedream/v5/lite/edit"
    prompt: str = Field(
        ...,
        description="Text prompt used to edit the input images.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    image_urls: list[str] = Field(
        ...,
        description=(
            "List of URLs of input images for editing. When more than 10 references "
            "are provided, only the last 10 are used."
        ),
    )

    @model_validator(mode="after")
    def validate_references_and_outputs(self) -> SeedreamV5LiteEditConfig:
        references = min(len(self.image_urls), 10)
        outputs = 1 if self.sequential_image_generation == "disabled" else self.max_images
        if references + outputs > 15:
            raise FieldRuleError(
                "The {references} references in {0} and the {outputs} outputs in {1} total "
                "{total}, but one generation may have at most 15. "
                "Remove images from {0}, or lower {1}.",
                "image_urls",
                "max_images",
                references=references,
                outputs=outputs,
                total=references + outputs,
            )
        return self


class SeedreamV5ProEditConfig(SeedreamV5ProGenerationCommon):
    app_id: ClassVar[str] = "bytedance/seedream/v5/pro/edit"
    prompt: str = Field(
        ...,
        description="The text prompt used to edit the image.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    background: Literal["opaque", "transparent"] = Field(
        default="opaque",
        description=(
            "Use `transparent` with exactly one alpha-channel reference and PNG output "
            "to preserve transparency."
        ),
    )
    image_urls: list[str] = Field(
        ...,
        description=(
            "List of URLs of input reference images. Up to 10 images are supported; "
            "if more are sent, only the last 10 are used."
        ),
    )

    @model_validator(mode="after")
    def validate_transparent_output(self) -> SeedreamV5ProEditConfig:
        require_png_for_transparency(self)
        return self


class SeedreamV5ProLayerizeConfig(FalModel):
    app_id: ClassVar[str] = "bytedance/seedream/v5/pro/layerize"
    prompt: str = Field(
        default="",
        description=(
            "Optional instructions describing which elements to separate. When empty, "
            "the model automatically separates the major elements. Normalized "
            "<bbox>left top right bottom</bbox> tags may be used for precise coordinate "
            "targeting."
        ),
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    image_url: str = Field(
        ...,
        description=(
            "URL of the image to decompose into a base image and independently editable "
            "layers. The image must contain between 512x512 and 6000x6000 total pixels, "
            "have an aspect ratio between 1/16 and 16, and be no larger than 30 MB."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    image_size: Literal["auto", "auto_1K", "auto_1.5K", "auto_2K"] = Field(
        default="auto",
        description=(
            "Resolution tier for the output base image and layers. auto adapts to the "
            "input image while preserving each element's aspect ratio."
        ),
    )
    output_format: Literal["jpeg", "png"] = Field(
        default="png",
        description="Format of the base image. Separated layers always use PNG.",
    )
    watermark: bool = Field(
        default=False,
        description="Whether to add the provider's visible watermark.",
    )
    sync_mode: bool = Field(
        default=False,
        description=(
            "When true, generated media is returned as a data URI and is not available "
            "in request history."
        ),
    )
    enable_safety_checker: bool = Field(
        default=True,
        description=(
            "Enables the safety checker. Disabling it requires account authorization; "
            "unauthorized requests are always checked."
        ),
    )
    enhance_prompt_mode: Literal["standard", "fast"] = Field(
        default="standard",
        description=(
            "Prompt optimization mode. standard prioritizes image quality; fast reduces "
            "generation time."
        ),
    )


class SeedreamV5ProTextToImageConfig(SeedreamV5ProGenerationCommon):
    app_id: ClassVar[str] = "bytedance/seedream/v5/pro/text-to-image"
    prompt: str = Field(
        ...,
        description="The text prompt used to generate the image.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )


class SeedreamV5ProUsEditConfig(SeedreamV5FlashEditConfig):
    app_id: ClassVar[str] = "bytedance/seedream/v5/pro/us/edit"
    enhance_prompt_mode: Literal["standard", "fast"] = Field(
        default="standard",
        description=(
            "Prompt optimization mode. standard prioritizes image quality; fast reduces "
            "generation time."
        ),
    )


class SeedreamV5ProUsTextToImageConfig(SeedreamV5FlashTextToImageConfig):
    app_id: ClassVar[str] = "bytedance/seedream/v5/pro/us/text-to-image"
    enhance_prompt_mode: Literal["standard", "fast"] = Field(
        default="standard",
        description=(
            "Prompt optimization mode. standard prioritizes image quality; fast reduces "
            "generation time."
        ),
    )
