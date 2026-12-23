"""Qwen Image 3 generation and editing."""

from typing import Literal, Self

from pydantic import Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.providers._higgs_models import HiggsfieldModel, HiggsfieldURL


class _QwenImage3(HiggsfieldModel):
    output_modalities = ("image",)
    seed_field = "seed"

    seed: int = Field(default_factory=lambda: None, ge=0, le=2147483647)
    prompt: str = Field(
        min_length=1,
        pattern=r"\S",
        description="Positive prompt or editing instruction in Chinese or English.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    resolution: Literal["1k", "2k"] = Field(
        default="1k", json_schema_extra={"ui": {"important": True}}
    )
    aspect_ratio: Literal[
        "1:1", "2:3", "3:2", "3:4", "4:3", "7:9", "9:7", "9:16", "16:9", "21:9"
    ] = Field(default="1:1", json_schema_extra={"ui": {"important": True}})
    prompt_extend: bool = Field(default=True, description="Improve the prompt before generation.")
    enable_thinking: bool = Field(
        default=True, description="Use model reasoning to improve the image."
    )
    negative_prompt: str = Field(
        default_factory=lambda: None,
        description="Content, styles, or artifacts to avoid.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )

    @model_validator(mode="after")
    def _validate_thinking(self) -> Self:
        if self.enable_thinking and not self.prompt_extend:
            raise FieldRuleError(
                "{0} requires {1} to be true. Set {1} to true, or set {0} to false.",
                "enable_thinking",
                "prompt_extend",
            )
        return self


class QwenImage3TextToImage(_QwenImage3):
    """Generate a Qwen Image 3 image from text."""

    app_id = "alibaba/qwen-image-3/text-to-image"

    prompt_extend_mode: Literal["direct", "agent"] = "direct"

    @model_validator(mode="after")
    def _require_explicit_prompt_enhancement(self) -> Self:
        supplied = self.model_fields_set
        if (
            "enable_thinking" in supplied
            and self.enable_thinking
            and "prompt_extend" not in supplied
        ):
            raise FieldRuleError(
                "{0} requires explicit true in {1}. Write true in {1} or set {0} to false.",
                "enable_thinking",
                "prompt_extend",
            )
        return self


class QwenImage3Edit(_QwenImage3):
    """Edit one to three ordered references with Qwen Image 3."""

    app_id = "alibaba/qwen-image-3/edit"

    image_urls: list[HiggsfieldURL] = Field(
        min_length=1,
        max_length=3,
        description="Ordered references for editing.",
        json_schema_extra={"ui": {"important": True}},
    )
    prompt_extend_mode: Literal["direct"] = "direct"
