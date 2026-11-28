"""fal queue operations and CDN uploads using the shared REST transport."""

import asyncio
import base64
import hashlib
import json
import mimetypes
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

from gevanni.auth import redact
from gevanni.errors import (
    AcceptedInteractionError,
    APIError,
    GevanniError,
    HTTPErrorDetails,
    public_error,
)
from gevanni.http import RestClient
from gevanni.jobs import Job
from gevanni.media import Media
from gevanni.models import Model
from gevanni.providers._fal_models import (
    KlingV4FlashReferenceToVideo,
    QwenImage3Edit,
    QwenImage3TextToImage,
)
from gevanni.providers.base import Interaction, Provider
from gevanni.results import InteractionReference

if TYPE_CHECKING:
    import typer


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
            run_host = os.environ.get("FAL_RUN_HOST", "fal.run")
            queue_host = os.environ.get("FAL_QUEUE_RUN_HOST", f"queue.{run_host}")
            base_url = f"https://{queue_host}"
        return replace(
            self,
            api_key=key,
            base_url=base_url.rstrip("/") + "/",
            upload_base_url=self.upload_base_url.rstrip("/") + "/",
        )


def _ascii_name(path: Path) -> str:
    stem = unicodedata.normalize("NFKD", path.stem).encode("ascii", "ignore").decode("ascii")
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", stem).strip("-._")
    if not stem:
        stem = "asset-" + hashlib.sha256(path.stem.encode("utf-8")).hexdigest()[:8]
    suffix = path.suffix if path.suffix.isascii() else ".bin"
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
    if (
        mime is None
        or mime == "application/octet-stream"
        or mimetypes.guess_extension(mime) is None
    ):
        mime = None
    return Media(mime, url=file["url"], extension_hint=suffix)


class FalProvider(Provider):
    name = "fal"
    config_type = FalConfig
    models = {
        model.app_id: model
        for model in (QwenImage3TextToImage, QwenImage3Edit, KlingV4FlashReferenceToVideo)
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
    def known_secrets(cls) -> set[str]:
        key = os.environ.get("FAL_KEY", "")
        return {key} if key else set()

    @classmethod
    def config_secrets(cls, config: Any) -> set[str]:
        return {config.api_key} if isinstance(config, FalConfig) and config.api_key else set()

    async def headers(self, method: str, url: str) -> dict[str, str]:
        config = self._config if self._config is not None else FalConfig().resolved()
        return {"Authorization": f"Key {config.api_key}"}

    @staticmethod
    def parse_error(status_code: int, body: Any, headers: Mapping[str, str]) -> HTTPErrorDetails:
        headers = {key.lower(): value for key, value in headers.items()}
        body = body if isinstance(body, dict) else {}
        detail = body.get("detail")
        code = body.get("error_type") or headers.get("x-fal-error-type") or body.get("type")
        message = None
        if isinstance(detail, str):
            message = detail
        elif isinstance(detail, list):
            errors = [item for item in detail if isinstance(item, dict)]
            code = next((item["type"] for item in errors if "type" in item), code)
            message = (
                "; ".join(item["msg"] for item in errors if isinstance(item.get("msg"), str))
                or None
            )
        elif isinstance(detail, dict):
            code = detail.get("type", detail.get("code", code))
            message = detail.get("msg", detail.get("message"))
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
                self.secrets.add(payload["token"])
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
        path = path.expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(f"Local input file does not exist: {path}")
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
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
        except Exception as primary_error:
            try:
                return await self._upload_via_storage(path, mime, data)
            except Exception as fallback_error:
                messages = []
                for label, error in (("fal_v3", primary_error), ("fal", fallback_error)):
                    safe = public_error(error, self.secrets)
                    detail = getattr(safe, "message", None)
                    messages.append(f"{label}: {safe}" + (f": {detail}" if detail else ""))
                message = "; ".join(messages)
                failure = public_error(fallback_error, self.secrets)
                if isinstance(failure, APIError):
                    failure.message = message
                    raise failure from None
                raise GevanniError(message) from None

    async def _upload_inputs(self, value: Any, *, url_field: bool = False) -> Any:
        if isinstance(value, dict):
            return {
                key: await self._upload_inputs(
                    item, url_field=key.lower().endswith(("url", "urls"))
                )
                for key, item in value.items()
            }
        if isinstance(value, list):
            return [await self._upload_inputs(item, url_field=url_field) for item in value]
        if url_field and isinstance(value, str) and urlparse(value).scheme not in {"http", "https"}:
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
            return replace(
                interaction,
                media=tuple(_media(file) for file in _file_objects(result)),
                metadata={**interaction.metadata, **result},
            )
        except Exception as error:
            if isinstance(error, httpx.HTTPStatusError) and error.response.status_code == 499:
                failure = public_error(error, ())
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

    async def create(self, job: Job, parameters: Model) -> Interaction:
        arguments = await self._upload_inputs(parameters.model_dump(exclude_none=True))
        config = self._config if self._config is not None else FalConfig().resolved()
        headers = {}
        if config.output_expiration_seconds is not None:
            headers["X-Fal-Object-Lifecycle-Preference"] = json.dumps(
                {"expiration_duration_seconds": config.output_expiration_seconds}
            )
        response = await self.client.request(
            "POST", job.app_id, json=arguments, headers=headers, create=True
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

    @classmethod
    def configure_cli(
        cls, commands: "typer.Typer", *, transport: httpx.AsyncBaseTransport | None
    ) -> None:
        import typer

        @commands.command()
        def upload(files: list[Path]) -> None:
            """Upload local files and print each successful path and CDN URL as TSV."""
            secrets = cls.known_secrets()

            async def execute() -> bool:
                config = cls.resolve_config()
                secrets.update(cls.config_secrets(config))
                async with RestClient(
                    config.base_url, error_parser=cls.parse_error, transport=transport
                ) as client:
                    provider = cls(client, config=config)
                    failed = False
                    for path in files:
                        try:
                            url = await provider.upload_file(path)
                            secrets.update(provider.secrets)
                            typer.echo(redact(f"{path}\t{url}", secrets))
                        except Exception as error:
                            failed = True
                            secrets.update(provider.secrets)
                            safe = public_error(error, secrets)
                            message = safe.message if hasattr(safe, "message") else str(safe)
                            typer.echo(redact(f"{path}: {message}", secrets), err=True)
                    return failed

            try:
                failed = asyncio.run(execute())
            except Exception as error:
                typer.echo(redact(str(public_error(error, secrets)), secrets), err=True)
                raise typer.Exit(1) from None
            if failed:
                raise typer.Exit(1)
