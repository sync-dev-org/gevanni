"""Deliver one provider result while the job owns all artifact streams."""

from asyncio import CancelledError, create_task, shield, to_thread, wait
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, aclosing, suppress
from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from re import fullmatch

from gevanni.core import (
    Artifact,
    InputResolver,
    InteractionReference,
    Job,
    Model,
    Provider,
    Result,
    input_mime,
)
from gevanni.helper import build_result_record, embed_result_metadata
from gevanni.server.contracts import (
    AttemptIdentity,
    ProviderResult,
    ResultAcknowledgement,
    ResultArtifact,
    ResultArtifactInfo,
    ResultDelivery,
    ResultSink,
)
from gevanni.server.failures import CAPACITY_EXCEEDED_MESSAGE, ResultDeliveryError


def now() -> str:
    return datetime.now(UTC).isoformat()


def result_info(result: Result) -> ProviderResult:
    return ProviderResult(
        result.status,
        result.request_id,
        result.reference,
        result.provider_status,
        deepcopy(result.metadata),
        deepcopy(result.receipt),
    )


async def file_work(function, *args, **kwargs):
    """Wait for file access to stop before letting a cancelled caller release its inputs."""
    reader = create_task(to_thread(function, *args, **kwargs))
    try:
        return await shield(reader)
    except CancelledError:
        while not reader.done():
            with suppress(CancelledError):
                await wait({reader})
        if not reader.cancelled():
            reader.exception()
        raise


async def generation_record(
    job: Job, result: Result, *, provider: str, model: type[Model], input_files=None
) -> dict:
    try:
        return await file_work(
            build_result_record,
            job,
            result,
            provider=provider,
            model=model,
            input_files=input_files,
        )
    except Exception:
        raise ResultDeliveryError("Could not prepare the generation record") from None


def recovery_record(
    record: dict | None,
    result: Result,
    *,
    provider: type[Provider],
    reference: InteractionReference,
    input_resolver: InputResolver | None,
) -> tuple[dict | None, type[Model] | None]:
    if record is None or input_resolver is None:
        return None, None
    reported_model = result.reference.model if result.reference is not None else None
    app_id = reference.model or reported_model or record.get("app_id")
    parameters = record.get("parameters")
    inputs, results = record.get("input_files"), record.get("results")
    if not isinstance(app_id, str) or not app_id or not isinstance(parameters, dict):
        return None, None
    if not isinstance(inputs, list) or not all(_permanent_input(entry) for entry in inputs):
        return None, None
    if not isinstance(results, list) or len(results) != 1 or not isinstance(results[0], dict):
        return None, None
    prior = results[0]
    submitted_at = prior.get("submitted_at")
    if not isinstance(submitted_at, str) or not submitted_at:
        return None, None
    generator = record.get("generator", {})
    saved_reference = prior.get("reference")
    if saved_reference is None:
        saved_reference = {}
    if not isinstance(generator, dict) or not isinstance(saved_reference, dict):
        return None, None
    # A fetch can report a model different from the requested one. Keep both
    # constraints and compare generation IDs only, not HTTP IDs in metadata.
    if (
        reported_model not in (None, app_id)
        or record.get("app_id", app_id) != app_id
        or generator.get("provider", provider.name) != provider.name
        or generator.get("model") not in (None, app_id)
        or saved_reference.get("model") not in (None, app_id)
        or prior.get("request_id") not in (None, reference.request_id)
        or saved_reference.get("request_id") not in (None, reference.request_id)
    ):
        return None, None
    job = Job(app_id=app_id, parameters=parameters)
    try:
        validated_parameters = provider.validate(job, input_resolver=input_resolver)
    except Exception:
        # The result can still be received if the original inputs cannot be verified.
        return None, None
    identities = [entry["input"] for entry in inputs]
    if any(entry.written not in identities for entry in job.resolved_inputs or ()):
        return None, None
    model = type(validated_parameters)
    written = build_result_record(
        job,
        result,
        provider=provider.name,
        model=model,
        input_files=inputs,
        submitted_at=submitted_at,
    )
    return written, model


def _permanent_input(entry) -> bool:
    if not isinstance(entry, dict):
        return False
    identity = entry.get("input")
    digest = entry.get("sha256")
    return (
        set(entry) == {"input", "sha256"}
        and isinstance(identity, dict)
        and set(identity) == {"digest", "filename", "mime_type"}
        and isinstance(digest, str)
        and fullmatch(r"[0-9a-f]{64}", digest) is not None
        and identity["digest"] == f"sha256:{digest}"
        and all(isinstance(value, str) and value for value in identity.values())
    )


def _image(artifact: Artifact) -> bool:
    mime = artifact.mime_type
    if not mime and artifact.extension_hint:
        mime = input_mime(Path(f"artifact{artifact.extension_hint}"))
    return bool(mime and mime.lower().startswith("image/"))


class _ArtifactRead:
    def __init__(self, artifact: Artifact) -> None:
        self.artifact = artifact
        self.exhausted = False
        self.failure: Exception | None = None

    async def chunks(self) -> AsyncIterator[bytes]:
        try:
            async with self.artifact.open() as chunks:
                async for chunk in chunks:
                    yield chunk
        except Exception as error:
            self.failure = error
            raise
        self.exhausted = True


async def deliver(
    sink: ResultSink,
    result: Result,
    *,
    model: type[Model] | None,
    identity: AttemptIdentity | None = None,
    record: dict | None = None,
    client_metadata: dict | None = None,
) -> ResultAcknowledgement:
    artifacts = []
    warnings = []
    for artifact in result.artifacts:
        if record is not None and _image(artifact):
            async with artifact.open() as chunks:
                data = b"".join([chunk async for chunk in chunks])
            report = await to_thread(embed_result_metadata, data, record, model=model)
            warnings.extend(report.warnings)
            artifact = Artifact(artifact.mime_type, report.data, artifact.extension_hint)
        artifacts.append(_ArtifactRead(artifact))

    async with AsyncExitStack() as streams:
        outputs = []
        for number, read in enumerate(artifacts, 1):
            chunks = await streams.enter_async_context(aclosing(read.chunks()))
            outputs.append(
                ResultArtifact(
                    number, read.artifact.mime_type, read.artifact.extension_hint, chunks
                )
            )
        delivery = ResultDelivery(
            result=result_info(result),
            artifacts=tuple(outputs),
            identity=identity,
            record=deepcopy(record),
            client_metadata=deepcopy(client_metadata),
            warnings=tuple(warnings),
        )

        acknowledgement = None
        capacity_exceeded = False
        # The destination's exception may contain paths, inputs or credentials.
        try:
            acknowledgement = await sink(delivery)
        except ResultDeliveryError as error:
            capacity_exceeded = error.reason == "capacity_exceeded"
        except Exception:
            pass

        for read in artifacts:
            if read.failure is not None:
                raise read.failure
        if capacity_exceeded:
            raise ResultDeliveryError(CAPACITY_EXCEEDED_MESSAGE, reason="capacity_exceeded")
        if not isinstance(acknowledgement, ResultAcknowledgement) or not all(
            read.exhausted for read in artifacts
        ):
            raise ResultDeliveryError("The result destination did not confirm complete receipt")
        references = acknowledgement.artifact_refs
        if not isinstance(references, tuple) or (
            references
            and (
                len(references) != len(artifacts)
                or not all(
                    reference is None or isinstance(reference, str) for reference in references
                )
            )
        ):
            raise ResultDeliveryError("The result destination returned invalid artifact references")
        return replace(
            acknowledgement,
            artifacts=tuple(
                ResultArtifactInfo(output.number, output.mime_type, output.extension_hint)
                for output in outputs
            ),
            warnings=tuple(replace(warning, file_path=None) for warning in warnings),
        )
