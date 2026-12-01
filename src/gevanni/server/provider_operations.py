"""HTTP uploads and service input restrictions around core provider operations."""

import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from starlette.concurrency import run_in_threadpool

from gevanni.core import InputFile, validation_error
from gevanni.core import Job as CoreJob
from gevanni.server.paths import resolve_path
from gevanni.server.schema import Job


def _copy_upload(upload, path):
    with path.open("wb") as target:
        shutil.copyfileobj(upload.file, target)


async def upload_file(session, upload):
    """Keep the uploaded bytes only for the duration of fal's CDN transfer."""
    filename = Path(upload.filename or "file").name
    if filename in {"", ".", ".."}:
        filename = "file"
    with TemporaryDirectory(prefix="gevanni-upload-") as directory:
        path = Path(directory) / filename
        await run_in_threadpool(_copy_upload, upload, path)
        return {"url": await session.upload_file(path)}


def _estimate_parameters(session, payload, root, store):
    provider_type = session.provider_type
    try:
        job = Job.from_mapping(payload, base_dir=root)
        core_job = CoreJob.from_mapping(
            {"app_id": job.app_id, "parameters": job.parameters}, base_dir=root
        )
        parameters = provider_type.validate(core_job, store=store)
        for path in provider_type.local_inputs(parameters):
            if not isinstance(path, InputFile):
                resolve_path(root, path)
        return core_job, parameters
    except ValueError as error:
        raise validation_error(error, session.secrets) from None


async def estimate_job(session, payload, *, root, store):
    """Constrain local inputs before asking core for a provider estimate."""
    job, parameters = await run_in_threadpool(_estimate_parameters, session, payload, root, store)
    return await session.estimate(job, parameters=parameters)
