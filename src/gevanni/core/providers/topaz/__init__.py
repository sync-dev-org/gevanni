"""Topaz Labs image and video APIs assembled through the shared REST client."""

import os
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

from gevanni.core.errors import AcceptedInteractionError, HTTPErrorDetails
from gevanni.core.http import BaseURL
from gevanni.core.inputs import InputFile, input_mime, materialize
from gevanni.core.jobs import Job
from gevanni.core.media import Media, mime_for_filename
from gevanni.core.models import Model
from gevanni.core.providers.base import AcceptanceObserver, Interaction, Provider
from gevanni.core.providers.topaz.models import (
    Astra2,
    Astra2Express,
    Bloom2,
    BloomCreative,
    BloomRealism,
    DenoiseMax,
    Hyperion3BitDepth,
    Hyperion3BitDepthExpress,
    Hyperion3Hdr,
    Hyperion3HdrExpress,
    ImageJobConfig,
    Proteus,
    ProteusExpress,
    Standard2,
    Starlight27,
    Starlight27Express,
    StarlightFast2,
    StarlightFast2Express,
    StarlightFast3,
    StarlightFast3Express,
    StarlightMini,
    StarlightMiniExpress,
    StarlightPrecise25,
    StarlightPrecise25Express,
    StarlightPrecise26,
    StarlightPrecise26Express,
    VideoJobConfig,
    Wonder4,
)
from gevanni.core.results import ExternalReceipt, InteractionReference

_VIDEO_PROCESSING = {"initializing", "preprocessing", "processing", "postprocessing"}


@dataclass(frozen=True)
class TopazConfig:
    """Per-session credentials and the origin shared by all Topaz API families."""

    api_key: str | None = field(default=None, repr=False)
    base_url: str | None = None

    def resolved(self) -> "TopazConfig":
        key = self.api_key if self.api_key is not None else os.environ.get("TOPAZ_API_KEY", "")
        if not key.strip():
            raise ValueError("TOPAZ_API_KEY is required")
        base = BaseURL.from_env(
            "TOPAZ_BASE_URL", "https://api.topazlabs.com", override=self.base_url
        )
        return TopazConfig(key, base)


class TopazProvider(Provider):
    name = "topaz"
    config_type = TopazConfig
    models = {
        model.app_id: model
        for model in (
            Bloom2,
            Proteus,
            ProteusExpress,
            Astra2,
            Astra2Express,
            BloomCreative,
            BloomRealism,
            Wonder4,
            Standard2,
            DenoiseMax,
            StarlightPrecise25,
            StarlightPrecise25Express,
            StarlightPrecise26,
            StarlightPrecise26Express,
            Starlight27,
            Starlight27Express,
            StarlightFast2,
            StarlightFast2Express,
            StarlightFast3,
            StarlightFast3Express,
            StarlightMini,
            StarlightMiniExpress,
            Hyperion3Hdr,
            Hyperion3HdrExpress,
            Hyperion3BitDepth,
            Hyperion3BitDepthExpress,
        )
    }
    status_map = {
        "Pending": "in_progress",
        "Queued": "in_progress",
        "Processing": "in_progress",
        "In Progress": "in_progress",
        "Completed": "completed",
        "Failed": "failed",
        "Cancelled": "cancelled",
        "Canceled": "cancelled",
        "requested": "in_progress",
        "accepted": "in_progress",
        **dict.fromkeys(_VIDEO_PROCESSING, "in_progress"),
        "queued": "in_progress",
        "canceling": "in_progress",
        "complete": "completed",
        "failed": "failed",
        "canceled": "cancelled",
        "cancelled": "cancelled",
    }

    @classmethod
    def local_inputs(cls, parameters: Model) -> tuple[Path | InputFile, ...]:
        paths = super().local_inputs(parameters)
        source = parameters.source_file
        return (*paths, source) if isinstance(source, Path) else paths

    async def headers(self, method: str, url: str) -> dict[str, str]:
        return {"X-API-Key": self._config.api_key, "Accept": "application/json"}

    @staticmethod
    def parse_error(status_code: int, body: Any, headers: Mapping[str, str]) -> HTTPErrorDetails:
        body = body if isinstance(body, dict) else {}
        code = body.get("errorCode")
        code = code if isinstance(code, str) and code else None
        message = body.get("message")
        parts = [message] if isinstance(message, str) and message else []
        errors = body.get("errors")
        if isinstance(errors, list):
            for error in errors:
                if not isinstance(error, dict):
                    continue
                path, location, detail = (
                    value if isinstance(value, str) else ""
                    for value in (error.get("path"), error.get("location"), error.get("msg"))
                )
                if path or location or detail:
                    parts.append(f"{path} ({location}): {detail}")
        request_ids = (headers.get("x-request-id"), body.get("requestId"))
        request_id = next(
            (value for value in request_ids if isinstance(value, str) and value), None
        )
        permanent = {
            "INSUFFICIENT_CREDITS",
            "CREDIT_DIFFERENCE",
            "INVALID_INPUT",
            "FORBIDDEN",
            "UNAUTHORIZED",
            "REQUEST_ENTITY_TOO_LARGE",
            "NOT_FOUND",
        }
        return HTTPErrorDetails(
            code=code,
            message="; ".join(parts) or None,
            request_id=request_id,
            retryable=code not in permanent and (status_code == 429 or 500 <= status_code < 600),
        )

    @staticmethod
    def _metadata(payload: dict[str, Any]) -> dict[str, Any]:
        metadata = {
            key: payload[key]
            for key in ("source_id", "eta", "estimates", "seed", "credits", "errorCode", "message")
            if key in payload
        }
        download = payload.get("download")
        if isinstance(download, dict) and "expiresAt" in download:
            metadata["download_expires_at"] = download["expiresAt"]
        return metadata

    @classmethod
    def prepare_estimate(cls, parameters: ImageJobConfig | VideoJobConfig) -> Any:
        if isinstance(parameters, ImageJobConfig):
            if parameters.source_file is None:
                raise ValueError("Image estimate requires source_path")
            with materialize(parameters.source_file) as source:
                try:
                    import cv2
                except ModuleNotFoundError:
                    raise ValueError(
                        "Install gevanni[media] to read local media metadata"
                    ) from None
                image = cv2.imread(str(source))
            if image is None:
                raise ValueError("Could not read source image dimensions")
            height, width = image.shape[:2]
            fields = parameters.to_form_fields()
            fields.update(input_width=str(width), input_height=str(height))
            return parameters.estimate_endpoint, fields
        if parameters.express:
            raise ValueError("Express video estimates are available only after submission")
        return "video/", parameters.to_create_request_payload()

    async def estimate(self, prepared: Any) -> Any:
        endpoint, payload = prepared
        if endpoint == "video/":
            response = await self.client.request("POST", endpoint, json=payload, create=True)
        elif payload["model"] in (Standard2.model_name, Wonder4.model_name, DenoiseMax.model_name):
            fields = (
                "model",
                "input_width",
                "input_height",
                "output_width",
                "output_height",
                "output_format",
                "crop_to_fill",
            )
            form = {name: (None, payload[name]) for name in fields if name in payload}
            if payload["model"] == DenoiseMax.model_name:
                form["category"] = (None, "Denoise")
            response = await self.client.request("POST", endpoint, files=form)
        else:
            response = await self.client.request("POST", endpoint, data=payload)
        return response.json()

    async def credits(self) -> Any:
        response = await self.client.request("GET", "account/v1/credits/balance", retry=True)
        return response.json()

    async def create(self, job: Job, parameters: ImageJobConfig | VideoJobConfig) -> Interaction:
        if isinstance(parameters, ImageJobConfig):
            fields = parameters.to_form_fields()
            source = parameters.source_file
            if source is None:
                # HTTPX needs a files entry to send multipart even without an upload.
                form = {name: (None, value) for name, value in fields.items()}
                response = await self.client.request(
                    "POST", parameters.create_endpoint, files=form, create=True, generation=True
                )
            else:
                media_type = input_mime(source) or "application/octet-stream"
                with source.open("rb") as file:
                    response = await self.client.request(
                        "POST",
                        parameters.create_endpoint,
                        data=fields,
                        files={"image": (source.name, file, media_type)},
                        create=True,
                        generation=True,
                    )
            payload = response.json()
            request_id = payload["process_id"]
            raw = payload.get("status", "Pending")
            return Interaction(
                request_id,
                self.normalize_status(raw),
                reference=InteractionReference(request_id, model=job.app_id),
                provider_status=raw,
                metadata=self._metadata(payload),
            )
        return await self._create_video(job, parameters)

    async def create_with_notifications(
        self,
        job: Job,
        parameters: ImageJobConfig | VideoJobConfig,
        *,
        on_accepted: AcceptanceObserver,
    ) -> Interaction:
        if isinstance(parameters, VideoJobConfig):
            return await self._create_video(job, parameters, on_accepted=on_accepted)
        return await super().create_with_notifications(job, parameters, on_accepted=on_accepted)

    async def _create_video(
        self,
        job: Job,
        parameters: VideoJobConfig,
        *,
        on_accepted: AcceptanceObserver | None = None,
    ) -> Interaction:
        source_external = parameters.source_external if parameters.express else None
        payload = (
            parameters.to_create_express_request_payload()
            if parameters.express
            else parameters.to_create_request_payload()
        )
        response = await self.client.request(
            "POST",
            "video/express" if parameters.express else "video/",
            json=payload,
            create=True,
            generation=True,
        )
        accepted = response.json()
        request_id = accepted["requestId"]
        reference = InteractionReference(
            request_id, model=job.app_id, external_destination=parameters.external_destination()
        )
        raw = accepted.get("status", "requested")
        metadata = self._metadata(accepted)
        try:
            if on_accepted is not None:
                await on_accepted(
                    Interaction(
                        request_id,
                        self.normalize_status(raw),
                        reference=reference,
                        provider_status=raw,
                        metadata=metadata,
                    )
                )
            if parameters.express:
                upload = accepted
                urls = upload.get("uploadUrls", [])
            else:
                response = await self.client.request(
                    "PATCH", f"video/{quote(request_id, safe='')}/accept"
                )
                upload = response.json()
                raw = upload.get("status", "accepted")
                urls = upload.get("urls", [])
            if source_external is None:
                results = await self._upload(parameters, urls)
                if not parameters.express:
                    await self.client.request(
                        "PATCH",
                        f"video/{quote(request_id, safe='')}/complete-upload/",
                        json={"uploadResults": results},
                    )
            return Interaction(
                request_id,
                self.normalize_status(raw),
                reference=reference,
                provider_status=raw,
                metadata=metadata,
            )
        except Exception as error:
            raise AcceptedInteractionError(
                request_id,
                self.normalize_status(raw),
                error,
                reference=reference,
                provider_status=raw,
                metadata=metadata,
            ) from None

    async def _upload(self, parameters: VideoJobConfig, urls: list[Any]) -> list[dict[str, Any]]:
        if not urls:
            raise ValueError("Topaz did not return any upload URLs")
        source = parameters.source_file
        size, remainder = divmod(source.stat().st_size, len(urls))
        results = []
        with source.open("rb") as file:
            for index, destination in enumerate(urls):
                headers = {"Content-Type": f"video/{parameters.source_container}"}
                if isinstance(destination, dict):
                    headers.update(destination.get("headers", {}))
                    url = destination["url"]
                else:
                    url = destination
                response = await self.client.request(
                    "PUT",
                    url,
                    content=file.read(size + (index < remainder)),
                    headers=headers,
                    authenticated=False,
                    retry=True,
                )
                etag = response.headers.get("ETag")
                if not etag:
                    raise ValueError(f"Multipart upload part {index + 1} did not return an ETag")
                results.append({"partNum": index + 1, "eTag": etag.strip('"')})
        return results

    async def fetch(self, request_id: InteractionReference | str) -> Interaction:
        reference = self.operation_reference(request_id, "fetch")
        model = self.model_for(reference.model)
        identifier = quote(reference.request_id, safe="")
        path = (
            f"image/v1/status/{identifier}"
            if model.api_family == "image"
            else f"video/{identifier}/status"
        )
        response = await self.client.request("GET", path, retry=True)
        payload = response.json()
        raw = payload["status"]
        status = self.normalize_status(raw)
        if model.api_family == "video" and ("uploadId" in payload or "urls" in payload):
            status = "requires_continuation"
        metadata = self._metadata(payload)
        media = ()
        receipt = None
        submission = None
        if model.api_family == "video" and status != "requires_continuation":
            if raw == "canceling":
                submission = "canceling"
            elif raw in _VIDEO_PROCESSING or raw == "complete":
                submission = "complete"
            else:
                submission = "incomplete"
        if status == "completed":
            if reference.external_destination is not None:
                destination = reference.external_destination
                location = urlsplit(destination)
                descriptor = {
                    "kind": "external",
                    "provider": "s3",
                    "access_mode": "assume_role" if location.scheme == "s3" else "presigned_url",
                }
                if location.scheme == "s3":
                    authority, separator, key = destination.partition("://")[2].partition("/")
                    if not separator or authority != location.netloc:
                        key = location.path.lstrip("/")
                    descriptor.update(bucket_name=location.netloc, key=key)
                receipt = ExternalReceipt(destination, metadata=descriptor)
            else:
                try:
                    extension = None
                    if model.api_family == "image":
                        response = await self.client.request(
                            "GET", f"image/v1/download/{identifier}", retry=True
                        )
                        download = response.json()
                        url = download.get("download_url") or download.get("url")
                        extension = payload.get("output_format")
                        if "expiry" in download:
                            metadata["download_expires_at"] = download["expiry"]
                    else:
                        download = payload.get("download") or {}
                        url = download.get("url")
                        expiry = download.get("expiresAt")
                        if isinstance(expiry, int | float) and expiry <= time.time() * 1000:
                            raise ValueError("The video download URL has expired")
                    if url:
                        mime = mime_for_filename(urlsplit(url).path)
                        if model.api_family == "video" and mime is None:
                            response = await self.client.request(
                                "GET", f"video/{identifier}", retry=True
                            )
                            extension = response.json().get("destination", {}).get("container")
                        if extension is not None:
                            mime = mime_for_filename(f"output.{extension}")
                        media = (Media(mime, url=url, extension_hint=extension),)
                except Exception as error:
                    raise AcceptedInteractionError(
                        reference.request_id,
                        status,
                        error,
                        reference=reference,
                        provider_status=raw,
                        metadata=metadata,
                    ) from None
        return Interaction(
            reference.request_id,
            status,
            media,
            reference=reference,
            provider_status=raw,
            metadata=metadata,
            receipt=receipt,
            submission=submission,
        )

    async def cancel(self, request_id: InteractionReference | str) -> None:
        reference = self.operation_reference(request_id, "cancel")
        model = self.model_for(reference.model)
        identifier = quote(reference.request_id, safe="")
        path = (
            f"image/v1/cancel/{identifier}"
            if model.api_family == "image"
            else f"video/{identifier}"
        )
        await self.client.request("DELETE", path)
        return None
