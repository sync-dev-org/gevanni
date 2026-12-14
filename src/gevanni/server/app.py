"""One REST and SSE implementation for both embedded and standard servers."""

import asyncio
import re
from collections.abc import Callable, Mapping
from contextlib import nullcontext
from dataclasses import asdict
from inspect import isawaitable
from typing import Annotated, Any
from urllib.parse import quote, urlsplit

from fastapi import Body, FastAPI, File, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse, StreamingResponse

from gevanni.core import (
    GevanniError,
    InteractionReference,
    InteractionReferenceRequiredError,
    JobValidationError,
    OperationNotSupportedError,
    Provider,
    redact_value,
    validation_error,
)
from gevanni.server.contracts import AttemptIdentity, RecoveryOrigin
from gevanni.server.failures import ProviderConfigurationError, ResultDeliveryError, error_payload
from gevanni.server.jobs import JobService
from gevanni.server.provider_operations import estimate_job, upload_file
from gevanni.server.responses import (
    ACTIVE_JOBS,
    ArtifactResponse,
    artifact_payload,
    job_payload,
    status_url,
)
from gevanni.server.rest import (
    ARTIFACT_PREFIX,
    Authenticator,
    AuthorizationTarget,
    Authorizer,
    RestInputs,
    RestOperations,
    artifact_filename,
    job_input_fields,
)

_FAL_MODEL = re.compile(r"[a-zA-Z0-9_-]+(?:/[a-zA-Z0-9_.-]+)+")
_UPLOAD_CHUNK = 64 * 1024
_NO_JOB = "The job is not on this server."
_RECOVERY_GUIDANCE = (
    "Use a saved artifact URL within 24 hours of writing. To recover a generation accepted "
    "by a provider, use POST /api/providers/{provider}/recover with the provider name and "
    "the typed reference containing request_id."
)


class _Reference(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    request_id: str = Field(min_length=1)
    model: str | None = None
    status_url: str | None = None
    cancel_url: str | None = None
    can_fetch: bool = True
    can_cancel: bool = True
    external_destination: str | None = None
    deployment_id: str | None = None

    def identification(self) -> InteractionReference:
        return InteractionReference(**self.model_dump())

    def configured_target(self, provider: str) -> InteractionReference:
        if self.request_id in {".", ".."} or any(
            character.isspace() or ord(character) < 32 for character in self.request_id
        ):
            raise _InvalidReference("Supply the request_id issued by the provider.")
        if provider == "fal" and (
            not self.model
            or not _FAL_MODEL.fullmatch(self.model)
            or any(part in {".", ".."} for part in self.model.split("/"))
        ):
            raise _InvalidReference("Add the fal model to the typed reference.")
        if provider == "litellm" and not (self.deployment_id or self.model):
            raise _InvalidReference(
                "Add the litellm deployment_id or model to the typed reference."
            )
        if provider == "topaz" and not self.model:
            raise _InvalidReference("Add the Topaz model to the typed reference.")
        fields = self.model_dump(exclude={"status_url", "cancel_url"})
        if provider == "topaz" and self.external_destination:
            try:
                destination = urlsplit(self.external_destination)
            except ValueError:
                raise _InvalidReference(
                    "Supply the external destination URL without credentials."
                ) from None
            fields["external_destination"] = destination._replace(
                netloc=destination.netloc.rpartition("@")[2], query="", fragment=""
            ).geturl()
        return InteractionReference(**fields)


class _InvalidReference(ValueError):
    pass


class _Origin(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    job_id: str = Field(min_length=1)
    task_number: int = Field(ge=1)
    attempt_id: str = Field(min_length=1)
    record: dict[str, Any] | None = None
    client_metadata: dict[str, Any] | None = None


class _CancelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reference: _Reference


class _RecoverRequest(_CancelRequest):
    origin: _Origin | None = None


def _origin(value: str) -> tuple[str, str, int] | None:
    try:
        parsed = urlsplit(value)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.path
            or parsed.query
            or parsed.fragment
            or "?" in value
            or "#" in value
            or any(character.isspace() for character in value)
        ):
            return None
        default_port = 443 if parsed.scheme == "https" else 80
        return (
            parsed.scheme,
            parsed.hostname,
            parsed.port if parsed.port is not None else default_port,
        )
    except ValueError:
        return None


class _OriginMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] not in {"GET", "HEAD", "OPTIONS"}:
            request = Request(scope)
            origins = request.headers.getlist("origin")
            if origins:
                target = _origin(f"{scope['scheme']}://{request.headers.get('host', '')}")
                if target is None or len(origins) != 1 or _origin(origins[0]) != target:
                    response = JSONResponse(
                        {
                            "error": {
                                "type": "http_error",
                                "message": "Origin must match the request origin",
                            }
                        },
                        status_code=403,
                    )
                    await response(scope, receive, send)
                    return
        await self.app(scope, receive, send)


def _input_ids(payload):
    def visit(value):
        if isinstance(value, Mapping):
            if isinstance(value.get("cache_id"), str):
                yield value["cache_id"]
            for item in value.values():
                yield from visit(item)
        elif isinstance(value, list):
            for item in value:
                yield from visit(item)

    yield from visit(job_input_fields(payload))


async def _upload_chunks(file: UploadFile):
    while data := await file.read(_UPLOAD_CHUNK):
        yield data


def create_app(
    *,
    job_service: JobService,
    operations: RestOperations,
    authenticate: Authenticator,
    authorize: Authorizer,
    check_inputs: Callable[[type[Provider], dict[str, Any]], None] | None = None,
) -> FastAPI:
    """Create the common HTTP application around the supplied policies and operations."""
    app = FastAPI(title="gevanni")
    app.add_middleware(_OriginMiddleware)

    def payload_json(payload: Any, *, status_code: int = 200, headers=None) -> JSONResponse:
        secrets = set().union(
            *(provider.known_secrets() for provider in job_service.registry.all())
        )
        return JSONResponse(redact_value(payload, secrets), status_code, headers=headers)

    def failure(details: dict, status_code: int, *, headers=None) -> JSONResponse:
        return payload_json({"error": details}, status_code=status_code, headers=headers)

    def get_provider(name: str):
        for provider in job_service.registry.all():
            if provider.name == name:
                return provider
        raise HTTPException(404, "Provider not found")

    async def identify(request: Request) -> str:
        value = authenticate(request)
        principal = await value if isawaitable(value) else value
        if principal is None:
            raise HTTPException(
                401, "Authentication required", headers={"WWW-Authenticate": "Bearer"}
            )
        return principal

    class AuthenticatedRoute(APIRoute):
        def get_route_handler(self):
            handle = super().get_route_handler()

            async def authenticated(request: Request):
                # FastAPI reads JSON and multipart data inside its route handler.
                request.state.gevanni_principal = await identify(request)
                return await handle(request)

            return authenticated

    app.router.route_class = AuthenticatedRoute

    async def allow(principal: str, target: AuthorizationTarget) -> None:
        value = authorize(principal, target)
        allowed = await value if isawaitable(value) else value
        if not allowed:
            raise HTTPException(403, "Operation not permitted")

    async def before(request: Request, operation: str, **target) -> str:
        principal = request.state.gevanni_principal
        await allow(principal, AuthorizationTarget(operation, **target))
        return principal

    async def allow_inputs(principal: str, provider: str, payload: dict) -> None:
        for identifier in dict.fromkeys(_input_ids(payload)):
            await allow(
                principal, AuthorizationTarget("use_input", provider=provider, input_id=identifier)
            )

    async def job_provider(principal: str, provider: str, payload: dict):
        await allow_inputs(principal, provider, payload)
        selected = get_provider(provider)
        if check_inputs is not None:
            check_inputs(selected, payload)
        return selected

    @app.exception_handler(JobValidationError)
    async def job_error(request: Request, error: JobValidationError):
        return failure(error_payload(error), 422)

    @app.exception_handler(ValidationError)
    async def invalid_job(request: Request, error: ValidationError):
        return await job_error(request, validation_error(error))

    @app.exception_handler(RequestValidationError)
    async def request_error(request: Request, error: RequestValidationError):
        return failure(
            {
                "type": "request_validation",
                "issues": [
                    {"location": item["loc"], "message": item["msg"]} for item in error.errors()
                ],
            },
            422,
        )

    @app.exception_handler(_InvalidReference)
    async def reference_error(request: Request, error: _InvalidReference):
        return failure({"type": "interaction_reference", "message": str(error)}, 422)

    @app.exception_handler(GevanniError)
    async def provider_error(request: Request, error: GevanniError):
        if isinstance(error, OperationNotSupportedError):
            status = 409
        elif isinstance(error, InteractionReferenceRequiredError):
            status = 422
        else:
            status = 502
        return failure(error_payload(error), status)

    @app.exception_handler(ProviderConfigurationError)
    async def configuration_error(request: Request, error: ProviderConfigurationError):
        return failure(
            {"type": "configuration", "message": str(error), "reason": error.reason}, 503
        )

    @app.exception_handler(ResultDeliveryError)
    async def storage_error(request: Request, error: ResultDeliveryError):
        details = {"type": "storage", "message": str(error)}
        if error.reason is not None:
            details["reason"] = error.reason
        return failure(details, 507 if error.reason == "capacity_exceeded" else 500)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, error: HTTPException):
        return failure(
            {"type": "http_error", "message": error.detail},
            error.status_code,
            headers=error.headers,
        )

    @app.exception_handler(Exception)
    async def internal_error(request: Request, error: Exception):
        return failure({"type": "internal_error", "message": "Server operation failed"}, 500)

    @app.get("/api/providers")
    async def list_providers(request: Request):
        principal = await before(request, "list_providers")
        credentials = {}
        for provider in job_service.registry.all():
            credentials[provider.name] = {
                "configured": await job_service.credentials_configured(
                    provider.name, principal=principal
                )
            }
        return payload_json({"providers": list(credentials), "credentials": credentials})

    @app.get("/api/providers/{provider}/models")
    async def list_models(request: Request, provider: str):
        await before(request, "list_models", provider=provider)
        return payload_json({"models": list(get_provider(provider).models)})

    @app.get("/api/providers/{provider}/schema")
    async def model_schema(request: Request, provider: str, model: str):
        await before(request, "read_schema", provider=provider)
        provider_type = get_provider(provider)
        if model not in provider_type.models:
            raise HTTPException(404, "Model not found")
        return payload_json(provider_type.model_for(model).parameter_schema())

    @app.post("/api/providers/{provider}/jobs/validate")
    async def validate(request: Request, provider: str, payload: Annotated[dict[str, Any], Body()]):
        principal = await before(request, "validate_job", provider=provider)
        await job_provider(principal, provider, payload)
        with operations.prepare_inputs(payload, principal=principal) as inputs:
            job_service.validate_job(
                provider,
                inputs.payload,
                base_dir=inputs.base_dir,
                input_resolver=inputs.input_resolver,
            )
        return payload_json({"status": "valid", "app_id": payload["app_id"]})

    @app.post("/api/uploads", status_code=201)
    async def upload(request: Request, file: Annotated[UploadFile, File()]):
        principal = await before(request, "upload_input")
        result = await operations.upload_input(
            _upload_chunks(file),
            filename=file.filename or "file",
            mime_type=file.content_type or "application/octet-stream",
            principal=principal,
        )
        return payload_json(result, status_code=201)

    @app.post("/api/providers/fal/uploads", status_code=201)
    async def fal_upload(request: Request, file: Annotated[UploadFile, File()]):
        principal = await before(request, "fal_upload", provider="fal")
        get_provider("fal")
        async with await job_service.provider_session("fal", principal=principal) as session:
            result = await upload_file(session, file)
        return payload_json(result, status_code=201)

    @app.post("/api/providers/topaz/jobs/estimate")
    async def topaz_estimate(request: Request, payload: Annotated[dict[str, Any], Body()]):
        principal = await before(request, "topaz_estimate", provider="topaz")
        provider = await job_provider(principal, "topaz", payload)
        with operations.prepare_inputs(payload, principal=principal) as inputs:
            result = await estimate_job(job_service, provider, inputs, principal=principal)
        return payload_json(result)

    @app.get("/api/providers/topaz/credits")
    async def topaz_credits(request: Request):
        principal = await before(request, "topaz_credits", provider="topaz")
        get_provider("topaz")
        async with await job_service.provider_session("topaz", principal=principal) as session:
            result = await session.credits()
        return payload_json(result)

    @app.post("/api/providers/{provider}/jobs", status_code=202)
    async def submit(request: Request, provider: str, payload: Annotated[dict[str, Any], Body()]):
        principal = await before(request, "submit_job", provider=provider)
        await job_provider(principal, provider, payload)
        snapshot = await operations.submit_job(provider, payload, principal=principal)
        url = status_url(snapshot.job_id)
        return payload_json(
            {"id": snapshot.job_id, "status_url": url}, status_code=202, headers={"Location": url}
        )

    def missing_job() -> HTTPException:
        return HTTPException(404, f"{_NO_JOB} {_RECOVERY_GUIDANCE}")

    async def state(identifier: str, principal: str):
        try:
            return await operations.get_job(identifier, principal=principal)
        except KeyError:
            raise missing_job() from None

    @app.get("/api/jobs/{identifier}")
    async def job_status(request: Request, identifier: str):
        principal = await before(request, "get_job", job_id=identifier)
        return payload_json(job_payload(await state(identifier, principal)))

    @app.get("/api/jobs/{identifier}/events")
    async def job_events(request: Request, identifier: str):
        principal = await before(request, "watch_job", job_id=identifier)
        initial = await state(identifier, principal)

        async def events():
            snapshot = initial
            previous = None
            while True:
                data = payload_json(job_payload(snapshot)).body
                if data != previous:
                    yield b"data: " + data + b"\n\n"
                    previous = data
                if snapshot.status not in ACTIVE_JOBS:
                    return
                await asyncio.sleep(0.05)
                try:
                    snapshot = await state(identifier, principal)
                except HTTPException as error:
                    if error.status_code == 404:
                        return
                    raise

        return StreamingResponse(
            events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"}
        )

    @app.post("/api/jobs/{identifier}/cancel")
    async def cancel_job(request: Request, identifier: str):
        principal = await before(request, "cancel_job", job_id=identifier)
        try:
            snapshot = await operations.cancel_job(identifier, principal=principal)
        except KeyError:
            raise missing_job() from None
        return payload_json(job_payload(snapshot))

    @app.delete("/api/jobs/{identifier}")
    async def delete_job(request: Request, identifier: str):
        principal = await before(request, "delete_job", job_id=identifier)
        try:
            deleted = await operations.delete_job(identifier, principal=principal)
        except KeyError:
            raise missing_job() from None
        return payload_json({"deleted": deleted})

    @app.post("/api/providers/{provider}/recover")
    async def recover(request: Request, provider: str, payload: _RecoverRequest):
        principal = await before(
            request, "recover", provider=provider, reference=payload.reference.identification()
        )
        get_provider(provider)
        reference = payload.reference.configured_target(provider)
        origin = payload.origin
        if origin is None:
            outcome = await job_service.recover_result(provider, reference, principal=principal)
        else:
            await allow(
                principal,
                AuthorizationTarget("recover_job", provider=provider, job_id=origin.job_id),
            )
            record = origin.record
            if record is not None:
                await allow_inputs(principal, provider, record)
            preparation = (
                operations.prepare_inputs(record, principal=principal)
                if record is not None
                else nullcontext(RestInputs({}))
            )
            with preparation as inputs:
                outcome = await job_service.recover_result(
                    provider,
                    reference,
                    principal=principal,
                    origin=RecoveryOrigin(
                        AttemptIdentity(origin.job_id, origin.task_number, origin.attempt_id),
                        inputs.payload if record is not None else None,
                        origin.client_metadata,
                    ),
                    input_resolver=inputs.input_resolver,
                )
        return payload_json(
            {
                "result": asdict(outcome.result),
                "artifacts": artifact_payload(outcome.acknowledgement),
            }
        )

    @app.post("/api/providers/{provider}/cancel")
    async def cancel_request(request: Request, provider: str, payload: _CancelRequest):
        principal = await before(
            request,
            "cancel_request",
            provider=provider,
            reference=payload.reference.identification(),
        )
        get_provider(provider)
        result = await job_service.cancel_request(
            provider, payload.reference.configured_target(provider), principal=principal
        )
        return payload_json({"result": asdict(result)})

    @app.get("/api/jobs/{identifier}/tasks/{task_number}/artifacts/{number}")
    async def job_artifact(request: Request, identifier: str, task_number: int, number: int):
        principal = await before(request, "download_job_artifact", job_id=identifier)
        snapshot = await state(identifier, principal)
        task = next((task for task in snapshot.tasks if task.number == task_number), None)
        artifacts = artifact_payload(task.acknowledgement) if task is not None else []
        artifact = next((value for value in artifacts if value["number"] == number), None)
        if artifact is None or (url := artifact["url"]) is None:
            raise HTTPException(404, "Artifact not found")
        await allow(
            principal, AuthorizationTarget("download_artifact", job_id=identifier, artifact_url=url)
        )
        filename = artifact_filename(
            f"{identifier}-{task_number}-{number}",
            artifact["mime_type"],
            artifact["extension_hint"],
        )
        return ArtifactResponse(
            lambda: operations.open_artifact(url, principal=principal), filename=filename
        )

    @app.api_route(f"{ARTIFACT_PREFIX}{{identifier}}", methods=["GET", "HEAD"])
    async def download(request: Request, identifier: str):
        url = f"{ARTIFACT_PREFIX}{quote(identifier, safe='')}"
        principal = await before(request, "download_artifact", artifact_url=url)
        return ArtifactResponse(lambda: operations.open_artifact(url, principal=principal))

    return app
