"""Structural saved-file inputs; implementations may come from any Python caller."""

from pathlib import Path
from typing import Any, Protocol


class Output(Protocol):
    output_dir: Path
    slug: str
    version: int
    output_dir_value: str


class OutputJob(Output, Protocol):
    app_id: str
    parameters: dict[str, Any]
    base_dir: Path
    resolved_inputs: tuple | None
    model_fields_set: set[str]

    def model_dump(self, **kwargs) -> dict[str, Any]: ...


class Artifact(Protocol):
    mime_type: str | None
    file_path: Path | None


class Result(Protocol):
    status: str
    request_id: str | None
    artifacts: tuple[Artifact, ...]
    metadata: dict[str, Any]
