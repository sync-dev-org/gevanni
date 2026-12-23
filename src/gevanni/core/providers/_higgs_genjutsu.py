"""Higgsfield model definitions for Genjutsu."""

from typing import Annotated, Literal

from pydantic import AfterValidator, Field, GetPydanticSchema
from pydantic.json_schema import GetJsonSchemaHandler, JsonSchemaValue
from pydantic_core import PydanticKnownError, core_schema

from gevanni.core.inputs import LocalFile
from gevanni.core.providers._higgs_models import HiggsfieldModel, HiggsfieldURL

_MAX_MEDIA_URL_LENGTH = 2083


def _limit_media_url(value: str | LocalFile) -> str | LocalFile:
    if isinstance(value, str) and len(value) > _MAX_MEDIA_URL_LENGTH:
        raise PydanticKnownError("string_too_long", {"max_length": _MAX_MEDIA_URL_LENGTH})
    return value


def _media_url_schema(
    core: core_schema.CoreSchema, handler: GetJsonSchemaHandler
) -> JsonSchemaValue:
    schema = handler(core)
    return {
        **schema,
        "anyOf": [
            {**branch, "maxLength": _MAX_MEDIA_URL_LENGTH}
            if branch.get("format") == "uri"
            else branch
            for branch in schema["anyOf"]
        ],
    }


NonemptyMediaURL = Annotated[HiggsfieldURL, Field(json_schema_extra={"minLength": 1})]
ShortMediaURL = Annotated[
    HiggsfieldURL,
    AfterValidator(_limit_media_url),
    GetPydanticSchema(get_pydantic_json_schema=_media_url_schema),
    Field(json_schema_extra={"minLength": 1}),
]


class _GenjutsuParameters(HiggsfieldModel):
    output_modalities = ("video",)
    prompt: str = Field(
        default="",
        max_length=10000,
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )


class _GenjutsuImageReferences(_GenjutsuParameters):
    video_url: ShortMediaURL = Field(json_schema_extra={"ui": {"important": True}})
    image_urls: list[ShortMediaURL] = Field(
        min_length=1, max_length=8, json_schema_extra={"ui": {"important": True}}
    )
    resolution: Literal["720p", "480p", "1080p"] = "720p"


class GenjutsuMotionTransfer(_GenjutsuImageReferences):
    """Genjutsu — Motion transfer."""

    app_id = "higgsfield/genjutsu/motion-transfer/v1.0"


class GenjutsuObjectSwap(_GenjutsuImageReferences):
    """Genjutsu — Object swap."""

    app_id = "higgsfield/genjutsu/object-swap/v1.0"


class GenjutsuRestyle(_GenjutsuParameters):
    """Genjutsu — Restyle."""

    app_id = "higgsfield/genjutsu/restyle/v1.0"

    preset_id: str = Field(
        pattern="^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$",
        json_schema_extra={"format": "uuid", "ui": {"important": True}},
    )
    video_url: NonemptyMediaURL = Field(
        description="Source video. Videos longer than 30 seconds are trimmed.",
        json_schema_extra={"ui": {"important": True}},
    )
    image_urls: list[NonemptyMediaURL] = Field(
        default=[], max_length=5, json_schema_extra={"ui": {"important": True}}
    )
    resolution: Literal["480p", "720p", "1080p"] = "720p"
