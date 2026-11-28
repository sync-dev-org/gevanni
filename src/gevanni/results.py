"""Typed outcomes shared by Python callers and user interfaces."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Artifact:
    """One generated output, either returned in memory or saved locally."""

    mime_type: str
    data: bytes | None = None
    file_path: Path | None = None


@dataclass(frozen=True)
class Result:
    request_id: str | None
    status: str
    artifacts: tuple[Artifact, ...] = ()
    take: int | None = None


@dataclass(frozen=True)
class ValidationResult:
    app_id: str
    status: str = "valid"
    request_id: None = None
