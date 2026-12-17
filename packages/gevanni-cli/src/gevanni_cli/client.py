"""Async Python client for gevanni REST and job events."""

import json
from collections.abc import AsyncGenerator
from contextlib import aclosing
from functools import partial
from pathlib import Path
from typing import Any, BinaryIO
from urllib.parse import quote

import httpx

from gevanni_cli._inputs import JSONObject, field_name, replace_local_inputs
from gevanni_cli._output import export_snapshot

_INPUT_UPLOAD_PATH = "api/uploads"


class InvalidAPIKeyError(ValueError):
    """The supplied API key cannot be sent in an Authorization header."""


class ServiceError(ValueError):
    """The backend rejected an operation or returned an unusable response."""

    def __init__(self, message: str, status_code: int):
        super().__init__(message)
        self.status_code = status_code


def _error_message(error: JSONObject) -> str:
    if error.get("type") == "accepted_interaction" and isinstance(error.get("cause"), dict):
        return _error_message(error["cause"])
    if isinstance(error.get("issues"), list):
        lines = []
        for issue in error["issues"]:
            field = field_name(issue.get("location") or [])
            message = issue["message"]
            lines.append(f"{field}: {message}" if field else message)
        return "\n".join(lines)
    if error.get("type") == "api_error":
        status = f"HTTP {error['status_code']}"
        if error.get("code") is not None:
            status += f" {error['code']}"
        message = f"API request failed ({status})"
        return f"{message}: {error['message']}" if error.get("message") else message
    return error.get("message") or "Service operation failed"


def _object(value: Any, label: str) -> JSONObject:
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a JSON object")
    return value


def _provider_path(provider: str) -> str:
    return f"api/providers/{quote(provider, safe='')}"


def _job_path(job_id: str) -> str:
    if not job_id or not job_id.strip() or job_id in {".", ".."}:
        raise ValueError("The job ID must be a nonempty identifier")
    return f"api/jobs/{quote(job_id, safe='')}"


def _job_payload(job: JSONObject, client_metadata: JSONObject | None) -> JSONObject:
    payload = dict(job)
    if client_metadata is not None:
        payload["client_metadata"] = client_metadata
    if "client_metadata" in payload:
        _object(payload["client_metadata"], "client_metadata")
    return payload


class Client:
    """Use as an async context manager to share and close HTTP connections."""

    def __init__(
        self,
        server_url: str,
        *,
        api_key: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        address = httpx.URL(server_url)
        if address.scheme not in {"http", "https"} or not address.host:
            raise ValueError("The server URL must be an absolute http or https URL")
        if address.username or address.password or address.query or address.fragment:
            raise ValueError("The server URL must omit credentials, query parameters and fragments")
        # HTTPX encodes string headers as ASCII. After the Bearer prefix, h11
        # allows spaces and tabs except at the end of the field value.
        if api_key and (
            not api_key.isascii()
            or api_key.endswith((" ", "\t"))
            or any(char in api_key for char in "\x00\r\n\v\f")
        ):
            raise InvalidAPIKeyError("The API key cannot be used in the Authorization header")
        self._http = httpx.AsyncClient(
            base_url=address,
            headers={"Authorization": f"Bearer {api_key}"} if api_key else None,
            timeout=httpx.Timeout(None, connect=5),
            transport=transport,
        )

    async def __aenter__(self) -> "Client":
        await self._http.__aenter__()
        return self

    async def __aexit__(self, *details) -> None:
        await self._http.__aexit__(*details)

    async def _check(self, response: httpx.Response) -> None:
        if response.is_success:
            return
        message = f"Service request failed (HTTP {response.status_code})"
        try:
            await response.aread()
            error = response.json().get("error")
            if isinstance(error, dict):
                message += f": {_error_message(error)}"
        except (ValueError, AttributeError, KeyError, TypeError):
            pass
        raise ServiceError(message, response.status_code)

    async def _json(self, method: str, path: str, **kwargs) -> JSONObject:
        response = await self._http.request(method, path, **kwargs)
        await self._check(response)
        if response.status_code == 204:
            return {}
        return _object(response.json(), "Service response")

    async def _upload(self, path: str, file: Path) -> JSONObject:
        file = Path(file).expanduser()
        with file.open("rb") as source:
            return await self._upload_file(path, file.name, source)

    async def _upload_file(self, path: str, filename: str, source: BinaryIO) -> JSONObject:
        return await self._json(
            "POST", path, files={"file": (filename, source, "application/octet-stream")}
        )

    async def upload_input(self, file: Path) -> JSONObject:
        """Upload a local input and return the backend's input descriptor response."""
        return await self._upload(_INPUT_UPLOAD_PATH, file)

    async def upload_job_inputs(
        self, provider: str, job: JSONObject, *, base_dir: Path | str | None = None
    ) -> JSONObject:
        """Return a copy of the job with local inputs replaced by upload descriptors.

        Relative paths use base_dir, which defaults to the current working directory.
        """
        # Round-trip through JSON so each field has its own mutable containers.
        prepared = json.loads(json.dumps(job))
        model = prepared.get("app_id")
        if not isinstance(model, str) or not model:
            return prepared
        directory = Path.cwd() if base_dir is None else Path(base_dir).expanduser().absolute()
        try:
            schema = await self.get_schema(provider, model)
        except ServiceError as error:
            if error.status_code == 404:
                raise ValueError(f"Unknown model or model schema unavailable: {error}") from error
            raise
        upload = partial(self._upload_file, _INPUT_UPLOAD_PATH)
        await replace_local_inputs(prepared, schema, directory, upload)
        return prepared

    async def validate_job(
        self, provider: str, job: JSONObject, *, client_metadata: JSONObject | None = None
    ) -> JSONObject:
        return await self._json(
            "POST",
            f"{_provider_path(provider)}/jobs/validate",
            json=_job_payload(job, client_metadata),
        )

    async def submit_job(
        self, provider: str, job: JSONObject, *, client_metadata: JSONObject | None = None
    ) -> JSONObject:
        return await self._json(
            "POST", f"{_provider_path(provider)}/jobs", json=_job_payload(job, client_metadata)
        )

    async def get_job(self, job_id: str) -> JSONObject:
        return await self._json("GET", _job_path(job_id))

    async def recover_result(
        self, provider: str, reference: JSONObject, *, origin: JSONObject | None = None
    ) -> JSONObject:
        """Retrieve an accepted provider result, optionally associated with its original attempt."""
        payload = {"reference": _object(reference, "reference")}
        if origin is not None:
            payload["origin"] = _object(origin, "origin")
        return await self._json("POST", f"{_provider_path(provider)}/recover", json=payload)

    async def iter_events(self, job_id: str) -> AsyncGenerator[JSONObject, None]:
        """Yield snapshots from one SSE connection; after disconnect, use get_job."""
        async with self._http.stream(
            "GET", f"{_job_path(job_id)}/events", headers={"Accept": "text/event-stream"}
        ) as response:
            await self._check(response)
            if response.headers.get("content-type", "").split(";", 1)[0] != "text/event-stream":
                raise ServiceError(
                    "The backend did not return an event stream", response.status_code
                )
            data = []
            async for line in response.aiter_lines():
                if not line:
                    if data:
                        yield _object(json.loads("\n".join(data)), "SSE data")
                        data.clear()
                    continue
                field, _, value = line.partition(":")
                if field == "data":
                    data.append(value.removeprefix(" "))

    async def cancel_job(self, job_id: str) -> JSONObject:
        return await self._json("POST", f"{_job_path(job_id)}/cancel")

    async def cancel_request(self, provider: str, reference: JSONObject) -> JSONObject:
        """Cancel a provider request identified by its typed reference."""
        return await self._json(
            "POST",
            f"{_provider_path(provider)}/cancel",
            json={"reference": _object(reference, "reference")},
        )

    async def download_artifact(
        self, job_id: str, task: int, number: int
    ) -> AsyncGenerator[bytes, None]:
        """Stream one artifact from the backend in file order."""
        if type(task) is not int or type(number) is not int or min(task, number) < 1:
            raise ValueError("Task and artifact numbers must be positive integers")
        path = f"{_job_path(job_id)}/tasks/{task}/artifacts/{number}"
        async with aclosing(self._download(path)) as chunks:
            async for chunk in chunks:
                yield chunk

    async def _download(self, path: str) -> AsyncGenerator[bytes, None]:
        url = self._http.base_url.join(path)
        base = self._http.base_url
        if (url.scheme, url.netloc) != (base.scheme, base.netloc) or url.userinfo:
            raise ValueError("The backend returned an artifact URL on another origin")
        async with self._http.stream("GET", url) as response:
            await self._check(response)
            async for chunk in response.aiter_bytes():
                yield chunk

    async def export_job(
        self,
        job_id: str,
        *,
        out: Path = Path(),
        snapshot: JSONObject | None = None,
    ) -> list[Path]:
        """Write an accepted job's artifacts and job.json under out, preserving existing files."""
        snapshot = await self.get_job(job_id) if snapshot is None else snapshot
        if snapshot["id"] != job_id:
            raise ValueError("The backend returned a different job ID while exporting")
        return await export_snapshot(snapshot, Path(out), self.download_artifact)

    async def delete_job(self, job_id: str) -> JSONObject:
        return await self._json("DELETE", _job_path(job_id))

    async def list_providers(self) -> JSONObject:
        return await self._json("GET", "api/providers")

    async def list_models(self, provider: str) -> JSONObject:
        return await self._json("GET", f"{_provider_path(provider)}/models")

    async def get_schema(self, provider: str, model: str) -> JSONObject:
        return await self._json(
            "GET", f"{_provider_path(provider)}/schema", params={"model": model}
        )

    async def fal_upload(self, file: Path) -> JSONObject:
        return await self._upload("api/providers/fal/uploads", file)

    async def topaz_estimate(self, job: JSONObject) -> JSONObject:
        return await self._json("POST", "api/providers/topaz/jobs/estimate", json=job)

    async def topaz_credits(self) -> JSONObject:
        return await self._json("GET", "api/providers/topaz/credits")
