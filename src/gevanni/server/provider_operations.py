"""Adapt standard server uploads and estimates to the core's provider operations."""

from collections.abc import AsyncIterator
from pathlib import Path
from tempfile import TemporaryDirectory

from starlette.concurrency import run_in_threadpool

from gevanni.core import Job as CoreJob
from gevanni.core import Session, parameter_secrets, validation_error
from gevanni.server.failures import ProviderConfigurationError
from gevanni.server.rest import RestInputs
from gevanni.server.schema import Job


async def upload_file(
    session: Session, chunks: AsyncIterator[bytes], *, filename: str
) -> dict[str, str]:
    """Keep uploaded bytes only for the duration of fal's CDN transfer."""
    filename = Path(filename.replace("\\", "/")).name
    if filename in {"", ".", ".."}:
        filename = "file"
    with TemporaryDirectory(prefix="gevanni-upload-") as directory:
        path = Path(directory) / filename
        with path.open("wb") as target:
            async for chunk in chunks:
                await run_in_threadpool(target.write, chunk)
        return {"url": await session.upload_file(path)}


def _estimate_parameters(provider, inputs: RestInputs):
    try:
        supplied = Job.from_mapping(inputs.payload, base_dir=inputs.base_dir or Path.cwd())
        job = CoreJob.from_mapping(
            {"app_id": supplied.app_id, "parameters": supplied.parameters},
            base_dir=supplied.base_dir,
        )
        parameters = provider.validate(job, input_resolver=inputs.input_resolver)
        return job, parameters
    except ValueError as error:
        raise validation_error(error, provider.known_secrets()) from None


async def estimate_job(job_service, provider, inputs: RestInputs, *, principal):
    """Use the supplied input resolver before asking core for an estimate."""
    job, parameters = await run_in_threadpool(_estimate_parameters, provider, inputs)
    try:
        session = await job_service.provider_session(provider.name, principal=principal)
    except ProviderConfigurationError as error:
        if error.reason == "unconfigured":
            try:
                await run_in_threadpool(provider.prepare_estimate, parameters)
            except ValueError as invalid:
                secrets = provider.known_secrets() | parameter_secrets(parameters)
                raise validation_error(invalid, secrets) from None
        raise
    async with session:
        return await session.estimate(job, parameters=parameters)
