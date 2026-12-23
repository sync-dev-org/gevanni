"""Fal heygen parameter definitions migrated from falx 00425e8."""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import Field

from gevanni.core.providers._fal_models import FalModel


class HeygenVideoBaseConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = "seed"

    prompt: str = Field(
        ..., min_length=1, max_length=32_000, json_schema_extra={"ui": {"field": "textarea"}}
    )
    duration: int = Field(default=5, ge=5, le=30)
    resolution: Literal["480p", "768p", "1080p", "2k"] = Field(default="768p")
    prompt_enhancement: Literal["turbo", "quality", "ultraquality", "disabled"] = Field(
        default="turbo",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )
    seed: int | None = Field(default=None, ge=0, le=4_294_967_295)


class HeygenVideoImageToVideoConfig(HeygenVideoBaseConfig):
    app_id: ClassVar[str] = "heygen/heygen-video/image-to-video"
    image_url: str = Field(..., description="Image to use as the first frame")


class HeygenVideoReferenceToVideoConfig(HeygenVideoBaseConfig):
    app_id: ClassVar[str] = "heygen/heygen-video/reference-to-video"
    reference_image_urls: list[str] = Field(default_factory=list, max_length=9)
    reference_video_urls: list[str] = Field(default_factory=list, max_length=3)
    reference_audio_urls: list[str] = Field(default_factory=list, max_length=3)
    aspect_ratio: Literal["adaptive", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"] = Field(
        default="adaptive",
    )


class HeygenVideoTextToVideoConfig(HeygenVideoBaseConfig):
    app_id: ClassVar[str] = "heygen/heygen-video/text-to-video"
    aspect_ratio: Literal["21:9", "16:9", "4:3", "1:1", "3:4", "9:16"] = Field(default="16:9")


class HeygenVoiceConfig(FalModel):
    output_modalities = ("audio",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "heygen/heygen-voice"
    text: str = Field(
        ...,
        min_length=1,
        max_length=5000,
        description="The text to speak.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    voice: Literal[
        "Jonah",
        "Nadine",
        "Tabitha",
        "Soren",
        "Elowen",
        "Vincent",
        "Jocelyn",
        "Marielle",
        "Corinne",
        "Lucian",
        "Kieran",
        "Hugh",
        "Noelle",
        "Bram",
        "Ewan",
        "Iona",
        "Cecily",
        "Simon",
        "Weston",
        "Felicity",
        "Gareth",
        "Rory",
        "Meredith",
        "Sabrina",
    ] = Field(
        default="Jonah",
        description="HeyGen public voice. Ignored when reference_audio_url is set.",
        json_schema_extra={"ui": {"important": True}},
    )
    reference_audio_url: str | None = Field(
        default=None,
        description=(
            "Recording of a single speaker to clone instead of using a public voice. "
            "Only the first 3 minutes are used."
        ),
    )
    language: (
        Literal[
            "ar",
            "be",
            "bg",
            "ca",
            "cs",
            "da",
            "de",
            "el",
            "en",
            "es",
            "fa",
            "fi",
            "fr",
            "he",
            "hi",
            "hr",
            "hu",
            "id",
            "it",
            "ja",
            "ko",
            "mk",
            "ms",
            "nl",
            "pl",
            "pt",
            "ro",
            "ru",
            "sk",
            "sl",
            "sr",
            "sv",
            "ta",
            "th",
            "tl",
            "tr",
            "uk",
            "vi",
            "zh",
        ]
        | None
    ) = Field(
        default=None,
        description="Language of the text. Detected from the text when omitted.",
    )
    expressiveness_boost: float = Field(
        default=1,
        ge=0,
        le=1,
        description="How expressive the delivery is.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="Authorized callers may set false to request relaxed screening.",
    )
