"""Lyria endpoint parameters migrated from falx 00425e8."""

from __future__ import annotations

from typing import ClassVar, Self

from pydantic import Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.providers._fal_models import FalModel


class Lyria2Config(FalModel):
    output_modalities = ("audio",)
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "fal-ai/lyria2"
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        description="The text prompt describing the music you want to generate",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    negative_prompt: str = Field(
        default="low quality",
        description="A description of what to exclude from the generated audio",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    seed: int | None = Field(
        default=None,
        description=(
            "A seed for deterministic generation. If provided, the model will attempt to "
            "produce the same audio given the same prompt and other parameters."
        ),
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )


class Lyria3Config(FalModel):
    output_modalities = ("audio",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "fal-ai/lyria3"
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=5000,
        description=(
            "The text prompt describing the music you want to generate. Include genre, mood, "
            "instrumentation, tempo, and vocal style for best results. Lyria 3 supports vocals,"
            " lyrics, and multi-language generation."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    negative_prompt: str = Field(
        default="",
        deprecated=True,
        description="Negative prompting is not supported by Lyria 3.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    image_url: str | None = Field(
        default=None,
        description=(
            "Optional image URL to use as inspiration for music generation. The model will "
            "create music that matches the mood and theme of the image."
        ),
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )

    @model_validator(mode="after")
    def reject_negative_prompt(self) -> Self:
        if self.negative_prompt:
            raise FieldRuleError(
                "{0} is not supported by this model. Leave {0} empty.", "negative_prompt"
            )
        return self


class Lyria3ProConfig(Lyria3Config):
    app_id: ClassVar[str] = "fal-ai/lyria3/pro"


class Lyria35Config(Lyria3Config):
    app_id: ClassVar[str] = "google/lyria-3.5"
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=5000,
        description=(
            "The text prompt describing the music you want to generate. Include genre, mood, "
            "instrumentation, tempo, vocals, and structure for best results. Lyria 3.5 supports"
            " full-length songs up to a few minutes — use timestamps or duration hints in your "
            "prompt to control song length, e.g. 'a 2-minute track' or section markers like "
            "'[0:00-0:30] Intro: ...' / '[0:30-1:00] Verse: ...'. Supports English, German, "
            "Spanish, French, Hindi, Japanese, Korean, and Portuguese."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    negative_prompt: str = Field(
        default="",
        deprecated=True,
        description="Negative prompting is not supported by Lyria 3.5.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    image_url: str | None = Field(
        default=None,
        description=(
            "Optional image URL to use as visual inspiration for music generation. The model "
            "will create music that matches the mood and theme of the image."
        ),
    )
