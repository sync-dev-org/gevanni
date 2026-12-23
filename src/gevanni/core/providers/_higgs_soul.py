"""SOUL Standard, SOUL V2 and SOUL Cinema image generation."""

from typing import Annotated, Literal, Self

from pydantic import AfterValidator, Field, StringConstraints, TypeAdapter, model_validator
from pydantic.json_schema import JsonSchemaValue

from gevanni.core.errors import FieldRuleError
from gevanni.core.providers._higgs_models import (
    HiggsfieldIntegerEnum,
    HiggsfieldModel,
    HiggsfieldNumber,
    HiggsfieldURL,
)

_UUID_PATTERN = r"^[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$"
_UUID = Annotated[str, Field(pattern=_UUID_PATTERN, json_schema_extra={"format": "uuid"})]
_Seed = Annotated[int, Field(ge=1, le=1000000)]
_Strength = Annotated[int | float, HiggsfieldNumber(ge=0, le=1)]
_AspectRatio = Literal["9:16", "16:9", "4:3", "3:4", "1:1", "2:3", "3:2"]

_REFERENCE_URL = TypeAdapter(Annotated[str, StringConstraints(min_length=1, max_length=2083)])


def _validate_reference_url(value):
    if isinstance(value, str):
        _REFERENCE_URL.validate_python(value)
    return value


def _add_url_constraints(schema: JsonSchemaValue) -> None:
    remote = next(branch for branch in schema["anyOf"] if branch.get("format") == "uri")
    remote.update(_REFERENCE_URL.json_schema())


_ReferenceURL = Annotated[
    HiggsfieldURL,
    AfterValidator(_validate_reference_url),
    Field(json_schema_extra=_add_url_constraints),
]


class _Soul(HiggsfieldModel):
    output_modalities = ("image",)
    seed_field = "seed"

    prompt: str = Field(json_schema_extra={"ui": {"important": True, "field": "textarea"}})
    aspect_ratio: _AspectRatio = Field(default="1:1", json_schema_extra={"ui": {"important": True}})
    resolution: Literal["720p", "1080p"] = Field(
        default="720p", json_schema_extra={"ui": {"important": True}}
    )
    enhance_prompt: bool = False
    custom_reference_id: _UUID | None = Field(
        default=None,
        description="ID of a trained character available to this account.",
    )
    custom_reference_strength: _Strength = Field(
        default=1.0,
        description="Strength of the trained character reference.",
    )
    batch_size: HiggsfieldIntegerEnum[Literal[1, 4]] = 1


class SoulStandard(_Soul):
    """Generate a fashion or lifestyle image with SOUL style presets."""

    app_id = "higgsfield-ai/soul/standard"

    aspect_ratio: _AspectRatio = Field(default="4:3", json_schema_extra={"ui": {"important": True}})
    style_id: _UUID = "464ea177-8d40-4940-8d9d-b438bab269c7"
    style_strength: _Strength = 1.0
    seed: _Seed | None = None
    image_reference_url: _ReferenceURL | None = Field(
        default=None,
        description="Image reference for prompt enhancement.",
        json_schema_extra={"ui": {"important": True}},
    )


class SoulV2Standard(_Soul):
    """Generate a portrait, fashion or editorial image with SOUL V2."""

    app_id = "higgsfield-ai/soul/v2/standard"

    aspect_ratio: _AspectRatio = Field(default="4:3", json_schema_extra={"ui": {"important": True}})
    enhance_prompt: bool = True
    style_id: _UUID = "3db34ab5-3439-4317-9e03-08dc30852e69"
    style_strength: _Strength = Field(
        default=1.0, description="Accepted by SOUL V2 without affecting generation."
    )
    seed: _Seed = Field(default_factory=lambda: None)

    @model_validator(mode="after")
    def _validate_reference_strength(self) -> Self:
        if self.custom_reference_id is not None and self.custom_reference_strength == 0:
            raise FieldRuleError(
                "{0} requires {1} greater than 0. Set {1} above 0, or omit {0}.",
                "custom_reference_id",
                "custom_reference_strength",
            )
        return self


class SoulCinema(_Soul):
    """Generate a cinema-inspired still image with SOUL Cinema's fixed style."""

    app_id = "higgsfield-ai/soul/cinema"

    seed: _Seed = Field(default_factory=lambda: None)
