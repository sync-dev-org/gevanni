"""The common, input-only job schema and YAML loading."""

from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, field_validator
from ruamel.yaml import YAML


class OutputJob(BaseModel):
    """Model and destination fields needed to save an existing interaction."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    app_id: str = Field(min_length=1)
    output_dir: Path
    slug: str = Field(min_length=1)
    version: int = Field(default=1, ge=1, strict=True)
    _base_dir: Path = PrivateAttr(default_factory=Path.cwd)

    @field_validator("slug")
    @classmethod
    def filename_component(cls, value: str) -> str:
        if value in {".", ".."} or any(c in value for c in "/\\\x00"):
            raise ValueError("slug must be a single filename component")
        return value

    @property
    def base_dir(self) -> Path:
        return self._base_dir


class Job(OutputJob):
    """A generation job with parameters to validate before submission."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    parameters: dict[str, Any]


def _load_job[T: OutputJob](path: Path, schema: type[T]) -> T:
    path = path.resolve()
    payload = YAML(typ="safe").load(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("The job YAML root must be a mapping")
    job = schema.model_validate(payload)
    job._base_dir = path.parent
    return job.model_copy(update={"output_dir": (path.parent / job.output_dir).resolve()})


def load_job(path: Path) -> Job:
    return _load_job(path, Job)


def load_output_job(path: Path) -> OutputJob:
    return _load_job(path, OutputJob)
