"""Ads Studio image generation from a marketing brief."""

from typing import Annotated, Literal

from pydantic import AfterValidator, Field, StringConstraints, TypeAdapter
from pydantic.json_schema import JsonSchemaValue

from gevanni.core.providers._higgs_models import HiggsfieldModel, HiggsfieldURL

_REFERENCE_CONSTRAINTS = StringConstraints(min_length=1, max_length=8192, pattern=r"^https?://")
_REFERENCE_URL = TypeAdapter(Annotated[str, _REFERENCE_CONSTRAINTS])


def _validate_reference_url(value):
    # Local files and cached input descriptors are uploaded by the adapter.
    if isinstance(value, str):
        _REFERENCE_URL.validate_python(value)
    return value


def _add_url_constraints(schema: JsonSchemaValue) -> None:
    remote = next(branch for branch in schema["anyOf"] if branch.get("format") == "uri")
    remote.update(_REFERENCE_URL.json_schema())


_AdsReference = Annotated[
    HiggsfieldURL,
    AfterValidator(_validate_reference_url),
    Field(json_schema_extra=_add_url_constraints),
]


class AdsStudio(HiggsfieldModel):
    """Generate ad concepts and render each concept as an image."""

    output_modalities = ("image",)
    app_id = "higgsfield/ads-studio/v1.0"

    prompt: str = Field(
        min_length=1,
        max_length=8000,
        pattern=r"\S",
        description="Brief for the ad concepts and images.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    niche: str = Field(
        default="", max_length=1000, description="Product category or business niche."
    )
    language: str = Field(default="", max_length=80, description="Language for copy in the ads.")
    batch_size: int = Field(default=1, ge=1, le=8, description="Number of ad concepts to render.")
    image_urls: list[_AdsReference] = Field(
        default=[],
        max_length=10,
        description="Ordered product references.",
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: Literal[
        "1:1", "4:5", "5:4", "16:9", "9:16", "4:3", "3:4", "21:9", "3:2", "2:3", "2:1", "1:2"
    ] = Field(default="1:1", json_schema_extra={"ui": {"important": True}})
    target_audience: str = Field(
        default="",
        max_length=2000,
        description="Description of the people the ads should reach.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
