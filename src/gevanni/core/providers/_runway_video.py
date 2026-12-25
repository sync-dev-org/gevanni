"""Runway video generation and processing request models."""

from collections.abc import Callable
from functools import partial
from typing import Annotated, ClassVar, Literal

from pydantic import ConfigDict, Field, WithJsonSchema, model_validator

from gevanni.core.models import Model
from gevanni.core.providers import _runway_video_rules as rules
from gevanni.core.providers._runway_gen4 import Gen45TextToVideo
from gevanni.core.providers._runway_gen4 import PromptImage as FirstFrame
from gevanni.core.providers._runway_models import (
    AudioURI,
    ContentModeration,
    ImageURI,
    RunwayModel,
    Seed,
    VideoURI,
    VisualPrompt,
)

Important = Field(json_schema_extra={"ui": {"important": True}})
MainText = Field(json_schema_extra={"ui": {"important": True, "field": "textarea"}})
LongText = Field(json_schema_extra={"ui": {"field": "textarea"}})
Unset = Field(default_factory=lambda: None)
UUID4Text = Annotated[
    str,
    Field(
        pattern=r"^([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-4[0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12})$",
        json_schema_extra={"format": "uuid"},
    ),
]


class VideoParameters(Model):
    model_config = ConfigDict(strict=True)


# Some public array schemas leave their items unspecified. Declare the documented
# item shapes so that local inputs in their URI fields still use Runway uploads.
class PositionedImage(VideoParameters):
    model_config = ConfigDict(extra="allow")

    uri: ImageURI
    position: Literal["first", "last"] = Unset


class Kling4Frame(VideoParameters):
    uri: ImageURI
    position: Literal["first", "middle", "last"]


class Kling45Frame(VideoParameters):
    uri: ImageURI
    position: Literal["first", "last"]


class VideoReference(VideoParameters):
    uri: VideoURI


class FirstOrLastFrame(VideoParameters):
    position: Literal["first", "last"]
    uri: ImageURI


class MultiPrompt(VideoParameters):
    duration: Annotated[int, Field(ge=1, le=15)]
    prompt: Annotated[Annotated[str, Field(min_length=3, max_length=512)], LongText]


class KlingMultiShotSettings(VideoParameters):
    multiPrompt: Annotated[list[MultiPrompt], Field(min_length=1, max_length=6)] = Unset
    shotType: Literal["intelligence", "customize"] = Unset


class ImageReference(VideoParameters):
    uri: ImageURI


Kling4Ratio = Literal[
    "1280:720",
    "720:1280",
    "940:940",
    "1460:624",
    "1920:1080",
    "1080:1920",
    "1440:1440",
    "2200:940",
    "3840:2160",
    "2160:3840",
    "2880:2880",
    "4396:1884",
    "auto_720p",
    "auto_1080p",
    "auto_4k",
]


Kling4FlashRatio = Literal[
    "1280:720", "720:1280", "960:960", "1464:628", "auto_720p", "940:940", "1460:624"
]


class OptionalKeyframe(VideoParameters):
    model_config = ConfigDict(extra="allow")

    position: Literal["first", "last"] = Unset
    uri: ImageURI


class KlingEditSettings(VideoParameters):
    keepOriginalSound: bool = True
    multiPrompt: Annotated[list[MultiPrompt], Field(min_length=1, max_length=6)] = Unset
    shotType: Literal["intelligence", "customize"] = Unset


SeedanceRatio = Literal[
    "992:432",
    "864:496",
    "752:560",
    "640:640",
    "560:752",
    "496:864",
    "1470:630",
    "1280:720",
    "1112:834",
    "960:960",
    "834:1112",
    "720:1280",
    "2206:946",
    "1920:1080",
    "1664:1248",
    "1440:1440",
    "1248:1664",
    "1080:1920",
    "3840:1646",
    "3840:2160",
    "3840:2880",
    "3840:3840",
    "2880:3840",
    "2160:3840",
]


class AudioReference(VideoParameters):
    model_config = ConfigDict(extra="allow")

    type: Literal["audio"]
    uri: AudioURI


class TypedVideoReference(VideoParameters):
    model_config = ConfigDict(extra="allow")

    type: Literal["video"]
    uri: VideoURI


Seedance25Ratio = Literal[
    "992:432",
    "854:480",
    "752:560",
    "640:640",
    "560:752",
    "480:854",
    "1470:630",
    "1280:720",
    "1112:834",
    "960:960",
    "834:1112",
    "720:1280",
    "2206:946",
    "1920:1080",
    "1664:1248",
    "1440:1440",
    "1248:1664",
    "1080:1920",
    "4398:1886",
    "3840:2160",
    "3326:2494",
    "2880:2880",
    "2494:3326",
    "2160:3840",
    "3840:1646",
    "3840:2880",
    "3840:3840",
    "2880:3840",
]


Seedance25FlashRatio = Literal[
    "992:432",
    "854:480",
    "752:560",
    "640:640",
    "560:752",
    "480:854",
    "1470:630",
    "1280:720",
    "1112:834",
    "960:960",
    "834:1112",
    "720:1280",
]


Seedance26Ratio = Literal[
    "1470:630",
    "1280:720",
    "1112:834",
    "960:960",
    "834:1112",
    "720:1280",
    "2206:946",
    "1920:1080",
    "1664:1248",
    "1440:1440",
    "1248:1664",
    "1080:1920",
    "4398:1886",
    "3840:2160",
    "3326:2494",
    "2880:2880",
    "2494:3326",
    "2160:3840",
    "3840:1646",
    "3840:2880",
    "3840:3840",
    "2880:3840",
]


Seedance2FastRatio = Literal[
    "992:432",
    "864:496",
    "752:560",
    "640:640",
    "560:752",
    "496:864",
    "1470:630",
    "1280:720",
    "1112:834",
    "960:960",
    "834:1112",
    "720:1280",
]


GeminiOmniRatio = Literal[
    "640:360", "360:640", "1280:720", "720:1280", "1920:1080", "1080:1920", "3840:2160", "2160:3840"
]


class StrictAudioReference(VideoParameters):
    type: Literal["audio"]
    uri: AudioURI


class StrictOptionalKeyframe(VideoParameters):
    position: Literal["first", "last"] = Unset
    uri: ImageURI


HappyWanRatio = Literal[
    "992:432",
    "854:480",
    "752:560",
    "640:640",
    "560:752",
    "480:854",
    "1470:630",
    "1280:720",
    "1112:834",
    "960:960",
    "834:1112",
    "720:1280",
    "2206:946",
    "1920:1080",
    "1664:1248",
    "1440:1440",
    "1248:1664",
    "1080:1920",
    "auto_480p",
    "auto_720p",
    "auto_1080p",
]


class StrictTypedVideoReference(VideoParameters):
    type: Literal["video"]
    uri: VideoURI


HappyWanPrimeRatio = Literal[
    "992:432",
    "854:480",
    "752:560",
    "640:640",
    "560:752",
    "480:854",
    "1470:630",
    "1280:720",
    "1112:834",
    "960:960",
    "834:1112",
    "720:1280",
    "2206:946",
    "1920:1080",
    "1664:1248",
    "1440:1440",
    "1248:1664",
    "1080:1920",
    "auto_480p",
    "auto_720p",
    "auto_1080p",
    "4410:1890",
    "3840:2160",
    "3336:2502",
    "2880:2880",
    "2502:3336",
    "2160:3840",
    "4096:2160",
    "auto_4k",
]


Wan3Ratio = Literal[
    "832:480",
    "720:544",
    "624:624",
    "544:720",
    "480:832",
    "1280:720",
    "1104:832",
    "960:960",
    "832:1104",
    "720:1280",
    "1920:1080",
    "1648:1248",
    "1440:1440",
    "1248:1648",
    "1080:1920",
    "auto_480p",
    "auto_720p",
    "auto_1080p",
]


Hailuo3Ratio = Literal["adaptive", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"]


Hailuo3LiteRatio = Literal["21:9", "16:9", "4:3", "1:1", "3:4", "9:16"]


PixVerseRatio = Literal["auto", "16:9", "4:3", "3:2", "21:9", "1:1", "9:16", "3:4", "2:3"]


class ReferenceImage(VideoParameters):
    tag: Annotated[str, Field(min_length=3, max_length=16, pattern="^[a-zA-Z][a-zA-Z0-9_]+$")] = (
        Unset
    )
    uri: ImageURI


class ActTwoImageReference(VideoParameters):
    model_config = ConfigDict(extra="allow")

    type: Literal["image"]
    uri: ImageURI


class TimeRange(VideoParameters):
    end_seconds: Annotated[int, Field(gt=0)]
    start_seconds: Annotated[int, Field(ge=0)]


class KeyframeSeconds(VideoParameters):
    range: TimeRange = Unset
    seconds: Annotated[float, Field(ge=0, le=30)]
    uri: ImageURI


class KeyframeFraction(VideoParameters):
    at: Annotated[float, Field(ge=0, le=1)]
    range: TimeRange = Unset
    uri: ImageURI


class AvatarRunwayPreset(VideoParameters):
    model_config = ConfigDict(extra="allow")

    presetId: Literal[
        "game-character",
        "music-superstar",
        "game-character-man",
        "cat-character",
        "influencer",
        "tennis-coach",
        "human-resource",
        "fashion-designer",
        "cooking-teacher",
    ]
    type: Literal["runway-preset"]


class AvatarCustom(VideoParameters):
    model_config = ConfigDict(extra="allow")

    avatarId: UUID4Text
    type: Literal["custom"]


class SpeechAudio(VideoParameters):
    model_config = ConfigDict(extra="allow")

    audio: AudioURI
    type: Literal["audio"]


class VoicePreset(VideoParameters):
    model_config = ConfigDict(extra="allow")

    presetId: Literal[
        "victoria",
        "vincent",
        "clara",
        "drew",
        "skye",
        "max",
        "morgan",
        "felix",
        "mia",
        "marcus",
        "summer",
        "ruby",
        "aurora",
        "jasper",
        "leo",
        "adrian",
        "nina",
        "emma",
        "blake",
        "david",
        "maya",
        "nathan",
        "sam",
        "georgia",
        "petra",
        "adam",
        "zach",
        "violet",
        "roman",
        "luna",
    ]
    type: Literal["preset"]


class VoiceCustom(VideoParameters):
    model_config = ConfigDict(extra="allow")

    id: UUID4Text
    type: Literal["custom"]


class SpeechText(VideoParameters):
    model_config = ConfigDict(extra="allow")

    text: Annotated[Annotated[str, Field(min_length=1, max_length=5000)], LongText]
    type: Literal["text"]
    voice: Annotated[VoicePreset | VoiceCustom, Field(discriminator="type")] = Unset


HAPPYWAN_HDR_SCHEMA = {
    "if": {"required": ["dynamicRange"], "properties": {"dynamicRange": {"const": "hdr"}}},
    "then": {
        "required": ["ratio"],
        "properties": {"ratio": {"enum": list(rules.HAPPYWAN_4K_RATIOS)}},
    },
}


class RunwayVideoModel(RunwayModel):
    video_rules: ClassVar[tuple[Callable[[Model], None], ...]] = ()

    @model_validator(mode="after")
    def _validate_video_fields(self):
        for rule in self.video_rules:
            rule(self)
        return self


# Gen-4


class Gen45ImageToVideo(Gen45TextToVideo):
    endpoint = "image_to_video"
    model_name = "gen4.5"

    promptImage: Annotated[
        ImageURI | Annotated[list[FirstFrame], Field(min_length=1, max_length=1)], Important
    ]
    ratio: Literal["1280:720", "720:1280", "1104:832", "960:960", "832:1104", "1584:672"]


# Veo


class Veo31ImageToVideo(RunwayVideoModel):
    endpoint = "image_to_video"
    model_name = "veo3.1"
    video_rules = (rules.first_and_last,)
    seed_field = "seed"

    promptText: Annotated[VisualPrompt, MainText] = Unset
    promptImage: Annotated[
        ImageURI | Annotated[list[FirstOrLastFrame], Field(min_length=1, max_length=2)], Important
    ]
    ratio: Literal["1280:720", "720:1280", "1080:1920", "1920:1080"]
    audio: bool = True
    negativePrompt: Annotated[Annotated[str, Field(min_length=1, max_length=1000)], LongText] = (
        Unset
    )
    seed: Seed = Unset
    duration: Annotated[Literal[4, 6, 8], WithJsonSchema({"enum": [4, 6, 8], "type": "number"})] = (
        Unset
    )


class Veo31TextToVideo(RunwayModel):
    endpoint = "text_to_video"
    model_name = "veo3.1"
    seed_field = "seed"

    promptText: Annotated[VisualPrompt, MainText]
    ratio: Literal["1280:720", "720:1280", "1080:1920", "1920:1080"]
    audio: bool = True
    negativePrompt: Annotated[Annotated[str, Field(min_length=1, max_length=1000)], LongText] = (
        Unset
    )
    seed: Seed = Unset
    duration: Annotated[Literal[4, 6, 8], WithJsonSchema({"enum": [4, 6, 8], "type": "number"})] = (
        Unset
    )


class Veo31FastImageToVideo(Veo31ImageToVideo):
    endpoint = "image_to_video"
    model_name = "veo3.1_fast"


class Veo31FastTextToVideo(Veo31TextToVideo):
    endpoint = "text_to_video"
    model_name = "veo3.1_fast"


# Kling


class Kling25TurboProImageToVideo(RunwayVideoModel):
    endpoint = "image_to_video"
    model_name = "kling2.5_turbo_pro"
    video_rules = (rules.first_and_last,)

    promptText: Annotated[Annotated[str, Field(min_length=2, max_length=2500)], MainText]
    promptImage: Annotated[
        ImageURI | Annotated[list[FirstOrLastFrame], Field(min_length=1, max_length=2)], Important
    ]
    cfgScale: Annotated[float, Field(ge=0, le=1)] = 0.5
    duration: Annotated[Literal[5, 10], WithJsonSchema({"enum": [5, 10], "type": "number"})] = Unset


class Kling25TurboProTextToVideo(RunwayModel):
    endpoint = "text_to_video"
    model_name = "kling2.5_turbo_pro"

    promptText: Annotated[Annotated[str, Field(min_length=2, max_length=2500)], MainText]
    ratio: Literal["1920:1080", "1440:1440", "1080:1920", "1280:720", "720:720", "720:1280"] = (
        "1920:1080"
    )
    cfgScale: Annotated[float, Field(ge=0, le=1)] = 0.5
    duration: Annotated[Literal[5, 10], WithJsonSchema({"enum": [5, 10], "type": "number"})] = Unset


class Kling304KImageToVideo(RunwayVideoModel):
    endpoint = "image_to_video"
    model_name = "kling3.0_4k"
    video_rules = (
        rules.first_and_last,
        rules.kling_multishot,
    )

    audio: bool = True
    providerSettings: KlingMultiShotSettings = Unset
    cfgScale: Annotated[float, Field(ge=0, le=1)] = 0.5
    promptText: Annotated[Annotated[str, Field(min_length=2, max_length=2500)], MainText] = Unset
    promptImage: Annotated[
        ImageURI | Annotated[list[FirstOrLastFrame], Field(min_length=1, max_length=2)], Important
    ]
    ratio: Literal["3840:2160", "2160:3840", "2880:2880"] = Unset
    duration: Annotated[int, Field(ge=3, le=15)] = Unset


class Kling304KTextToVideo(RunwayVideoModel):
    endpoint = "text_to_video"
    model_name = "kling3.0_4k"
    video_rules = (rules.kling_multishot,)

    audio: bool = True
    providerSettings: KlingMultiShotSettings = Unset
    cfgScale: Annotated[float, Field(ge=0, le=1)] = 0.5
    promptText: Annotated[Annotated[str, Field(min_length=2, max_length=2500)], MainText] = Unset
    ratio: Literal["3840:2160", "2160:3840", "2880:2880"]
    duration: Annotated[int, Field(ge=3, le=15)] = Unset


class Kling30ProImageToVideo(RunwayVideoModel):
    endpoint = "image_to_video"
    model_name = "kling3.0_pro"
    video_rules = (
        rules.first_and_last,
        rules.kling_multishot,
    )

    audio: bool = True
    providerSettings: KlingMultiShotSettings = Unset
    cfgScale: Annotated[float, Field(ge=0, le=1)] = 0.5
    promptText: Annotated[Annotated[str, Field(min_length=2, max_length=2500)], MainText] = Unset
    promptImage: Annotated[
        ImageURI | Annotated[list[FirstOrLastFrame], Field(min_length=1, max_length=2)], Important
    ]
    ratio: Literal["1920:1080", "1080:1920", "1440:1440"] = Unset
    duration: Annotated[int, Field(ge=3, le=15)] = Unset


class Kling30ProTextToVideo(RunwayVideoModel):
    endpoint = "text_to_video"
    model_name = "kling3.0_pro"
    video_rules = (rules.kling_multishot,)

    audio: bool = True
    providerSettings: KlingMultiShotSettings = Unset
    cfgScale: Annotated[float, Field(ge=0, le=1)] = 0.5
    promptText: Annotated[Annotated[str, Field(min_length=2, max_length=2500)], MainText] = Unset
    ratio: Literal["1920:1080", "1080:1920", "1440:1440"]
    duration: Annotated[int, Field(ge=3, le=15)] = Unset


class Kling30StandardImageToVideo(RunwayVideoModel):
    endpoint = "image_to_video"
    model_name = "kling3.0_standard"
    video_rules = (
        rules.first_and_last,
        rules.kling_multishot,
    )

    audio: bool = True
    providerSettings: KlingMultiShotSettings = Unset
    cfgScale: Annotated[float, Field(ge=0, le=1)] = 0.5
    promptText: Annotated[Annotated[str, Field(min_length=2, max_length=2500)], MainText] = Unset
    promptImage: Annotated[
        ImageURI | Annotated[list[FirstOrLastFrame], Field(min_length=1, max_length=2)], Important
    ]
    ratio: Literal["1280:720", "720:1280", "960:960"] = Unset
    duration: Annotated[int, Field(ge=3, le=15)] = Unset


class Kling30StandardTextToVideo(RunwayVideoModel):
    endpoint = "text_to_video"
    model_name = "kling3.0_standard"
    video_rules = (rules.kling_multishot,)

    audio: bool = True
    providerSettings: KlingMultiShotSettings = Unset
    cfgScale: Annotated[float, Field(ge=0, le=1)] = 0.5
    promptText: Annotated[Annotated[str, Field(min_length=2, max_length=2500)], MainText] = Unset
    ratio: Literal["1280:720", "720:1280", "960:960"]
    duration: Annotated[int, Field(ge=3, le=15)] = Unset


class Kling4ImageToVideo(RunwayVideoModel):
    endpoint = "image_to_video"
    model_name = "kling_4"
    video_rules = (
        rules.kling4_frames,
        rules.kling_image_prompt,
        rules.kling_prompt_length,
        rules.kling_hdr,
    )

    promptImage: Annotated[
        ImageURI | Annotated[list[Kling4Frame], Field(min_length=1, max_length=10)],
        Important,
    ]
    ratio: Literal["auto_720p", "auto_1080p", "auto_4k"] = Unset
    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=26000)], MainText] = Unset
    duration: Annotated[int, Field(ge=3, le=30)] = Unset
    references: Annotated[list[ImageReference], Field(min_length=0, max_length=10)] = Unset
    referenceVideos: Annotated[list[VideoReference], Field(min_length=0, max_length=5)] = Unset
    hdr: bool = Unset


class Kling4TextToVideo(RunwayVideoModel):
    endpoint = "text_to_video"
    model_name = "kling_4"
    video_rules = (rules.kling_prompt_length, rules.kling_hdr)

    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=26000)], MainText]
    ratio: Kling4Ratio = Unset
    duration: Annotated[int, Field(ge=3, le=30)] = Unset
    references: Annotated[list[ImageReference], Field(min_length=0, max_length=10)] = Unset
    referenceVideos: Annotated[list[VideoReference], Field(min_length=0, max_length=5)] = Unset
    hdr: bool = Unset


class Kling4VideoToVideo(RunwayVideoModel):
    endpoint = "video_to_video"
    model_name = "kling_4"
    video_rules = (
        rules.kling4_frames,
        rules.kling_prompt_length,
        rules.kling_hdr,
    )

    videoUri: Annotated[VideoURI, Important]
    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=26000)], MainText]
    ratio: Kling4Ratio = Unset
    duration: Annotated[int, Field(ge=3, le=30)] = Unset
    promptImage: Annotated[
        ImageURI | Annotated[list[Kling4Frame], Field(min_length=1, max_length=10)],
        Important,
    ] = Unset
    references: Annotated[list[ImageReference], Field(min_length=0, max_length=10)] = Unset
    referenceVideos: Annotated[list[VideoReference], Field(min_length=0, max_length=4)] = Unset
    hdr: bool = Unset


class Kling45ImageToVideo(RunwayVideoModel):
    endpoint = "image_to_video"
    model_name = "kling_4_5"
    video_rules = (rules.kling45_last_frame, rules.kling45_frame_formats, rules.kling_prompt_length)

    promptImage: Annotated[
        ImageURI | Annotated[list[Kling45Frame], Field(min_length=1, max_length=2)],
        Important,
    ]
    ratio: Literal["auto_480p", "auto_1080p"] = "auto_1080p"
    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=52000)], MainText] = Unset
    duration: Annotated[int, Field(ge=3, le=45)] | Literal["auto"] = Unset
    draft: bool = Unset


class Kling45TextToVideo(RunwayVideoModel):
    endpoint = "text_to_video"
    model_name = "kling_4_5"
    video_rules = (rules.kling45_draft, rules.kling_prompt_length)

    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=52000)], MainText] = Unset
    ratio: Literal[
        "992:432",
        "854:480",
        "752:560",
        "640:640",
        "560:752",
        "480:854",
        "2206:946",
        "1920:1080",
        "1664:1248",
        "1440:1440",
        "1248:1664",
        "1080:1920",
        "auto_480p",
        "auto_1080p",
    ] = Unset
    duration: Annotated[int, Field(ge=3, le=45)] | Literal["auto"] = Unset
    draft: bool = Unset
    draftTaskId: UUID4Text = Unset


class Kling4FlashImageToVideo(RunwayVideoModel):
    endpoint = "image_to_video"
    model_name = "kling_4_flash"
    video_rules = (
        rules.kling_flash_image_count,
        rules.kling_image_prompt,
        rules.kling_prompt_length,
    )

    promptImage: Annotated[
        ImageURI | Annotated[list[FirstFrame], Field(min_length=1, max_length=1)], Important
    ]
    ratio: Literal["auto_720p"] = Unset
    duration: Annotated[int, Field(ge=3, le=20)] = Unset
    references: Annotated[list[ImageReference], Field(min_length=0, max_length=10)] = Unset
    referenceVideos: Annotated[list[VideoReference], Field(min_length=0, max_length=5)] = Unset
    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=26000)], MainText] = Unset


class Kling4FlashTextToVideo(RunwayVideoModel):
    endpoint = "text_to_video"
    model_name = "kling_4_flash"
    video_rules = (rules.kling_prompt_length,)

    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=26000)], MainText]
    duration: Annotated[int, Field(ge=3, le=20)] = Unset
    references: Annotated[list[ImageReference], Field(min_length=0, max_length=10)] = Unset
    referenceVideos: Annotated[list[VideoReference], Field(min_length=0, max_length=5)] = Unset
    ratio: Kling4FlashRatio = Unset


class Kling4FlashVideoToVideo(RunwayVideoModel):
    endpoint = "video_to_video"
    model_name = "kling_4_flash"
    video_rules = (rules.kling_flash_video_count, rules.kling_prompt_length)

    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=26000)], MainText]
    videoUri: Annotated[VideoURI, Important]
    duration: Annotated[int, Field(ge=3, le=20)] = Unset
    references: Annotated[list[ImageReference], Field(min_length=0, max_length=10)] = Unset
    referenceVideos: Annotated[list[VideoReference], Field(min_length=0, max_length=5)] = Unset
    ratio: Kling4FlashRatio = Unset


class KlingO34KImageToVideo(RunwayVideoModel):
    endpoint = "image_to_video"
    model_name = "klingO3_4k"
    video_rules = (
        rules.first_and_last,
        rules.kling_multishot,
        rules.kling_o3_references,
        rules.kling_o3_last_frame,
    )

    audio: bool = True
    providerSettings: KlingMultiShotSettings = Unset
    promptText: Annotated[Annotated[str, Field(min_length=2, max_length=2500)], MainText] = Unset
    promptImage: Annotated[
        ImageURI | Annotated[list[FirstOrLastFrame], Field(min_length=1, max_length=2)], Important
    ]
    ratio: Literal["3840:2160", "2160:3840", "2880:2880"] = Unset
    duration: Annotated[int, Field(ge=3, le=15)] = Unset
    references: ImageURI | list[OptionalKeyframe] = Unset


class KlingO34KTextToVideo(RunwayVideoModel):
    endpoint = "text_to_video"
    model_name = "klingO3_4k"
    video_rules = (rules.kling_multishot,)

    audio: bool = True
    providerSettings: KlingMultiShotSettings = Unset
    promptText: Annotated[Annotated[str, Field(min_length=2, max_length=2500)], MainText] = Unset
    ratio: Literal["3840:2160", "2160:3840", "2880:2880"]
    duration: Annotated[int, Field(ge=3, le=15)] = Unset


class KlingO34KVideoToVideo(RunwayVideoModel):
    endpoint = "video_to_video"
    model_name = "klingO3_4k"
    video_rules = (
        rules.kling_o3_edit_settings,
        rules.kling_multishot,
        rules.kling_o3_references,
    )

    providerSettings: KlingEditSettings = Field(
        default_factory=KlingEditSettings,
        json_schema_extra={"default": {"keepOriginalSound": True}},
    )
    promptText: Annotated[Annotated[str, Field(min_length=2, max_length=2500)], MainText]
    promptVideo: Annotated[VideoURI, Important]
    references: ImageURI | list[OptionalKeyframe] = Unset


class KlingO3ProImageToVideo(RunwayVideoModel):
    endpoint = "image_to_video"
    model_name = "klingO3_pro"
    video_rules = (
        rules.first_and_last,
        rules.kling_multishot,
        rules.kling_o3_references,
        rules.kling_o3_last_frame,
    )

    audio: bool = True
    providerSettings: KlingMultiShotSettings = Unset
    promptText: Annotated[Annotated[str, Field(min_length=2, max_length=2500)], MainText] = Unset
    promptImage: Annotated[
        ImageURI | Annotated[list[FirstOrLastFrame], Field(min_length=1, max_length=2)], Important
    ]
    ratio: Literal["1920:1080", "1080:1920", "1440:1440"] = Unset
    duration: Annotated[int, Field(ge=3, le=15)] = Unset
    references: ImageURI | list[OptionalKeyframe] = Unset


class KlingO3ProTextToVideo(RunwayVideoModel):
    endpoint = "text_to_video"
    model_name = "klingO3_pro"
    video_rules = (rules.kling_multishot,)

    audio: bool = True
    providerSettings: KlingMultiShotSettings = Unset
    promptText: Annotated[Annotated[str, Field(min_length=2, max_length=2500)], MainText] = Unset
    ratio: Literal["1920:1080", "1080:1920", "1440:1440"]
    duration: Annotated[int, Field(ge=3, le=15)] = Unset


class KlingO3ProVideoToVideo(KlingO34KVideoToVideo):
    endpoint = "video_to_video"
    model_name = "klingO3_pro"


class KlingO3StandardImageToVideo(RunwayVideoModel):
    endpoint = "image_to_video"
    model_name = "klingO3_standard"
    video_rules = (
        rules.first_and_last,
        rules.kling_multishot,
        rules.kling_o3_references,
        rules.kling_o3_last_frame,
    )

    audio: bool = True
    providerSettings: KlingMultiShotSettings = Unset
    promptText: Annotated[Annotated[str, Field(min_length=2, max_length=2500)], MainText] = Unset
    promptImage: Annotated[
        ImageURI | Annotated[list[FirstOrLastFrame], Field(min_length=1, max_length=2)], Important
    ]
    ratio: Literal["1280:720", "720:1280", "960:960"] = Unset
    duration: Annotated[int, Field(ge=3, le=15)] = Unset
    references: ImageURI | list[OptionalKeyframe] = Unset


class KlingO3StandardTextToVideo(RunwayVideoModel):
    endpoint = "text_to_video"
    model_name = "klingO3_standard"
    video_rules = (rules.kling_multishot,)

    audio: bool = True
    providerSettings: KlingMultiShotSettings = Unset
    promptText: Annotated[Annotated[str, Field(min_length=2, max_length=2500)], MainText] = Unset
    ratio: Literal["1280:720", "720:1280", "960:960"]
    duration: Annotated[int, Field(ge=3, le=15)] = Unset


class KlingO3StandardVideoToVideo(KlingO34KVideoToVideo):
    endpoint = "video_to_video"
    model_name = "klingO3_standard"


# Seedance


class Seedance2ImageToVideo(RunwayVideoModel):
    endpoint = "image_to_video"
    model_name = "seedance2"
    video_rules = (rules.distinct_image_modes,)
    seed_field = "seed"

    promptImage: Annotated[ImageURI | list[OptionalKeyframe], Important]
    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=10000)], MainText] = Unset
    audio: bool = True
    seed: Seed = Unset
    bitrate: Literal["standard", "high"] = "standard"
    duration: Annotated[int, Field(ge=4, le=15)] | Literal["auto"] = Unset
    ratio: SeedanceRatio = Unset
    referenceAudio: Annotated[list[AudioReference], Field(max_length=3)] = Unset


class Seedance2TextToVideo(RunwayModel):
    endpoint = "text_to_video"
    model_name = "seedance2"
    seed_field = "seed"

    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=10000)], MainText]
    audio: bool = True
    seed: Seed = Unset
    bitrate: Literal["standard", "high"] = "standard"
    duration: Annotated[int, Field(ge=4, le=15)] | Literal["auto"] = Unset
    ratio: SeedanceRatio = Unset
    references: Annotated[list[ImageReference], Field(max_length=9)] = Unset
    referenceVideos: Annotated[list[TypedVideoReference], Field(max_length=3)] = Unset
    referenceAudio: Annotated[list[AudioReference], Field(max_length=3)] = Unset


class Seedance2VideoToVideo(RunwayModel):
    endpoint = "video_to_video"
    model_name = "seedance2"
    seed_field = "seed"

    promptVideo: Annotated[VideoURI, Important]
    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=10000)], MainText] = Unset
    audio: bool = True
    seed: Seed = Unset
    bitrate: Literal["standard", "high"] = "standard"
    duration: Annotated[int, Field(ge=4, le=15)] | Literal["auto"] = Unset
    ratio: SeedanceRatio = Unset
    references: Annotated[list[ImageReference], Field(max_length=9)] = Unset
    referenceVideos: Annotated[list[TypedVideoReference], Field(max_length=2)] = Unset
    referenceAudio: Annotated[list[AudioReference], Field(max_length=3)] = Unset


class Seedance25ImageToVideo(RunwayVideoModel):
    endpoint = "image_to_video"
    model_name = "seedance2_5"
    video_rules = (
        rules.distinct_image_modes,
        rules.seedance_preview_format,
    )
    seed_field = "seed"

    promptImage: Annotated[ImageURI | list[OptionalKeyframe], Important]
    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=15000)], MainText] = Unset
    audio: bool = True
    seed: Seed = Unset
    outputFormat: Literal["mp4", "mov"] = Unset
    duration: Annotated[int, Field(ge=4, le=30)] | Literal["auto"] = Unset
    ratio: Seedance25Ratio = Unset
    referenceAudio: Annotated[list[AudioReference], Field(max_length=10)] = Unset
    draft: bool = Unset


class Seedance25TextToVideo(RunwayVideoModel):
    endpoint = "text_to_video"
    model_name = "seedance2_5"
    video_rules = (
        rules.seedance_draft,
        rules.seedance_preview_format,
    )
    seed_field = "seed"

    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=15000)], MainText] = Unset
    audio: bool = Unset
    seed: Seed = Unset
    outputFormat: Literal["mp4", "mov"] = Unset
    duration: Annotated[int, Field(ge=4, le=30)] | Literal["auto"] = Unset
    ratio: Seedance25Ratio = Unset
    references: Annotated[list[ImageReference], Field(max_length=30)] = Unset
    referenceVideos: Annotated[list[TypedVideoReference], Field(max_length=10)] = Unset
    referenceAudio: Annotated[list[AudioReference], Field(max_length=10)] = Unset
    draft: bool = Unset
    draftTaskId: UUID4Text = Unset
    enhanceResolution: Literal["1080p", "4k"] = Unset


class Seedance25VideoToVideo(RunwayVideoModel):
    endpoint = "video_to_video"
    model_name = "seedance2_5"
    video_rules = (
        rules.seedance_video_mode,
        rules.seedance_preview_format,
    )
    seed_field = "seed"

    promptVideo: Annotated[VideoURI, Important]
    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=15000)], MainText] = Unset
    audio: bool = True
    seed: Seed = Unset
    outputFormat: Literal["mp4", "mov"] = Unset
    mode: Literal["reference", "extend", "edit"] = "reference"
    duration: Annotated[int, Field(ge=4, le=30)] | Literal["auto"] = Unset
    ratio: Seedance25Ratio = Unset
    references: Annotated[list[ImageReference], Field(max_length=30)] = Unset
    referenceVideos: Annotated[list[TypedVideoReference], Field(max_length=9)] = Unset
    referenceAudio: Annotated[list[AudioReference], Field(max_length=10)] = Unset
    draft: bool = Unset


class Seedance25FlashImageToVideo(RunwayVideoModel):
    endpoint = "image_to_video"
    model_name = "seedance2_5_flash"
    video_rules = (partial(rules.distinct_image_modes, max_references=10),)
    seed_field = "seed"

    promptImage: Annotated[ImageURI | list[OptionalKeyframe], Important]
    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=15000)], MainText] = Unset
    audio: bool = True
    seed: Seed = Unset
    outputFormat: Literal["mp4", "mov"] = Unset
    duration: Annotated[int, Field(ge=4, le=30)] | Literal["auto"] = Unset
    ratio: Seedance25FlashRatio = Unset
    referenceAudio: Annotated[list[AudioReference], Field(max_length=5)] = Unset


class Seedance25FlashTextToVideo(RunwayModel):
    endpoint = "text_to_video"
    model_name = "seedance2_5_flash"
    seed_field = "seed"

    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=15000)], MainText] = Unset
    audio: bool = Unset
    seed: Seed = Unset
    outputFormat: Literal["mp4", "mov"] = Unset
    duration: Annotated[int, Field(ge=4, le=30)] | Literal["auto"] = Unset
    ratio: Seedance25FlashRatio = Unset
    references: Annotated[list[ImageReference], Field(max_length=10)] = Unset
    referenceVideos: Annotated[list[TypedVideoReference], Field(max_length=5)] = Unset
    referenceAudio: Annotated[list[AudioReference], Field(max_length=5)] = Unset


class Seedance25FlashVideoToVideo(RunwayVideoModel):
    endpoint = "video_to_video"
    model_name = "seedance2_5_flash"
    video_rules = (rules.seedance_video_mode,)
    seed_field = "seed"

    promptVideo: Annotated[VideoURI, Important]
    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=15000)], MainText] = Unset
    audio: bool = True
    seed: Seed = Unset
    outputFormat: Literal["mp4", "mov"] = Unset
    mode: Literal["reference", "extend", "edit"] = "reference"
    duration: Annotated[int, Field(ge=4, le=30)] | Literal["auto"] = Unset
    ratio: Seedance25FlashRatio = Unset
    references: Annotated[list[ImageReference], Field(max_length=10)] = Unset
    referenceVideos: Annotated[list[TypedVideoReference], Field(max_length=4)] = Unset
    referenceAudio: Annotated[list[AudioReference], Field(max_length=5)] = Unset


class Seedance26ImageToVideo(RunwayVideoModel):
    endpoint = "image_to_video"
    model_name = "seedance2_6"
    video_rules = (partial(rules.distinct_image_modes, max_references=30),)
    seed_field = "seed"

    promptImage: Annotated[ImageURI | list[OptionalKeyframe], Important]
    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=15000)], MainText] = Unset
    audio: bool = True
    seed: Seed = Unset
    outputFormat: Literal["mp4", "mov"] = Unset
    duration: Annotated[int, Field(ge=4, le=30)] | Literal["auto"] = Unset
    ratio: Seedance26Ratio = Unset
    referenceAudio: Annotated[list[AudioReference], Field(max_length=10)] = Unset


class Seedance26TextToVideo(RunwayModel):
    endpoint = "text_to_video"
    model_name = "seedance2_6"
    seed_field = "seed"

    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=15000)], MainText] = Unset
    audio: bool = Unset
    seed: Seed = Unset
    outputFormat: Literal["mp4", "mov"] = Unset
    duration: Annotated[int, Field(ge=4, le=30)] | Literal["auto"] = Unset
    ratio: Seedance26Ratio = Unset
    references: Annotated[list[ImageReference], Field(max_length=30)] = Unset
    referenceVideos: Annotated[list[TypedVideoReference], Field(max_length=10)] = Unset
    referenceAudio: Annotated[list[AudioReference], Field(max_length=10)] = Unset


class Seedance26VideoToVideo(RunwayVideoModel):
    endpoint = "video_to_video"
    model_name = "seedance2_6"
    video_rules = (rules.seedance_video_mode,)
    seed_field = "seed"

    promptVideo: Annotated[VideoURI, Important]
    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=15000)], MainText] = Unset
    audio: bool = True
    seed: Seed = Unset
    outputFormat: Literal["mp4", "mov"] = Unset
    mode: Literal["reference", "extend", "edit"] = "reference"
    duration: Annotated[int, Field(ge=4, le=30)] | Literal["auto"] = Unset
    ratio: Seedance26Ratio = Unset
    references: Annotated[list[ImageReference], Field(max_length=30)] = Unset
    referenceVideos: Annotated[list[TypedVideoReference], Field(max_length=9)] = Unset
    referenceAudio: Annotated[list[AudioReference], Field(max_length=10)] = Unset


class Seedance2FastImageToVideo(RunwayVideoModel):
    endpoint = "image_to_video"
    model_name = "seedance2_fast"
    video_rules = (rules.distinct_image_modes,)
    seed_field = "seed"

    promptImage: Annotated[ImageURI | list[OptionalKeyframe], Important]
    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=10000)], MainText] = Unset
    audio: bool = True
    seed: Seed = Unset
    bitrate: Literal["standard", "high"] = "standard"
    duration: Annotated[int, Field(ge=4, le=15)] | Literal["auto"] = Unset
    ratio: Seedance2FastRatio = Unset
    referenceAudio: Annotated[list[AudioReference], Field(max_length=3)] = Unset


class Seedance2FastTextToVideo(RunwayModel):
    endpoint = "text_to_video"
    model_name = "seedance2_fast"
    seed_field = "seed"

    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=10000)], MainText]
    audio: bool = True
    seed: Seed = Unset
    bitrate: Literal["standard", "high"] = "standard"
    duration: Annotated[int, Field(ge=4, le=15)] | Literal["auto"] = Unset
    ratio: Seedance2FastRatio = Unset
    references: Annotated[list[ImageReference], Field(max_length=9)] = Unset
    referenceVideos: Annotated[list[TypedVideoReference], Field(max_length=3)] = Unset
    referenceAudio: Annotated[list[AudioReference], Field(max_length=3)] = Unset


class Seedance2FastVideoToVideo(RunwayModel):
    endpoint = "video_to_video"
    model_name = "seedance2_fast"
    seed_field = "seed"

    promptVideo: Annotated[VideoURI, Important]
    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=10000)], MainText] = Unset
    audio: bool = True
    seed: Seed = Unset
    bitrate: Literal["standard", "high"] = "standard"
    duration: Annotated[int, Field(ge=4, le=15)] | Literal["auto"] = Unset
    ratio: Seedance2FastRatio = Unset
    references: Annotated[list[ImageReference], Field(max_length=9)] = Unset
    referenceVideos: Annotated[list[TypedVideoReference], Field(max_length=2)] = Unset
    referenceAudio: Annotated[list[AudioReference], Field(max_length=3)] = Unset


class Seedance2MiniImageToVideo(Seedance2FastImageToVideo):
    endpoint = "image_to_video"
    model_name = "seedance2_mini"


class Seedance2MiniTextToVideo(Seedance2FastTextToVideo):
    endpoint = "text_to_video"
    model_name = "seedance2_mini"


class Seedance2MiniVideoToVideo(Seedance2FastVideoToVideo):
    endpoint = "video_to_video"
    model_name = "seedance2_mini"


# Gemini Omni


class GeminiOmniFlashImageToVideo(RunwayModel):
    endpoint = "image_to_video"
    model_name = "gemini_omni_flash"
    model_config = ConfigDict(extra="allow")

    promptImage: Annotated[
        ImageURI | Annotated[list[FirstFrame], Field(min_length=1, max_length=1)], Important
    ]
    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=4000)], MainText] = Unset
    ratio: Literal["1280:720", "720:1280"] = Unset
    duration: Annotated[int, Field(ge=3, le=10)] = Unset


class GeminiOmniFlashTextToVideo(RunwayModel):
    endpoint = "text_to_video"
    model_name = "gemini_omni_flash"
    model_config = ConfigDict(extra="allow")

    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=4000)], MainText]
    ratio: Literal["1280:720", "720:1280"] = Unset
    duration: Annotated[int, Field(ge=3, le=10)] = Unset


class GeminiOmniFlashVideoToVideo(RunwayModel):
    endpoint = "video_to_video"
    model_name = "gemini_omni_flash"

    videoUri: Annotated[VideoURI, Important]
    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=4000)], MainText]
    references: Annotated[list[ImageReference], Field(max_length=5)] = Unset


class GeminiOmniFlash11ImageToVideo(RunwayVideoModel):
    endpoint = "image_to_video"
    model_name = "gemini_omni_flash_1.1"
    video_rules = (rules.first_and_last,)

    promptImage: Annotated[
        ImageURI | Annotated[list[FirstOrLastFrame], Field(min_length=1, max_length=2)], Important
    ]
    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=4000)], MainText]
    ratio: GeminiOmniRatio = Unset
    duration: Literal["auto"] | Annotated[int, Field(ge=3, le=10)] = Unset


class GeminiOmniFlash11TextToVideo(RunwayModel):
    endpoint = "text_to_video"
    model_name = "gemini_omni_flash_1.1"

    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=4000)], MainText]
    ratio: GeminiOmniRatio = Unset
    duration: Literal["auto"] | Annotated[int, Field(ge=3, le=10)] = Unset
    references: Annotated[list[ImageReference], Field(max_length=5)] = Unset
    referenceVideos: Annotated[list[VideoReference], Field(max_length=3)] = Unset


class GeminiOmniFlash11VideoToVideo(RunwayModel):
    endpoint = "video_to_video"
    model_name = "gemini_omni_flash_1.1"

    videoUri: Annotated[VideoURI, Important]
    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=4000)], MainText]
    mode: Literal["reference", "extend", "edit"] = "reference"
    ratio: GeminiOmniRatio = Unset
    duration: Literal["auto"] | Annotated[int, Field(ge=3, le=10)] = Unset
    references: Annotated[list[ImageReference], Field(max_length=5)] = Unset


class GeminiOmniFlash12ImageToVideo(RunwayVideoModel):
    endpoint = "image_to_video"
    model_name = "gemini_omni_flash_1.2"
    video_rules = (rules.first_and_last,)

    promptImage: Annotated[
        ImageURI | Annotated[list[FirstOrLastFrame], Field(min_length=1, max_length=2)], Important
    ]
    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=4000)], MainText]
    ratio: GeminiOmniRatio = Unset
    duration: Literal["auto"] | Annotated[int, Field(ge=3, le=15)] = Unset


class GeminiOmniFlash12TextToVideo(RunwayModel):
    endpoint = "text_to_video"
    model_name = "gemini_omni_flash_1.2"

    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=4000)], MainText]
    ratio: GeminiOmniRatio = Unset
    duration: Literal["auto"] | Annotated[int, Field(ge=3, le=15)] = Unset
    references: Annotated[list[ImageReference], Field(min_length=0, max_length=5)] = Unset
    referenceVideos: Annotated[list[VideoReference], Field(min_length=0, max_length=3)] = Unset


class GeminiOmniFlash12VideoToVideo(RunwayVideoModel):
    endpoint = "video_to_video"
    model_name = "gemini_omni_flash_1.2"
    video_rules = (rules.gemini_video_mode,)

    videoUri: Annotated[VideoURI, Important]
    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=4000)], MainText]
    mode: Literal["reference", "extend", "edit"] = "reference"
    resolution: Literal["360p", "720p", "1080p", "4k"] = Unset
    ratio: GeminiOmniRatio = Unset
    duration: Literal["auto"] | Annotated[int, Field(ge=3, le=15)] = Unset
    references: Annotated[list[ImageReference], Field(min_length=0, max_length=5)] = Unset


# Grok Imagine


class GrokImagine15ImageToVideo(RunwayModel):
    endpoint = "image_to_video"
    model_name = "grok_imagine_1_5"

    promptImage: Annotated[
        ImageURI | Annotated[list[FirstFrame], Field(min_length=1, max_length=1)], Important
    ]
    resolution: Literal["480p", "720p", "1080p"] = Unset
    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=2500)], MainText] = Unset
    duration: Annotated[int, Field(ge=1, le=15)] = Unset


class GrokImagine15TextToVideo(RunwayVideoModel):
    endpoint = "text_to_video"
    model_name = "grok_imagine_1_5"
    video_rules = (rules.grok_visual_references,)

    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=2500)], MainText]
    resolution: Literal["480p", "720p", "1080p"] = Unset
    duration: Annotated[int, Field(ge=1, le=15)] = Unset
    ratio: Literal["1:1", "16:9", "9:16", "4:3", "3:4", "3:2", "2:3"] = Unset
    references: Annotated[list[ImageReference], Field(max_length=7)] = Unset
    referenceAudio: Annotated[list[StrictAudioReference], Field(max_length=3)] = Unset


class GrokImagine15LiteImageToVideo(RunwayModel):
    endpoint = "image_to_video"
    model_name = "grok_imagine_1_5_lite"

    promptImage: Annotated[
        ImageURI | Annotated[list[FirstFrame], Field(min_length=1, max_length=1)], Important
    ]
    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=2500)], MainText] = Unset
    duration: Annotated[int, Field(ge=1, le=15)] = Unset
    ratio: Literal["auto_480p", "auto_720p", "auto_1080p"] = Unset


class GrokImagine15LiteTextToVideo(RunwayModel):
    endpoint = "text_to_video"
    model_name = "grok_imagine_1_5_lite"

    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=2500)], MainText]
    duration: Annotated[int, Field(ge=1, le=15)] = Unset
    ratio: Literal[
        "848:480",
        "480:848",
        "480:480",
        "640:480",
        "480:640",
        "720:480",
        "480:720",
        "1280:720",
        "720:1280",
        "720:720",
        "960:720",
        "720:960",
        "1088:720",
        "720:1088",
        "1904:1072",
        "1072:1904",
        "1424:1424",
        "1648:1232",
        "1232:1648",
        "1744:1152",
        "1152:1744",
    ] = Unset


# Wan and HappyWan


class HappyWanImageToVideo(RunwayVideoModel):
    endpoint = "image_to_video"
    model_name = "happywan"
    video_rules = (rules.keyframes_without_other_media,)

    promptImage: Annotated[
        ImageURI | Annotated[list[StrictOptionalKeyframe], Field(min_length=1, max_length=50)],
        Important,
    ]
    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=25000)], MainText]
    audio: bool = Unset
    duration: Annotated[int, Field(ge=2, le=45)] = Unset
    ratio: HappyWanRatio = Unset
    referenceVideos: Annotated[
        list[StrictTypedVideoReference], Field(min_length=0, max_length=10)
    ] = Unset
    referenceAudio: Annotated[list[StrictAudioReference], Field(min_length=0, max_length=10)] = (
        Unset
    )


class HappyWanTextToVideo(RunwayModel):
    endpoint = "text_to_video"
    model_name = "happywan"

    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=25000)], MainText]
    audio: bool = Unset
    duration: Annotated[int, Field(ge=2, le=45)] = Unset
    ratio: HappyWanRatio = Unset
    references: Annotated[list[ImageReference], Field(min_length=0, max_length=50)] = Unset
    referenceVideos: Annotated[
        list[StrictTypedVideoReference], Field(min_length=0, max_length=10)
    ] = Unset
    referenceAudio: Annotated[list[StrictAudioReference], Field(min_length=0, max_length=10)] = (
        Unset
    )


class HappyWanVideoToVideo(RunwayVideoModel):
    endpoint = "video_to_video"
    model_name = "happywan"
    video_rules = (rules.happywan_video_mode,)

    promptVideo: Annotated[VideoURI, Important]
    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=25000)], MainText]
    audio: bool = Unset
    mode: Literal["reference", "edit", "extend"] = "reference"
    duration: Annotated[int, Field(ge=2, le=45)] = Unset
    ratio: HappyWanRatio = Unset
    references: Annotated[list[ImageReference], Field(min_length=0, max_length=50)] = Unset
    referenceVideos: Annotated[
        list[StrictTypedVideoReference], Field(min_length=0, max_length=9)
    ] = Unset
    referenceAudio: Annotated[list[StrictAudioReference], Field(min_length=0, max_length=10)] = (
        Unset
    )


class HappyWanPrimeImageToVideo(RunwayVideoModel):
    endpoint = "image_to_video"
    model_name = "happywan_prime"
    video_rules = (
        rules.keyframes_without_other_media,
        rules.happywan_prime_hdr,
        rules.happywan_prime_frame_ratio,
    )
    model_config = ConfigDict(json_schema_extra=HAPPYWAN_HDR_SCHEMA)

    promptImage: Annotated[
        ImageURI | Annotated[list[StrictOptionalKeyframe], Field(min_length=1, max_length=50)],
        Important,
    ]
    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=25000)], MainText]
    audio: bool = Unset
    duration: Annotated[int, Field(ge=2, le=45)] = Unset
    ratio: HappyWanPrimeRatio = Unset
    referenceVideos: Annotated[
        list[StrictTypedVideoReference], Field(min_length=0, max_length=10)
    ] = Unset
    referenceAudio: Annotated[list[StrictAudioReference], Field(min_length=0, max_length=10)] = (
        Unset
    )
    dynamicRange: Literal["sdr", "hdr"] = Unset


class HappyWanPrimeTextToVideo(RunwayVideoModel):
    endpoint = "text_to_video"
    model_name = "happywan_prime"
    video_rules = (rules.happywan_prime_hdr,)
    model_config = ConfigDict(json_schema_extra=HAPPYWAN_HDR_SCHEMA)

    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=25000)], MainText]
    audio: bool = Unset
    duration: Annotated[int, Field(ge=2, le=45)] = Unset
    ratio: HappyWanPrimeRatio = Unset
    references: Annotated[list[ImageReference], Field(min_length=0, max_length=50)] = Unset
    referenceVideos: Annotated[
        list[StrictTypedVideoReference], Field(min_length=0, max_length=10)
    ] = Unset
    referenceAudio: Annotated[list[StrictAudioReference], Field(min_length=0, max_length=10)] = (
        Unset
    )
    dynamicRange: Literal["sdr", "hdr"] = Unset


class HappyWanPrimeVideoToVideo(RunwayVideoModel):
    endpoint = "video_to_video"
    model_name = "happywan_prime"
    video_rules = (
        rules.happywan_video_mode,
        rules.happywan_prime_hdr,
    )
    model_config = ConfigDict(json_schema_extra=HAPPYWAN_HDR_SCHEMA)

    promptVideo: Annotated[VideoURI, Important]
    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=25000)], MainText]
    audio: bool = Unset
    mode: Literal["reference", "edit", "extend"] = "reference"
    duration: Annotated[int, Field(ge=2, le=45)] = Unset
    ratio: HappyWanPrimeRatio = Unset
    references: Annotated[list[ImageReference], Field(min_length=0, max_length=50)] = Unset
    referenceVideos: Annotated[
        list[StrictTypedVideoReference], Field(min_length=0, max_length=9)
    ] = Unset
    referenceAudio: Annotated[list[StrictAudioReference], Field(min_length=0, max_length=10)] = (
        Unset
    )
    dynamicRange: Literal["sdr", "hdr"] = Unset


class Wan3ImageToVideo(RunwayVideoModel):
    endpoint = "image_to_video"
    model_name = "wan3"
    video_rules = (rules.keyframes_without_other_media, rules.wan_keyframe_ratio)

    promptImage: Annotated[
        ImageURI | Annotated[list[PositionedImage], Field(min_length=1, max_length=10)],
        Important,
    ]
    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=20000)], MainText]
    audio: bool = Unset
    duration: Annotated[int, Field(ge=2, le=30)] = Unset
    ratio: Wan3Ratio = Unset
    referenceVideos: Annotated[list[StrictTypedVideoReference], Field(max_length=5)] = Unset
    referenceAudio: Annotated[list[StrictAudioReference], Field(max_length=5)] = Unset


class Wan3TextToVideo(RunwayModel):
    endpoint = "text_to_video"
    model_name = "wan3"

    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=20000)], MainText]
    audio: bool = Unset
    duration: Annotated[int, Field(ge=2, le=30)] = Unset
    ratio: Wan3Ratio = Unset
    references: Annotated[list[ImageReference], Field(max_length=10)] = Unset
    referenceVideos: Annotated[list[StrictTypedVideoReference], Field(max_length=5)] = Unset
    referenceAudio: Annotated[list[StrictAudioReference], Field(max_length=5)] = Unset


class Wan3PrimeImageToVideo(Wan3ImageToVideo):
    endpoint = "image_to_video"
    model_name = "wan3_prime"


class Wan3PrimeTextToVideo(Wan3TextToVideo):
    endpoint = "text_to_video"
    model_name = "wan3_prime"


# Hailuo and MiniMax


class H3MaxImageToVideo(RunwayVideoModel):
    endpoint = "image_to_video"
    model_name = "h3_max"
    video_rules = (rules.first_and_last,)
    seed_field = "seed"

    promptImage: Annotated[
        ImageURI | Annotated[list[FirstOrLastFrame], Field(min_length=1, max_length=2)], Important
    ]
    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=6000)], MainText]
    resolution: Literal["480p", "768p"] = Unset
    promptExpansionMode: Literal["disabled", "balanced", "quality"] = Unset
    seed: Seed = Unset
    duration: Annotated[int, Field(ge=5, le=15)] = Unset


class H3MaxTextToVideo(RunwayModel):
    endpoint = "text_to_video"
    model_name = "h3_max"
    seed_field = "seed"

    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=6000)], MainText]
    resolution: Literal["480p", "768p"] = Unset
    promptExpansionMode: Literal["disabled", "balanced", "quality"] = Unset
    seed: Seed = Unset
    duration: Annotated[int, Field(ge=5, le=15)] = Unset


class Hailuo3ImageToVideo(RunwayVideoModel):
    endpoint = "image_to_video"
    model_name = "hailuo3"
    video_rules = (rules.hailuo_audio_references,)

    promptImage: Annotated[
        ImageURI | Annotated[list[PositionedImage], Field(min_length=1, max_length=9)],
        Important,
    ]
    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=6000)], MainText]
    resolution: Literal["768p", "2k", "768P", "2K"] = Unset
    duration: Annotated[int, Field(ge=5, le=15)] = Unset
    ratio: Hailuo3Ratio = Unset
    referenceAudio: Annotated[list[StrictAudioReference], Field(max_length=3)] = Unset


class Hailuo3TextToVideo(RunwayVideoModel):
    endpoint = "text_to_video"
    model_name = "hailuo3"
    video_rules = (rules.hailuo_audio_references, rules.hailuo_adaptive_ratio)

    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=6000)], MainText]
    resolution: Literal["768p", "2k", "768P", "2K"] = Unset
    duration: Annotated[int, Field(ge=5, le=15)] = Unset
    ratio: Hailuo3Ratio = Unset
    references: Annotated[list[ImageReference], Field(max_length=9)] = Unset
    referenceVideos: Annotated[list[StrictTypedVideoReference], Field(max_length=3)] = Unset
    referenceAudio: Annotated[list[StrictAudioReference], Field(max_length=3)] = Unset


class Hailuo3VideoToVideo(RunwayVideoModel):
    endpoint = "video_to_video"
    model_name = "hailuo3"
    video_rules = (rules.hailuo_audio_references,)

    promptVideo: Annotated[VideoURI, Important]
    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=6000)], MainText]
    resolution: Literal["768p", "2k", "768P", "2K"] = Unset
    duration: Annotated[int, Field(ge=5, le=15)] = Unset
    ratio: Hailuo3Ratio = Unset
    references: Annotated[list[ImageReference], Field(max_length=9)] = Unset
    referenceVideos: Annotated[list[StrictTypedVideoReference], Field(max_length=2)] = Unset
    referenceAudio: Annotated[list[StrictAudioReference], Field(max_length=3)] = Unset


class Hailuo3HighspeedImageToVideo(RunwayVideoModel):
    endpoint = "image_to_video"
    model_name = "hailuo3_highspeed"
    video_rules = (rules.distinct_image_modes, rules.reference_video_formats)

    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=7000)], MainText]
    resolution: Literal["480p", "768p"] = "768p"
    promptImage: Annotated[
        ImageURI | Annotated[list[StrictOptionalKeyframe], Field(min_length=1, max_length=9)],
        Important,
    ]
    duration: Annotated[int, Field(ge=4, le=15)] = 5
    ratio: Hailuo3Ratio = Unset
    references: Annotated[list[ImageReference], Field(min_length=0, max_length=9)] = Unset
    referenceVideos: Annotated[
        list[StrictTypedVideoReference], Field(min_length=0, max_length=3)
    ] = Unset
    referenceAudio: Annotated[list[StrictAudioReference], Field(min_length=0, max_length=3)] = Unset


class Hailuo3HighspeedTextToVideo(RunwayVideoModel):
    endpoint = "text_to_video"
    model_name = "hailuo3_highspeed"
    video_rules = (rules.hailuo_adaptive_ratio, rules.reference_video_formats)

    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=7000)], MainText]
    resolution: Literal["480p", "768p"] = "768p"
    duration: Annotated[int, Field(ge=4, le=15)] = 5
    ratio: Hailuo3Ratio = Unset
    references: Annotated[list[ImageReference], Field(min_length=0, max_length=9)] = Unset
    referenceVideos: Annotated[
        list[StrictTypedVideoReference], Field(min_length=0, max_length=3)
    ] = Unset
    referenceAudio: Annotated[list[StrictAudioReference], Field(min_length=0, max_length=3)] = Unset


class Hailuo3HighspeedVideoToVideo(RunwayVideoModel):
    endpoint = "video_to_video"
    model_name = "hailuo3_highspeed"
    video_rules = (rules.hailuo_edit_formats,)

    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=7000)], MainText]
    resolution: Literal["480p", "768p"] = "768p"
    promptVideo: Annotated[VideoURI, Important]
    duration: Annotated[int, Field(ge=4, le=15)] = 5
    ratio: Hailuo3Ratio = Unset
    references: Annotated[list[ImageReference], Field(min_length=0, max_length=9)] = Unset
    referenceVideos: Annotated[
        list[StrictTypedVideoReference], Field(min_length=0, max_length=2)
    ] = Unset
    referenceAudio: Annotated[list[StrictAudioReference], Field(min_length=0, max_length=3)] = Unset


class Hailuo3LiteImageToVideo(Hailuo3HighspeedImageToVideo):
    endpoint = "image_to_video"
    model_name = "hailuo3_lite"


class Hailuo3LiteTextToVideo(RunwayVideoModel):
    endpoint = "text_to_video"
    model_name = "hailuo3_lite"
    video_rules = (rules.reference_video_formats,)

    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=7000)], MainText]
    resolution: Literal["480p", "768p"] = "768p"
    duration: Annotated[int, Field(ge=4, le=15)] = 5
    ratio: Hailuo3LiteRatio = Unset
    references: Annotated[list[ImageReference], Field(min_length=0, max_length=9)] = Unset
    referenceVideos: Annotated[
        list[StrictTypedVideoReference], Field(min_length=0, max_length=3)
    ] = Unset
    referenceAudio: Annotated[list[StrictAudioReference], Field(min_length=0, max_length=3)] = Unset


class Hailuo3LiteVideoToVideo(RunwayVideoModel):
    endpoint = "video_to_video"
    model_name = "hailuo3_lite"
    video_rules = (rules.hailuo_edit_formats,)

    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=7000)], MainText]
    resolution: Literal["480p", "768p"] = "768p"
    promptVideo: Annotated[VideoURI, Important]
    duration: Annotated[int, Field(ge=4, le=15)] = 5
    ratio: Hailuo3LiteRatio = Unset
    references: Annotated[list[ImageReference], Field(min_length=0, max_length=9)] = Unset
    referenceVideos: Annotated[
        list[StrictTypedVideoReference], Field(min_length=0, max_length=2)
    ] = Unset
    referenceAudio: Annotated[list[StrictAudioReference], Field(min_length=0, max_length=3)] = Unset


# HappyHorse


class HappyHorse10ImageToVideo(RunwayVideoModel):
    endpoint = "image_to_video"
    model_name = "happyhorse_1_0"
    video_rules = (rules.happyhorse_prompt_length,)

    promptText: Annotated[Annotated[str, Field(min_length=2, max_length=2500)], MainText] = Unset
    promptImage: Annotated[
        ImageURI | Annotated[list[FirstFrame], Field(min_length=1, max_length=1)], Important
    ]
    resolution: Literal["720p", "1080p", "720P", "1080P"] = Unset
    duration: Annotated[int, Field(ge=3, le=15)] = Unset


class HappyHorse10TextToVideo(RunwayVideoModel):
    endpoint = "text_to_video"
    model_name = "happyhorse_1_0"
    video_rules = (rules.happyhorse_prompt_length,)

    promptText: Annotated[Annotated[str, Field(min_length=2, max_length=2500)], MainText]
    duration: Annotated[int, Field(ge=3, le=15)] = Unset
    ratio: Literal[
        "1280:720",
        "720:1280",
        "960:960",
        "1108:832",
        "832:1108",
        "1920:1080",
        "1080:1920",
        "1440:1440",
        "1662:1248",
        "1248:1662",
    ] = Unset


# PixVerse


class PixVerseV7ImageToVideo(RunwayVideoModel):
    endpoint = "image_to_video"
    model_name = "pixverse_v7"
    video_rules = (rules.pixverse_prompt_length,)
    seed_field = "seed"

    promptImage: Annotated[
        ImageURI | Annotated[list[FirstFrame], Field(min_length=1, max_length=1)], Important
    ]
    resolution: Literal["480p", "720p", "1080p", "2k"] = "720p"
    audio: bool = True
    seed: Annotated[int, Field(ge=0, le=2147483647)] = Unset
    promptText: Annotated[Annotated[str, Field(min_length=1)], MainText] = Unset
    duration: Annotated[int, Field(ge=3, le=60)] = 5


class PixVerseV7TextToVideo(RunwayVideoModel):
    endpoint = "text_to_video"
    model_name = "pixverse_v7"
    video_rules = (
        rules.pixverse_visual_references,
        rules.pixverse_image_tags,
        rules.pixverse_prompt_length,
        rules.pixverse_text_formats,
    )
    seed_field = "seed"

    promptText: Annotated[Annotated[str, Field(min_length=1)], MainText]
    resolution: Literal["480p", "720p", "1080p", "2k"] = "720p"
    audio: bool = True
    seed: Annotated[int, Field(ge=0, le=2147483647)] = Unset
    duration: Annotated[int, Field(ge=3, le=60)] = 5
    ratio: PixVerseRatio = Unset
    references: Annotated[list[ReferenceImage], Field(min_length=0, max_length=30)] = Unset
    referenceVideos: Annotated[
        list[StrictTypedVideoReference], Field(min_length=0, max_length=5)
    ] = Unset
    referenceAudio: Annotated[list[StrictAudioReference], Field(min_length=0, max_length=5)] = Unset


class PixVerseV7VideoToVideo(RunwayVideoModel):
    endpoint = "video_to_video"
    model_name = "pixverse_v7"
    video_rules = (
        rules.pixverse_visual_references,
        rules.pixverse_image_tags,
        rules.pixverse_prompt_length,
        rules.pixverse_edit_formats,
    )
    seed_field = "seed"

    promptVideo: Annotated[VideoURI, Important]
    promptText: Annotated[Annotated[str, Field(min_length=1)], MainText]
    resolution: Literal["480p", "720p", "1080p", "2k"] = "720p"
    audio: bool = True
    seed: Annotated[int, Field(ge=0, le=2147483647)] = Unset
    duration: Annotated[int, Field(ge=3, le=60)] = 5
    ratio: PixVerseRatio = Unset
    references: Annotated[list[ReferenceImage], Field(min_length=0, max_length=30)] = Unset
    referenceVideos: Annotated[
        list[StrictTypedVideoReference], Field(min_length=0, max_length=4)
    ] = Unset
    referenceAudio: Annotated[list[StrictAudioReference], Field(min_length=0, max_length=5)] = Unset


# Muse


class MuseVideo2TextToVideo(RunwayVideoModel):
    endpoint = "text_to_video"
    model_name = "muse_video_2"
    video_rules = (rules.muse_audio_formats,)

    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=32000)], MainText]
    ratio: Literal["1680:720", "1280:720", "960:720", "720:720", "720:960", "720:1280"] = Unset
    duration: Annotated[int, Field(ge=4, le=30)] = Unset
    references: Annotated[list[ReferenceImage], Field(min_length=0, max_length=20)] = Unset
    referenceVideos: Annotated[
        list[StrictTypedVideoReference], Field(min_length=0, max_length=5)
    ] = Unset
    referenceAudio: Annotated[list[StrictAudioReference], Field(min_length=0, max_length=5)] = Unset


# Editing and avatars


class ActTwo(RunwayModel):
    endpoint = "character_performance"
    model_name = "act_two"
    model_config = ConfigDict(extra="allow")
    seed_field = "seed"

    seed: Seed = Unset
    character: Annotated[
        Annotated[ActTwoImageReference | TypedVideoReference, Field(discriminator="type")],
        Important,
    ]
    reference: Annotated[Annotated[TypedVideoReference, Field(discriminator="type")], Important]
    bodyControl: bool = Unset
    expressionIntensity: Annotated[int, Field(ge=1, le=5)] = 3
    ratio: Literal["1280:720", "720:1280", "960:960", "1104:832", "832:1104", "1584:672"] = Unset
    contentModeration: ContentModeration = Unset


class Aleph2VideoToVideo(RunwayVideoModel):
    endpoint = "video_to_video"
    model_name = "aleph2"
    video_rules = (
        rules.aleph_keyframes,
        rules.aleph_prores_format,
    )
    seed_field = "seed"

    promptText: Annotated[Annotated[str, Field(min_length=1, max_length=1000)], MainText] = Unset
    keyframes: Annotated[
        list[KeyframeSeconds | KeyframeFraction], Field(min_length=1, max_length=5)
    ] = Unset
    videoUri: Annotated[VideoURI, Important]
    seed: Seed = Unset
    ratio: str = Unset
    targetAspectRatio: Literal["16:9", "4:3", "3:2", "1:1", "2:3", "3:4", "9:16", "21:9"] = Unset
    contentModeration: ContentModeration = Unset
    outputFormat: Literal["mp4", "prores", "png_sequence", "sdr_rec709_10bit"] = Unset
    proresProfile: Literal["422", "4444", "422 Proxy", "422 LT", "422 HQ", "4444 XQ"] = Unset


class EnhanceFrameRate(RunwayModel):
    endpoint = "video_upscale"
    model_name = "enhance_frame_rate"

    videoUri: Annotated[VideoURI, Important]
    targetFramerate: Annotated[
        Literal["24", "25", "30", "48", "50", "60", "120", "23_98", "29_97", "59_94"], Important
    ]


class Gwm1AvatarVideo(RunwayModel):
    endpoint = "avatar_videos"
    model_name = "gwm1_avatars"

    avatar: Annotated[
        Annotated[AvatarRunwayPreset | AvatarCustom, Field(discriminator="type")], Important
    ]
    speech: Annotated[Annotated[SpeechAudio | SpeechText, Field(discriminator="type")], Important]


class MagnificVideoUpscalerCreative(RunwayModel):
    endpoint = "video_upscale"
    model_name = "magnific_video_upscaler_creative"

    videoUri: Annotated[VideoURI, Important]
    resolution: Literal["720p", "1k", "2k", "4k"] = Unset
    creativity: Annotated[int, Field(ge=0, le=100)] = Unset
    sharpen: Annotated[int, Field(ge=0, le=100)] = Unset
    smartGrain: Annotated[int, Field(ge=0, le=100)] = Unset
    flavor: Literal["vivid", "natural"] = Unset
    fpsBoost: bool = Unset


class Ruby(RunwayVideoModel):
    endpoint = "video_to_hdr"
    model_name = "ruby"
    video_rules = (rules.ruby_prores_format,)

    videoUri: Annotated[VideoURI, Important]
    outputFormat: Literal[
        "hdr10",
        "hlg",
        "hdr_prores",
        "hdr_exr_sequence",
        "hdr_exr_acescg_sequence_1_3",
        "hdr_exr_acescg_sequence_2_0",
    ] = Unset
    proresProfile: Literal["422", "4444", "422 HQ"] = Unset


VIDEO_MODELS = (
    Gen45ImageToVideo,
    Veo31ImageToVideo,
    Veo31TextToVideo,
    Veo31FastImageToVideo,
    Veo31FastTextToVideo,
    Kling25TurboProImageToVideo,
    Kling25TurboProTextToVideo,
    Kling304KImageToVideo,
    Kling304KTextToVideo,
    Kling30ProImageToVideo,
    Kling30ProTextToVideo,
    Kling30StandardImageToVideo,
    Kling30StandardTextToVideo,
    Kling4ImageToVideo,
    Kling4TextToVideo,
    Kling4VideoToVideo,
    Kling45ImageToVideo,
    Kling45TextToVideo,
    Kling4FlashImageToVideo,
    Kling4FlashTextToVideo,
    Kling4FlashVideoToVideo,
    KlingO34KImageToVideo,
    KlingO34KTextToVideo,
    KlingO34KVideoToVideo,
    KlingO3ProImageToVideo,
    KlingO3ProTextToVideo,
    KlingO3ProVideoToVideo,
    KlingO3StandardImageToVideo,
    KlingO3StandardTextToVideo,
    KlingO3StandardVideoToVideo,
    Seedance2ImageToVideo,
    Seedance2TextToVideo,
    Seedance2VideoToVideo,
    Seedance25ImageToVideo,
    Seedance25TextToVideo,
    Seedance25VideoToVideo,
    Seedance25FlashImageToVideo,
    Seedance25FlashTextToVideo,
    Seedance25FlashVideoToVideo,
    Seedance26ImageToVideo,
    Seedance26TextToVideo,
    Seedance26VideoToVideo,
    Seedance2FastImageToVideo,
    Seedance2FastTextToVideo,
    Seedance2FastVideoToVideo,
    Seedance2MiniImageToVideo,
    Seedance2MiniTextToVideo,
    Seedance2MiniVideoToVideo,
    GeminiOmniFlashImageToVideo,
    GeminiOmniFlashTextToVideo,
    GeminiOmniFlashVideoToVideo,
    GeminiOmniFlash11ImageToVideo,
    GeminiOmniFlash11TextToVideo,
    GeminiOmniFlash11VideoToVideo,
    GeminiOmniFlash12ImageToVideo,
    GeminiOmniFlash12TextToVideo,
    GeminiOmniFlash12VideoToVideo,
    GrokImagine15ImageToVideo,
    GrokImagine15TextToVideo,
    GrokImagine15LiteImageToVideo,
    GrokImagine15LiteTextToVideo,
    HappyWanImageToVideo,
    HappyWanTextToVideo,
    HappyWanVideoToVideo,
    HappyWanPrimeImageToVideo,
    HappyWanPrimeTextToVideo,
    HappyWanPrimeVideoToVideo,
    Wan3ImageToVideo,
    Wan3TextToVideo,
    Wan3PrimeImageToVideo,
    Wan3PrimeTextToVideo,
    H3MaxImageToVideo,
    H3MaxTextToVideo,
    Hailuo3ImageToVideo,
    Hailuo3TextToVideo,
    Hailuo3VideoToVideo,
    Hailuo3HighspeedImageToVideo,
    Hailuo3HighspeedTextToVideo,
    Hailuo3HighspeedVideoToVideo,
    Hailuo3LiteImageToVideo,
    Hailuo3LiteTextToVideo,
    Hailuo3LiteVideoToVideo,
    HappyHorse10ImageToVideo,
    HappyHorse10TextToVideo,
    PixVerseV7ImageToVideo,
    PixVerseV7TextToVideo,
    PixVerseV7VideoToVideo,
    MuseVideo2TextToVideo,
    ActTwo,
    Aleph2VideoToVideo,
    EnhanceFrameRate,
    Gwm1AvatarVideo,
    MagnificVideoUpscalerCreative,
    Ruby,
)
