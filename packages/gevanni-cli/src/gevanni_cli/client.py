"""Async Python client for gevanni REST and job events."""

import asyncio
import ipaddress
import json
import re
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path
from typing import Any, BinaryIO, Never
from urllib.parse import quote

import httpx

from gevanni_cli._cleanup import ClosingIterator, TransferResource, preserve_failure
from gevanni_cli._inputs import JobInput, JSONObject, field_name, replace_local_inputs
from gevanni_cli._output import export_snapshot

_INPUT_UPLOAD_PATH = "api/uploads"
_EVENT_STREAM = "text/event-stream"
_UPLOAD_SCHEMA = "gevanni.upload_schema"
_SSE_LINE_END = re.compile(r"\r\n|\r|\n")


class InvalidAPIKeyError(ValueError):
    """The supplied API key cannot be sent in an Authorization header."""


class ServiceError(ValueError):
    """The backend returned an unsuccessful HTTP status."""

    def __init__(self, message: str, status_code: int):
        super().__init__(message)
        self.status_code = status_code


class _ErrorBodyReadFailure(ServiceError):
    """The backend returned an unsuccessful HTTP status and its body could not be read."""

    _read_interrupted = False


class ServiceConnectionError(Exception):
    """Communication failed before the response could be received in full."""

    _read_interrupted = False

    def __init__(self, message: str, *, request_not_sent: bool):
        super().__init__(message)
        self.request_not_sent = request_not_sent


class ServiceResponseError(ValueError):
    """The backend returned a successful HTTP status with an unusable response."""

    def __init__(self, message: str, status_code: int):
        super().__init__(message)
        self.status_code = status_code


class _UnexpectedEventStream(ServiceResponseError):
    """The response headers prevent the client from starting SSE."""


class _ResponseDecodingError(ServiceResponseError):
    """The HTTP client's response decoder could not read the body."""


# Keep the CLI's existing connection diagnostics for these HTTP failures.
_CLI_CONNECTION_ERRORS = (
    ServiceConnectionError,
    _ErrorBodyReadFailure,
    _ResponseDecodingError,
    httpx.RequestError,
)


def _raise_request_failure(
    failure: ServiceConnectionError | _ErrorBodyReadFailure, cause: Exception
) -> Never:
    # An interrupted read permits re-subscribing to SSE after checking the job.
    failure._read_interrupted = isinstance(
        cause, (httpx.ReadError, httpx.ReadTimeout, httpx.RemoteProtocolError)
    )
    raise failure from cause


def _error_message(error: JSONObject) -> str:
    if error.get("type") == "accepted_interaction" and isinstance(error.get("cause"), dict):
        cause = _error_message(error["cause"])
        # The outer message says what the provider had accepted before the cause.
        accepted = error.get("message")
        if not isinstance(accepted, str) or not accepted:
            return cause
        return f"{accepted.removesuffix('.')}: {cause}"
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


def _reject_json_constant(literal: str) -> None:
    raise ValueError(f"{literal} is not a JSON number")


def _response_object(content: bytes | str, label: str, status_code: int) -> JSONObject:
    try:
        return _object(json.loads(content, parse_constant=_reject_json_constant), label)
    except (ValueError, RecursionError) as error:
        raise ServiceResponseError(str(error), status_code) from error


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


def _is_loopback(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host == "localhost"


async def _sse_lines(chunks: AsyncIterator[str]) -> AsyncGenerator[str, None]:
    """Yield complete SSE lines. HTTPX's aiter_lines() also splits at U+0085, U+2028 and U+2029."""
    line: list[str] = []
    after_cr = False
    async for text in chunks:
        if after_cr:
            # The previous chunk's CR already ended the line.
            text = text.removeprefix("\n")
        after_cr = text.endswith("\r")
        first, *rest = _SSE_LINE_END.split(text)
        line.append(first)
        for following in rest:
            yield "".join(line)
            line = [following]


async def _rejection_message(response: httpx.Response, message: str) -> str:
    try:
        content = await response.aread()
    except Exception as cause:
        _raise_request_failure(_ErrorBodyReadFailure(message, response.status_code), cause)
    try:
        error = json.loads(content, parse_constant=_reject_json_constant).get("error")
        if isinstance(error, dict):
            message += f": {_error_message(error)}"
    except (ValueError, AttributeError, KeyError, TypeError, RecursionError):
        pass
    return message


async def _raise_rejection(response: httpx.Response, *, encoded: bool) -> Never:
    message = f"Service request failed (HTTP {response.status_code})"
    if not encoded:
        message = await _rejection_message(response, message)
    error = ServiceError(message, response.status_code)
    # Only the response hook knows that the backend actually rejected this lookup.
    if response.status_code == 404 and response.request.extensions.get(_UPLOAD_SCHEMA):
        raise ServiceError(f"Unknown model or model schema unavailable: {error}", 404) from error
    raise error


@asynccontextmanager
async def _close_on_failure(response: httpx.Response) -> AsyncIterator[None]:
    try:
        yield
    except (Exception, asyncio.CancelledError) as failure:
        # HTTPX closes after a failed hook and on stream exit. Close here first
        # so its idempotent cleanup cannot replace the original failure.
        with preserve_failure(failure):
            await response.aclose()
        raise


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
        headers = {"Accept-Encoding": "identity"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        self._uses_default_transport = transport is None
        network = {}
        if transport is None and _is_loopback(address.host):
            # HTTPX reads the OS proxy without its exceptions. trust_env also covers
            # SSL_CERT_FILE and SSL_CERT_DIR, so read those here.
            network = {"trust_env": False, "verify": httpx.create_ssl_context()}
        self._http = httpx.AsyncClient(
            base_url=address,
            headers=headers,
            timeout=httpx.Timeout(None, connect=5),
            transport=transport,
            event_hooks={"response": [self._check]},
            **network,
        )

    async def __aenter__(self) -> "Client":
        await self._http.__aenter__()
        return self

    async def __aexit__(self, exc_type=None, exc_value=None, traceback=None) -> None:
        with preserve_failure(exc_value):
            await self._http.__aexit__(exc_type, exc_value, traceback)

    @staticmethod
    async def _check(response: httpx.Response) -> None:
        # HTTPX calls the hook before reading the body or interpreting a redirect Location.
        async with _close_on_failure(response):
            encoded = any(
                value.lower() not in ("", "identity")
                for value in response.headers.get_list("content-encoding", split_commas=True)
            )
            if not response.is_success:
                await _raise_rejection(response, encoded=encoded)
            if encoded:
                error_type = (
                    _UnexpectedEventStream
                    if response.request.headers.get("accept") == _EVENT_STREAM
                    else ServiceResponseError
                )
                raise error_type("The backend returned an encoded response", response.status_code)

    @asynccontextmanager
    async def _stream(
        self, method: str, url: str | httpx.URL, **kwargs
    ) -> AsyncIterator[httpx.Response]:
        status_code = None
        try:
            async with (
                self._http.stream(method, url, **kwargs) as response,
                _close_on_failure(response),
            ):
                status_code = response.status_code
                yield response
        except httpx.UnsupportedProtocol:
            raise
        except httpx.RequestError as error:
            if isinstance(error, httpx.DecodingError) and status_code is not None:
                raise _ResponseDecodingError(str(error), status_code) from error
            request_not_sent = (
                status_code is None
                and self._uses_default_transport
                and isinstance(error, (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout))
            )
            _raise_request_failure(
                ServiceConnectionError(str(error), request_not_sent=request_not_sent), error
            )

    async def _json(
        self,
        method: str,
        path: str,
        *,
        require_job_id: bool = False,
        allow_no_content: bool = False,
        **kwargs,
    ) -> JSONObject:
        async with self._stream(method, path, **kwargs) as response:
            # HTTPX may fail while closing the stream before aread() returns.
            content = await response.aread()
            status = response.status_code
            if status == 204:
                if allow_no_content:
                    return {}
                raise ServiceResponseError("The backend returned no JSON body", status)
            result = _response_object(content, "Service response", status)
            if require_job_id:
                job_id = result.get("id")
                if not isinstance(job_id, str) or not job_id.strip() or job_id in {".", ".."}:
                    raise ServiceResponseError("The backend did not return a job ID", status)
            return result

    async def _upload(self, path: str, file: Path) -> JSONObject:
        file = Path(file).expanduser()
        with TransferResource(file.open("rb")) as source:
            return await self._upload_file(path, file.name, source)

    async def _upload_file(
        self, path: str, filename: str, source: BinaryIO | JobInput
    ) -> JSONObject:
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
        schema = await self._schema(provider, model, for_upload=True)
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
            "POST",
            f"{_provider_path(provider)}/jobs",
            json=_job_payload(job, client_metadata),
            require_job_id=True,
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
        async with self._stream(
            "GET", f"{_job_path(job_id)}/events", headers={"Accept": _EVENT_STREAM}
        ) as response:
            if response.headers.get("content-type", "").split(";", 1)[0] != _EVENT_STREAM:
                raise _UnexpectedEventStream(
                    "The backend did not return an event stream", response.status_code
                )
            data = []
            async for line in _sse_lines(response.aiter_text()):
                if not line:
                    if data:
                        yield _response_object("\n".join(data), "SSE data", response.status_code)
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
        async with ClosingIterator(self._download(path)) as chunks:
            async for chunk in chunks:
                yield chunk

    async def _download(self, path: str) -> AsyncGenerator[bytes, None]:
        url = self._http.base_url.join(path)
        base = self._http.base_url
        if (url.scheme, url.netloc) != (base.scheme, base.netloc) or url.userinfo:
            raise ValueError("The backend returned an artifact URL on another origin")
        async with self._stream("GET", url) as response:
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
        return await self._json("DELETE", _job_path(job_id), allow_no_content=True)

    async def list_providers(self) -> JSONObject:
        return await self._json("GET", "api/providers")

    async def list_models(self, provider: str) -> JSONObject:
        return await self._json("GET", f"{_provider_path(provider)}/models")

    async def get_schema(self, provider: str, model: str) -> JSONObject:
        return await self._schema(provider, model, for_upload=False)

    async def _schema(self, provider: str, model: str, *, for_upload: bool) -> JSONObject:
        return await self._json(
            "GET",
            f"{_provider_path(provider)}/schema",
            params={"model": model},
            extensions={_UPLOAD_SCHEMA: True} if for_upload else None,
        )

    async def fal_upload(self, file: Path) -> JSONObject:
        return await self._upload("api/providers/fal/uploads", file)

    async def topaz_estimate(self, job: JSONObject) -> JSONObject:
        return await self._json("POST", "api/providers/topaz/jobs/estimate", json=job)

    async def topaz_credits(self) -> JSONObject:
        return await self._json("GET", "api/providers/topaz/credits")
