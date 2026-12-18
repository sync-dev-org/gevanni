"""Compose the standard one-process server with its expiring disk cache."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import ExitStack, asynccontextmanager, contextmanager, suppress
from dataclasses import replace
from pathlib import Path
from typing import Any

from gevanni.core import (
    InputFile,
    InteractionReference,
    JobValidationError,
    Provider,
    ValidationIssue,
    default_registry,
    input_mime,
    validation_error,
)
from gevanni.server.app import create_app
from gevanni.server.cache import CacheEntry, DiskCache
from gevanni.server.contracts import (
    AttemptEvent,
    ProviderConfigSource,
    ProviderResult,
    RecoveryOrigin,
    RecoveryResult,
)
from gevanni.server.jobs import JobService
from gevanni.server.provider_operations import estimate_job, upload_file
from gevanni.server.rest import (
    ARTIFACT_PREFIX,
    ArtifactFile,
    RestInputs,
    artifact_filename,
    job_input_fields,
    standard_authenticate,
    standard_authorize,
)
from gevanni.server.schema import Job

_DESCRIPTOR_FIELDS = ("digest", "filename", "mime_type")
_CACHE_DESCRIPTOR = {*_DESCRIPTOR_FIELDS, "cache_id"}


class _UploadedInput(dict[str, str]):
    """Keep the cache ID on this occurrence without including it in the replay JSON."""

    def __init__(self, value):
        super().__init__((key, value[key]) for key in _DESCRIPTOR_FIELDS)
        self.cache_id = value["cache_id"]


def _input_issue(location: tuple[str | int, ...], problem: str) -> ValidationIssue:
    name = "".join(
        f"[{part}]" if isinstance(part, int) else f".{part}" for part in location
    ).lstrip(".")
    if problem == "invalid_url":
        return ValidationIssue(
            location,
            f"{name} is not a valid public HTTP or HTTPS URL. Write a valid URL in {name}.",
        )
    return ValidationIssue(
        location,
        f"{name} is not an uploaded input or a URL accepted by this field. "
        "Use POST /api/uploads and put the returned input object here.",
    )


def _check_inputs(provider: type[Provider], payload: dict) -> None:
    """Check the original fields and each replacement, even if no task uses the original."""
    job = Job.from_mapping(payload, base_dir=Path.cwd())
    try:
        model = provider.model_for(job.app_id)
    except ValueError as error:
        raise validation_error(error) from None
    issues = [
        _input_issue(location, problem)
        for location, problem in model.input_reference_problems(job.parameters).items()
    ]
    if job.matrix_axes:
        for index, axis in enumerate(job.matrix_axes.axes):
            for row, values in enumerate(axis.replacement_groups):
                for column, name in enumerate(axis.parameter_fields):
                    value = values[column]
                    if value is None:
                        continue
                    path = ("values", row) if axis.field is not None else ("value_set", row, column)
                    for location, problem in model.input_reference_problems({name: value}).items():
                        written = ("matrix_axes", "axes", index, *path, *location[1:])
                        issues.append(_input_issue(written, problem))
    if issues:
        raise JobValidationError(tuple(issues))


class _StandardOperations:
    def __init__(self, root: Path, cache: DiskCache):
        self.root = root
        self.cache = cache
        self.service: JobService
        self._providers = default_registry().all()
        self._task_inputs: dict[tuple[str, int], ExitStack] = {}

    def attempt(self, event: AttemptEvent) -> None:
        if event.phase == "finished":
            identity = (event.identity.job_id, event.identity.task_number)
            if (stack := self._task_inputs.pop(identity, None)) is not None:
                stack.close()

    def prepare_inputs(self, payload, *, principal):
        return self._prepare_inputs(payload, {})

    @contextmanager
    def _prepare_inputs(self, payload, borrowed: dict[str, CacheEntry]):
        def make_portable(value):
            if isinstance(value, dict):
                if set(value) == _CACHE_DESCRIPTOR and all(
                    isinstance(item, str) for item in value.values()
                ):
                    return _UploadedInput(value)
                return {name: make_portable(item) for name, item in value.items()}
            if isinstance(value, list):
                return [make_portable(item) for item in value]
            return value

        with ExitStack() as leases:

            def resolve(descriptor):
                if not isinstance(descriptor, _UploadedInput):
                    raise ValueError(
                        "Upload the input and include its cache_id with the input descriptor"
                    )
                key = descriptor.cache_id
                entry = borrowed.get(key)
                if entry is None:
                    try:
                        entry = leases.enter_context(self.cache.open_input(key))
                    except FileNotFoundError:
                        raise ValueError(
                            "Upload the input again: its cache_id is missing or expired"
                        ) from None
                    borrowed[key] = entry
                identity = tuple(descriptor[field] for field in _DESCRIPTOR_FIELDS)
                if (entry.digest, entry.filename, entry.mime_type) != identity:
                    raise ValueError(
                        "Use the digest, filename and MIME returned with this cache_id"
                    )
                return InputFile(entry.path, entry.filename, entry.mime_type)

            portable = make_portable(job_input_fields(payload))
            yield RestInputs(payload | portable, resolve)

    async def upload_input(self, chunks, *, filename, mime_type, principal):
        filename = Path(filename.replace("\\", "/")).name or "file"
        if filename in {".", ".."}:
            filename = "file"
        if mime_type == "application/octet-stream":
            mime_type = input_mime(Path(filename)) or mime_type
        try:
            InputFile(self.root / filename, filename, mime_type)
        except ValueError as error:
            raise validation_error(error) from None
        entry = await self.cache.store_input(chunks, filename=filename, mime_type=mime_type)
        return {
            "input": {
                "cache_id": entry.key,
                "digest": entry.digest,
                "filename": entry.filename,
                "mime_type": entry.mime_type,
            },
            "size_bytes": entry.size,
        }

    async def submit_job(self, provider, payload, *, principal):
        borrowed = {}

        def hold_inputs(job_id, tasks):
            key_by_path = {entry.path: entry.key for entry in borrowed.values()}
            try:
                with ExitStack() as rollback:
                    pending = {}
                    for number, files in tasks.items():
                        keys = {key_by_path[file.path] for file in files}
                        if keys:
                            lease = rollback.enter_context(ExitStack())
                            for key in keys:
                                lease.enter_context(self.cache.open_input(key))
                            pending[job_id, number] = lease
                    self._task_inputs.update(
                        (identity, lease.pop_all()) for identity, lease in pending.items()
                    )
            except FileNotFoundError:
                raise validation_error(
                    ValueError("Upload the input again: its cache_id is missing or expired")
                ) from None

        with self._prepare_inputs(payload, borrowed) as inputs:
            return await self.service.submit(
                provider,
                inputs.payload,
                base_dir=inputs.base_dir,
                input_resolver=inputs.input_resolver,
                principal=principal,
                on_inputs_accepted=hold_inputs,
            )

    async def get_job(self, job_id, *, principal):
        return self.service.get_job(job_id)

    async def cancel_job(self, job_id, *, principal):
        return await self.service.cancel_job(job_id)

    async def delete_job(self, job_id, *, principal):
        self.service.get_job(job_id)
        return False

    @contextmanager
    def open_artifact(self, artifact_url, *, principal):
        if not artifact_url.startswith(ARTIFACT_PREFIX):
            raise FileNotFoundError(artifact_url)
        with self.cache.open_artifact(artifact_url.removeprefix(ARTIFACT_PREFIX)) as stored:
            yield ArtifactFile(
                stored.path,
                stored.mime_type,
                artifact_filename(stored.key, stored.mime_type, stored.extension_hint),
            )

    async def provider_credentials(self, *, principal: str) -> dict[str, bool]:
        return {
            provider.name: await self.service.credentials_configured(
                provider.name, principal=principal
            )
            for provider in self._providers
        }

    async def recover_result(
        self,
        provider: str,
        reference: InteractionReference,
        *,
        principal: str,
        origin: RecoveryOrigin | None,
    ) -> RecoveryResult:
        if origin is None or origin.record is None:
            return await self.service.recover_result(
                provider, reference, principal=principal, origin=origin
            )
        with self.prepare_inputs(origin.record, principal=principal) as inputs:
            return await self.service.recover_result(
                provider,
                reference,
                principal=principal,
                origin=replace(origin, record=inputs.payload),
                input_resolver=inputs.input_resolver,
            )

    async def cancel_request(
        self, provider: str, reference: InteractionReference, *, principal: str
    ) -> ProviderResult:
        return await self.service.cancel_request(provider, reference, principal=principal)

    async def fal_upload(
        self, chunks: AsyncIterator[bytes], *, filename: str, mime_type: str, principal: str
    ) -> dict[str, Any]:
        async with await self.service.provider_session("fal", principal=principal) as session:
            return await upload_file(session, chunks, filename=filename)

    async def topaz_estimate(self, payload: dict[str, Any], *, principal: str) -> dict[str, Any]:
        provider = next(item for item in self._providers if item.name == "topaz")
        with self.prepare_inputs(payload, principal=principal) as inputs:
            return await estimate_job(self.service, provider, inputs, principal=principal)

    async def topaz_credits(self, *, principal: str) -> dict[str, Any]:
        async with await self.service.provider_session("topaz", principal=principal) as session:
            return await session.credits()


def create_standard_app(
    root: Path,
    *,
    max_concurrency: int,
    cache_dir: Path | None,
    cache_max_bytes: int,
    provider_config: ProviderConfigSource | None,
):
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    location = Path(cache_dir).resolve() if cache_dir is not None else root / "cache"
    cache = DiskCache(
        location,
        max_bytes=cache_max_bytes,
        artifact_url=lambda key: f"{ARTIFACT_PREFIX}{key}",
    )
    operations = _StandardOperations(root, cache)
    service = operations.service = JobService(
        result_sink=cache,
        provider_config=provider_config,
        on_attempt=operations.attempt,
        max_concurrency=max_concurrency,
    )
    app = create_app(
        job_service=service,
        operations=operations,
        authenticate=standard_authenticate,
        authorize=standard_authorize,
        check_inputs=_check_inputs,
    )

    async def sweep_cache():
        while True:
            await asyncio.sleep(60)
            await asyncio.to_thread(cache.sweep)

    @asynccontextmanager
    async def lifespan(app):
        maintenance = asyncio.create_task(sweep_cache())
        try:
            yield
        finally:
            maintenance.cancel()
            with suppress(asyncio.CancelledError):
                await maintenance

    app.router.lifespan_context = lifespan
    return app
