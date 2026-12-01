"""The REST job boundary, shared by validation and submission routes."""

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from gevanni.core.errors import validation_error
from gevanni.core.inputs import InputFile
from gevanni.core.providers.base import Provider
from gevanni.server import paths
from gevanni.server.schema import Job
from gevanni.server.session import Session


def validate_job(
    provider: type[Provider], payload: Mapping[str, Any], *, root: Path, store=None
) -> Job:
    """Apply library validation to all cells and confine their local inputs and output."""
    try:
        job = Job.from_mapping(payload, base_dir=root)
        plan = Session(provider, store=store).expand(job)
        for unit in plan.units:
            for path in provider.local_inputs(unit.parameters):
                if not isinstance(path, InputFile):
                    paths.resolve_path(root, path)
        return job
    except ValueError as error:
        raise validation_error(error, provider.known_secrets()) from None
