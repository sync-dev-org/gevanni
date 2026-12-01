"""The REST job boundary, shared by validation and submission routes."""

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from gevanni.core.errors import validation_error
from gevanni.core.inputs import InputFile
from gevanni.core.providers.base import Provider
from gevanni.server.schema import StoredJob
from gevanni.server.session import Session


def resolve_path(root: Path, path: str | Path) -> Path:
    """Resolve a local path and reject destinations outside the real service root."""
    try:
        root = root.resolve()
        resolved = (root / path).resolve()
    except (OSError, RuntimeError, ValueError):
        raise ValueError("Path cannot be resolved within the service root") from None
    if not resolved.is_relative_to(root):
        raise ValueError("Local paths must stay within the service root")
    return resolved


def validate_job(
    provider: type[Provider], payload: Mapping[str, Any], *, root: Path, store=None
) -> StoredJob:
    """Apply library validation to all cells and confine their local inputs and output."""
    try:
        job = StoredJob.from_mapping(payload, base_dir=root)
        resolve_path(root, job.output_dir)
        plan = Session(provider, store=store).expand(job)
        for unit in plan.units:
            for path in provider.local_inputs(unit.parameters):
                if not isinstance(path, InputFile):
                    resolve_path(root, path)
        return job
    except ValueError as error:
        raise validation_error(error, provider.known_secrets()) from None
