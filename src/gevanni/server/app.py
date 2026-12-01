"""Local REST service for provider discovery, validation and files."""

import logging
import mimetypes
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

import httpx
from digestore import Store
from fastapi import Body, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from gevanni.core import APIError, GevanniError, JobValidationError, TransportError
from gevanni.core.auth import redact
from gevanni.core.providers import ProviderRegistry, default_registry
from gevanni.core.providers.base import Provider
from gevanni.server import Session
from gevanni.server.jobs import JobService, error_payload
from gevanni.server.provider_operations import account_credits, estimate_job, upload_file
from gevanni.server.validation import resolve_path, validate_job

WEBUI_DIR = Path(__file__).resolve().with_name("webui")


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
    providers = {provider.name: provider for provider in (registry or default_registry()).all()}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.root.mkdir(parents=True, exist_ok=True)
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
            )
            app.state.jobs.start()
            try:
                yield
            finally:
                await app.state.jobs.close()

    app = FastAPI(title="gevanni", lifespan=lifespan)
    app.state.root = Path(root).resolve()
    app.state.input_store = Store(
        Path(store_dir).resolve() if store_dir is not None else app.state.root / "store"
    )
    app.state.max_concurrency = max_concurrency
    app.state.providers = providers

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

    @app.exception_handler(Exception)
    async def internal_error(request: Request, error: Exception):
        return json_response(
            app,
            {"error": {"type": "internal_error", "message": "Local operation failed"}},
            status_code=500,
        )

    @app.get("/api/providers")
    async def list_providers():
        return json_response(app, {"providers": list(providers)})

    @app.get("/api/providers/{provider}/models")
    async def list_models(provider: str):
        return json_response(app, {"models": list(get_provider(provider).models)})

    @app.get("/api/providers/{provider}/schema")
    async def model_schema(provider: str, model: str):
        provider_type = get_provider(provider)
        if model not in provider_type.models:
            raise HTTPException(404, "Model not found")
        return json_response(app, provider_type.model_for(model).model_json_schema())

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
            payload = await upload_file(get_provider("fal"), file, transport=transport)
        finally:
            await file.close()
        return json_response(app, payload, status_code=201)

    @app.post("/api/providers/topaz/jobs/estimate")
    async def topaz_estimate(payload: Annotated[dict[str, Any], Body()]):
        result = await estimate_job(
            get_provider("topaz"),
            payload,
            root=app.state.root,
            store=app.state.input_store,
            transport=transport,
        )
        return json_response(app, result)

    @app.get("/api/providers/topaz/credits")
    async def topaz_credits():
        return json_response(app, await account_credits(get_provider("topaz"), transport=transport))

    @app.post("/api/providers/{provider}/jobs", status_code=202)
    async def submit(provider: str, payload: Annotated[dict[str, Any], Body()]):
        provider_type = get_provider(provider)
        job = validate_job(provider_type, payload, root=app.state.root, store=app.state.input_store)
        return json_response(app, app.state.jobs.submit(provider_type, job), status_code=202)

    @app.get("/api/jobs")
    async def job_history():
        return json_response(app, {"jobs": app.state.jobs.history()})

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

    @app.get("/api/files/{path:path}")
    async def download(path: str):
        try:
            target = resolve_path(app.state.root, path)
        except ValueError:
            raise HTTPException(403, "File must stay within the service root") from None
        if not target.is_file():
            raise HTTPException(404, "File not found")
        mime = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        return FileResponse(target, media_type=mime)

    if (WEBUI_DIR / "index.html").is_file():
        app.mount("/", StaticFiles(directory=WEBUI_DIR, html=True), name="webui")
    else:
        logging.getLogger(__name__).warning("Built WebUI is missing; serving the REST API only.")

    return app
