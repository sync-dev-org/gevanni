"""Marketing Studio campaign image generation and editing."""

from typing import Literal, Self

from pydantic import Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.inputs import input_mime
from gevanni.core.providers._higgs_models import HiggsfieldModel, HiggsfieldURL

_UUID_PATTERN = r"^[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$"
_REFERENCE_IMAGE_TYPES = {"image/jpeg", "image/jpg", "image/png", "image/webp"}

_ExtendedQuality = Literal["low", "medium", "high", "xhigh", "max"]


class _MarketingStudioImage(HiggsfieldModel):
    output_modalities = ("image",)
    prompt: str = Field(
        min_length=1,
        max_length=5000,
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    preset_id: str = Field(
        default_factory=lambda: None,
        pattern=_UUID_PATTERN,
        description="Marketing Studio preset ID required for prompt enhancement.",
        json_schema_extra={"format": "uuid"},
    )
    image_urls: list[HiggsfieldURL] = Field(
        default_factory=list,
        min_length=0,
        max_length=16,
        description="For enhancement, put the product first and the optional person second.",
        json_schema_extra={"ui": {"important": True}},
    )
    moderation: Literal["auto", "low"] = "auto"
    resolution: Literal["1k", "2k", "4k"] = Field(
        default="2k",
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: Literal["auto", "1:1", "3:2", "2:3", "4:3", "3:4", "16:9", "9:16", "21:9"] = (
        Field(default="auto", json_schema_extra={"ui": {"important": True}})
    )
    enhance_prompt: bool = Field(
        default=False,
        description="Enhance the prompt using a preset and product reference.",
    )

    @model_validator(mode="after")
    def _validate_reference_image_types(self) -> Self:
        for index, reference in enumerate(self.image_urls):
            if isinstance(reference, str):
                continue
            mime = input_mime(reference)
            if mime not in _REFERENCE_IMAGE_TYPES:
                raise FieldRuleError(
                    "{0} has local MIME type {mime}. Use a JPEG, PNG or WebP file in {0}.",
                    ("image_urls", index),
                    mime=mime or "unknown",
                )
        return self

    @model_validator(mode="after")
    def _validate_enhancement_references(self) -> Self:
        if self.enhance_prompt:
            if self.preset_id is None:
                raise FieldRuleError(
                    "{0} requires {1}. Select a preset in {1}, or set {0} to false.",
                    "enhance_prompt",
                    "preset_id",
                )
            if not 1 <= len(self.image_urls) <= 2:
                raise FieldRuleError(
                    "{0} requires one or two references in {1}. Supply one or two images in {1}, "
                    "or set {0} to false.",
                    "enhance_prompt",
                    "image_urls",
                )
        return self


class MarketingStudioImage(_MarketingStudioImage):
    """Generate or edit a campaign image with optional preset-based prompt enhancement."""

    app_id = "marketing-studio/image"

    quality: Literal["low", "medium", "high"] = "high"

    @model_validator(mode="after")
    def _validate_enhancement_quality(self) -> Self:
        if self.enhance_prompt and self.quality != "high":
            raise FieldRuleError(
                '{0} requires {1} "high". Set {1} to "high", or set {0} to false.',
                "enhance_prompt",
                "quality",
            )
        return self


class MarketingStudioImageFlare(_MarketingStudioImage):
    """Generate or edit a Marketing Studio image with the Flare renderer."""

    app_id = "marketing-studio/image/flare"

    quality: _ExtendedQuality = "high"


class MarketingStudioImageSunburst(_MarketingStudioImage):
    """Generate or edit a Marketing Studio image with the Sunburst renderer."""

    app_id = "marketing-studio/image/sunburst"

    quality: _ExtendedQuality = "high"
