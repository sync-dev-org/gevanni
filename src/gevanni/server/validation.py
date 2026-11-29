"""The REST job boundary, shared by validation and submission routes."""

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from gevanni.errors import validation_error
from gevanni.jobs import StoredJob
from gevanni.matrix import _validated_cells
from gevanni.providers.base import Provider
from gevanni.runner import _validated_parameters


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


def validate_job(provider: type[Provider], payload: Mapping[str, Any], *, root: Path) -> StoredJob:
    """Apply library validation to all cells and confine their local inputs and output."""
    try:
        job = StoredJob.from_mapping(payload, base_dir=root)
        resolve_path(root, job.output_dir)
        parameters = (
            tuple(cell.parameters for cell in _validated_cells(provider, job))
            if job.matrix_axes is not None
            else (_validated_parameters(provider, job),)
        )
        for model in parameters:
            for path in provider._local_inputs(model):
                resolve_path(root, path)
        return job
    except ValueError as error:
        raise validation_error(error, provider.known_secrets()) from None
