"""Topaz Labs image and video APIs assembled through the shared REST client."""

import asyncio
import json
import mimetypes
import os
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import quote, urlsplit

from digestore import Store

from gevanni.errors import AcceptedInteractionError, HTTPErrorDetails, public_error
from gevanni.http import RestClient
from gevanni.inputs import InputFile, input_mime, materialize
from gevanni.jobs import Job
from gevanni.media import Media
from gevanni.models import Model
from gevanni.providers.base import AcceptanceObserver, Interaction, Provider
from gevanni.providers.topaz.models import (
    Astra2,
    Bloom2,
    BloomCreative,
    BloomRealism,
    ImageJobConfig,
    Proteus,
    StarlightFast2,
    StarlightHQ,
    StarlightMini,
    StarlightPrecise25,
    StarlightPrecise26,
    StarlightSharp,
    VideoJobConfig,
    _opencv,
)
from gevanni.results import ExternalReceipt, InteractionReference, _redact_value

_VIDEO_PROCESSING = {"initializing", "preprocessing", "processing", "postprocessing"}


@dataclass(frozen=True)
class TopazConfig:
    """Per-session credentials and the origin shared by all Topaz API families."""

    api_key: str | None = field(default=None, repr=False)
    base_url: str | None = None

    def resolved(self) -> "TopazConfig":
        key = self.api_key if self.api_key is not None else os.environ.get("TOPAZ_API_KEY", "")
        if not key:
            raise ValueError("TOPAZ_API_KEY is required")
        base = (
            self.base_url
            if self.base_url is not None
            else os.environ.get("TOPAZ_BASE_URL", "https://api.topazlabs.com")
        )
        return TopazConfig(key, base.rstrip("/") + "/")


class TopazProvider(Provider):
    name = "topaz"
    config_type = TopazConfig
    models = {
        model.app_id: model
        for model in (
            Bloom2,
            Proteus,
            Astra2,
            BloomCreative,
            BloomRealism,
            StarlightPrecise25,
            StarlightPrecise26,
            StarlightFast2,
            StarlightHQ,
            StarlightMini,
            StarlightSharp,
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
    def _local_inputs(cls, parameters: Model) -> tuple[Path | InputFile, ...]:
        paths = super()._local_inputs(parameters)
        source = parameters.source_file
        return (*paths, source) if isinstance(source, Path) else paths

    @classmethod
    def known_secrets(cls) -> set[str]:
        key = os.environ.get("TOPAZ_API_KEY", "")
        return {key} if key else set()

    @classmethod
    def config_secrets(cls, config: Any) -> set[str]:
        return {config.api_key} if isinstance(config, TopazConfig) and config.api_key else set()

    async def headers(self, method: str, url: str) -> dict[str, str]:
        return {"X-API-Key": self._config.api_key, "Accept": "application/json"}

    @staticmethod
    def parse_error(status_code: int, body: Any, headers: Mapping[str, str]) -> HTTPErrorDetails:
        body = body if isinstance(body, dict) else {}
        code = body.get("errorCode")
        message = body.get("message")
        parts = [message] if isinstance(message, str) and message else []
        errors = body.get("errors")
        if isinstance(errors, list):
            parts.extend(
                f"{error.get('path', '')} ({error.get('location', '')}): {error.get('msg', '')}"
                for error in errors
                if isinstance(error, dict)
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
            code=code if isinstance(code, str) else None,
            message="; ".join(parts) or None,
            request_id=headers.get("x-request-id") or body.get("requestId"),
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

    async def create(self, job: Job, parameters: ImageJobConfig | VideoJobConfig) -> Interaction:
        if isinstance(parameters, ImageJobConfig):
            fields = parameters.to_form_fields()
            source = parameters.source_file
            if source is None:
                response = await self.client.request(
                    "POST", "image/v1/enhance-gen/async", data=fields, create=True
                )
            else:
                media_type = input_mime(source) or "application/octet-stream"
                with source.open("rb") as file:
                    response = await self.client.request(
                        "POST",
                        "image/v1/enhance-gen/async",
                        data=fields,
                        files={"image": (source.name, file, media_type)},
                        create=True,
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
        for storage in (parameters.source_external, parameters.destination_external):
            if storage is not None:
                self.secrets.update(storage.configured_secret_values())
        payload = (
            parameters.to_create_express_request_payload()
            if parameters.express
            else parameters.to_create_request_payload()
        )
        response = await self.client.request(
            "POST", "video/express" if parameters.express else "video/", json=payload, create=True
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
            if parameters.source_external is None:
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
                    descriptor.update(bucket_name=location.netloc, key=location.path.lstrip("/"))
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
                        mime = mimetypes.guess_type(urlsplit(url).path)[0]
                        if model.api_family == "video" and mime is None:
                            response = await self.client.request(
                                "GET", f"video/{identifier}", retry=True
                            )
                            extension = response.json().get("destination", {}).get("container")
                        if extension is not None:
                            mime = mimetypes.guess_type(f"output.{extension}")[0]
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

    @classmethod
    def configure_cli(cls, commands, *, transport):
        import typer

        from gevanni.cli import InputStoreDir

        def execute(job_path: Path | None, store_dir: Path | None = None) -> None:
            secrets = cls.known_secrets()

            async def request():
                settings = cls.resolve_config()
                secrets.update(cls.config_secrets(settings))
                async with RestClient(
                    settings.base_url,
                    headers={"X-API-Key": settings.api_key},
                    error_parser=cls.parse_error,
                    transport=transport,
                ) as client:
                    if job_path is None:
                        response = await client.request(
                            "GET", "account/v1/credits/balance", retry=True
                        )
                    else:
                        job = Job.from_json(job_path)
                        store = Store(
                            store_dir if store_dir is not None else job.base_dir / "store"
                        )
                        parameters = cls.validate(job, store=store)
                        if isinstance(parameters, ImageJobConfig):
                            if parameters.source_file is None:
                                raise ValueError("Image estimate requires source_path")
                            with materialize(parameters.source_file) as source:
                                image = _opencv().imread(str(source))
                            if image is None:
                                raise ValueError("Could not read source image dimensions")
                            height, width = image.shape[:2]
                            fields = parameters.to_form_fields()
                            fields.update(input_width=str(width), input_height=str(height))
                            response = await client.request(
                                "POST", "image/v1/estimate-gen", data=fields
                            )
                        else:
                            if parameters.express:
                                raise ValueError(
                                    "Express video estimates are available only after submission"
                                )
                            response = await client.request(
                                "POST",
                                "video/",
                                json=parameters.to_create_request_payload(),
                                create=True,
                            )
                    return response.json()

            try:
                payload = asyncio.run(request())
                typer.echo(
                    json.dumps(
                        _redact_value(payload, secrets),
                        ensure_ascii=False,
                        allow_nan=False,
                        indent=2,
                    )
                )
            except Exception as error:
                typer.echo(str(public_error(error, secrets)), err=True)
                raise typer.Exit(1) from None

        @commands.command()
        def estimate(
            config: Annotated[Path, typer.Option("--config", "-c")],
            store_dir: InputStoreDir = None,
        ) -> None:
            """Estimate the cost of an image or non-express video job."""
            execute(config, store_dir)

        @commands.command()
        def credits() -> None:
            """Return the account's credit balance."""
            execute(None)
