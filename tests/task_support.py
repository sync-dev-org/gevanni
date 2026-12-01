"""Drive provider tests with the public task expansion and core operations."""

import asyncio

from gevanni.server import GenerationPlan, Job


async def run_iterations(session, job, **options):
    plan = GenerationPlan(session.provider_type, job, secrets=session.secrets)
    slots = asyncio.Semaphore(job.max_concurrency)

    async def run(unit):
        async with slots:
            return await session.run(unit.job, parameters=unit.parameters, **options)

    return tuple(await asyncio.gather(*(run(unit) for unit in plan.units)))


async def run_task(session, job, **options):
    from gevanni.core import validation_error

    if not isinstance(job, Job):
        job = Job.from_mapping(job.model_dump(mode="json"), base_dir=job.base_dir)
    try:
        plan = GenerationPlan(session.provider_type, job, secrets=session.secrets)
    except ValueError as error:
        raise validation_error(error, session.secrets) from None
    session.register_secrets(plan.secrets)
    unit = plan.units[0]
    return await session.run(unit.job, parameters=unit.parameters, **options)


def artifact_files(result, create_cli):
    """Download real artifact responses to caller-selected test files for media parsers."""
    import json
    import tempfile
    from pathlib import Path

    if hasattr(result, "artifact_files"):
        return result.artifact_files
    payload = json.loads(result.stdout)
    service = create_cli.service()
    directory = Path(tempfile.mkdtemp(prefix="downloads-", dir=service.app.state.root))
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
