"""Local REST service for provider discovery, validation and files."""

import logging
import stat
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

import httpx
from digestore import NotFoundError, Store
from fastapi import Body, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StrictStr, field_validator
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Receive, Scope, Send

from gevanni.core import (
    APIError,
    GevanniError,
    JobValidationError,
    Model,
    Provider,
    ProviderRegistry,
    TransportError,
    default_registry,
    input_mime,
    provider_credentials,
    redact,
)
from gevanni.server.artifacts import export_artifacts, extension, file_work, thumbnail_path
from gevanni.server.failures import RecordWriteError, error_payload
from gevanni.server.jobs import JobService, JobServiceError
from gevanni.server.paths import resolve_path, resolve_store_dir
from gevanni.server.provider_operations import estimate_job, upload_file
from gevanni.server.responses import ArtifactResponse
from gevanni.server.session import Session
from gevanni.server.store import JobStore
from gevanni.server.validation import validate_job

WEBUI_DIR = Path(__file__).resolve().with_name("webui")


class _SettingsUpdate(BaseModel):
    language: Annotated[StrictStr, Field(min_length=1)] | None = None
    store_dir: StrictStr | None = None

    @field_validator("store_dir")
    @classmethod
    def absolute_store_path(cls, value):
        if value is None:
            return None
        if not Path(value).is_absolute():
            raise ValueError("Store directory must be an absolute path")
        return str(resolve_store_dir(value))


def json_response(app: FastAPI, payload: Any, *, status_code: int = 200) -> JSONResponse:
    """Redact JSON values and keys without damaging JSON escaping or copying raw input errors."""
    secrets = set().union(*(p.known_secrets() for p in app.state.providers.values()))
    for session in getattr(app.state, "sessions", {}).values():
        secrets.update(session.secrets)

    def clean(value: Any) -> Any:
        if isinstance(value, str):
            return redact(value, secrets)
        if isinstance(value, dict):
            return {clean(key): clean(item) for key, item in value.items()}
        if isinstance(value, list | tuple):
            return [clean(item) for item in value]
        return value

    return JSONResponse(clean(payload), status_code=status_code)


def _parameter_schema(model: type[Model]) -> dict[str, Any]:
    """The model's parameter schema, with the field it declares as its seed marked `ui.seed`.

    The mark only tells the WebUI which field is the seed: validation and the values sent stay
    as the model defines them.
    """
    schema = model.model_json_schema()
    if model.seed_field is not None:
        field = schema["properties"][model.seed_field]
        field["ui"] = {**field.get("ui", {}), "seed": True}
    return schema


class _OriginMiddleware:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] == "http" and scope["method"] not in {"GET", "HEAD", "OPTIONS"}:
            request = Request(scope)
            origin = request.headers.get("origin")
            target_origin = f"{request.url.scheme}://{request.headers.get('host', '')}"
            if origin is not None and origin != target_origin:
                response = json_response(
                    request.app,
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


def _save_upload(store: Store, upload: UploadFile) -> dict[str, Any]:
    result = store.put(upload.file)
    return {
        "input": {
            "digest": f"sha256:{result.sha256}",
            "filename": upload.filename or "file",
            "mime_type": upload.content_type or "application/octet-stream",
        },
        "size_bytes": result.size,
    }


def create_app(
    root: Path,
    *,
    registry: ProviderRegistry | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    max_concurrency: int = 8,
    store_dir: Path | None = None,
) -> FastAPI:
    """Construct the app; its lifespan owns one lazy Session per registered provider."""
    if type(max_concurrency) is not int or max_concurrency < 1:
        raise ValueError("max_concurrency must be a positive integer")
    registry = registry if registry is not None else default_registry()
    providers = {provider.name: provider for provider in registry.all()}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.root.mkdir(parents=True, exist_ok=True)
        app.state.record_store = JobStore(app.state.root)
        saved = app.state.record_store.read_settings()["store_dir"]
        if store_dir is not None:
            active, source = resolve_store_dir(store_dir), "option"
        elif saved is not None:
            active, source = resolve_store_dir(saved), "settings"
        else:
            active, source = app.state.root / "store", "default"
        app.state.store_dir = {"active": str(active), "source": source}
        app.state.input_store = Store(active)
        async with AsyncExitStack() as stack:
            app.state.sessions = {
                name: await stack.enter_async_context(
                    Session(provider, transport=transport, store=app.state.input_store)
                )
                for name, provider in providers.items()
            }
            app.state.jobs = JobService(
                app.state.root,
                app.state.sessions,
                max_concurrency=max_concurrency,
                input_store=app.state.input_store,
                record_store=app.state.record_store,
            )
            app.state.jobs.start()
            try:
                yield
            finally:
                await app.state.jobs.close()

    app = FastAPI(title="gevanni", lifespan=lifespan)
    app.state.root = Path(root).resolve()
    app.state.max_concurrency = max_concurrency
    app.state.providers = providers
    app.add_middleware(_OriginMiddleware)

    def get_provider(name: str) -> type[Provider]:
        try:
            return providers[name]
        except KeyError:
            raise HTTPException(404, "Provider not found") from None

    @app.exception_handler(JobValidationError)
    async def job_error(request: Request, error: JobValidationError):
        return json_response(
            app,
            {
                "error": {
                    "type": "job_validation",
                    "issues": [
                        {"location": issue.location, "message": issue.message}
                        for issue in error.issues
                    ],
                }
            },
            status_code=422,
        )

    @app.exception_handler(RequestValidationError)
    async def request_error(request: Request, error: RequestValidationError):
        return json_response(
            app,
            {
                "error": {
                    "type": "request_validation",
                    "issues": [
                        {"location": item["loc"], "message": item["msg"]} for item in error.errors()
                    ],
                }
            },
            status_code=422,
        )

    @app.exception_handler(GevanniError)
    async def provider_error(request: Request, error: GevanniError):
        return json_response(
            app,
            {"error": error_payload(error)},
            status_code=502 if isinstance(error, APIError | TransportError) else 500,
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, error: StarletteHTTPException):
        return json_response(
            app,
            {"error": {"type": "http_error", "message": error.detail}},
            status_code=error.status_code,
        )

    @app.exception_handler(JobServiceError)
    async def job_service_error(request: Request, error: JobServiceError):
        return json_response(
            app,
            {"error": {"type": "http_error", "message": str(error)}},
            status_code={"not_found": 404, "conflict": 409}[error.kind],
        )

    @app.exception_handler(RecordWriteError)
    async def record_error(request: Request, error: RecordWriteError):
        return json_response(
            app, {"error": {"type": "record_error", "message": str(error)}}, status_code=500
        )

    @app.exception_handler(Exception)
    async def internal_error(request: Request, error: Exception):
        return json_response(
            app,
            {"error": {"type": "internal_error", "message": "Local operation failed"}},
            status_code=500,
        )

    def settings_response(values):
        return json_response(
            app,
            {
                "language": values["language"],
                "store_dir": {"saved": values["store_dir"], **app.state.store_dir},
            },
        )

    @app.get("/api/settings")
    async def get_settings():
        values = await run_in_threadpool(app.state.record_store.read_settings)
        return settings_response(values)

    @app.put("/api/settings")
    async def put_settings(payload: _SettingsUpdate):
        values = await run_in_threadpool(
            app.state.record_store.save_settings, payload.model_dump(exclude_unset=True)
        )
        return settings_response(values)

    @app.get("/api/providers")
    async def list_providers():
        credentials = await run_in_threadpool(provider_credentials, registry)
        return json_response(
            app,
            {
                "providers": list(providers),
                "credentials": {
                    name: {"configured": configured} for name, configured in credentials.items()
                },
            },
        )

    @app.get("/api/providers/{provider}/models")
    async def list_models(provider: str):
        return json_response(app, {"models": list(get_provider(provider).models)})

    @app.get("/api/providers/{provider}/schema")
    async def model_schema(provider: str, model: str):
        provider_type = get_provider(provider)
        if model not in provider_type.models:
            raise HTTPException(404, "Model not found")
        return json_response(app, _parameter_schema(provider_type.model_for(model)))

    @app.post("/api/providers/{provider}/jobs/validate")
    async def validate(provider: str, payload: Annotated[dict[str, Any], Body()]):
        job = validate_job(
            get_provider(provider), payload, root=app.state.root, store=app.state.input_store
        )
        return json_response(app, {"status": "valid", "app_id": job.app_id})

    @app.post("/api/uploads", status_code=201)
    async def upload(file: Annotated[UploadFile, File()]):
        try:
            payload = await run_in_threadpool(_save_upload, app.state.input_store, file)
        finally:
            await file.close()
        return json_response(app, payload, status_code=201)

    @app.post("/api/providers/fal/uploads", status_code=201)
    async def fal_upload(file: Annotated[UploadFile, File()]):
        try:
            payload = await upload_file(app.state.sessions[get_provider("fal").name], file)
        finally:
            await file.close()
        return json_response(app, payload, status_code=201)

    @app.post("/api/providers/topaz/jobs/estimate")
    async def topaz_estimate(payload: Annotated[dict[str, Any], Body()]):
        result = await estimate_job(
            app.state.sessions[get_provider("topaz").name],
            payload,
            root=app.state.root,
            store=app.state.input_store,
        )
        return json_response(app, result)

    @app.get("/api/providers/topaz/credits")
    async def topaz_credits():
        return json_response(app, await app.state.sessions[get_provider("topaz").name].credits())

    @app.post("/api/providers/{provider}/jobs", status_code=202)
    async def submit(provider: str, payload: Annotated[dict[str, Any], Body()]):
        provider_type = get_provider(provider)
        job = validate_job(provider_type, payload, root=app.state.root, store=app.state.input_store)
        return json_response(app, app.state.jobs.submit(provider_type, job), status_code=202)

    @app.get("/api/jobs")
    async def job_history(provider: str | None = None, model: str | None = None):
        return json_response(app, {"jobs": app.state.jobs.history(provider=provider, model=model)})

    @app.delete("/api/jobs/{identifier}", status_code=204)
    async def delete_job(identifier: str):
        await app.state.jobs.delete(identifier)
        return Response(status_code=204)

    @app.get("/api/jobs/{identifier}")
    async def job_status(identifier: str):
        return json_response(app, app.state.jobs.snapshot(identifier))

    @app.post("/api/jobs/{identifier}/cancel")
    async def cancel_job(identifier: str):
        return json_response(app, await app.state.jobs.cancel(identifier))

    @app.post("/api/jobs/{identifier}/fetch")
    async def fetch_job(identifier: str):
        return json_response(app, await app.state.jobs.fetch(identifier))

    @app.post("/api/jobs/{identifier}/retry", status_code=202)
    async def retry_job(identifier: str):
        return json_response(app, await app.state.jobs.retry(identifier), status_code=202)

    @app.post("/api/jobs/{identifier}/export")
    async def export_job(
        identifier: str, directory: Annotated[str, Body(embed=True, min_length=1)]
    ):
        record = app.state.jobs.snapshot(identifier)
        try:
            files = await file_work(
                export_artifacts, app.state.input_store, app.state.root, record, directory
            )
        except ValueError:
            raise HTTPException(
                403, "Export directory must stay within the service root and must not use symlinks"
            ) from None
        except FileExistsError:
            raise HTTPException(409, "Export destination already exists") from None
        except NotFoundError:
            raise HTTPException(404, "Artifact bytes not found") from None
        except OSError:
            raise HTTPException(500, "Artifact export failed") from None
        return json_response(app, {"id": identifier, "files": files})

    @app.get("/api/jobs/{identifier}/tasks/{task_number}/artifacts/{number}")
    async def artifact(identifier: str, task_number: int, number: int):
        value = app.state.jobs.artifact(identifier, task_number, number)
        if not app.state.input_store.exists(value["digest"].removeprefix("sha256:")):
            raise HTTPException(404, "Artifact bytes not found")
        return ArtifactResponse(
            app.state.input_store,
            value,
            filename=f"{identifier}-{task_number}-{number}{extension(value)}",
        )

    @app.get("/api/jobs/{identifier}/tasks/{task_number}/artifacts/{number}/thumbnail")
    async def artifact_thumbnail(identifier: str, task_number: int, number: int):
        value = app.state.jobs.artifact(identifier, task_number, number)
        try:
            path = await run_in_threadpool(
                thumbnail_path, app.state.input_store, app.state.root, value
            )
        except (NotFoundError, OSError, ValueError):
            raise HTTPException(404, "Artifact thumbnail not available") from None
        return FileResponse(
            path,
            media_type="image/jpeg",
            headers={"Cache-Control": "public, max-age=31536000, immutable"},
        )

    @app.get("/api/files/{path:path}")
    async def download(path: str):
        try:
            target = resolve_path(app.state.root, path)
        except ValueError:
            raise HTTPException(403, "File must stay within the service root") from None
        if not target.is_file():
            raise HTTPException(404, "File not found")
        mime = input_mime(target) or "application/octet-stream"
        return FileResponse(target, media_type=mime)

    if (WEBUI_DIR / "index.html").is_file():
        webui_files = StaticFiles(directory=WEBUI_DIR, html=True)

        @app.get("/models", include_in_schema=False)
        @app.get("/settings", include_in_schema=False)
        @app.get("/models/{path:path}", include_in_schema=False)
        @app.get("/jobs/{path:path}", include_in_schema=False)
        async def webui_index(request: Request):
            path = webui_files.get_path(request.scope)
            _, file_stat = await run_in_threadpool(webui_files.lookup_path, path)
            if file_stat is not None and stat.S_ISREG(file_stat.st_mode):
                return await webui_files.get_response(path, request.scope)
            return FileResponse(WEBUI_DIR / "index.html")

        app.mount("/", webui_files, name="webui")
    else:
        logging.getLogger(__name__).warning("Built WebUI is missing; serving the REST API only.")

    return app
