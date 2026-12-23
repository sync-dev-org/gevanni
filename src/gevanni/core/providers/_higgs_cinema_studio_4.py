"""Higgsfield model definitions for Cinema Studio 4.0."""

import re
from typing import Literal, Self

from pydantic import Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.providers._higgs_models import HiggsfieldModel, HiggsfieldURL


class CinemaStudio4(HiggsfieldModel):
    """Cinema Studio 4.0 — Generate."""

    output_modalities = ("video",)
    app_id = "higgsfield/cinema-studio/4.0"

    era: Literal["1960s", "1980s", "1990s", "2000s", "2020s"] = Field(default_factory=lambda: None)
    genre: Literal["epic", "drama", "noir", "comedy", "horror", "action"] = Field(
        default_factory=lambda: None
    )
    light: Literal[
        "silhouette", "practicals", "window", "overhead-fall", "contre-jour", "soft-cross"
    ] = Field(default_factory=lambda: None)
    pacing: Literal["chaotic", "dynamic", "calm", "single-shot"] = Field(
        default_factory=lambda: None
    )
    prompt: str = Field(
        min_length=1,
        pattern="\\S",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    duration: int = Field(default=5, ge=4, le=30, json_schema_extra={"ui": {"important": True}})
    audio_urls: list[HiggsfieldURL] = Field(
        default_factory=lambda: None, max_length=10, json_schema_extra={"ui": {"important": True}}
    )
    image_urls: list[HiggsfieldURL] = Field(
        default_factory=lambda: None, max_length=30, json_schema_extra={"ui": {"important": True}}
    )
    resolution: Literal["480p", "720p"] = "720p"
    video_urls: list[HiggsfieldURL] = Field(
        default_factory=lambda: None, max_length=10, json_schema_extra={"ui": {"important": True}}
    )
    camera_lens: Literal[
        "clean-sharp", "anamorphic", "vintage-anamorphic", "warm-vintage", "halation-vintage"
    ] = Field(default_factory=lambda: None)
    aspect_ratio: Literal["16:9", "4:3", "1:1", "3:4", "9:16", "21:9"] = "16:9"
    camera_model: Literal["modern", "35mm-film", "8mm-film", "dv-camcorder"] = Field(
        default_factory=lambda: None
    )
    color_palette: Literal[
        "static-noon",
        "twilight-fable",
        "back-row-kissing-seats",
        "on-the-other-side-of-the-porthole",
        "the-emerald-ambush",
        "highway-standoff",
        "the-faded-fresco",
        "oil-ochre",
        "the-mountain-convent",
        "ghost-in-the-code",
        "pink-velvet",
        "two-days-to-the-horizon",
        "industrial-fog",
        "stairs-go-up",
        "field-post",
        "home-is-the-next-gas-station",
        "glossy-flesh",
        "the-crimson-ballet",
        "neon-rain-at-midnight",
        "the-morning-after-rain",
        "the-iron-borough",
        "the-ground",
        "the-investigation",
        "turquoise-mirage",
        "a-dream-in-color",
        "breakfast-on-schedule",
        "favela-gold",
        "a-hotel-for-one",
        "after-dark",
        "crimson-vigi",
        "the-neighbors-saw-everything",
        "the-grey-channel",
        "mirage-at-noon",
        "bubblegum-boulevard",
        "yellow-room",
        "the-earth-keeps-things-reluctantly",
        "tropic-fever-dream",
        "bioluminescent-night",
        "dont-turn-it-off-im-watching",
        "the-silk-curtain-falls",
        "the-butterfly",
        "playtime",
        "wallpaper-romance",
        "overtime",
        "the-way-home-is-longer",
        "everyone-speaks-in-whispers",
        "runaway-summer",
        "amber-wasteland",
        "the-circus",
        "gasoline-sunset",
    ] = Field(default_factory=lambda: None)
    generate_audio: bool = True
    camera_aperture: Literal["f14-wide-open", "f4-moderate", "f11-deep-focus"] = Field(
        default_factory=lambda: None
    )
    camera_movement: Literal[
        "snorricam",
        "robot-arm",
        "tilt-up",
        "rack-focus",
        "tilt-down",
        "pov",
        "pan-left",
        "crane-up",
        "pan-right",
        "crane-down",
        "side-tracking",
        "pedestal-up",
        "pedestal-down",
        "handheld",
        "tracking",
        "drone-orbit",
        "dolly-zoom",
        "aerial-pullback",
        "static-shot",
        "bullet-time",
        "whip-pan",
        "slow-zoom-in",
        "arc-left",
        "slow-zoom-out",
        "arc-right",
        "truck-right",
        "dolly-in",
        "truck-left",
        "dolly-out",
        "slider-right",
        "crush-zoom",
        "slider-left",
        "helicopter-shot",
    ] = Field(default_factory=lambda: None)

    @model_validator(mode="after")
    def validate_prompt_references(self) -> Self:
        for kind, number in re.findall(r"<<<(image|video|audio)_([0-9]+)>>>", self.prompt):
            field = f"{kind}_urls"
            count = len(getattr(self, field) or ())
            index = number.lstrip("0") or "0"
            if len(index) > 2 or not 1 <= int(index) <= count:
                raise FieldRuleError(
                    "{0} refers to {token}, which has no matching media in {1}. "
                    "Attach the referenced item in {1} or correct the reference in {0}.",
                    "prompt",
                    field,
                    token=f"<<<{kind}_{number}>>>",
                )
        return self
