"""Runway recipes for image and video generation."""

from typing import Literal, Self

from pydantic import (
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    model_serializer,
    model_validator,
)
from pydantic.json_schema import JsonSchemaValue

from gevanni.core.errors import FieldRuleError
from gevanni.core.models import Model
from gevanni.core.providers._runway_models import ImageURI, RunwayModel, VideoURI


class RecipeImage(Model):
    model_config = ConfigDict(strict=True)
    uri: ImageURI


class RecipeVideo(Model):
    model_config = ConfigDict(strict=True)
    uri: VideoURI


class ProductView(Model):
    model_config = ConfigDict(strict=True)
    uri: ImageURI
    view: Literal["front", "side", "back"] = Field(default_factory=lambda: None)


class Shot(Model):
    model_config = ConfigDict(strict=True)
    prompt: str = Field(
        min_length=3,
        max_length=512,
        json_schema_extra={"ui": {"field": "textarea", "important": True}},
    )
    duration: int = Field(ge=1, le=15)


class AdLocalization(RunwayModel):
    output_modalities = ("image",)
    endpoint = "recipes/ad_localization"
    model_name = None
    version: Literal["2026-06", "unsafe-latest"]
    referenceImage: RecipeImage
    targetLanguage: Literal[
        "ar",
        "zh",
        "zh-Hant",
        "nl",
        "en",
        "fr",
        "de",
        "hi",
        "id",
        "it",
        "ja",
        "ko",
        "pl",
        "pt",
        "ru",
        "es",
        "sv",
        "th",
        "tr",
        "uk",
        "vi",
        "el",
    ] = Field(json_schema_extra={"ui": {"important": True}})


class MarketingStockImage(RunwayModel):
    output_modalities = ("image",)
    endpoint = "recipes/marketing_stock_image"
    model_name = None
    version: Literal["2026-06", "unsafe-latest"]
    prompt: str = Field(
        min_length=1,
        max_length=3500,
        json_schema_extra={"ui": {"field": "textarea", "important": True}},
    )
    referenceImage: RecipeImage = Field(default_factory=lambda: None)
    outputCount: int = Field(4, ge=1, le=4)
    quality: Literal["low", "medium", "high"] = "high"


class ProductAd(RunwayModel):
    output_modalities = ("video",)
    endpoint = "recipes/product_ad"
    model_name = None
    version: Literal["2026-06", "2026-07", "unsafe-latest"]
    productImages: list[RecipeImage] = Field(
        min_length=1, max_length=10, json_schema_extra={"ui": {"important": True}}
    )
    styleImages: list[RecipeImage] = Field(default_factory=lambda: None, max_length=4)
    productInfo: str = Field("", max_length=2500, json_schema_extra={"ui": {"field": "textarea"}})
    userConcept: str = Field("", max_length=3500, json_schema_extra={"ui": {"field": "textarea"}})
    ratio: Literal[
        "1280:720",
        "720:1280",
        "960:960",
        "834:1112",
        "1920:1080",
        "1080:1920",
        "1440:1440",
        "1248:1664",
    ] = Field(default_factory=lambda: None, json_schema_extra={"ui": {"important": True}})
    duration: int = Field(default_factory=lambda: None, ge=4, le=15)
    audio: bool = False


class ProductCampaignImage(RunwayModel):
    output_modalities = ("image",)
    endpoint = "recipes/product_campaign_image"
    model_name = None
    version: Literal["2026-06", "unsafe-latest"]
    image: RecipeImage
    prompt: str = Field(
        min_length=1,
        max_length=3500,
        json_schema_extra={"ui": {"field": "textarea", "important": True}},
    )


class ProductSwap(RunwayModel):
    output_modalities = ("video",)
    endpoint = "recipes/product_swap"
    model_name = None
    version: Literal["2026-06", "unsafe-latest"]
    referenceVideo: RecipeVideo
    originalProductImage: RecipeImage
    newProductImages: list[ProductView] = Field(min_length=1, max_length=10)
    duration: int = Field(default_factory=lambda: None, ge=4, le=15)
    resolution: Literal["720p", "1080p"] = Field(
        default_factory=lambda: None, json_schema_extra={"ui": {"important": True}}
    )
    audio: bool = True


class ProductUgc(RunwayModel):
    output_modalities = ("video",)
    endpoint = "recipes/product_ugc"
    model_name = None
    version: Literal["2026-06", "unsafe-latest"]
    characterImage: RecipeImage = Field(json_schema_extra={"ui": {"important": True}})
    productImage: RecipeImage
    productInfo: str = Field("", max_length=2500, json_schema_extra={"ui": {"field": "textarea"}})
    userConcept: str = Field("", max_length=3500, json_schema_extra={"ui": {"field": "textarea"}})
    duration: int = Field(default_factory=lambda: None, ge=4, le=15)
    ratio: Literal["720:1280", "1080:1920"] = Field(
        default_factory=lambda: None, json_schema_extra={"ui": {"important": True}}
    )
    audio: bool = True


_MULTI_SHOT_MODE_FIELDS = {"auto": "prompt", "custom": "shots"}


def _multi_shot_schema(schema: JsonSchemaValue) -> None:
    """Publish the two OpenAPI shapes using the flat model's field declarations."""
    properties = schema.pop("properties")
    required = schema.pop("required")
    object_schema = {
        "type": schema.pop("type"),
        "additionalProperties": schema.pop("additionalProperties"),
    }
    mode_schema = {key: value for key, value in properties["mode"].items() if key != "enum"}
    common = {
        key: value
        for key, value in properties.items()
        if key not in _MULTI_SHOT_MODE_FIELDS.values()
    }
    schema["oneOf"] = [
        {
            **object_schema,
            "properties": {
                **common,
                "mode": {**mode_schema, "const": mode},
                field: properties[field],
            },
            "required": [*required, field],
        }
        for mode, field in _MULTI_SHOT_MODE_FIELDS.items()
    ]
    schema["discriminator"] = {"propertyName": "mode"}


class MultiShotVideo(RunwayModel):
    output_modalities = ("video",)
    model_config = ConfigDict(json_schema_extra=_multi_shot_schema)
    endpoint = "recipes/multi_shot_video"
    model_name = None

    version: Literal["2026-06", "unsafe-latest"]
    mode: Literal["auto", "custom"] = Field(json_schema_extra={"ui": {"important": True}})
    firstFrame: RecipeImage = Field(default_factory=lambda: None)
    ratio: Literal["1280:720", "720:1280", "960:960", "1920:1080", "1080:1920", "1440:1440"] = (
        Field(default_factory=lambda: None, json_schema_extra={"ui": {"important": True}})
    )
    duration: Literal[5, 10, 15] = Field(
        default_factory=lambda: None, json_schema_extra={"type": "number"}
    )
    audio: bool = True
    prompt: str = Field(
        default_factory=lambda: None,
        min_length=1,
        max_length=2500,
        json_schema_extra={"ui": {"field": "textarea", "important": True}},
    )
    shots: list[Shot] = Field(default_factory=lambda: None, min_length=3, max_length=5)

    @model_serializer(mode="wrap")
    def _serialize_mode_fields(self, handler: SerializerFunctionWrapHandler):
        parameters = handler(self)
        for field in _MULTI_SHOT_MODE_FIELDS.values():
            if parameters.get(field) is None:
                parameters.pop(field, None)
        return parameters

    @model_validator(mode="after")
    def _check_mode(self) -> Self:
        required = _MULTI_SHOT_MODE_FIELDS[self.mode]
        duration = self.duration if self.duration is not None else 10
        if required not in self.model_fields_set:
            raise FieldRuleError(
                '{0} "{mode}" requires {required}. '
                'For one prompt, set {0} to "auto", write {1}, and omit {2}. '
                'For a shot list, set {0} to "custom", add three to five {2} '
                "that total {seconds} seconds to match {3}, and omit {1}.",
                "mode",
                _MULTI_SHOT_MODE_FIELDS["auto"],
                _MULTI_SHOT_MODE_FIELDS["custom"],
                "duration",
                mode=self.mode,
                required=required,
                seconds=duration,
            )
        for field in _MULTI_SHOT_MODE_FIELDS.values():
            if field != required and field in self.model_fields_set:
                raise FieldRuleError(
                    "{0} {mode} cannot use {1}. Leave {1} empty or change {0}.",
                    "mode",
                    field,
                    mode=self.mode,
                )
        if self.mode == "custom":
            total = sum(shot.duration for shot in self.shots)
            if total != duration:
                raise FieldRuleError(
                    "{0} is {duration} seconds, but the durations sum to {total} seconds. "
                    "Change {all_fields} so that the shot durations sum to {0}.",
                    "duration",
                    *(("shots", i, "duration") for i in range(len(self.shots))),
                    duration=duration,
                    total=total,
                )
        return self


MODELS = (
    AdLocalization,
    MarketingStockImage,
    ProductAd,
    ProductCampaignImage,
    ProductSwap,
    ProductUgc,
    MultiShotVideo,
)
