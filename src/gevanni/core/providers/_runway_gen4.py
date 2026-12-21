"""Runway Gen-4 image and video generation."""

from typing import Annotated, Literal

from pydantic import ConfigDict, Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.models import Model
from gevanni.core.providers._runway_models import (
    ContentModeration,
    ImageURI,
    RunwayModel,
    Seed,
    VisualPrompt,
)

Duration = Annotated[int, Field(ge=2, le=10)]


class ReferenceImage(Model):
    model_config = ConfigDict(strict=True, extra="allow")
    uri: ImageURI
    tag: str = Field(
        default_factory=lambda: None,
        min_length=3,
        max_length=16,
        pattern=r"^[a-zA-Z][a-zA-Z0-9_]+$",
    )


class PromptImage(Model):
    model_config = ConfigDict(strict=True)
    uri: ImageURI
    position: Literal["first"]


class Gen4Image(RunwayModel):
    endpoint = "text_to_image"
    model_name = "gen4_image"
    model_config = ConfigDict(extra="allow")
    seed_field = "seed"

    promptText: VisualPrompt
    ratio: Literal[
        "1024:1024",
        "1080:1080",
        "1168:880",
        "1360:768",
        "1440:1080",
        "1080:1440",
        "1808:768",
        "1920:1080",
        "1080:1920",
        "2112:912",
        "1280:720",
        "720:1280",
        "720:720",
        "960:720",
        "720:960",
        "1680:720",
    ]
    seed: Seed = Field(default_factory=lambda: None)
    referenceImages: list[ReferenceImage] = Field(default_factory=lambda: None, max_length=3)
    contentModeration: ContentModeration = Field(default_factory=lambda: None)


class Gen45TextToVideo(RunwayModel):
    endpoint = "text_to_video"
    model_name = "gen4.5"
    model_config = ConfigDict(extra="allow")
    seed_field = "seed"

    promptText: VisualPrompt = Field(
        json_schema_extra={"ui": {"important": True, "field": "textarea"}}
    )
    ratio: Literal["1280:720", "720:1280"]
    duration: Duration
    seed: Seed = Field(default_factory=lambda: None)
    contentModeration: ContentModeration = Field(default_factory=lambda: None)
    outputFormat: Literal[
        "mp4",
        "prores",
        "png_sequence",
        "hdr10",
        "hlg",
        "sdr_rec709_10bit",
        "hdr_pq_12bit_master",
        "hdr_prores",
        "hdr_png_sequence",
        "hdr_exr_sequence",
        "hdr_exr_acescg_sequence_1_3",
        "hdr_exr_acescg_sequence_2_0",
    ] = Field(default_factory=lambda: None)
    proresProfile: Literal["422", "4444", "422 Proxy", "422 LT", "422 HQ", "4444 XQ"] = Field(
        default_factory=lambda: None
    )

    @model_validator(mode="after")
    def _check_prores_profile(self):
        if self.proresProfile is not None:
            fields = (("proresProfile",), ("outputFormat",))
            if self.outputFormat not in {"prores", "hdr_prores"}:
                raise FieldRuleError(
                    "{0} requires {1} to be prores or hdr_prores. Set {1} or remove {0}.",
                    *fields,
                )
            if self.outputFormat == "hdr_prores" and self.proresProfile not in {
                "422",
                "422 HQ",
                "4444",
            }:
                raise FieldRuleError(
                    "{1} hdr_prores only supports 422, 422 HQ, or 4444 in {0}. "
                    "Choose a supported {0} or change {1}.",
                    *fields,
                )
        return self


class Gen4TurboImageToVideo(RunwayModel):
    endpoint = "image_to_video"
    model_name = "gen4_turbo"
    seed_field = "seed"

    promptImage: ImageURI | Annotated[list[PromptImage], Field(min_length=1, max_length=1)] = Field(
        json_schema_extra={"ui": {"important": True}}
    )
    ratio: Literal["1280:720", "720:1280", "1104:832", "832:1104", "960:960", "1584:672"]
    promptText: VisualPrompt = Field(
        default_factory=lambda: None, json_schema_extra={"ui": {"field": "textarea"}}
    )
    seed: Seed = Field(default_factory=lambda: None)
    duration: Duration = Field(default_factory=lambda: None)
    contentModeration: ContentModeration = Field(default_factory=lambda: None)
