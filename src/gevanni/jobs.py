"""The common, input-only job schema and YAML loading."""

from collections.abc import Mapping
from pathlib import Path
from typing import Any, Self

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, ValidationError, field_validator
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from gevanni.errors import validation_error


class JobFields(BaseModel):
    """Shared schema parsing for mapping and YAML inputs."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    _base_dir: Path = PrivateAttr(default_factory=Path.cwd)

    def __init__(self, **data: Any) -> None:
        try:
            super().__init__(**data)
        except ValidationError as error:
            raise validation_error(error) from None

    @classmethod
    def from_mapping(cls, payload: Mapping[str, Any], *, base_dir: Path) -> Self:
        try:
            if not isinstance(payload, Mapping):
                raise ValueError("The job YAML root must be a mapping")
            job = cls(**dict(payload))
        except ValueError as error:
            raise validation_error(error) from None
        job._base_dir = Path(base_dir).resolve()
        if isinstance(job, Output):
            job = job.model_copy(update={"output_dir": (job.base_dir / job.output_dir).resolve()})
        return job

    @classmethod
    def from_yaml(cls, path: Path) -> Self:
        path = Path(path).resolve()
        try:
            payload = YAML(typ="safe").load(path.read_text(encoding="utf-8"))
        except (OSError, YAMLError, UnicodeError) as error:
            raise validation_error(error) from None
        return cls.from_mapping(payload, base_dir=path.parent)

    @property
    def base_dir(self) -> Path:
        return self._base_dir


class Output(JobFields):
    """Destination information used only when outputs are saved locally."""

    output_dir: Path
    slug: str = Field(min_length=1)
    version: int = Field(default=1, ge=1, strict=True)

    @field_validator("slug")
    @classmethod
    def filename_component(cls, value: str) -> str:
        if value in {".", ".."} or any(c in value for c in "/\\\x00"):
            raise ValueError("slug must be a single filename component")
        return value


class ModelJobFields(JobFields):
    """The model identifier shared by generation and stored-interaction jobs."""

    app_id: str = Field(min_length=1)


class OutputJob(Output, ModelJobFields):
    """Model and destination fields needed by the CLI to retrieve an interaction."""


class Job(ModelJobFields):
    """A generation job with parameters to validate before submission."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    parameters: dict[str, Any]

    @classmethod
    def from_mapping(cls, payload: Mapping[str, Any], *, base_dir: Path) -> Self:
        if (
            cls is Job
            and isinstance(payload, Mapping)
            and {"output_dir", "slug", "version"}.intersection(payload)
        ):
            # A CLI YAML may contain a destination. Validate that full schema, then
            # leave saving to the caller's separate Output value.
            stored = StoredJob.from_mapping(payload, base_dir=base_dir)
            payload = {"app_id": stored.app_id, "parameters": stored.parameters}
        return super().from_mapping(payload, base_dir=base_dir)


class StoredJob(Job, OutputJob):
    """The CLI job combines generation input and a required local destination."""

    model_config = ConfigDict(extra="forbid", frozen=True)


def load_job(path: Path) -> StoredJob:
    return StoredJob.from_yaml(path)


def load_output_job(path: Path) -> OutputJob:
    return OutputJob.from_yaml(path)
