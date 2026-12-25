"""Higgsfield Model API transport and asynchronous request handling."""

import asyncio
import os
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

import httpx

from gevanni.core.errors import AcceptedInteractionError, HTTPErrorDetails
from gevanni.core.http import BaseURL
from gevanni.core.inputs import InputFile, LocalFile, input_mime
from gevanni.core.jobs import Job
from gevanni.core.media import Media, mime_for_filename
from gevanni.core.models import Model
from gevanni.core.providers._higgs_ads_studio import AdsStudio
from gevanni.core.providers._higgs_cinema_studio_4 import CinemaStudio4
from gevanni.core.providers._higgs_genjutsu import (
    GenjutsuMotionTransfer,
    GenjutsuObjectSwap,
    GenjutsuRestyle,
)
from gevanni.core.providers._higgs_grok_image import GrokImage2
from gevanni.core.providers._higgs_grok_video import GrokVideo15
from gevanni.core.providers._higgs_hailuo import (
    Hailuo23StandardImageToVideo,
    Hailuo23StandardTextToVideo,
)
from gevanni.core.providers._higgs_happy_horse import (
    HappyHorse11ImageToVideo,
    HappyHorse11ReferenceToVideo,
    HappyHorse11TextToVideo,
    HappyHorseImageToVideo,
    HappyHorseReferenceToVideo,
    HappyHorseTextToVideo,
)
from gevanni.core.providers._higgs_happy_wan import (
    HappyWanImageToVideo,
    HappyWanPrimeImageToVideo,
    HappyWanPrimeReferenceToVideo,
    HappyWanPrimeTextToVideo,
    HappyWanPrimeVideoEdit,
    HappyWanPrimeVideoExtend,
    HappyWanReferenceToVideo,
    HappyWanTextToVideo,
    HappyWanVideoEdit,
    HappyWanVideoExtend,
)
from gevanni.core.providers._higgs_ideogram import Ideogram4
from gevanni.core.providers._higgs_kling_3 import (
    Kling3ProImageToVideo,
    Kling3ProTextToVideo,
    Kling3StandardImageToVideo,
    Kling3StandardTextToVideo,
    Kling3TurboImageToVideo,
    Kling3TurboTextToVideo,
    Kling34KImageToVideo,
    Kling34KTextToVideo,
)
from gevanni.core.providers._higgs_kling_3_motion_control import (
    Kling3MotionControlPro,
    Kling3MotionControlStandard,
)
from gevanni.core.providers._higgs_kling_25_turbo import (
    Kling25TurboProImageToVideo,
    Kling25TurboProTextToVideo,
    Kling25TurboStandardImageToVideo,
)
from gevanni.core.providers._higgs_kling_26 import Kling26ProImageToVideo, Kling26ProTextToVideo
from gevanni.core.providers._higgs_kling_26_motion_control import (
    Kling26MotionControlPro,
    Kling26MotionControlStandard,
)
from gevanni.core.providers._higgs_kling_45_preview import (
    Kling45PreviewFinalizeDraft,
    Kling45PreviewImageToVideo,
    Kling45PreviewTextToVideo,
)
from gevanni.core.providers._higgs_kling_o3 import (
    KlingO3FirstLastFrame,
    KlingO3ImageReference,
    KlingO3VideoEdit,
    KlingO3VideoReference,
)
from gevanni.core.providers._higgs_kling_omni import (
    KlingOmniFirstLastFrame,
    KlingOmniImageReference,
    KlingOmniVideoEdit,
    KlingOmniVideoReference,
)
from gevanni.core.providers._higgs_ltx import (
    Ltx25ImageToVideoFast,
    Ltx25ImageToVideoPro,
    Ltx25TextToVideoFast,
    Ltx25TextToVideoPro,
)
from gevanni.core.providers._higgs_marketing_studio import (
    MarketingStudioImage,
    MarketingStudioImageFlare,
    MarketingStudioImageSunburst,
)
from gevanni.core.providers._higgs_minimax_h3 import (
    MiniMaxH3ImageToVideo,
    MiniMaxH3ReferenceToVideo,
    MiniMaxH3TextToVideo,
)
from gevanni.core.providers._higgs_models import UPLOAD_MIME_TYPES
from gevanni.core.providers._higgs_muse_image import MuseImage2Edit, MuseImage2TextToImage
from gevanni.core.providers._higgs_muse_video import (
    MuseVideo2Edit,
    MuseVideo2Extend,
    MuseVideo2ReferenceToVideo,
    MuseVideo2TextToVideo,
)
from gevanni.core.providers._higgs_pixverse import (
    PixVerseV6ImageToVideo,
    PixVerseV6TextToVideo,
)
from gevanni.core.providers._higgs_qwen_image import QwenImage3Edit, QwenImage3TextToImage
from gevanni.core.providers._higgs_recraft import (
    RecraftV41,
    RecraftV41Pro,
    RecraftV41Utility,
    RecraftV41UtilityPro,
)
from gevanni.core.providers._higgs_seedance_2 import (
    Seedance2ImageToVideo,
    Seedance2ReferenceToVideo,
    Seedance2TextToVideo,
)
from gevanni.core.providers._higgs_seedance_25 import (
    Seedance25ImageToVideo,
    Seedance25ReferenceToVideo,
    Seedance25TextToVideo,
    Seedance25VideoEdit,
    Seedance25VideoExtend,
)
from gevanni.core.providers._higgs_soul import SoulCinema, SoulStandard, SoulV2Standard
from gevanni.core.providers._higgs_wan_3 import (
    Wan30ImageToVideo,
    Wan30PrimeImageToVideo,
    Wan30PrimeReferenceToVideo,
    Wan30PrimeTextToVideo,
    Wan30ReferenceToVideo,
    Wan30TextToVideo,
)
from gevanni.core.providers._higgs_wan_26 import (
    Wan26ImageToVideo,
    Wan26ReferenceToVideo,
    Wan26TextToVideo,
)
from gevanni.core.providers._higgs_wan_27 import (
    Wan27ImageToVideo,
    Wan27ReferenceToVideo,
    Wan27TextToVideo,
)
from gevanni.core.providers._higgs_z_image import ZImageTurbo
from gevanni.core.providers.base import Interaction, Provider
from gevanni.core.results import InteractionReference

_OUTPUT_MIME_TYPES = {
    "images": "image/jpeg",
    "video": "video/mp4",
    "audio": "audio/mpeg",
    "audios": "audio/mpeg",
}


@dataclass(frozen=True)
class HiggsfieldConfig:
    api_key: str | None = field(default=None, repr=False)
    base_url: str | None = None

    def resolved(self) -> "HiggsfieldConfig":
        key = self.api_key if self.api_key is not None else os.environ.get("HF_KEY", "")
        key_id, _, key_secret = key.partition(":")
        if not key_id or not key_secret or not all("!" <= char <= "~" for char in key):
            raise ValueError("Set HF_KEY to a Higgsfield key in <key-id>:<key-secret> format.")
        base_url = BaseURL.from_env(
            "HIGGSFIELD_BASE_URL", "https://api.higgsfield.ai", override=self.base_url
        )
        return HiggsfieldConfig(api_key=key, base_url=base_url)


class HiggsfieldProvider(Provider):
    name = "higgs"
    models = {
        model.app_id: model
        for model in (
            GrokImage2,
            GrokVideo15,
            Hailuo23StandardTextToVideo,
            Hailuo23StandardImageToVideo,
            HappyHorseImageToVideo,
            HappyHorseReferenceToVideo,
            HappyHorseTextToVideo,
            HappyHorse11ImageToVideo,
            HappyHorse11ReferenceToVideo,
            HappyHorse11TextToVideo,
            HappyWanTextToVideo,
            HappyWanImageToVideo,
            HappyWanReferenceToVideo,
            HappyWanVideoEdit,
            HappyWanVideoExtend,
            HappyWanPrimeTextToVideo,
            HappyWanPrimeImageToVideo,
            HappyWanPrimeReferenceToVideo,
            HappyWanPrimeVideoEdit,
            HappyWanPrimeVideoExtend,
            Ltx25TextToVideoPro,
            Ltx25TextToVideoFast,
            Ltx25ImageToVideoPro,
            Ltx25ImageToVideoFast,
            MiniMaxH3TextToVideo,
            MiniMaxH3ImageToVideo,
            MiniMaxH3ReferenceToVideo,
            PixVerseV6TextToVideo,
            PixVerseV6ImageToVideo,
            Wan26TextToVideo,
            Wan26ImageToVideo,
            Wan26ReferenceToVideo,
            Wan27TextToVideo,
            Wan27ImageToVideo,
            Wan27ReferenceToVideo,
            Wan30TextToVideo,
            Wan30ImageToVideo,
            Wan30ReferenceToVideo,
            Wan30PrimeTextToVideo,
            Wan30PrimeImageToVideo,
            Wan30PrimeReferenceToVideo,
            CinemaStudio4,
            GenjutsuMotionTransfer,
            GenjutsuObjectSwap,
            GenjutsuRestyle,
            Kling25TurboProImageToVideo,
            Kling25TurboProTextToVideo,
            Kling25TurboStandardImageToVideo,
            Kling26ProImageToVideo,
            Kling26ProTextToVideo,
            Kling26MotionControlPro,
            Kling26MotionControlStandard,
            Kling34KImageToVideo,
            Kling34KTextToVideo,
            Kling3ProImageToVideo,
            Kling3ProTextToVideo,
            Kling3StandardImageToVideo,
            Kling3StandardTextToVideo,
            Kling3TurboImageToVideo,
            Kling3TurboTextToVideo,
            Kling3MotionControlPro,
            Kling3MotionControlStandard,
            KlingO3FirstLastFrame,
            KlingO3ImageReference,
            KlingO3VideoEdit,
            KlingO3VideoReference,
            KlingOmniFirstLastFrame,
            KlingOmniImageReference,
            KlingOmniVideoEdit,
            KlingOmniVideoReference,
            Seedance2ImageToVideo,
            Seedance2ReferenceToVideo,
            Seedance2TextToVideo,
            Seedance25ImageToVideo,
            Seedance25ReferenceToVideo,
            Seedance25TextToVideo,
            Seedance25VideoEdit,
            Seedance25VideoExtend,
            Kling45PreviewTextToVideo,
            Kling45PreviewImageToVideo,
            Kling45PreviewFinalizeDraft,
            MuseVideo2TextToVideo,
            MuseVideo2ReferenceToVideo,
            MuseVideo2Edit,
            MuseVideo2Extend,
            AdsStudio,
            Ideogram4,
            MarketingStudioImage,
            MarketingStudioImageFlare,
            MarketingStudioImageSunburst,
            QwenImage3TextToImage,
            QwenImage3Edit,
            RecraftV41,
            RecraftV41Pro,
            RecraftV41Utility,
            RecraftV41UtilityPro,
            SoulStandard,
            SoulV2Standard,
            SoulCinema,
            ZImageTurbo,
            MuseImage2TextToImage,
            MuseImage2Edit,
        )
    }
    accepts_request_id = True
    config_type = HiggsfieldConfig
    idempotency_header = "Idempotency-Key"
    status_map = {
        "queued": "in_progress",
        "in_progress": "in_progress",
        "completed": "completed",
        "failed": "failed",
        "nsfw": "rejected",
        "canceled": "cancelled",
    }

    async def headers(self, method: str, url: str) -> dict[str, str]:
        config = self._config if self._config is not None else HiggsfieldConfig().resolved()
        return {"Authorization": f"Key {config.api_key}"}

    @staticmethod
    def parse_error(status_code: int, body: Any, headers: Mapping[str, str]) -> HTTPErrorDetails:
        headers = httpx.Headers(headers)
        body = body if isinstance(body, dict) else {}
        detail = body.get("detail")
        code = message = retry_after = None
        if isinstance(detail, str):
            message = detail
        elif isinstance(detail, dict):
            code = detail.get("code")
            message = detail.get("message")
            retry_after = detail.get("retry_after_seconds")
        elif isinstance(detail, list):
            errors = [item for item in detail if isinstance(item, dict)]
            code = next(
                (item["type"] for item in errors if isinstance(item.get("type"), str)), None
            )
            message = (
                "; ".join(
                    item["msg"]
                    for item in errors
                    if isinstance(item.get("msg"), str) and item["msg"]
                )
                or None
            )
        return HTTPErrorDetails(
            code=code if type(code) in {str, int} else None,
            message=message if isinstance(message, str) else None,
            request_id=headers.get("x-request-id") or headers.get("x-correlation-id"),
            retryable=status_code == 429 or 500 <= status_code < 600,
            retry_after=retry_after if type(retry_after) in {int, float} else None,
            refused_before_acceptance=True if status_code == 503 else None,
        )

    async def upload_file(self, path: LocalFile) -> str:
        mime = input_mime(path)
        if mime not in UPLOAD_MIME_TYPES:
            raise ValueError("Higgsfield cannot upload this MIME type. Supply a public URL.")
        response = await self.client.request(
            "POST", "files/generate-upload-url", json={"content_type": mime}
        )
        upload = response.json()
        content = await asyncio.to_thread(path.read_bytes)
        await self.client.request(
            "PUT",
            upload["upload_url"],
            content=content,
            headers=upload["upload_headers"],
            authenticated=False,
        )
        return upload["public_url"]

    async def _upload_inputs(self, value: Any) -> Any:
        if isinstance(value, Path | InputFile):
            return await self.upload_file(value)
        if isinstance(value, dict):
            return {key: await self._upload_inputs(item) for key, item in value.items()}
        if isinstance(value, list | tuple):
            return [await self._upload_inputs(item) for item in value]
        return value

    @staticmethod
    def _media(payload: dict[str, Any]) -> Iterator[Media]:
        seen_urls: set[str] = set()
        for name, default_mime in _OUTPUT_MIME_TYPES.items():
            outputs = payload.get(name)
            for item in outputs if isinstance(outputs, list) else (outputs,):
                if not isinstance(item, dict) or not isinstance(item.get("url"), str):
                    continue
                url = item["url"]
                if url.lower().startswith(("http://", "https://")):
                    if url in seen_urls:
                        continue
                    seen_urls.add(url)
                path = urlsplit(url).path
                mime = item.get("content_type") or mime_for_filename(path) or default_mime
                yield Media(mime, url=url)

    def _interaction(
        self, response: httpx.Response, payload: dict[str, Any], reference: InteractionReference
    ) -> Interaction:
        provider_status = payload["status"]
        status = self.normalize_status(provider_status)
        metadata = {
            key: payload[key] for key in ("expires_at", "expires_after", "error") if key in payload
        }
        if correlation := response.headers.get("X-Correlation-ID"):
            metadata["x_correlation_id"] = correlation
        return Interaction(
            reference.request_id,
            status,
            media=tuple(self._media(payload)) if status == "completed" else (),
            reference=reference,
            provider_status=provider_status,
            metadata=metadata,
        )

    async def create(self, job: Job, parameters: Model) -> Interaction:
        arguments = await self._upload_inputs(parameters.model_dump(exclude_unset=True))
        response = await self.client.request(
            "POST", job.app_id, json=arguments, create=True, generation=True
        )
        payload = response.json()
        reference = InteractionReference(
            payload["request_id"],
            model=job.app_id,
            status_url=payload.get("status_url"),
            cancel_url=payload.get("cancel_url"),
        )
        try:
            return self._interaction(response, payload, reference)
        except Exception as error:
            raise AcceptedInteractionError(
                reference.request_id,
                "in_progress",
                error,
                reference=reference,
                provider_status=payload.get("status"),
            ) from None

    @staticmethod
    def _request_path(reference: InteractionReference, operation: str) -> str:
        # REST recovery passes the issued request ID to its configured provider.
        request_id = reference.request_id
        if not request_id or request_id in {".", ".."}:
            raise ValueError("Supply the request_id issued by Higgsfield.")
        return f"requests/{quote(request_id, safe='')}/{operation}"

    async def fetch(self, request_id: InteractionReference | str) -> Interaction:
        reference = self.operation_reference(request_id, "fetch")
        path = reference.status_url or self._request_path(reference, "status")
        response = await self.client.request("GET", path, retry=True)
        payload = response.json()
        reference = replace(
            reference,
            status_url=reference.status_url or payload.get("status_url"),
            cancel_url=reference.cancel_url or payload.get("cancel_url"),
        )
        return self._interaction(response, payload, reference)

    async def cancel(self, request_id: InteractionReference | str) -> Interaction | None:
        reference = self.operation_reference(request_id, "cancel")
        path = reference.cancel_url or self._request_path(reference, "cancel")
        await self.client.request("POST", path)
        return None
