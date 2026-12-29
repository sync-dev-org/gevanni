"""fal queue operations and CDN uploads using the shared REST transport."""

import asyncio
import base64
import hashlib
import json
import os
import re
import unicodedata
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import quote, unquote_to_bytes, urlparse

import httpx

from gevanni.core.errors import (
    AcceptedInteractionError,
    APIError,
    HTTPErrorDetails,
    _operation_error,
)
from gevanni.core.http import BaseURL, RestClient
from gevanni.core.inputs import InputFile, input_mime, is_file_url_field
from gevanni.core.jobs import Job
from gevanni.core.media import Media
from gevanni.core.models import Model
from gevanni.core.providers._fal_bria import (
    BriaFibo2EditConfig,
    BriaFibo2GenerateConfig,
    BriaFiboEdit15ExpandConfig,
    BriaGuidedRemoveBackgroundConfig,
    BriaIncreaseResolutionConfig,
    BriaRmbg3Config,
    BriaVideoBackgroundRemovalConfig,
    BriaVideoBackgroundRemovalGreenScreenDespillConfig,
    BriaVideoBackgroundRemovalV3Config,
    BriaVideoEraseKeypointsConfig,
    BriaVideoEraseMaskConfig,
    BriaVideoErasePromptConfig,
    BriaVideoIncreaseResolutionConfig,
)
from gevanni.core.providers._fal_elevenlabs import (
    ElevenLabsMusicV25Config,
    ElevenLabsSoundEffectsV3Config,
    ElevenLabsTtsV4Config,
    ElevenLabsTtsV4TurboConfig,
)
from gevanni.core.providers._fal_flux import (
    Flux3DraftEnhanceConfig,
    Flux3EditImageConfig,
    Flux3EditVideoConfig,
    Flux3ExtendVideoConfig,
    Flux3ExtendVideoDraftConfig,
    Flux3FirstLastFrameToVideoConfig,
    Flux3FirstLastFrameToVideoDraftConfig,
    Flux3ImageToVideoConfig,
    Flux3ImageToVideoDraftConfig,
    Flux3KeyframesToVideoConfig,
    Flux3KeyframesToVideoDraftConfig,
    Flux3KleinBaseEditImageLoraConfig,
    Flux3KleinBaseTextToImageLoraConfig,
    Flux3KleinEditImageConfig,
    Flux3KleinEditImageLoraConfig,
    Flux3KleinTextToImageConfig,
    Flux3KleinTextToImageLoraConfig,
    Flux3MaxImageToVideoConfig,
    Flux3MaxKeyframesToVideoConfig,
    Flux3MaxTextToVideoConfig,
    Flux3TextToImageConfig,
    Flux3TextToVideoConfig,
    Flux3TextToVideoDraftConfig,
    Flux31EditImageConfig,
    Flux31ImageToVideoConfig,
    Flux31ReferenceToVideoConfig,
    Flux31TextToImageConfig,
    Flux31TextToVideoConfig,
    FluxVideoUpscaleConfig,
)
from gevanni.core.providers._fal_gemini_omni import (
    GeminiOmniFlashEditConfig,
    GeminiOmniFlashImageToVideoConfig,
    GeminiOmniFlashReferenceToVideoConfig,
    GeminiOmniFlashTextToVideoConfig,
    GeminiOmniFlashV11EditConfig,
    GeminiOmniFlashV11ImageToVideoConfig,
    GeminiOmniFlashV11ReferenceToVideoConfig,
    GeminiOmniFlashV11TextToVideoConfig,
    GeminiOmniFlashV12EditConfig,
    GeminiOmniFlashV12ExtendConfig,
    GeminiOmniFlashV12ImageToVideoConfig,
    GeminiOmniFlashV12ReferenceToVideoConfig,
    GeminiOmniFlashV12TextToVideoConfig,
    GeminiOmniFlashV12UpscaleConfig,
)
from gevanni.core.providers._fal_gemini_tts import (
    Gemini38FlashLiteTtsConfig,
    Gemini38FlashTtsConfig,
    GeminiTtsConfig,
)
from gevanni.core.providers._fal_gpt_image import (
    GptImage2Config,
    GptImage2EditConfig,
    GptImage25FlareEditConfig,
    GptImage25FlareTextToImageConfig,
    GptImage25SunburstEditConfig,
    GptImage25SunburstTextToImageConfig,
    GptImage26FlareEditConfig,
    GptImage26FlareTextToImageConfig,
    GptImage26SunburstEditConfig,
    GptImage26SunburstTextToImageConfig,
)
from gevanni.core.providers._fal_grok import (
    GrokImagineImageV20EditConfig,
    GrokImagineImageV20TextToImageConfig,
    GrokImagineVideoV15ImageToVideoConfig,
    GrokImagineVideoV15LiteImageToVideoConfig,
    GrokImagineVideoV15LiteTextToVideoConfig,
    GrokImagineVideoV15ReferenceToVideoConfig,
    GrokImagineVideoV15TextToVideoConfig,
)
from gevanni.core.providers._fal_happy_horse import (
    HappyHorseImageToVideoConfig,
    HappyHorseReferenceToVideoConfig,
    HappyHorseTextToVideoConfig,
    HappyHorseVideoEditConfig,
)
from gevanni.core.providers._fal_happy_wan import (
    HappyWanEditVideoConfig,
    HappyWanExtendVideoConfig,
    HappyWanImageToVideoConfig,
    HappyWanReferenceToVideoConfig,
    HappyWanTextToVideoConfig,
)
from gevanni.core.providers._fal_heygen import (
    HeygenVideoImageToVideoConfig,
    HeygenVideoReferenceToVideoConfig,
    HeygenVideoTextToVideoConfig,
    HeygenVoiceConfig,
)
from gevanni.core.providers._fal_hyper3d import (
    Hyper3dLowpolyImageTo3dConfig,
    Hyper3dLowpolyMeshTo3dConfig,
    Hyper3dLowpolyTextTo3dConfig,
    Hyper3dRiggingAnimationsConfig,
    Hyper3dRiggingConfig,
)
from gevanni.core.providers._fal_ideogram import (
    IdeogramV4Config,
    IdeogramV4FastConfig,
    IdeogramV4ImageToImageConfig,
    IdeogramV4ImageToImageLoraConfig,
    IdeogramV4InstantConfig,
    IdeogramV4LoraConfig,
    IdeogramV4TilingConfig,
    IdeogramV4TilingLoraConfig,
    IdeogramV46Config,
    IdeogramV46EditConfig,
    IdeogramV46LayerizeConfig,
    IdeogramVectorImageToVectorConfig,
    IdeogramVectorTextToVectorConfig,
)
from gevanni.core.providers._fal_idol import (
    IdolConfig,
    IdolMaxConfig,
)
from gevanni.core.providers._fal_iris import (
    IrisZDepthConfig,
    IrisZDepthToImageConfig,
    IrisZSmallDepthConfig,
    IrisZSmallDepthToImageConfig,
    IrisZSmallTextToImageConfig,
    IrisZSmallTextToRgbdConfig,
    IrisZTextToImageConfig,
    IrisZTextToRgbdConfig,
)
from gevanni.core.providers._fal_kling_o3 import (
    KlingVideoO3ProImageToVideoConfig,
    KlingVideoO3ProReferenceToVideoConfig,
    KlingVideoO3ProTextToVideoConfig,
    KlingVideoO3ProVideoToVideoEditConfig,
    KlingVideoO3StandardImageToVideoConfig,
    KlingVideoO3StandardReferenceToVideoConfig,
    KlingVideoO3StandardTextToVideoConfig,
    KlingVideoO3StandardVideoToVideoEditConfig,
    KlingVideoO3VideoToVideoReferenceConfig,
    KlingVideoO34kImageToVideoConfig,
    KlingVideoO34kReferenceToVideoConfig,
    KlingVideoO34kTextToVideoConfig,
    KlingVideoO34kVideoToVideoEditConfig,
    KlingVideoO34kVideoToVideoReferenceConfig,
)
from gevanni.core.providers._fal_kling_v3 import (
    KlingVideoV3ProImageToVideoConfig,
    KlingVideoV3ProMotionControlConfig,
    KlingVideoV3ProTextToVideoConfig,
    KlingVideoV3StandardImageToVideoConfig,
    KlingVideoV3StandardMotionControlConfig,
    KlingVideoV3StandardTextToVideoConfig,
    KlingVideoV3TurboImageToVideoConfig,
    KlingVideoV3TurboTextToVideoConfig,
    KlingVideoV34kImageToVideoConfig,
    KlingVideoV34kTextToVideoConfig,
)
from gevanni.core.providers._fal_kling_v4 import (
    KlingV4FlashImageToVideoConfig,
    KlingV4FlashTextToVideoConfig,
    KlingV4FlashVideoToVideoConfig,
    KlingV4ImageToVideoConfig,
    KlingV4ReferenceToVideoConfig,
    KlingV4TextToVideoConfig,
    KlingV4VideoToVideoEditConfig,
)
from gevanni.core.providers._fal_kling_v4_image import (
    KlingV4ImageToImageConfig,
    KlingV4LongImageConfig,
    KlingV4TextToImageConfig,
)
from gevanni.core.providers._fal_kling_v45_preview import (
    KlingV45PreviewDraftToVideoConfig,
    KlingV45PreviewImageToVideoConfig,
    KlingV45PreviewReferenceToVideoConfig,
    KlingV45PreviewTextToVideoConfig,
)
from gevanni.core.providers._fal_kotoba import KotobaSttV1SpeechToTextConfig
from gevanni.core.providers._fal_krea import (
    Krea3EditConfig,
    Krea3EditLoraConfig,
    Krea3TextToImageConfig,
    Krea3TextToImageLoraConfig,
)
from gevanni.core.providers._fal_ltx import (
    Ltx25AlphaGenConfig,
    Ltx25HdrConfig,
    Ltx25ReframeConfig,
    Ltx25UpscaleConfig,
)
from gevanni.core.providers._fal_luma import (
    LumaRay32ImageToVideoConfig,
    LumaRay32ReframeConfig,
    LumaRay32TextToVideoConfig,
    LumaRay32VideoToVideoConfig,
)
from gevanni.core.providers._fal_lyria import (
    Lyria2Config,
    Lyria3Config,
    Lyria3ProConfig,
    Lyria35Config,
)
from gevanni.core.providers._fal_mai import (
    MaiImage27EditConfig,
    MaiImage27FlashEditConfig,
    MaiImage27FlashTextToImageConfig,
    MaiImage27TextToImageConfig,
)
from gevanni.core.providers._fal_meshy import (
    MeshyN1RetextureConfig,
    MeshyReliefConfig,
    MeshyRiggingConfig,
    MeshyRiggingMultiAnimationConfig,
    MeshyT2ImageTo3dConfig,
    MeshyT2TextTo3dConfig,
    MeshyT25ImageTo3dConfig,
    MeshyT25TextTo3dConfig,
    MeshyV6LiteRetextureConfig,
    MeshyV6RetextureConfig,
    MeshyV7RetextureConfig,
    MeshyV75ImageTo3dConfig,
    MeshyV75MultiImageTo3dConfig,
    MeshyV75TextTo3dConfig,
)
from gevanni.core.providers._fal_minimax import (
    MinimaxH3ImageEditConfig,
    MinimaxH3ImageHighspeedEditConfig,
    MinimaxH3ImageHighspeedTextToImageConfig,
    MinimaxH3ImageTextToImageConfig,
    MinimaxH3ImageToVideoConfig,
    MinimaxH3ImageToVideoLoraConfig,
    MinimaxH3Max3dToVideoConfig,
    MinimaxH3MaxCameraControlsConfig,
    MinimaxH3MaxExtendVideoConfig,
    MinimaxH3MaxImageToVideoConfig,
    MinimaxH3MaxInsertVideoConfig,
    MinimaxH3MaxLipSyncImageToVideoConfig,
    MinimaxH3MaxRecastConfig,
    MinimaxH3MaxReferenceToVideoConfig,
    MinimaxH3MaxReframeVideoConfig,
    MinimaxH3MaxRelightConfig,
    MinimaxH3MaxTextToVideoConfig,
    MinimaxH3MaxTurboExtendVideoConfig,
    MinimaxH3MaxTurboImageToVideoConfig,
    MinimaxH3MaxTurboReferenceToVideoConfig,
    MinimaxH3MaxTurboTextToVideoConfig,
    MinimaxH3ReferenceToVideoConfig,
    MinimaxH3ReferenceToVideoLoraConfig,
    MinimaxH3TextToVideoConfig,
    MinimaxH3TextToVideoLoraConfig,
    MinimaxMusic3Config,
)
from gevanni.core.providers._fal_models import (
    KlingV4FlashReferenceToVideo,
    QwenImage3Edit,
    QwenImage3TextToImage,
    _is_local_input,
    _local_input_paths,
)
from gevanni.core.providers._fal_mureka import (
    Mureka96InstrumentalConfig,
    Mureka96SongConfig,
    MurekaFilesUploadConfig,
    MurekaInstrumentalConfig,
    MurekaSongConfig,
    MurekaSongExtendConfig,
    MurekaSongRemixConfig,
    MurekaSoundtrackConfig,
    MurekaTrackConfig,
)
from gevanni.core.providers._fal_muse_video import (
    MuseVideo2ImageToVideoConfig,
    MuseVideo2ReferenceToVideoConfig,
    MuseVideo2TextToVideoConfig,
)
from gevanni.core.providers._fal_nano_banana import (
    NanoBanana2Config,
    NanoBanana2EditConfig,
    NanoBanana3Config,
    NanoBanana3EditConfig,
    NanoBanana21Config,
    NanoBanana21EditConfig,
    NanoBananaConfig,
    NanoBananaEditConfig,
    NanoBananaLiteConfig,
    NanoBananaLiteEditConfig,
    NanoBananaProConfig,
    NanoBananaProEditConfig,
)
from gevanni.core.providers._fal_other import (
    FlashvsrPlusConfig,
    MarigoldV2Config,
    MireloSfx20TextToAudioConfig,
    MireloSfx20VideoToAudioConfig,
    MireloSfx20VideoToVideoConfig,
    MireloSfx21TextToAudioConfig,
    MireloSfx21VideoToAudioConfig,
    MireloSfx21VideoToVideoConfig,
    Mischief1ImageToVideoConfig,
    Moge2Config,
    Moge3Config,
    MossImageConfig,
    MotionToCodeGlslConfig,
    MotionToCodeGsapConfig,
    MuseImage2EditConfig,
    MuseImage2TextToImageConfig,
    MuseImageEditConfig,
    MuseImageTextToImageConfig,
    VeedDubbingConfig,
    VeedDubbingProConfig,
    Vggt1bConfig,
    VirtualTryOnConfig,
)
from gevanni.core.providers._fal_pixverse import (
    PixverseV6ExtendConfig,
    PixverseV6MaxImageToVideoConfig,
    PixverseV6MaxTextToVideoConfig,
    PixverseV6TransitionConfig,
    PixverseV7ImageToVideoConfig,
    PixverseV7ReferenceToVideoConfig,
    PixverseV7TextToVideoConfig,
)
from gevanni.core.providers._fal_qwen_audio import (
    QwenAudio3TtsConfig,
)
from gevanni.core.providers._fal_recraft import (
    RecraftV41FlashV2TextToImageConfig,
    RecraftVectorizeProConfig,
)
from gevanni.core.providers._fal_sam import (
    Sam31ImageConfig,
    Sam31ImageRleConfig,
    Sam31VideoConfig,
    Sam31VideoRleConfig,
)
from gevanni.core.providers._fal_seed_tts import (
    SeedTtsV3Config,
)
from gevanni.core.providers._fal_seedance import (
    Seedance2FastImageToVideoConfig,
    Seedance2FastReferenceToVideoConfig,
    Seedance2FastTextToVideoConfig,
    Seedance2ImageToVideoConfig,
    Seedance2MiniImageToVideoConfig,
    Seedance2MiniReferenceToVideoConfig,
    Seedance2MiniTextToVideoConfig,
    Seedance2ReferenceToVideoConfig,
    Seedance2TextToVideoConfig,
    Seedance2UsImageToVideoConfig,
    Seedance2UsReferenceToVideoConfig,
    Seedance2UsTextToVideoConfig,
    Seedance25FlashImageToVideoConfig,
    Seedance25FlashReferenceToVideoConfig,
    Seedance25FlashTextToVideoConfig,
    Seedance25ImageToVideoConfig,
    Seedance25ReferenceToVideoConfig,
    Seedance25TextToVideoConfig,
    Seedance25UsDraftCompleteConfig,
    Seedance25UsImageToVideoConfig,
    Seedance25UsReferenceToVideoConfig,
    Seedance25UsTextToVideoConfig,
    Seedance26FlashImageToVideoConfig,
    Seedance26FlashReferenceToVideoConfig,
    Seedance26FlashTextToVideoConfig,
    Seedance26ImageToVideoConfig,
    Seedance26ReferenceToVideoConfig,
    Seedance26TextToVideoConfig,
)
from gevanni.core.providers._fal_seedream import (
    SeedreamV5FlashEditConfig,
    SeedreamV5FlashLayerizeConfig,
    SeedreamV5FlashTextToImageConfig,
    SeedreamV5LiteEditConfig,
    SeedreamV5LiteTextToImageConfig,
    SeedreamV5ProEditConfig,
    SeedreamV5ProLayerizeConfig,
    SeedreamV5ProTextToImageConfig,
    SeedreamV5ProUsEditConfig,
    SeedreamV5ProUsTextToImageConfig,
    SeedreamV45EditConfig,
    SeedreamV45TextToImageConfig,
    SeedreamV55EditConfig,
    SeedreamV55LayerizeConfig,
    SeedreamV55TextToImageConfig,
)
from gevanni.core.providers._fal_sonilo import (
    SoniloV11TextToMusicConfig,
    SoniloV11TextToSoundEffectsConfig,
    SoniloV11VideoToMusicConfig,
    SoniloV11VideoToSoundEffectsConfig,
    SoniloV11VideoToVideoMusicConfig,
    SoniloV11VideoToVideoSoundEffectsConfig,
)
from gevanni.core.providers._fal_topaz import (
    TopazAdjustImageConfig,
    TopazBitDepthVideoConfig,
    TopazDeblurVideoConfig,
    TopazDenoiseImageConfig,
    TopazDenoiseVideoConfig,
    TopazInterpolateVideoConfig,
    TopazRestoreImageConfig,
    TopazSdrToHdrVideoConfig,
    TopazSharpenImageConfig,
    TopazUpscaleImageCreativeConfig,
    TopazUpscaleImageGenerativeConfig,
    TopazUpscaleImagePrecisionConfig,
    TopazUpscaleImageTransparentConfig,
    TopazUpscaleVideoCreativeConfig,
    TopazUpscaleVideoGenerativeConfig,
    TopazUpscaleVideoPrecisionConfig,
)
from gevanni.core.providers._fal_tripo import (
    TripoH35ImageTo3dConfig,
    TripoH35MultiviewTo3dConfig,
    TripoH35TextTo3dConfig,
)
from gevanni.core.providers._fal_veo3 import (
    Veo3ImageToVideoConfig,
    Veo3TextToVideoConfig,
    Veo31ExtendVideoConfig,
    Veo31FirstLastFrameToVideoConfig,
    Veo31ImageToVideoConfig,
    Veo31LiteFirstLastFrameToVideoConfig,
    Veo31LiteImageToVideoConfig,
    Veo31LiteTextToVideoConfig,
    Veo31ReferenceToVideoConfig,
    Veo31TextToVideoConfig,
)
from gevanni.core.providers._fal_vidu import (
    ViduQ3ImageToVideoConfig,
    ViduQ3ImageToVideoTurboConfig,
    ViduQ3ReferenceToVideoConfig,
    ViduQ3ReferenceToVideoMixConfig,
    ViduQ3TextToVideoConfig,
    ViduQ3TextToVideoTurboConfig,
    ViduQ4ImageToVideoConfig,
    ViduQ4ReferenceToVideoConfig,
)
from gevanni.core.providers._fal_wan import (
    Wan30ImageToVideoConfig,
    Wan30PrimeImageToVideoConfig,
    Wan30PrimeReferenceToVideoConfig,
    Wan30PrimeTextToVideoConfig,
    Wan30ReferenceToVideoConfig,
    Wan30TextToVideoConfig,
)
from gevanni.core.providers.base import Interaction, Provider
from gevanni.core.results import InteractionReference

if TYPE_CHECKING:
    pass


_MULTIPART_THRESHOLD = 100 * 1024 * 1024
_MULTIPART_CHUNK_SIZE = 10 * 1024 * 1024


@dataclass(frozen=True)
class _CDNToken:
    token: str = field(repr=False)
    token_type: str
    base_url: str
    expires_at: datetime

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"{self.token_type} {self.token}"}


def _queue_base_url_from_env() -> BaseURL:
    run_url = BaseURL.from_env("FAL_RUN_HOST", "https://fal.run")
    if "FAL_QUEUE_RUN_HOST" in os.environ:
        return BaseURL.from_env("FAL_QUEUE_RUN_HOST")
    try:
        return run_url.with_host_prefix("queue.")
    except (ValueError, httpx.InvalidURL):
        raise ValueError(
            "Cannot derive a queue host from FAL_RUN_HOST. "
            "Set FAL_QUEUE_RUN_HOST to an http:// or https:// URL with a host."
        ) from None


@dataclass(frozen=True)
class FalConfig:
    api_key: str | None = field(default=None, repr=False)
    base_url: str | None = None
    upload_base_url: str = "https://rest.fal.ai"
    output_expiration_seconds: int | None = None

    def resolved(self) -> "FalConfig":
        key = self.api_key if self.api_key is not None else os.environ.get("FAL_KEY", "")
        if not key.strip():
            raise ValueError("FAL_KEY is required")
        seconds = self.output_expiration_seconds
        if seconds is not None and (type(seconds) is not int or seconds < 1):
            raise ValueError("output_expiration_seconds must be a positive integer")
        base_url = self.base_url
        if base_url is None:
            base_url = _queue_base_url_from_env()
        return replace(
            self,
            api_key=key,
            base_url=BaseURL.from_env("FAL_QUEUE_RUN_HOST", override=base_url),
            upload_base_url=self.upload_base_url.rstrip("/") + "/",
        )


def _ascii_name(path: Path) -> str:
    stem = unicodedata.normalize("NFKD", path.stem).encode("ascii", "ignore").decode("ascii")
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", stem).strip("-._")
    if not stem:
        stem = "asset-" + hashlib.sha256(path.stem.encode("utf-8")).hexdigest()[:8]
    extension = Path(path.name).suffix
    suffix = extension if extension.isascii() else ".bin"
    return stem + suffix


def _file_objects(value: Any) -> Iterator[dict[str, Any]]:
    if isinstance(value, dict):
        if isinstance(value.get("url"), str):
            yield value
        else:
            for item in value.values():
                yield from _file_objects(item)
    elif isinstance(value, list):
        for item in value:
            yield from _file_objects(item)


def _media(file: dict[str, Any]) -> Media:
    mime = file.get("content_type")
    if file["url"].startswith("data:"):
        header, data = file["url"].split(",", 1)
        mime = mime or header[5:].split(";", 1)[0]
        content = (
            base64.b64decode(data, validate=True)
            if header.endswith(";base64")
            else unquote_to_bytes(data)
        )
        return Media(mime, data=content)
    suffix = Path(file.get("file_name") or urlparse(file["url"]).path).suffix or ".bin"
    mime = mime.split(";", 1)[0] if isinstance(mime, str) else None
    # Generic binary MIME values map to .bin, obscuring useful formats such as GLB.
    if mime == "application/octet-stream":
        mime = None
    return Media(mime, url=file["url"], extension_hint=suffix)


class FalProvider(Provider):
    name = "fal"
    config_type = FalConfig
    models = {
        **{
            model.app_id: model
            for model in (
                KotobaSttV1SpeechToTextConfig,
                Hyper3dRiggingAnimationsConfig,
                MurekaFilesUploadConfig,
                Mureka96InstrumentalConfig,
                Mureka96SongConfig,
                Sam31ImageRleConfig,
                Sam31VideoRleConfig,
                Gemini38FlashLiteTtsConfig,
                Gemini38FlashTtsConfig,
                GeminiOmniFlashEditConfig,
                GeminiOmniFlashImageToVideoConfig,
                GeminiOmniFlashReferenceToVideoConfig,
                GeminiOmniFlashTextToVideoConfig,
                GeminiOmniFlashV11EditConfig,
                GeminiOmniFlashV11ImageToVideoConfig,
                GeminiOmniFlashV11ReferenceToVideoConfig,
                GeminiOmniFlashV11TextToVideoConfig,
                GeminiOmniFlashV12EditConfig,
                GeminiOmniFlashV12ExtendConfig,
                GeminiOmniFlashV12ImageToVideoConfig,
                GeminiOmniFlashV12ReferenceToVideoConfig,
                GeminiOmniFlashV12TextToVideoConfig,
                GeminiOmniFlashV12UpscaleConfig,
                GeminiTtsConfig,
                GptImage25FlareEditConfig,
                GptImage25FlareTextToImageConfig,
                GptImage25SunburstEditConfig,
                GptImage25SunburstTextToImageConfig,
                GptImage26FlareEditConfig,
                GptImage26FlareTextToImageConfig,
                GptImage26SunburstEditConfig,
                GptImage26SunburstTextToImageConfig,
                GptImage2Config,
                GptImage2EditConfig,
                GrokImagineImageV20EditConfig,
                GrokImagineImageV20TextToImageConfig,
                GrokImagineVideoV15ImageToVideoConfig,
                GrokImagineVideoV15LiteImageToVideoConfig,
                GrokImagineVideoV15LiteTextToVideoConfig,
                GrokImagineVideoV15ReferenceToVideoConfig,
                GrokImagineVideoV15TextToVideoConfig,
                Lyria2Config,
                Lyria35Config,
                Lyria3Config,
                Lyria3ProConfig,
                Veo31ExtendVideoConfig,
                Veo31FirstLastFrameToVideoConfig,
                Veo31ImageToVideoConfig,
                Veo31LiteFirstLastFrameToVideoConfig,
                Veo31LiteImageToVideoConfig,
                Veo31LiteTextToVideoConfig,
                Veo31ReferenceToVideoConfig,
                Veo31TextToVideoConfig,
                Veo3ImageToVideoConfig,
                Veo3TextToVideoConfig,
                QwenImage3TextToImage,
                QwenImage3Edit,
                KlingV4FlashReferenceToVideo,
                KlingV4FlashImageToVideoConfig,
                KlingV4FlashTextToVideoConfig,
                KlingV4FlashVideoToVideoConfig,
                KlingV4ImageToImageConfig,
                KlingV4ImageToVideoConfig,
                KlingV4LongImageConfig,
                KlingV4ReferenceToVideoConfig,
                KlingV4TextToImageConfig,
                KlingV4TextToVideoConfig,
                KlingV4VideoToVideoEditConfig,
                KlingV45PreviewDraftToVideoConfig,
                KlingV45PreviewImageToVideoConfig,
                KlingV45PreviewReferenceToVideoConfig,
                KlingV45PreviewTextToVideoConfig,
                KlingVideoO34kImageToVideoConfig,
                KlingVideoO34kReferenceToVideoConfig,
                KlingVideoO34kTextToVideoConfig,
                KlingVideoO34kVideoToVideoEditConfig,
                KlingVideoO34kVideoToVideoReferenceConfig,
                KlingVideoO3ProImageToVideoConfig,
                KlingVideoO3ProReferenceToVideoConfig,
                KlingVideoO3ProTextToVideoConfig,
                KlingVideoO3ProVideoToVideoEditConfig,
                KlingVideoO3StandardImageToVideoConfig,
                KlingVideoO3StandardReferenceToVideoConfig,
                KlingVideoO3StandardTextToVideoConfig,
                KlingVideoO3StandardVideoToVideoEditConfig,
                KlingVideoO3VideoToVideoReferenceConfig,
                KlingVideoV34kImageToVideoConfig,
                KlingVideoV34kTextToVideoConfig,
                KlingVideoV3ProImageToVideoConfig,
                KlingVideoV3ProMotionControlConfig,
                KlingVideoV3ProTextToVideoConfig,
                KlingVideoV3StandardImageToVideoConfig,
                KlingVideoV3StandardMotionControlConfig,
                KlingVideoV3StandardTextToVideoConfig,
                KlingVideoV3TurboImageToVideoConfig,
                KlingVideoV3TurboTextToVideoConfig,
                NanoBananaConfig,
                NanoBananaEditConfig,
                NanoBananaProConfig,
                NanoBananaProEditConfig,
                NanoBanana2Config,
                NanoBanana2EditConfig,
                NanoBananaLiteConfig,
                NanoBananaLiteEditConfig,
                NanoBanana21Config,
                NanoBanana21EditConfig,
                NanoBanana3Config,
                NanoBanana3EditConfig,
                ElevenLabsMusicV25Config,
                ElevenLabsSoundEffectsV3Config,
                ElevenLabsTtsV4Config,
                ElevenLabsTtsV4TurboConfig,
                FlashvsrPlusConfig,
                HappyHorseImageToVideoConfig,
                HappyHorseReferenceToVideoConfig,
                HappyHorseTextToVideoConfig,
                HappyHorseVideoEditConfig,
                HappyWanEditVideoConfig,
                HappyWanExtendVideoConfig,
                HappyWanImageToVideoConfig,
                HappyWanReferenceToVideoConfig,
                HappyWanTextToVideoConfig,
                HeygenVideoImageToVideoConfig,
                HeygenVideoReferenceToVideoConfig,
                HeygenVideoTextToVideoConfig,
                HeygenVoiceConfig,
                Hyper3dLowpolyImageTo3dConfig,
                Hyper3dLowpolyMeshTo3dConfig,
                Hyper3dLowpolyTextTo3dConfig,
                Hyper3dRiggingConfig,
                MarigoldV2Config,
                MeshyN1RetextureConfig,
                MeshyReliefConfig,
                MeshyRiggingConfig,
                MeshyRiggingMultiAnimationConfig,
                MeshyT25ImageTo3dConfig,
                MeshyT25TextTo3dConfig,
                MeshyT2ImageTo3dConfig,
                MeshyT2TextTo3dConfig,
                MeshyV6LiteRetextureConfig,
                MeshyV6RetextureConfig,
                MeshyV7RetextureConfig,
                MeshyV75ImageTo3dConfig,
                MeshyV75MultiImageTo3dConfig,
                MeshyV75TextTo3dConfig,
                TripoH35ImageTo3dConfig,
                TripoH35MultiviewTo3dConfig,
                TripoH35TextTo3dConfig,
                MireloSfx20TextToAudioConfig,
                MireloSfx20VideoToAudioConfig,
                MireloSfx20VideoToVideoConfig,
                MireloSfx21TextToAudioConfig,
                MireloSfx21VideoToAudioConfig,
                MireloSfx21VideoToVideoConfig,
                Mischief1ImageToVideoConfig,
                Moge2Config,
                Moge3Config,
                MossImageConfig,
                MotionToCodeGlslConfig,
                MotionToCodeGsapConfig,
                MurekaInstrumentalConfig,
                MurekaSongConfig,
                MurekaSongExtendConfig,
                MurekaSongRemixConfig,
                MurekaSoundtrackConfig,
                MurekaTrackConfig,
                MuseImage2EditConfig,
                MuseImage2TextToImageConfig,
                MuseImageEditConfig,
                MuseImageTextToImageConfig,
                MuseVideo2ImageToVideoConfig,
                MuseVideo2ReferenceToVideoConfig,
                MuseVideo2TextToVideoConfig,
                Sam31ImageConfig,
                Sam31VideoConfig,
                SoniloV11TextToMusicConfig,
                SoniloV11TextToSoundEffectsConfig,
                SoniloV11VideoToMusicConfig,
                SoniloV11VideoToSoundEffectsConfig,
                SoniloV11VideoToVideoMusicConfig,
                SoniloV11VideoToVideoSoundEffectsConfig,
                TopazAdjustImageConfig,
                TopazBitDepthVideoConfig,
                TopazDeblurVideoConfig,
                TopazDenoiseImageConfig,
                TopazDenoiseVideoConfig,
                TopazInterpolateVideoConfig,
                TopazRestoreImageConfig,
                TopazSdrToHdrVideoConfig,
                TopazSharpenImageConfig,
                TopazUpscaleImageCreativeConfig,
                TopazUpscaleImageGenerativeConfig,
                TopazUpscaleImagePrecisionConfig,
                TopazUpscaleImageTransparentConfig,
                TopazUpscaleVideoCreativeConfig,
                TopazUpscaleVideoGenerativeConfig,
                TopazUpscaleVideoPrecisionConfig,
                VeedDubbingConfig,
                VeedDubbingProConfig,
                Vggt1bConfig,
                VirtualTryOnConfig,
                BriaFibo2EditConfig,
                BriaFibo2GenerateConfig,
                BriaFiboEdit15ExpandConfig,
                BriaGuidedRemoveBackgroundConfig,
                BriaIncreaseResolutionConfig,
                BriaRmbg3Config,
                BriaVideoEraseKeypointsConfig,
                BriaVideoEraseMaskConfig,
                BriaVideoErasePromptConfig,
                BriaVideoIncreaseResolutionConfig,
                BriaVideoBackgroundRemovalConfig,
                BriaVideoBackgroundRemovalV3Config,
                BriaVideoBackgroundRemovalGreenScreenDespillConfig,
                Flux3DraftEnhanceConfig,
                Flux3EditVideoConfig,
                Flux3ExtendVideoConfig,
                Flux3ExtendVideoDraftConfig,
                Flux3FirstLastFrameToVideoConfig,
                Flux3FirstLastFrameToVideoDraftConfig,
                Flux3ImageToVideoConfig,
                Flux3ImageToVideoDraftConfig,
                Flux3KeyframesToVideoConfig,
                Flux3KeyframesToVideoDraftConfig,
                Flux3KleinEditImageConfig,
                Flux3KleinEditImageLoraConfig,
                Flux3KleinBaseEditImageLoraConfig,
                Flux3KleinTextToImageConfig,
                Flux3KleinTextToImageLoraConfig,
                Flux3KleinBaseTextToImageLoraConfig,
                Flux3MaxImageToVideoConfig,
                Flux3MaxKeyframesToVideoConfig,
                Flux3MaxTextToVideoConfig,
                Flux31EditImageConfig,
                Flux31ImageToVideoConfig,
                Flux31ReferenceToVideoConfig,
                Flux31TextToImageConfig,
                Flux31TextToVideoConfig,
                Flux3TextToImageConfig,
                Flux3TextToVideoConfig,
                Flux3TextToVideoDraftConfig,
                FluxVideoUpscaleConfig,
                Flux3EditImageConfig,
                IdeogramV4Config,
                IdeogramV46Config,
                IdeogramV46EditConfig,
                IdeogramV46LayerizeConfig,
                IdeogramV4InstantConfig,
                IdeogramV4FastConfig,
                IdeogramV4LoraConfig,
                IdeogramV4ImageToImageConfig,
                IdeogramV4ImageToImageLoraConfig,
                IdeogramV4TilingConfig,
                IdeogramV4TilingLoraConfig,
                IdeogramVectorImageToVectorConfig,
                IdeogramVectorTextToVectorConfig,
                IdolConfig,
                IdolMaxConfig,
                IrisZDepthConfig,
                IrisZSmallDepthConfig,
                IrisZDepthToImageConfig,
                IrisZSmallDepthToImageConfig,
                IrisZTextToImageConfig,
                IrisZSmallTextToImageConfig,
                IrisZTextToRgbdConfig,
                IrisZSmallTextToRgbdConfig,
                Krea3EditConfig,
                Krea3EditLoraConfig,
                Krea3TextToImageConfig,
                Krea3TextToImageLoraConfig,
                MaiImage27TextToImageConfig,
                MaiImage27FlashTextToImageConfig,
                MaiImage27EditConfig,
                MaiImage27FlashEditConfig,
                QwenAudio3TtsConfig,
                RecraftV41FlashV2TextToImageConfig,
                RecraftVectorizeProConfig,
                Seedance25FlashImageToVideoConfig,
                Seedance25FlashReferenceToVideoConfig,
                Seedance25FlashTextToVideoConfig,
                Seedance25ImageToVideoConfig,
                Seedance25ReferenceToVideoConfig,
                Seedance25TextToVideoConfig,
                Seedance25UsDraftCompleteConfig,
                Seedance25UsImageToVideoConfig,
                Seedance25UsReferenceToVideoConfig,
                Seedance25UsTextToVideoConfig,
                Seedance26FlashImageToVideoConfig,
                Seedance26FlashReferenceToVideoConfig,
                Seedance26FlashTextToVideoConfig,
                Seedance26ImageToVideoConfig,
                Seedance26ReferenceToVideoConfig,
                Seedance26TextToVideoConfig,
                Seedance2FastImageToVideoConfig,
                Seedance2FastReferenceToVideoConfig,
                Seedance2FastTextToVideoConfig,
                Seedance2ImageToVideoConfig,
                Seedance2MiniImageToVideoConfig,
                Seedance2MiniReferenceToVideoConfig,
                Seedance2MiniTextToVideoConfig,
                Seedance2ReferenceToVideoConfig,
                Seedance2TextToVideoConfig,
                Seedance2UsImageToVideoConfig,
                Seedance2UsReferenceToVideoConfig,
                Seedance2UsTextToVideoConfig,
                SeedreamV45TextToImageConfig,
                SeedreamV45EditConfig,
                SeedreamV55EditConfig,
                SeedreamV5FlashLayerizeConfig,
                SeedreamV55LayerizeConfig,
                SeedreamV55TextToImageConfig,
                SeedreamV5FlashEditConfig,
                SeedreamV5FlashTextToImageConfig,
                SeedreamV5LiteTextToImageConfig,
                SeedreamV5LiteEditConfig,
                SeedreamV5ProEditConfig,
                SeedreamV5ProLayerizeConfig,
                SeedreamV5ProTextToImageConfig,
                SeedreamV5ProUsEditConfig,
                SeedreamV5ProUsTextToImageConfig,
                SeedTtsV3Config,
                Ltx25AlphaGenConfig,
                Ltx25HdrConfig,
                Ltx25ReframeConfig,
                Ltx25UpscaleConfig,
                LumaRay32ImageToVideoConfig,
                LumaRay32ReframeConfig,
                LumaRay32TextToVideoConfig,
                LumaRay32VideoToVideoConfig,
                MinimaxH3ImageEditConfig,
                MinimaxH3ImageHighspeedEditConfig,
                MinimaxH3ImageHighspeedTextToImageConfig,
                MinimaxH3ImageTextToImageConfig,
                MinimaxH3ImageToVideoConfig,
                MinimaxH3ImageToVideoLoraConfig,
                MinimaxH3Max3dToVideoConfig,
                MinimaxH3MaxCameraControlsConfig,
                MinimaxH3MaxExtendVideoConfig,
                MinimaxH3MaxImageToVideoConfig,
                MinimaxH3MaxInsertVideoConfig,
                MinimaxH3MaxLipSyncImageToVideoConfig,
                MinimaxH3MaxRecastConfig,
                MinimaxH3MaxReferenceToVideoConfig,
                MinimaxH3MaxReframeVideoConfig,
                MinimaxH3MaxRelightConfig,
                MinimaxH3MaxTextToVideoConfig,
                MinimaxH3MaxTurboExtendVideoConfig,
                MinimaxH3MaxTurboImageToVideoConfig,
                MinimaxH3MaxTurboReferenceToVideoConfig,
                MinimaxH3MaxTurboTextToVideoConfig,
                MinimaxH3ReferenceToVideoConfig,
                MinimaxH3ReferenceToVideoLoraConfig,
                MinimaxH3TextToVideoConfig,
                MinimaxH3TextToVideoLoraConfig,
                MinimaxMusic3Config,
                PixverseV6ExtendConfig,
                PixverseV6MaxImageToVideoConfig,
                PixverseV6MaxTextToVideoConfig,
                PixverseV6TransitionConfig,
                PixverseV7ImageToVideoConfig,
                PixverseV7ReferenceToVideoConfig,
                PixverseV7TextToVideoConfig,
                ViduQ3ImageToVideoConfig,
                ViduQ3ImageToVideoTurboConfig,
                ViduQ3ReferenceToVideoConfig,
                ViduQ3ReferenceToVideoMixConfig,
                ViduQ3TextToVideoConfig,
                ViduQ3TextToVideoTurboConfig,
                ViduQ4ImageToVideoConfig,
                ViduQ4ReferenceToVideoConfig,
                Wan30ImageToVideoConfig,
                Wan30PrimeImageToVideoConfig,
                Wan30PrimeReferenceToVideoConfig,
                Wan30PrimeTextToVideoConfig,
                Wan30ReferenceToVideoConfig,
                Wan30TextToVideoConfig,
            )
        },
        (
            "fal-ai/kling-video/o3/pro/video-to-video/reference"
        ): KlingVideoO3VideoToVideoReferenceConfig,
        "fal-ai/kling-video/v3/turbo/pro/image-to-video": KlingVideoV3TurboImageToVideoConfig,
        "fal-ai/kling-video/v3/turbo/pro/text-to-video": KlingVideoV3TurboTextToVideoConfig,
        "fal-ai/veo3.1/fast": Veo31TextToVideoConfig,
        "fal-ai/veo3.1/fast/extend-video": Veo31ExtendVideoConfig,
        "fal-ai/veo3.1/fast/first-last-frame-to-video": Veo31FirstLastFrameToVideoConfig,
        "fal-ai/veo3.1/fast/image-to-video": Veo31ImageToVideoConfig,
        "fal-ai/veo3.1/fast/reference-to-video": Veo31ReferenceToVideoConfig,
        "fal-ai/veo3/fast": Veo3TextToVideoConfig,
        "fal-ai/veo3/fast/image-to-video": Veo3ImageToVideoConfig,
        "speridlabs/idol/max/turbo": IdolMaxConfig,
        "bytedance/seedream/v5/lite/text-to-image": SeedreamV5LiteTextToImageConfig,
        "bytedance/seedream/v5/lite/edit": SeedreamV5LiteEditConfig,
        "fal-ai/pixverse/v6/image-to-video": PixverseV6MaxImageToVideoConfig,
        "fal-ai/pixverse/v6/text-to-video": PixverseV6MaxTextToVideoConfig,
        "fal-ai/gemini-25-flash-image": NanoBananaConfig,
        "fal-ai/gemini-25-flash-image/edit": NanoBananaEditConfig,
        "fal-ai/gemini-3-pro-image-preview": NanoBananaProConfig,
        "fal-ai/gemini-3-pro-image-preview/edit": NanoBananaProEditConfig,
        "fal-ai/gemini-3.1-flash-image-preview": NanoBanana2Config,
        "fal-ai/gemini-3.1-flash-image-preview/edit": NanoBanana2EditConfig,
        "heygen/heygen-voice/turbo": HeygenVoiceConfig,
        "mureka/v9/generate/instrumental": MurekaInstrumentalConfig,
        "mureka/v9/generate/song": MurekaSongConfig,
        "mureka/v9/generate/soundtrack": MurekaSoundtrackConfig,
    }
    status_map = {
        "IN_QUEUE": "in_progress",
        "IN_PROGRESS": "in_progress",
        "COMPLETED": "completed",
        "FAILED": "failed",
        "CANCELLED": "cancelled",
        "CANCELED": "cancelled",
        "REJECTED": "rejected",
    }

    def __init__(self, client: RestClient, *, config: FalConfig | None = None) -> None:
        super().__init__(client, config=config)
        self._cdn_token: _CDNToken | None = None
        self._cdn_token_lock = asyncio.Lock()

    @classmethod
    def local_inputs(cls, parameters: Model) -> tuple[Path | InputFile, ...]:
        return (*super().local_inputs(parameters), *_local_input_paths(parameters.model_dump()))

    async def headers(self, method: str, url: str) -> dict[str, str]:
        config = self._config if self._config is not None else FalConfig().resolved()
        return {"Authorization": f"Key {config.api_key}"}

    @staticmethod
    def parse_error(status_code: int, body: Any, headers: Mapping[str, str]) -> HTTPErrorDetails:
        headers = {key.lower(): value for key, value in headers.items()}
        body = body if isinstance(body, dict) else {}
        detail = body.get("detail")
        detail_codes: tuple[object, ...] = ()
        message = None
        if isinstance(detail, str):
            message = detail or None
        elif isinstance(detail, list):
            errors = [item for item in detail if isinstance(item, dict)]
            detail_codes = tuple(item.get("type") for item in errors)
            messages = (item.get("msg") for item in errors)
            message = (
                "; ".join(value for value in messages if isinstance(value, str) and value) or None
            )
        elif isinstance(detail, dict):
            detail_codes = (detail.get("type"), detail.get("code"))
            messages = (detail.get("msg"), detail.get("message"))
            message = next((value for value in messages if isinstance(value, str) and value), None)
        code_candidates = (
            *detail_codes,
            body.get("error_type"),
            headers.get("x-fal-error-type"),
            body.get("type"),
        )
        code = next(
            (
                value
                for value in code_candidates
                if type(value) is int or (isinstance(value, str) and value)
            ),
            None,
        )
        retry_header = headers.get("x-fal-needs-retry", "").strip().lower()
        retryable = (
            retry_header in {"true", "1"}
            if retry_header in {"true", "false", "1", "0"}
            else status_code == 429 or 500 <= status_code < 600
        )
        return HTTPErrorDetails(
            code=code,
            message=message,
            request_id=headers.get("x-fal-request-id") or headers.get("x-request-id"),
            retryable=retryable,
        )

    async def _get_cdn_token(self) -> _CDNToken:
        async with self._cdn_token_lock:
            if self._cdn_token is None or datetime.now(UTC) >= self._cdn_token.expires_at:
                config = self._config if self._config is not None else FalConfig().resolved()
                response = await self.client.request(
                    "POST",
                    config.upload_base_url + "storage/auth/token",
                    params={"storage_type": "fal-cdn-v3"},
                    json={},
                    headers={
                        "Authorization": f"Key {config.api_key}",
                        "Accept": "application/json",
                    },
                    authenticated=False,
                )
                payload = response.json()
                self._cdn_token = _CDNToken(
                    payload["token"],
                    payload["token_type"],
                    payload["base_url"].rstrip("/"),
                    datetime.fromisoformat(payload["expires_at"]),
                )
            return self._cdn_token

    async def _upload_multipart(self, path: Path, mime: str) -> str:
        token = await self._get_cdn_token()
        response = await self.client.request(
            "POST",
            token.base_url + "/files/upload/multipart",
            headers={
                **token.headers,
                "Accept": "application/json",
                "Content-Type": mime,
                "X-Fal-File-Name": _ascii_name(path),
            },
            authenticated=False,
            create=True,
        )
        payload = response.json()
        access_url = payload["access_url"]
        upload_url = f"{access_url}/multipart/{payload['uploadId']}"
        parts = []
        # Bound memory to one part and finish each PUT before reading the next.
        with path.open("rb") as file:
            while data := file.read(_MULTIPART_CHUNK_SIZE):
                token = await self._get_cdn_token()
                part_number = len(parts) + 1
                response = await self.client.request(
                    "PUT",
                    f"{upload_url}/{part_number}",
                    content=data,
                    headers={
                        **token.headers,
                        "Content-Type": mime,
                        "Accept-Encoding": "identity",
                    },
                    authenticated=False,
                    retry=True,
                )
                parts.append({"partNumber": part_number, "etag": response.headers["etag"]})
        token = await self._get_cdn_token()
        await self.client.request(
            "POST",
            upload_url + "/complete",
            headers=token.headers,
            json={"parts": parts},
            authenticated=False,
            create=True,
        )
        return access_url

    async def _upload_via_storage(self, path: Path, mime: str, data: bytes) -> str:
        config = self._config if self._config is not None else FalConfig().resolved()
        response = await self.client.request(
            "POST",
            config.upload_base_url + "storage/upload/initiate",
            params={"storage_type": "gcs"},
            json={"file_name": _ascii_name(path), "content_type": mime},
            headers={"Authorization": f"Key {config.api_key}"},
            authenticated=False,
            create=True,
        )
        payload = response.json()
        await self.client.request(
            "PUT",
            payload["upload_url"],
            content=data,
            headers={"Content-Type": mime},
            authenticated=False,
            retry=True,
        )
        return payload["file_url"]

    async def upload_file(self, path: Path) -> str:
        """Upload to the CDN, with multipart for large files and storage fallback for small ones."""
        path = path.expanduser().absolute() if isinstance(path, Path) else path
        if not path.is_file():
            raise FileNotFoundError(f"Local input file does not exist: {path}")
        mime = input_mime(path) or "application/octet-stream"
        # Like the official client, large uploads bypass the fallback chain.
        if path.stat().st_size > _MULTIPART_THRESHOLD:
            return await self._upload_multipart(path, mime)
        data = path.read_bytes()
        try:
            token = await self._get_cdn_token()
            response = await self.client.request(
                "POST",
                "https://v3.fal.media/files/upload",
                content=data,
                headers={
                    **token.headers,
                    "Content-Type": mime,
                    "X-Fal-File-Name": _ascii_name(path),
                },
                authenticated=False,
                create=True,
            )
            return response.json()["access_url"]
        except Exception:
            return await self._upload_via_storage(path, mime, data)

    async def _upload_inputs(self, value: Any, *, url_field: bool = False) -> Any:
        if isinstance(value, InputFile):
            return await self.upload_file(value)
        if isinstance(value, dict):
            return {
                key: await self._upload_inputs(item, url_field=is_file_url_field(key))
                for key, item in value.items()
            }
        if isinstance(value, list):
            return [await self._upload_inputs(item, url_field=url_field) for item in value]
        if url_field and _is_local_input(value):
            return await self.upload_file(Path(value))
        return value

    @staticmethod
    def _request_base(reference: InteractionReference) -> str:
        if reference.model is None:
            raise ValueError("fal operations require a model or an operation URL")
        app = "/".join(reference.model.split("/")[:2])
        return f"{app}/requests/{quote(reference.request_id, safe='')}"

    def _interaction(self, payload: dict[str, Any], reference: InteractionReference) -> Interaction:
        raw_status = payload.get("status", "IN_QUEUE")
        status = self.normalize_status(raw_status)
        if status == "completed" and payload.get("error_type") == "client_cancelled":
            status = "cancelled"
        reference = replace(
            reference,
            status_url=payload.get("status_url") or reference.status_url,
            cancel_url=payload.get("cancel_url") or reference.cancel_url,
        )
        return Interaction(
            reference.request_id,
            status,
            reference=reference,
            provider_status=raw_status,
            metadata={
                key: value
                for key, value in payload.items()
                if key not in {"request_id", "status", "status_url", "cancel_url"}
            },
        )

    async def _result(self, interaction: Interaction, payload: dict[str, Any]) -> Interaction:
        if interaction.status != "completed":
            return interaction
        reference = interaction.reference
        try:
            result_url = payload.get("response_url")
            if not result_url:
                result_url = (
                    reference.status_url.removesuffix("/status")
                    if reference.status_url is not None
                    else self._request_base(reference)
                )
            response = await self.client.request("GET", result_url, retry=True)
            result = response.json()
            media = []
            seen_urls: set[str] = set()
            for file in _file_objects(result):
                url = file["url"]
                if re.match(r"https?://", url, re.IGNORECASE):
                    if url in seen_urls:
                        continue
                    seen_urls.add(url)
                media.append(_media(file))
            return replace(
                interaction,
                media=tuple(media),
                metadata={**interaction.metadata, **result}
                if isinstance(result, dict)
                else interaction.metadata,
                value=result,
            )
        except Exception as error:
            if isinstance(error, httpx.HTTPStatusError) and error.response.status_code == 499:
                failure = _operation_error(error)
                if isinstance(failure, APIError) and failure.code == "client_cancelled":
                    try:
                        body = error.response.json()
                    except ValueError:
                        body = None
                    if not isinstance(body, dict):
                        body = {}
                    return self._interaction(
                        {
                            **interaction.metadata,
                            **body,
                            "status": interaction.provider_status,
                            "error_type": failure.code,
                        },
                        reference,
                    )
            raise AcceptedInteractionError(
                reference.request_id,
                interaction.status,
                error,
                reference=reference,
                provider_status=interaction.provider_status,
                metadata=interaction.metadata,
            ) from None

    @staticmethod
    def _parameter_payload(parameters: Model) -> dict[str, Any]:
        """Keep existing defaults and overlay supplied values, including nested nulls."""

        def merge(defaults: Any, supplied: Any) -> Any:
            if isinstance(defaults, dict) and isinstance(supplied, dict):
                return {
                    **defaults,
                    **{key: merge(defaults.get(key), value) for key, value in supplied.items()},
                }
            if isinstance(defaults, list) and isinstance(supplied, list):
                return [merge(old, new) for old, new in zip(defaults, supplied, strict=True)]
            return supplied

        return merge(
            parameters.model_dump(exclude_none=True),
            parameters.model_dump(exclude_unset=True),
        )

    async def create(self, job: Job, parameters: Model) -> Interaction:
        arguments = await self._upload_inputs(self._parameter_payload(parameters))
        config = self._config if self._config is not None else FalConfig().resolved()
        headers = {}
        if config.output_expiration_seconds is not None:
            headers["X-Fal-Object-Lifecycle-Preference"] = json.dumps(
                {"expiration_duration_seconds": config.output_expiration_seconds}
            )
        response = await self.client.request(
            "POST", job.app_id, json=arguments, headers=headers, create=True, generation=True
        )
        payload = response.json()
        reference = InteractionReference(
            payload["request_id"],
            model=job.app_id,
            status_url=payload.get("status_url"),
            cancel_url=payload.get("cancel_url"),
        )
        try:
            interaction = self._interaction(payload, reference)
        except Exception as error:
            raise AcceptedInteractionError(
                reference.request_id,
                "in_progress",
                error,
                reference=reference,
                provider_status=payload.get("status"),
            ) from None
        return await self._result(interaction, payload)

    async def fetch(self, request_id: InteractionReference | str) -> Interaction:
        reference = self.operation_reference(request_id, "fetch")
        path = reference.status_url or self._request_base(reference) + "/status"
        response = await self.client.request("GET", path, retry=True)
        payload = response.json()
        interaction = self._interaction(payload, reference)
        return await self._result(interaction, payload)

    async def cancel(self, request_id: InteractionReference | str) -> Interaction | None:
        reference = self.operation_reference(request_id, "cancel")
        path = reference.cancel_url or self._request_base(reference) + "/cancel"
        response = await self.client.request("PUT", path)
        if response.content:
            payload = response.json()
            if payload.get("status") in self.status_map:
                return await self._result(self._interaction(payload, reference), payload)
        return None
