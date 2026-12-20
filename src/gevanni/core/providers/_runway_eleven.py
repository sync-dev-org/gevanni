"""Runway ElevenLabs text to speech."""

from typing import Annotated, Literal

from pydantic import ConfigDict, Field

from gevanni.core.models import Model
from gevanni.core.providers._runway_models import RunwayModel, Seed

UnitNumber = Annotated[float, Field(ge=0, le=1)]


class RunwayPresetVoice(Model):
    model_config = ConfigDict(strict=True, extra="allow")
    type: Literal["runway-preset"]
    presetId: Literal[
        "Maya",
        "Arjun",
        "Serene",
        "Bernard",
        "Billy",
        "Mark",
        "Clint",
        "Mabel",
        "Chad",
        "Leslie",
        "Eleanor",
        "Elias",
        "Elliot",
        "Grungle",
        "Brodie",
        "Sandra",
        "Kirk",
        "Kylie",
        "Lara",
        "Lisa",
        "Malachi",
        "Marlene",
        "Martin",
        "Miriam",
        "Monster",
        "Paula",
        "Pip",
        "Rusty",
        "Ragnar",
        "Xylar",
        "Maggie",
        "Jack",
        "Katie",
        "Noah",
        "James",
        "Rina",
        "Ella",
        "Mariah",
        "Frank",
        "Claudia",
        "Niki",
        "Vincent",
        "Kendrick",
        "Myrna",
        "Tom",
        "Wanda",
        "Benjamin",
        "Kiana",
        "Rachel",
    ]


class CustomTextToSpeechVoice(Model):
    model_config = ConfigDict(strict=True, extra="allow")
    type: Literal["custom"]
    id: str = Field(
        pattern=r"^([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-4[0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12})$",
        json_schema_extra={"format": "uuid"},
    )


class ElevenV3(RunwayModel):
    endpoint = "text_to_speech"
    model_name = "eleven_v3"
    model_config = ConfigDict(extra="allow")
    seed_field = "seed"

    promptText: str = Field(
        min_length=1,
        max_length=5000,
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    voice: RunwayPresetVoice | CustomTextToSpeechVoice = Field(
        discriminator="type", json_schema_extra={"ui": {"important": True}}
    )
    stability: UnitNumber = Field(default_factory=lambda: None)
    similarityBoost: UnitNumber = Field(default_factory=lambda: None)
    style: UnitNumber = Field(default_factory=lambda: None)
    speed: float = Field(default_factory=lambda: None, ge=0.7, le=1.2)
    useSpeakerBoost: bool = Field(default_factory=lambda: None)
    languageCode: str = Field(default_factory=lambda: None, min_length=2, max_length=16)
    applyTextNormalization: Literal["auto", "on", "off"] = Field(default_factory=lambda: None)
    seed: Seed = Field(default_factory=lambda: None)
