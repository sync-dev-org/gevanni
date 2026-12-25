"""Runway API transport, ephemeral uploads, and task results."""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote, urlsplit

import httpx

from gevanni.core.errors import AcceptedInteractionError, HTTPErrorDetails
from gevanni.core.http import BaseURL
from gevanni.core.inputs import LocalFile, resolved_inputs
from gevanni.core.jobs import Job
from gevanni.core.media import Media, mime_for_filename
from gevanni.core.models import Model
from gevanni.core.providers._runway_audio import AUDIO_MODELS
from gevanni.core.providers._runway_eleven import ElevenV3
from gevanni.core.providers._runway_gen4 import Gen4Image, Gen4TurboImageToVideo, Gen45TextToVideo
from gevanni.core.providers._runway_image import MODELS as IMAGE_MODELS
from gevanni.core.providers._runway_mesh import MODELS as MESH_MODELS
from gevanni.core.providers._runway_models import UPLOAD_MIME_TYPES, RunwayModel, upload_mime
from gevanni.core.providers._runway_recipes import MODELS as RECIPE_MODELS
from gevanni.core.providers._runway_video import VIDEO_MODELS
from gevanni.core.providers.base import Interaction, Provider
from gevanni.core.results import InteractionReference

_VERSION = "2024-11-06"
_POLL_INTERVAL = 5.0
_RETRYABLE = {429, 502, 503, 504}
_METADATA = ("estimatedCost", "cost", "failure", "failureCode", "layers", "progress", "createdAt")


@dataclass(frozen=True)
class RunwayConfig:
    api_key: str | None = field(default=None, repr=False)
    base_url: str | None = None

    def resolved(self) -> "RunwayConfig":
        key = self.api_key if self.api_key is not None else os.environ.get("RUNWAYML_API_SECRET")
        if not key or not all("!" <= char <= "~" for char in key):
            raise ValueError("Set RUNWAYML_API_SECRET to a valid Runway API key.")
        base_url = BaseURL.from_env(
            "RUNWAYML_BASE_URL", "https://api.dev.runwayml.com", override=self.base_url
        )
        return RunwayConfig(api_key=key, base_url=base_url)


class RunwayProvider(Provider):
    name = "runway"
    config_type = RunwayConfig
    accepts_request_id = True
    minimum_poll_interval = _POLL_INTERVAL
    models = {
        model.app_id: model
        for model in (
            Gen4Image,
            Gen45TextToVideo,
            Gen4TurboImageToVideo,
            ElevenV3,
            *IMAGE_MODELS,
            *MESH_MODELS,
            *RECIPE_MODELS,
            *AUDIO_MODELS,
            *VIDEO_MODELS,
        )
    }
    status_map = {
        "PENDING": "in_progress",
        "THROTTLED": "in_progress",
        "RUNNING": "in_progress",
        "SUCCEEDED": "completed",
        "FAILED": "failed",
        "CANCELLED": "cancelled",
    }

    async def headers(self, method: str, url: str) -> dict[str, str]:
        config = self._config if self._config is not None else RunwayConfig().resolved()
        return {"Authorization": f"Bearer {config.api_key}", "X-Runway-Version": _VERSION}

    @staticmethod
    def parse_error(status_code: int, body: Any, headers: Mapping[str, str]) -> HTTPErrorDetails:
        body = body if isinstance(body, dict) else {}
        error = body.get("error")
        reason = body.get("reasonCode")
        headers = httpx.Headers(headers)
        return HTTPErrorDetails(
            code=reason if type(reason) in {str, int} else None,
            message=error if isinstance(error, str) else None,
            request_id=headers.get("x-request-id"),
            retryable=status_code in _RETRYABLE,
        )

    async def upload_file(self, path: LocalFile) -> str:
        mime = upload_mime(path)
        if mime not in UPLOAD_MIME_TYPES:
            raise ValueError("Supply a local file with a MIME type supported by Runway.")
        with path.open("rb") as source:
            response = await self.client.request(
                "POST", "v1/uploads", json={"type": "ephemeral", "filename": path.name}, create=True
            )
            upload = response.json()
            await self.client.request(
                "POST",
                upload["uploadUrl"],
                data=upload["fields"],
                files={"file": (path.name, source, mime)},
                authenticated=False,
                create=True,
                stream_request=True,
            )
        return upload["runwayUri"]

    async def create(self, job: Job, parameters: Model) -> Interaction:
        if not isinstance(parameters, RunwayModel):
            raise ValueError("Runway requires a Runway model's parameters.")
        arguments = parameters.model_dump(mode="json", exclude={"model"}, exclude_unset=True)
        for source in resolved_inputs(parameters, {}, set(), set()):
            parent = arguments
            for part in source.location[:-1]:
                parent = parent[part]
            parent[source.location[-1]] = await self.upload_file(source.file)
        if parameters.model_name is not None:
            arguments["model"] = parameters.model_name
        response = await self.client.request(
            "POST", f"v1/{parameters.endpoint}", json=arguments, create=True, generation=True
        )
        payload = response.json()
        reference = self.resolve_reference(payload["id"], model=job.app_id)
        metadata = {"estimatedCost": payload["estimatedCost"]} if "estimatedCost" in payload else {}
        return Interaction(
            reference.request_id, "in_progress", reference=reference, metadata=metadata
        )

    @staticmethod
    def _task_path(reference: InteractionReference) -> str:
        identifier = reference.request_id
        if not identifier or identifier in {".", ".."}:
            raise ValueError("Supply the task ID issued by Runway.")
        return f"v1/tasks/{quote(identifier, safe='')}"

    async def fetch(self, request_id: InteractionReference | str) -> Interaction:
        reference = self.operation_reference(request_id, "fetch")
        response = await self.client.request(
            "GET",
            self._task_path(reference),
            retry=True,
            retry_min_delay=_POLL_INTERVAL,
        )
        payload = response.json()
        raw = payload["status"]
        status = self.normalize_status(raw)
        code = payload.get("failureCode")
        if (
            status == "failed"
            and isinstance(code, str)
            and (code.startswith("SAFETY.") or code == "INPUT_PREPROCESSING.SAFETY.TEXT")
        ):
            status = "rejected"
        return Interaction(
            reference.request_id,
            status,
            media=tuple(self._output(url) for url in payload["output"])
            if status == "completed"
            else (),
            reference=reference,
            provider_status=raw,
            metadata={key: payload[key] for key in _METADATA if key in payload},
        )

    @staticmethod
    def _output(url: str) -> Media:
        filename = unquote(urlsplit(url).path).rsplit("/", 1)[-1]
        return Media(
            mime_for_filename(filename), url=url, extension_hint=Path(filename).suffix or None
        )

    async def resolve_media_type(self, media: Media) -> Media:
        if media.mime_type is not None or media.url is None:
            return media
        # The result exposes the MIME before its caller opens the artifact stream.
        # Read the GET headers and close the response without buffering the body.
        async with self.client.stream(
            "GET", media.url, retry=True, authenticated=False
        ) as response:
            mime = response.headers.get("Content-Type", "").partition(";")[0].strip().lower()
            return replace(media, mime_type=mime or None)

    async def cancel(self, request_id: InteractionReference | str) -> Interaction:
        reference = self.operation_reference(request_id, "cancel")
        previous = await self.fetch(reference)
        if previous.status != "in_progress":
            return previous
        await self.client.request("DELETE", self._task_path(reference), follow_redirects=False)
        metadata = {**previous.metadata, "cancellation_requested": True}
        try:
            confirmed = await self.fetch(reference)
        except Exception as error:
            raise AcceptedInteractionError(
                reference.request_id,
                previous.status,
                error,
                reference=reference,
                provider_status=previous.provider_status,
                metadata=metadata,
                message="Runway accepted the cancellation request, but the task's status "
                "could not be confirmed.",
            ) from None
        return replace(confirmed, metadata={**metadata, **confirmed.metadata})
