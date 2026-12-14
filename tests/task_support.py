"""Drive provider tests with the public task expansion and core operations."""

import asyncio

from gevanni.core import Job, ProviderRegistry
from gevanni.server import JobService


async def reject_delivery(_):
    raise AssertionError("Validation must not deliver results")


async def run_iterations(session, job, **options):
    registry = ProviderRegistry()
    registry.register(session.provider_type)
    service = JobService(result_sink=reject_delivery, registry=registry)
    tasks = service.validate_job(session.provider_type.name, job)
    slots = asyncio.Semaphore(job.max_concurrency)
    seed_field = session.provider_type.model_for(job.app_id).seed_field

    async def run(task):
        parameters = job.parameters.copy()
        if seed_field is not None:
            parameters[seed_field] = task.seed
        async with slots:
            child = Job.from_mapping(
                {"app_id": job.app_id, "parameters": parameters}, base_dir=job.base_dir
            )
            return await session.run(child, **options)

    return tuple(await asyncio.gather(*(run(task) for task in tasks)))


async def run_task(session, job, **options):
    if not isinstance(job, Job):
        job = Job.from_mapping(
            {"app_id": job.app_id, "parameters": job.parameters}, base_dir=job.base_dir
        )
    return await session.run(job, **options)


async def artifact_bytes(artifact):
    """Collect a core artifact while its source is still available."""
    async with artifact.open() as chunks:
        return b"".join([chunk async for chunk in chunks])


def artifact_files(result, create_cli):
    """Download real artifact responses to caller-selected test files for media parsers."""
    import json
    import tempfile
    from pathlib import Path

    if hasattr(result, "artifact_files"):
        return result.artifact_files
    payload = json.loads(result.stdout)
    service = create_cli.service()
    directory = Path(tempfile.mkdtemp(prefix="downloads-", dir=service.root))
    paths = []
    for artifact in payload["tasks"][0]["artifacts"]:
        response = service.client.get(artifact["url"])
        response.raise_for_status()
        assert response.headers["content-type"].split(";")[0] == artifact["mime_type"]
        path = directory / artifact["filename"]
        path.write_bytes(response.content)
        paths.append(path)
    result.artifact_files = paths
    return paths
