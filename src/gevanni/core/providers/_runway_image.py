"""Runway image generation, editing, upscaling and vectorization."""

import re
from typing import Annotated, Literal, Self

from pydantic import BeforeValidator, ConfigDict, Field, model_validator
from pydantic_core import PydanticCustomError

from gevanni.core.errors import FieldRuleError, reject_repeats
from gevanni.core.inputs import input_mime
from gevanni.core.models import Model
from gevanni.core.providers._runway_gen4 import ReferenceImage
from gevanni.core.providers._runway_models import (
    ContentModeration,
    ImageURI,
    RunwayModel,
    Seed,
    VisualPrompt,
)


class ImageReference(Model):
    model_config = ConfigDict(strict=True)
    uri: ImageURI


def _number_instead_of_boolean(value):
    if isinstance(value, bool):
        raise PydanticCustomError("runway_number", "Use a JSON number.")
    return value


GeminiOutputCount = Annotated[
    Literal[1, 4],
    BeforeValidator(_number_instead_of_boolean),
    Field(json_schema_extra={"type": "number"}),
]


class TaggedImageReference(Model):
    model_config = ConfigDict(strict=True)
    uri: ImageURI
    tag: str = Field(
        default_factory=lambda: None, min_length=3, max_length=16, pattern="^[a-zA-Z][a-zA-Z0-9_]+$"
    )


class GeminiImageReference(Model):
    model_config = ConfigDict(strict=True, extra="allow")
    uri: ImageURI
    tag: str = Field(
        default_factory=lambda: None, min_length=3, max_length=16, pattern="^[a-zA-Z][a-zA-Z0-9_]+$"
    )
    subject: Literal["object", "human"] = "object"


class GeminiProImageReference(Model):
    model_config = ConfigDict(strict=True)
    uri: ImageURI
    tag: str = Field(
        default_factory=lambda: None, min_length=3, max_length=16, pattern="^[a-zA-Z][a-zA-Z0-9_]+$"
    )
    subject: Literal["object", "human"] = "object"


GptImageRatio = Literal[
    "2048:880",
    "1920:1088",
    "1920:1280",
    "1920:1440",
    "1920:1536",
    "1920:1920",
    "1536:1920",
    "1440:1920",
    "1280:1920",
    "1088:1920",
    "2912:1248",
    "2560:1440",
    "2560:1712",
    "2560:1920",
    "2560:2048",
    "2560:2560",
    "2048:2560",
    "1920:2560",
    "1712:2560",
    "1440:2560",
    "3840:1648",
    "3840:2160",
    "3504:2336",
    "3264:2448",
    "3200:2560",
    "2880:2880",
    "2560:3200",
    "2448:3264",
    "2336:3504",
    "2160:3840",
    "auto",
]


class Gen4ImageTurbo(RunwayModel):
    model_config = ConfigDict(extra="allow")
    endpoint = "text_to_image"
    model_name = "gen4_image_turbo"
    seed_field = "seed"
    promptText: VisualPrompt = Field(
        json_schema_extra={"ui": {"field": "textarea", "important": True}}
    )
    seed: Seed = Field(default_factory=lambda: None)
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
    ] = Field(json_schema_extra={"ui": {"important": True}})
    referenceImages: list[ReferenceImage] = Field(
        min_length=1, max_length=3, json_schema_extra={"ui": {"important": True}}
    )
    contentModeration: ContentModeration = Field(default_factory=lambda: None)


class GptImage2(RunwayModel):
    endpoint = "text_to_image"
    model_name = "gpt_image_2"
    promptText: str = Field(
        min_length=1,
        max_length=32000,
        json_schema_extra={"ui": {"field": "textarea", "important": True}},
    )
    ratio: GptImageRatio = Field(json_schema_extra={"ui": {"important": True}})
    quality: Literal["low", "medium", "high", "auto"] = Field(default_factory=lambda: None)
    background: Literal["transparent", "opaque", "auto"] = Field(default_factory=lambda: None)
    referenceImages: list[TaggedImageReference] = Field(
        default_factory=lambda: None, max_length=16, json_schema_extra={"ui": {"important": True}}
    )
    outputCount: int = Field(default_factory=lambda: None, ge=1, le=10)


class GeminiImage31Flash(RunwayModel):
    model_config = ConfigDict(extra="allow")
    endpoint = "text_to_image"
    model_name = "gemini_image3.1_flash"
    promptText: str = Field(
        min_length=1,
        max_length=45000,
        json_schema_extra={"ui": {"field": "textarea", "important": True}},
    )
    ratio: Literal[
        "512:512",
        "416:624",
        "624:416",
        "432:592",
        "592:432",
        "448:576",
        "576:448",
        "384:672",
        "672:384",
        "768:336",
        "256:1024",
        "1024:256",
        "176:1408",
        "1408:176",
        "1024:1024",
        "832:1248",
        "1248:832",
        "864:1184",
        "1184:864",
        "896:1152",
        "1152:896",
        "768:1344",
        "1344:768",
        "1536:672",
        "512:2048",
        "2048:512",
        "352:2816",
        "2816:352",
        "2048:2048",
        "1696:2528",
        "2528:1696",
        "1792:2400",
        "2400:1792",
        "1856:2304",
        "2304:1856",
        "1536:2752",
        "2752:1536",
        "3168:1344",
        "1024:4096",
        "4096:1024",
        "704:5632",
        "5632:704",
        "4096:4096",
        "3392:5056",
        "5056:3392",
        "3584:4800",
        "4800:3584",
        "3712:4608",
        "4608:3712",
        "3072:5504",
        "5504:3072",
        "6336:2688",
        "2048:8192",
        "8192:2048",
        "1408:11264",
        "11264:1408",
    ] = Field(json_schema_extra={"ui": {"important": True}})
    referenceImages: list[GeminiImageReference] = Field(
        default_factory=lambda: None, max_length=14, json_schema_extra={"ui": {"important": True}}
    )
    outputCount: GeminiOutputCount = Field(default_factory=lambda: None)


class MuseImage(RunwayModel):
    endpoint = "text_to_image"
    model_name = "muse_image"
    promptText: str = Field(
        min_length=1,
        max_length=4000,
        json_schema_extra={"ui": {"field": "textarea", "important": True}},
    )
    ratio: Literal[
        "2352:1008",
        "2016:1152",
        "1920:1280",
        "1792:1344",
        "1600:1600",
        "1344:1792",
        "1280:1920",
        "1152:2016",
        "auto",
    ] = Field(json_schema_extra={"ui": {"important": True}})
    outputFormat: Literal["webp", "png", "jpeg"] = Field(default_factory=lambda: None)
    referenceImages: list[ImageReference] = Field(
        default_factory=lambda: None, max_length=10, json_schema_extra={"ui": {"important": True}}
    )
    outputCount: int = Field(default_factory=lambda: None, ge=1, le=10)


class Seedream5Pro(RunwayModel):
    endpoint = "text_to_image"
    model_name = "seedream5_pro"
    promptText: str = Field(
        min_length=1,
        max_length=4000,
        json_schema_extra={"ui": {"field": "textarea", "important": True}},
    )
    ratio: Literal[
        "1024:1024",
        "1184:896",
        "896:1184",
        "1376:768",
        "768:1376",
        "1296:864",
        "864:1296",
        "2048:2048",
        "2304:1728",
        "1728:2304",
        "2720:1530",
        "1530:2720",
        "2496:1664",
        "1664:2496",
        "auto_1k",
        "auto_2k",
    ] = Field(json_schema_extra={"ui": {"important": True}})
    outputFormat: Literal["png", "jpeg"] = Field(default_factory=lambda: None)
    referenceImages: list[ImageReference] = Field(
        default_factory=lambda: None, max_length=10, json_schema_extra={"ui": {"important": True}}
    )
    outputCount: int = Field(default_factory=lambda: None, ge=1, le=4)
    grounding: bool = Field(default_factory=lambda: None)


class Seedream5Lite(RunwayModel):
    endpoint = "text_to_image"
    model_name = "seedream5_lite"
    promptText: str = Field(
        min_length=1,
        max_length=4000,
        json_schema_extra={"ui": {"field": "textarea", "important": True}},
    )
    ratio: (
        Literal[
            "2048:2048",
            "2304:1728",
            "1728:2304",
            "2848:1600",
            "1600:2848",
            "2496:1664",
            "1664:2496",
            "3136:1344",
            "3072:3072",
            "3456:2592",
            "2592:3456",
            "4096:2304",
            "2304:4096",
            "3744:2496",
            "2496:3744",
            "4704:2016",
        ]
        | Annotated[str, Field(max_length=32)]
    ) = Field(json_schema_extra={"ui": {"important": True}})
    outputFormat: Literal["png", "jpeg"] = Field(default_factory=lambda: None)
    referenceImages: list[ImageReference] = Field(
        default_factory=lambda: None, max_length=14, json_schema_extra={"ui": {"important": True}}
    )
    outputCount: int = Field(default_factory=lambda: None, ge=1, le=4)
    grounding: bool = Field(default_factory=lambda: None)


class GrokImagineImage2(RunwayModel):
    endpoint = "text_to_image"
    model_name = "grok_imagine_image_2"
    promptText: str = Field(
        min_length=1,
        max_length=2500,
        json_schema_extra={"ui": {"field": "textarea", "important": True}},
    )
    ratio: Literal[
        "1024:1024",
        "1280:720",
        "720:1280",
        "1152:864",
        "864:1152",
        "1248:832",
        "832:1248",
        "1248:576",
        "576:1248",
        "1280:576",
        "576:1280",
        "1408:704",
        "704:1408",
        "2048:2048",
        "2816:1584",
        "1584:2816",
        "2368:1776",
        "1776:2368",
        "2496:1664",
        "1664:2496",
        "2912:1344",
        "1344:2912",
        "3200:1440",
        "1440:3200",
        "2912:1456",
        "1456:2912",
        "auto_1k",
        "auto_2k",
    ] = Field(json_schema_extra={"ui": {"important": True}})
    quality: Literal["low", "medium"] = Field(default_factory=lambda: None)
    edit: bool = Field(default_factory=lambda: None)
    referenceImages: list[ImageReference] = Field(
        default_factory=lambda: None, max_length=3, json_schema_extra={"ui": {"important": True}}
    )
    outputCount: int = Field(default_factory=lambda: None, ge=1, le=4)

    @model_validator(mode="after")
    def _check_edit(self) -> Self:
        if self.edit and not self.referenceImages:
            raise FieldRuleError.requires("edit", "referenceImages")
        return self


class GeminiImage31FlashLite(RunwayModel):
    model_config = ConfigDict(extra="allow")
    endpoint = "text_to_image"
    model_name = "gemini_image3.1_flash_lite"
    promptText: str = Field(
        min_length=1,
        max_length=45000,
        json_schema_extra={"ui": {"field": "textarea", "important": True}},
    )
    ratio: Literal[
        "1024:1024",
        "848:1264",
        "1264:848",
        "896:1200",
        "1200:896",
        "928:1152",
        "1152:928",
        "768:1376",
        "1376:768",
        "1584:672",
    ] = Field(json_schema_extra={"ui": {"important": True}})
    referenceImages: list[GeminiImageReference] = Field(
        default_factory=lambda: None, max_length=14, json_schema_extra={"ui": {"important": True}}
    )
    outputCount: GeminiOutputCount = Field(default_factory=lambda: None)


class GeminiImage3Pro(RunwayModel):
    endpoint = "text_to_image"
    model_name = "gemini_image3_pro"
    promptText: str = Field(
        min_length=3,
        max_length=45000,
        json_schema_extra={"ui": {"field": "textarea", "important": True}},
    )
    ratio: Literal[
        "1344:768",
        "768:1344",
        "1024:1024",
        "1184:864",
        "864:1184",
        "1536:672",
        "832:1248",
        "1248:832",
        "896:1152",
        "1152:896",
        "2048:2048",
        "1696:2528",
        "2528:1696",
        "1792:2400",
        "2400:1792",
        "1856:2304",
        "2304:1856",
        "1536:2752",
        "2752:1536",
        "3168:1344",
        "4096:4096",
        "3392:5056",
        "5056:3392",
        "3584:4800",
        "4800:3584",
        "3712:4608",
        "4608:3712",
        "3072:5504",
        "5504:3072",
        "6336:2688",
    ] = Field(json_schema_extra={"ui": {"important": True}})
    referenceImages: list[GeminiProImageReference] = Field(
        default_factory=lambda: None, max_length=14, json_schema_extra={"ui": {"important": True}}
    )
    outputCount: GeminiOutputCount = Field(default_factory=lambda: None)


class GptImage25Flare(RunwayModel):
    endpoint = "text_to_image"
    model_name = "gpt_image_2_5_flare"
    promptText: str = Field(
        min_length=1,
        max_length=32000,
        json_schema_extra={"ui": {"field": "textarea", "important": True}},
    )
    ratio: GptImageRatio = Field(json_schema_extra={"ui": {"important": True}})
    quality: Literal["low", "medium", "high", "xhigh", "max"] = Field(default_factory=lambda: None)
    background: Literal["opaque", "auto"] = Field(default_factory=lambda: None)
    referenceImages: list[TaggedImageReference] = Field(
        default_factory=lambda: None, max_length=16, json_schema_extra={"ui": {"important": True}}
    )
    outputCount: int = Field(default_factory=lambda: None, ge=1, le=10)


class GptImage25Sunburst(GptImage25Flare):
    endpoint = "text_to_image"
    model_name = "gpt_image_2_5_sunburst"
    background: Literal["transparent", "opaque", "auto"] = Field(default_factory=lambda: None)


class BriaFibo15(RunwayModel):
    endpoint = "text_to_image"
    model_name = "bria_fibo_1_5"
    seed_field = "seed"
    promptText: str = Field(
        min_length=1,
        max_length=10000,
        json_schema_extra={"ui": {"field": "textarea", "important": True}},
    )
    ratio: Literal[
        "1024:1024",
        "768:1152",
        "1152:768",
        "768:1024",
        "1024:768",
        "768:960",
        "960:768",
        "576:1024",
        "1024:576",
        "2048:2048",
        "1536:2304",
        "2304:1536",
        "1536:2048",
        "2048:1536",
        "1536:1920",
        "1920:1536",
        "1152:2048",
        "2048:1152",
    ] = Field(json_schema_extra={"ui": {"important": True}})
    seed: int = Field(default_factory=lambda: None, ge=0, le=2147483647)
    outputFormat: Literal["png", "jpeg"] = Field(default_factory=lambda: None)
    referenceImages: list[ImageReference] = Field(
        default_factory=lambda: None, max_length=1, json_schema_extra={"ui": {"important": True}}
    )


class BriaFiboEdit15(RunwayModel):
    endpoint = "text_to_image"
    model_name = "bria_fibo_edit_1_5"
    seed_field = "seed"
    promptText: str = Field(
        min_length=1,
        max_length=10000,
        json_schema_extra={"ui": {"field": "textarea", "important": True}},
    )
    seed: int = Field(default_factory=lambda: None, ge=0, le=2147483647)
    outputFormat: Literal["png", "jpeg"] = Field(default_factory=lambda: None)
    referenceImages: list[ImageReference] = Field(
        default_factory=lambda: None, max_length=4, json_schema_extra={"ui": {"important": True}}
    )
    ratio: Literal[
        "1024:1024",
        "768:1152",
        "1152:768",
        "768:1024",
        "1024:768",
        "768:960",
        "960:768",
        "576:1024",
        "1024:576",
        "auto",
    ] = Field(default_factory=lambda: None, json_schema_extra={"ui": {"important": True}})

    @model_validator(mode="after")
    def _check_ratio_with_references(self) -> Self:
        if self.ratio not in {None, "auto"} and len(self.referenceImages or ()) < 2:
            raise FieldRuleError(
                "{0} requires at least two images in {1} for an explicit size. "
                "Use auto in {0} or add another image to {1}.",
                "ratio",
                "referenceImages",
            )
        return self


class Ideogram40(RunwayModel):
    endpoint = "text_to_image"
    model_name = "ideogram_4_0"
    promptText: str = Field(
        min_length=1,
        max_length=4000,
        json_schema_extra={"ui": {"field": "textarea", "important": True}},
    )
    quality: Literal["low", "medium", "high"] = Field(default_factory=lambda: None)
    ratio: Literal[
        "2048:2048",
        "2560:1440",
        "1440:2560",
        "2304:1728",
        "1728:2304",
        "2496:1664",
        "1664:2496",
        "3072:1280",
        "1280:3072",
    ] = Field(default_factory=lambda: None, json_schema_extra={"ui": {"important": True}})
    referenceImages: list[ImageReference] = Field(
        default_factory=lambda: None, max_length=1, json_schema_extra={"ui": {"important": True}}
    )
    outputCount: int = Field(default_factory=lambda: None, ge=1, le=4)


class IdeogramPreciseEdit(RunwayModel):
    promptText: str = Field(
        min_length=1,
        max_length=10000,
        json_schema_extra={"ui": {"field": "textarea", "important": True}},
    )
    quality: Literal["very_low", "low", "medium", "high"] = Field(default_factory=lambda: None)
    ratio: str = Field(default_factory=lambda: None, json_schema_extra={"ui": {"important": True}})
    referenceImages: list[ImageReference] = Field(
        default_factory=lambda: None, max_length=5, json_schema_extra={"ui": {"important": True}}
    )
    preciseEdit: bool = Field(default_factory=lambda: None)
    contextWindow: str = Field(default_factory=lambda: None)
    maskUri: ImageURI = Field(default_factory=lambda: None)
    outputCount: int = Field(default_factory=lambda: None, ge=1, le=8)

    @property
    def _editing_field(self) -> str | None:
        if self.maskUri is not None:
            return "maskUri"
        return "preciseEdit" if self.preciseEdit else None

    def _fields_to_clear_for_edit(self) -> list[str]:
        return [
            field
            for field, incompatible in (
                ("ratio", self.ratio is not None),
                ("quality", self.model_name == "ideogram_4_5" and self.quality == "very_low"),
                ("magicPrompt", getattr(self, "magicPrompt", None) in {"on", "off"}),
                ("background", getattr(self, "background", None) is not None),
            )
            if incompatible
        ]

    def _missing_edit_references(self, edit_field: str) -> FieldRuleError:
        clear_fields = self._fields_to_clear_for_edit()
        if self.contextWindow == "auto" and self.maskUri is None:
            clear_fields.append("contextWindow")
        both_edit_fields_set = self.maskUri is not None and self.preciseEdit
        if not clear_fields and not both_edit_fields_set and self.contextWindow in {None, "none"}:
            return FieldRuleError.requires(edit_field, "referenceImages")

        message = "{0} requires {1}. Add one to {maximum} images to {1}."
        if clear_fields:
            names = ", ".join(f"{{{index}}}" for index in range(2, 2 + len(clear_fields)))
            message += f" Leave {names} empty."
        return FieldRuleError(
            message,
            edit_field,
            "referenceImages",
            *clear_fields,
            maximum="four" if self.maskUri is not None else "five",
        )

    @model_validator(mode="after")
    def _check_precise_edit(self) -> Self:
        edit_field = self._editing_field
        if edit_field is not None:
            if not self.referenceImages:
                raise self._missing_edit_references(edit_field)
            if self.ratio is not None:
                raise FieldRuleError.conflict("ratio", edit_field)
        if self.maskUri is not None and len(self.referenceImages) > 4:
            raise FieldRuleError(
                "{0} supports at most four images in {1}. "
                "Remove extra images from {1} or clear {0}.",
                "maskUri",
                "referenceImages",
            )
        if self.contextWindow == "auto" and self.maskUri is None:
            if (
                not self.referenceImages
                or len(self.referenceImages) > 4
                or self._fields_to_clear_for_edit()
            ):
                raise FieldRuleError(
                    '{0} set to "auto" requires {1}. Leave {0} empty.',
                    "contextWindow",
                    "maskUri",
                )
            raise FieldRuleError.requires("contextWindow", "maskUri")
        if self.contextWindow not in {None, "none", "auto"}:
            if not re.fullmatch(r"\s*[0-9]+(?:\s*,\s*[0-9]+){3}\s*", self.contextWindow):
                raise FieldRuleError(
                    "Use none, auto, or top,left,bottom,right pixel coordinates in {0}.",
                    "contextWindow",
                )
            try:
                top, left, bottom, right = map(int, self.contextWindow.split(","))
            except ValueError:
                raise FieldRuleError(
                    "Use smaller pixel coordinates in {0}.", "contextWindow"
                ) from None
            if not (top < bottom and left < right):
                raise FieldRuleError(
                    "Use top,left,bottom,right in {0} with top less than bottom "
                    "and left less than right.",
                    "contextWindow",
                )
            if edit_field is None:
                raise FieldRuleError(
                    "{0} requires an edit. Supply {1}, set {2} to true, or leave {0} empty.",
                    "contextWindow",
                    "maskUri",
                    "preciseEdit",
                )
        return self


class Ideogram45(IdeogramPreciseEdit):
    endpoint = "text_to_image"
    model_name = "ideogram_4_5"
    ratio: Literal[
        "1024:1024",
        "1280:720",
        "720:1280",
        "1152:864",
        "864:1152",
        "1248:832",
        "832:1248",
        "1120:896",
        "896:1120",
        "1440:720",
        "720:1440",
        "2048:2048",
        "2560:1440",
        "1440:2560",
        "2304:1728",
        "1728:2304",
        "2496:1664",
        "1664:2496",
        "2240:1792",
        "1792:2240",
        "2880:1440",
        "1440:2880",
        "1024:576",
        "576:1024",
        "1408:704",
        "704:1408",
        "auto",
    ] = Field(default_factory=lambda: None, json_schema_extra={"ui": {"important": True}})

    @model_validator(mode="after")
    def _check_quality_and_widescreen_size(self) -> Self:
        widescreen_sizes = {
            "1280:720": "1024:576",
            "720:1280": "576:1024",
            "1440:720": "1408:704",
            "720:1440": "704:1408",
        }
        if self.quality == "very_low":
            if (edit_field := self._editing_field) is not None:
                raise FieldRuleError(
                    "{0} cannot be very_low with {1}. Choose a higher {0} or clear {1}.",
                    "quality",
                    edit_field,
                )
            if not self.referenceImages:
                if self.ratio in widescreen_sizes or self.ratio in widescreen_sizes.values():
                    raise FieldRuleError(
                        '{0} "very_low" requires {1}. '
                        "Add an image to {1} or leave {0} empty. In either case, omit {2}.",
                        "quality",
                        "referenceImages",
                        "ratio",
                    )
                raise FieldRuleError.requires("quality", "referenceImages")
        available = (
            widescreen_sizes
            if self.referenceImages
            else {
                with_references: without_references
                for without_references, with_references in widescreen_sizes.items()
            }
        )
        if self.ratio in available:
            raise FieldRuleError(
                "{0} must be {ratio} for this widescreen size with the current {1}. "
                "Use {ratio} in {0} or omit {0}.",
                "ratio",
                "referenceImages",
                ratio=available[self.ratio],
            )
        return self


class Seedream5Flash(RunwayModel):
    endpoint = "text_to_image"
    model_name = "seedream5_flash"
    promptText: str = Field(
        min_length=1,
        max_length=4000,
        json_schema_extra={"ui": {"field": "textarea", "important": True}},
    )
    ratio: Literal[
        "1024:1024",
        "1184:896",
        "896:1184",
        "1376:768",
        "768:1376",
        "1248:832",
        "832:1248",
        "1568:672",
        "2048:2048",
        "2304:1728",
        "1728:2304",
        "2848:1600",
        "1600:2848",
        "2496:1664",
        "1664:2496",
        "3136:1344",
        "auto_1k",
        "auto_2k",
    ] = Field(json_schema_extra={"ui": {"important": True}})
    outputFormat: Literal["png", "jpeg"] = Field(default_factory=lambda: None)
    referenceImages: list[ImageReference] = Field(
        default_factory=lambda: None, max_length=10, json_schema_extra={"ui": {"important": True}}
    )
    outputCount: int = Field(default_factory=lambda: None, ge=1, le=4)


class NanoBanana21(RunwayModel):
    endpoint = "text_to_image"
    model_name = "nano_banana_2.1"
    promptText: str = Field(
        min_length=1,
        max_length=45000,
        json_schema_extra={"ui": {"field": "textarea", "important": True}},
    )
    ratio: Literal[
        "1024:1024",
        "848:1264",
        "1264:848",
        "896:1200",
        "1200:896",
        "928:1152",
        "1152:928",
        "768:1376",
        "1376:768",
        "1584:672",
        "512:2064",
        "2064:512",
        "352:2928",
        "2928:352",
        "2048:2048",
        "1696:2528",
        "2528:1696",
        "1792:2400",
        "2400:1792",
        "1856:2304",
        "2304:1856",
        "1536:2752",
        "2752:1536",
        "3168:1344",
        "1024:4128",
        "4128:1024",
        "704:5856",
        "5856:704",
        "4096:4096",
        "3392:5056",
        "5056:3392",
        "3584:4800",
        "4800:3584",
        "3712:4608",
        "4608:3712",
        "3072:5504",
        "5504:3072",
        "6336:2688",
        "2048:8256",
        "8256:2048",
        "1408:11712",
        "11712:1408",
    ] = Field(json_schema_extra={"ui": {"important": True}})
    thinkingLevel: Literal["minimal", "medium", "high"] = Field(default_factory=lambda: None)
    referenceImages: list[TaggedImageReference] = Field(
        default_factory=lambda: None, max_length=14, json_schema_extra={"ui": {"important": True}}
    )
    outputCount: int = Field(default_factory=lambda: None, ge=1, le=4)


class RecraftV41Flash(RunwayModel):
    endpoint = "text_to_image"
    model_name = "recraft_v4_1_flash"
    seed_field = "seed"
    promptText: str = Field(
        min_length=1,
        max_length=10000,
        json_schema_extra={"ui": {"field": "textarea", "important": True}},
    )
    ratio: Literal[
        "1024:1024",
        "1536:768",
        "768:1536",
        "1280:832",
        "832:1280",
        "1216:896",
        "896:1216",
        "1152:896",
        "896:1152",
        "832:1344",
        "1280:896",
        "896:1280",
        "1344:768",
        "768:1344",
    ] = Field(json_schema_extra={"ui": {"important": True}})
    seed: Seed = Field(default_factory=lambda: None)
    outputFormat: Literal["webp", "png"] = Field(default_factory=lambda: None)
    colors: list[Annotated[str, Field(pattern="^#[0-9a-fA-F]{6}$")]] = Field(
        default_factory=lambda: None, max_length=10
    )
    backgroundColor: str = Field(default_factory=lambda: None, pattern="^#[0-9a-fA-F]{6}$")
    outputCount: int = Field(default_factory=lambda: None, ge=1, le=6)


class RecraftV41Vector(RunwayModel):
    endpoint = "text_to_image"
    model_name = "recraft_v4_1_vector"
    promptText: str = Field(
        min_length=1,
        max_length=10000,
        json_schema_extra={"ui": {"field": "textarea", "important": True}},
    )
    colors: list[Annotated[str, Field(pattern="^#[0-9a-fA-F]{6}$")]] = Field([], max_length=10)
    backgroundColor: str = Field(default_factory=lambda: None, pattern="^#[0-9a-fA-F]{6}$")
    ratio: Literal["1024:1024", "1216:896", "896:1216", "1344:768", "768:1344"] = Field(
        default_factory=lambda: None, json_schema_extra={"ui": {"important": True}}
    )


class IdeogramVectorImage(RunwayModel):
    endpoint = "text_to_image"
    model_name = "ideogram_vector"
    seed_field = "seed"
    promptText: str = Field(
        max_length=9500, json_schema_extra={"ui": {"field": "textarea", "important": True}}
    )
    quality: Literal["low", "medium", "high"] = Field(default_factory=lambda: None)
    seed: int = Field(default_factory=lambda: None, ge=0, le=2147483647)
    ratio: Literal["auto"] = Field(
        default_factory=lambda: None, json_schema_extra={"ui": {"important": True}}
    )
    referenceImages: list[ImageReference] = Field(
        default_factory=lambda: None, max_length=5, json_schema_extra={"ui": {"important": True}}
    )


class GptImage26Sunburst(RunwayModel):
    output_modalities = ("image", "video")
    endpoint = "text_to_image"
    model_name = "gpt_image_2_6_sunburst"
    outputFormat: Literal["png", "jpeg", "webp", "gif", "svg"] = "png"
    frameCount: int = Field(default_factory=lambda: None, ge=2, le=16)
    frameDurationMs: int = Field(default_factory=lambda: None, ge=20, le=2000)
    promptText: str = Field(
        min_length=1,
        max_length=32000,
        json_schema_extra={"ui": {"field": "textarea", "important": True}},
    )
    ratio: GptImageRatio = Field(json_schema_extra={"ui": {"important": True}})
    quality: Literal["low", "medium", "high"] = Field(default_factory=lambda: None)
    reasoningEffort: Literal["low", "medium", "high"] = Field(default_factory=lambda: None)
    background: Literal["transparent", "opaque", "auto"] = Field(default_factory=lambda: None)
    referenceImages: list[TaggedImageReference] = Field(
        default_factory=lambda: None, max_length=16, json_schema_extra={"ui": {"important": True}}
    )
    outputCount: int = Field(default_factory=lambda: None, ge=1, le=10)

    @model_validator(mode="after")
    def _check_output_format(self) -> Self:
        if self.outputFormat in {"gif", "svg"} and self.referenceImages:
            raise FieldRuleError(
                "{0} gif and svg cannot use {1}. "
                "Leave {1} empty or choose png, jpeg, or webp in {0}.",
                "outputFormat",
                "referenceImages",
            )
        if self.outputFormat == "gif" and self.ratio != "auto":
            raise FieldRuleError(
                "{0} gif requires {1} auto. Use auto in {1} or choose another {0}.",
                "outputFormat",
                "ratio",
            )
        if self.outputFormat == "jpeg" and self.background == "transparent":
            raise FieldRuleError(
                "{0} jpeg cannot use a transparent {1}. "
                "Use opaque or auto in {1}, or choose another {0}.",
                "outputFormat",
                "background",
            )
        animation_fields = [
            name
            for name, value in (
                ("frameCount", self.frameCount),
                ("frameDurationMs", self.frameDurationMs),
            )
            if value is not None
        ]
        if animation_fields and self.outputFormat != "gif":
            raise FieldRuleError(
                "{all_fields} are incompatible unless the output format is gif. "
                "Use gif or empty the animation fields.",
                *animation_fields,
                "outputFormat",
            )
        return self


class GptImage26Flare(GptImage26Sunburst):
    output_modalities = ("image", "video")
    endpoint = "text_to_image"
    model_name = "gpt_image_2_6_flare"


class SeedreamLayers(RunwayModel):
    referenceImages: list[ImageReference] = Field(
        min_length=1, max_length=1, json_schema_extra={"ui": {"important": True}}
    )
    resolution: Literal["auto", "1k", "1.5k", "2k"] = Field(
        default_factory=lambda: None, json_schema_extra={"ui": {"important": True}}
    )
    outputFormat: Literal["png", "jpeg"] = Field(default_factory=lambda: None)
    promptText: str = Field(
        default_factory=lambda: None,
        min_length=1,
        max_length=4000,
        json_schema_extra={"ui": {"field": "textarea", "important": True}},
    )

    @model_validator(mode="after")
    def _check_source_format(self) -> Self:
        uri = self.referenceImages[0].uri
        if isinstance(uri, str):
            if not uri.startswith("data:"):
                return self
            mime = re.split(r"[;,]", uri[5:], maxsplit=1)[0].lower()
        else:
            mime = input_mime(uri)
        if mime not in {"image/png", "image/jpeg", "image/jpg"}:
            raise FieldRuleError("Use a PNG or JPEG image in {0}.", ("referenceImages", 0, "uri"))
        return self


class Seedream5ProLayers(SeedreamLayers):
    endpoint = "text_to_image"
    model_name = "seedream5_pro_layers"
    optimizePromptMode: Literal["standard", "fast"] = Field(default_factory=lambda: None)


class Seedream55(RunwayModel):
    endpoint = "text_to_image"
    model_name = "seedream5.5"
    promptText: str = Field(
        min_length=1,
        max_length=4000,
        json_schema_extra={"ui": {"field": "textarea", "important": True}},
    )
    ratio: Literal[
        "1024:1024",
        "1152:864",
        "864:1152",
        "1424:800",
        "800:1424",
        "1248:832",
        "832:1248",
        "1568:672",
        "1536:1536",
        "1792:1344",
        "1344:1792",
        "2048:1152",
        "1152:2048",
        "1872:1248",
        "1248:1872",
        "2352:1008",
        "2048:2048",
        "2368:1776",
        "1776:2368",
        "2816:1584",
        "1584:2816",
        "2496:1664",
        "1664:2496",
        "3136:1344",
        "2880:2880",
        "3264:2448",
        "2448:3264",
        "3840:2160",
        "2160:3840",
        "3504:2336",
        "2336:3504",
        "4368:1872",
        "auto_1k",
        "auto_1.5k",
        "auto_2k",
        "auto_4k",
    ] = Field(json_schema_extra={"ui": {"important": True}})
    outputFormat: Literal["png", "jpeg"] = Field(default_factory=lambda: None)
    background: Literal["transparent", "opaque"] = Field(default_factory=lambda: None)
    referenceImages: list[ImageReference] = Field(
        default_factory=lambda: None,
        min_length=0,
        max_length=10,
        json_schema_extra={"ui": {"important": True}},
    )
    outputCount: int = Field(default_factory=lambda: None, ge=1, le=4)

    @model_validator(mode="after")
    def _check_transparent_format(self) -> Self:
        if self.outputFormat == "jpeg" and self.background == "transparent":
            raise FieldRuleError(
                "A transparent {1} requires png in {0}. Choose png in {0} or change {1} to opaque.",
                "outputFormat",
                "background",
            )
        return self


class Seedream55Layers(SeedreamLayers):
    endpoint = "text_to_image"
    model_name = "seedream5.5_layers"
    maxImages: int = Field(default_factory=lambda: None, ge=2, le=100)


class MinimaxH3Image(RunwayModel):
    endpoint = "text_to_image"
    model_name = "minimax_h3_image"
    promptText: str = Field(
        min_length=1,
        max_length=32000,
        json_schema_extra={"ui": {"field": "textarea", "important": True}},
    )
    ratio: Literal[
        "1024:1024",
        "1152:928",
        "928:1152",
        "1184:896",
        "896:1184",
        "1248:832",
        "832:1248",
        "1376:768",
        "768:1376",
        "1440:736",
        "736:1440",
        "1568:672",
        "672:1568",
        "1760:576",
        "576:1760",
        "2048:2048",
        "2304:1824",
        "1824:2304",
        "2368:1760",
        "1760:2368",
        "2496:1664",
        "1664:2496",
        "2720:1536",
        "1536:2720",
        "2912:1440",
        "1440:2912",
        "3136:1344",
        "1344:3136",
        "3552:1184",
        "1184:3552",
        "4096:4096",
        "4576:3648",
        "3648:4576",
        "4736:3552",
        "3552:4736",
        "5024:3360",
        "3360:5024",
        "5472:3072",
        "3072:5472",
        "5792:2912",
        "2912:5792",
        "6272:2688",
        "2688:6272",
        "7104:2368",
        "2368:7104",
        "auto_1k",
        "auto_2k",
        "auto_4k",
    ] = Field(json_schema_extra={"ui": {"important": True}})
    highspeed: bool = Field(default_factory=lambda: None)
    referenceImages: list[ImageReference] = Field(
        default_factory=lambda: None,
        min_length=0,
        max_length=16,
        json_schema_extra={"ui": {"important": True}},
    )
    outputCount: int = Field(default_factory=lambda: None, ge=1, le=10)


class Gemini25Flash(RunwayModel):
    model_config = ConfigDict(extra="allow")
    endpoint = "text_to_image"
    model_name = "gemini_2.5_flash"
    promptText: str = Field(
        min_length=1,
        max_length=45000,
        json_schema_extra={"ui": {"field": "textarea", "important": True}},
    )
    ratio: Literal[
        "1344:768",
        "768:1344",
        "1024:1024",
        "1184:864",
        "864:1184",
        "1536:672",
        "832:1248",
        "1248:832",
        "896:1152",
        "1152:896",
    ] = Field(json_schema_extra={"ui": {"important": True}})
    referenceImages: list[ReferenceImage] = Field(
        default_factory=lambda: None, max_length=3, json_schema_extra={"ui": {"important": True}}
    )


_IDEOGRAM_46_4K_RATIOS = (
    "4096:4096",
    "4096:2304",
    "2304:4096",
    "4096:3072",
    "3072:4096",
    "3840:2560",
    "2560:3840",
    "3840:3072",
    "3072:3840",
    "4096:2048",
    "2048:4096",
)


class Ideogram46(IdeogramPreciseEdit):
    endpoint = "text_to_image"
    model_name = "ideogram_4_6"
    seed_field = "seed"
    magicPrompt: Literal["auto", "on", "off"] = Field(default_factory=lambda: None)
    background: Literal["transparent", "opaque"] = Field(default_factory=lambda: None)
    seed: int = Field(default_factory=lambda: None, ge=0, le=2147483647)
    ratio: Literal[
        "auto",
        "2048:2048",
        "2560:1440",
        "1440:2560",
        "2304:1728",
        "1728:2304",
        "2496:1664",
        "1664:2496",
        "2240:1792",
        "1792:2240",
        "2880:1440",
        "1440:2880",
        *_IDEOGRAM_46_4K_RATIOS,
    ] = Field(default_factory=lambda: None, json_schema_extra={"ui": {"important": True}})
    referenceImages: list[ImageReference] = Field(
        default_factory=lambda: None,
        min_length=0,
        max_length=5,
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def _check_reference_options(self) -> Self:
        if self.referenceImages and self.magicPrompt in {"on", "off"}:
            raise FieldRuleError(
                "{0} must be auto with {1}. Set {0} to auto or remove {1}.",
                "magicPrompt",
                "referenceImages",
            )
        edit_field = self._editing_field
        if self.background is not None and edit_field is not None:
            raise FieldRuleError.conflict("background", edit_field)
        if self.quality == "very_low" and self.ratio in _IDEOGRAM_46_4K_RATIOS:
            raise FieldRuleError(
                "{0} very_low is available at 2K only. Choose a 2K {1} or a higher {0}.",
                "quality",
                "ratio",
            )
        return self


_NANO_BANANA_3_SVG_SIZES = (
    "1024:1024",
    "832:1248",
    "1248:832",
    "864:1152",
    "1152:864",
    "895:1120",
    "1120:895",
    "756:1344",
    "1344:756",
    "1493:640",
    "512:2048",
    "2048:512",
    "352:2816",
    "2816:352",
    "2048:2048",
    "1664:2496",
    "2496:1664",
    "1752:2336",
    "2336:1752",
    "1817:2272",
    "2272:1817",
    "1530:2720",
    "2720:1530",
    "3061:1312",
    "1024:4096",
    "4096:1024",
    "704:5632",
    "5632:704",
)


class NanoBanana3(RunwayModel):
    endpoint = "text_to_image"
    model_name = "nano_banana_3"
    _input_choices = (("at_least_one_of", ("ratio", "maskUri")),)

    promptText: str = Field(
        min_length=1,
        max_length=45000,
        json_schema_extra={"ui": {"field": "textarea", "important": True}},
    )
    ratio: Literal[
        *_NANO_BANANA_3_SVG_SIZES,
        "4096:4096",
        "3328:4992",
        "4992:3328",
        "3504:4672",
        "4672:3504",
        "3634:4544",
        "4544:3634",
        "3060:5440",
        "5440:3060",
        "6122:2624",
        "2048:8192",
        "8192:2048",
        "1408:11264",
        "11264:1408",
        "8192:8192",
        "6656:9984",
        "9984:6656",
        "7008:9344",
        "9344:7008",
        "7268:9088",
        "9088:7268",
        "6120:10880",
        "10880:6120",
        "12244:5248",
        "4096:16384",
        "16384:4096",
        "2816:22528",
        "22528:2816",
    ] = Field(default_factory=lambda: None, json_schema_extra={"ui": {"important": True}})
    thinkingLevel: Literal["minimal", "medium", "high"] = Field(default_factory=lambda: None)
    referenceImages: list[TaggedImageReference] = Field(
        default_factory=lambda: None, max_length=14, json_schema_extra={"ui": {"important": True}}
    )
    outputCount: int = Field(default_factory=lambda: None, ge=1, le=4)
    background: Literal["opaque", "transparent"] = Field(default_factory=lambda: None)
    outputFormat: Literal["png", "svg"] = Field(default_factory=lambda: None)
    maskUri: ImageURI = Field(default_factory=lambda: None)

    @model_validator(mode="after")
    def _check_edit_and_vector_options(self) -> Self:
        if self.outputFormat == "svg":
            if self.maskUri is not None:
                raise FieldRuleError.conflict("outputFormat", "maskUri")
            if self.ratio is not None and self.ratio not in _NANO_BANANA_3_SVG_SIZES:
                raise FieldRuleError(
                    "{0} svg requires a 1K or 2K {1}. "
                    "Choose a 1K or 2K size in {1}, or use png in {0}.",
                    "outputFormat",
                    "ratio",
                )
            if self.outputCount not in {None, 1}:
                raise FieldRuleError(
                    "{0} svg can produce one image per request. Use 1 in {1} or use png in {0}.",
                    "outputFormat",
                    "outputCount",
                )
        if self.maskUri is not None:
            if len(self.referenceImages or ()) != 1:
                raise FieldRuleError(
                    "{0} requires exactly one image in {1}. Supply one image in {1} or clear {0}.",
                    "maskUri",
                    "referenceImages",
                )
        elif self.ratio is None:
            raise FieldRuleError(
                "{0} is required without {1}. Choose a size in {0} or supply a mask in {1}.",
                "ratio",
                "maskUri",
            )
        return self


class NanoBanana3Layers(RunwayModel):
    endpoint = "text_to_image"
    model_name = "nano_banana_3_layers"
    referenceImages: list[ImageReference] = Field(
        min_length=1, max_length=1, json_schema_extra={"ui": {"important": True}}
    )
    promptText: str = Field(
        default_factory=lambda: None,
        min_length=1,
        max_length=45000,
        json_schema_extra={"ui": {"field": "textarea", "important": True}},
    )


class KreaImage3(RunwayModel):
    endpoint = "text_to_image"
    model_name = "krea_image_3"
    seed_field = "seed"
    promptText: str = Field(
        min_length=1,
        max_length=5000,
        json_schema_extra={"ui": {"field": "textarea", "important": True}},
    )
    negativePromptText: str = Field(
        default_factory=lambda: None,
        min_length=1,
        max_length=1024,
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    ratio: Literal[
        "2048:2048",
        "1824:2288",
        "1776:2368",
        "1680:2512",
        "1536:2736",
        "2288:1824",
        "2368:1776",
        "2512:1680",
        "2736:1536",
        "3136:1344",
        "auto",
    ] = Field(json_schema_extra={"ui": {"important": True}})
    thinkingMode: Literal["fast", "high"] = Field(default_factory=lambda: None)
    variant: Literal["berry", "jam"] = Field(default_factory=lambda: None)
    seed: Seed = Field(default_factory=lambda: None)
    referenceImages: list[ImageReference] = Field(
        default_factory=lambda: None,
        min_length=0,
        max_length=7,
        json_schema_extra={"ui": {"important": True}},
    )


class MuseImage2(RunwayModel):
    endpoint = "text_to_image"
    model_name = "muse_image_2"
    promptText: str = Field(
        min_length=1,
        max_length=32000,
        json_schema_extra={"ui": {"field": "textarea", "important": True}},
    )
    ratio: Literal[
        "2464:1056",
        "2048:1152",
        "1920:1280",
        "1792:1344",
        "1760:1408",
        "1600:1600",
        "1408:1760",
        "1344:1792",
        "1280:1920",
        "1152:2048",
        "1056:2464",
        "auto",
    ] = Field(json_schema_extra={"ui": {"important": True}})
    outputFormat: Literal["webp", "png", "jpeg"] = Field(default_factory=lambda: None)
    referenceImages: list[TaggedImageReference] = Field(
        default_factory=lambda: None,
        min_length=0,
        max_length=10,
        json_schema_extra={"ui": {"important": True}},
    )
    outputCount: int = Field(default_factory=lambda: None, ge=1, le=10)

    @model_validator(mode="after")
    def _check_tags(self) -> Self:
        # An image without a tag is identified by its index, which never repeats.
        tags = [image.tag or index for index, image in enumerate(self.referenceImages or ())]
        reject_repeats("referenceImages", tags, "tag")
        return self


class MagnificPrecisionUpscalerV2(RunwayModel):
    endpoint = "image_upscale"
    model_name = "magnific_precision_upscaler_v2"
    imageUri: ImageURI = Field(json_schema_extra={"ui": {"important": True}})
    scaleFactor: Literal[2, 4, 8, 16] = Field(
        default_factory=lambda: None, json_schema_extra={"type": "number"}
    )
    sharpen: int = Field(default_factory=lambda: None, ge=0, le=100)
    smartGrain: int = Field(default_factory=lambda: None, ge=0, le=100)
    ultraDetail: int = Field(default_factory=lambda: None, ge=0, le=100)
    flavor: Literal["sublime", "photo", "photo_denoiser"] = Field(default_factory=lambda: None)


class NanoBanana3Upscale(RunwayModel):
    endpoint = "image_upscale"
    model_name = "nano_banana_3_upscale"
    imageUri: ImageURI = Field(json_schema_extra={"ui": {"important": True}})
    resolution: Literal["2k", "4k", "8k"] = Field(
        default_factory=lambda: None, json_schema_extra={"ui": {"important": True}}
    )


class IdeogramVectorTrace(RunwayModel):
    endpoint = "image_to_vector"
    model_name = "ideogram_vector"
    imageUri: ImageURI = Field(json_schema_extra={"ui": {"important": True}})
    vectorizationMode: Literal["simple", "default"] = Field(default_factory=lambda: None)


MODELS = (
    Gen4ImageTurbo,
    GptImage2,
    GeminiImage31Flash,
    MuseImage,
    Seedream5Pro,
    Seedream5Lite,
    GrokImagineImage2,
    GeminiImage31FlashLite,
    GeminiImage3Pro,
    GptImage25Flare,
    GptImage25Sunburst,
    BriaFibo15,
    BriaFiboEdit15,
    Ideogram40,
    Ideogram45,
    Seedream5Flash,
    NanoBanana21,
    RecraftV41Flash,
    RecraftV41Vector,
    IdeogramVectorImage,
    GptImage26Sunburst,
    GptImage26Flare,
    Seedream5ProLayers,
    Seedream55,
    Seedream55Layers,
    MinimaxH3Image,
    Gemini25Flash,
    Ideogram46,
    NanoBanana3,
    NanoBanana3Layers,
    KreaImage3,
    MuseImage2,
    MagnificPrecisionUpscalerV2,
    NanoBanana3Upscale,
    IdeogramVectorTrace,
)
