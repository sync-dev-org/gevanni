"""Opt-in media files and task metadata, independent of server storage layout."""

import hashlib
import json
import os
import re
import tempfile
from collections.abc import Callable, Iterable, Mapping
from contextlib import nullcontext
from copy import deepcopy
from dataclasses import asdict, dataclass
from importlib.metadata import version
from math import ceil, sqrt
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, TypeAdapter

from gevanni.core import (
    InputFile,
    InputResolver,
    Job,
    JobValidationError,
    LocalFile,
    Model,
    Result,
    ValidationIssue,
    default_registry,
    input_mime,
)
from gevanni.helper._image_metadata import ExifCapacityError, ExifPreservationError, embed_metadata

__all__ = [
    "EmbeddingReport",
    "HelperReport",
    "HelperWarning",
    "build_result_record",
    "embed_result_metadata",
    "write_comparison",
    "write_contact_sheet",
    "write_result_json",
    "write_thumbnail",
]


@dataclass(frozen=True)
class HelperWarning:
    """An optional operation failed without changing a generation's result."""

    file_path: Path | None
    message: str


@dataclass(frozen=True)
class HelperReport:
    """Written files and warnings, separate from generation outcomes."""

    paths: tuple[Path, ...] = ()
    warnings: tuple[HelperWarning, ...] = ()


@dataclass(frozen=True)
class EmbeddingReport:
    """Image bytes with metadata, or the original bytes and a warning."""

    data: bytes
    warnings: tuple[HelperWarning, ...] = ()


def _write_file(path: Path, data: bytes) -> None:
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as file:
            file.write(data)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def _warning(error: Exception, label: str, path: Path | None = None) -> HelperWarning:
    if isinstance(error, ImportError):
        message = f"Skipped {label}: install gevanni[media]"
    elif isinstance(error, ExifCapacityError):
        message = "Skipped image metadata: Exif exceeds 65533 bytes"
    elif isinstance(error, ExifPreservationError):
        message = "Skipped image metadata: cannot preserve Exif IFD1"
    else:
        # Exception text from third-party code may contain credentials or inputs.
        message = f"Could not write {label} ({type(error).__name__})"
    return HelperWarning(path, message)


def _write(
    path: Path,
    label: str,
    content: Callable[[], bytes],
    *,
    inputs: Iterable[LocalFile] = (),
) -> HelperReport:
    path = Path(path)
    try:
        for source in inputs:
            if isinstance(source, Path) and (
                source.resolve() == path.resolve() or (path.exists() and source.samefile(path))
            ):
                raise ValueError("The destination must differ from every read-only input")
        _write_file(path, content())
    except Exception as error:
        return HelperReport(warnings=(_warning(error, label, path),))
    return HelperReport(paths=(path,))


def _static_image(path: LocalFile, mime_type: str | None = None) -> bool:
    mime = mime_type or input_mime(path) or ""
    return mime.split(";", 1)[0].strip().lower().startswith("image/")


def _read_image(path: LocalFile) -> Any:
    import cv2
    import numpy as np

    image = cv2.imdecode(np.frombuffer(path.read_bytes(), dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("Could not read static image")
    return image


def _read_video_frame(source: LocalFile) -> Any:
    import cv2

    with source.materialize() if isinstance(source, InputFile) else nullcontext(source) as path:
        capture = cv2.VideoCapture(str(path))
        try:
            fps = capture.get(cv2.CAP_PROP_FPS)
            frames = capture.get(cv2.CAP_PROP_FRAME_COUNT)
            position = min(1.0, frames / fps / 4) if frames > 0 and fps > 0 else 0
            if position > 0 and capture.set(cv2.CAP_PROP_POS_MSEC, position * 1000):
                ok, image = capture.read()
                if ok:
                    return image
            capture.set(cv2.CAP_PROP_POS_MSEC, 0)
            ok, image = capture.read()
            if not ok:
                raise ValueError("Could not read video frame")
            return image
        finally:
            capture.release()


def _jpeg(image: Any) -> bytes:
    import cv2

    ok, data = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
    if not ok:
        raise ValueError("Could not encode JPEG")
    return data.tobytes()


def _contact(paths: tuple[LocalFile, ...]) -> bytes:
    import cv2
    import numpy as np

    images = []
    for path in paths:
        image = _read_image(path)
        size = tuple(max(1, round(length * 0.5)) for length in (image.shape[1], image.shape[0]))
        images.append(cv2.resize(image, size, interpolation=cv2.INTER_AREA))
    height = max(image.shape[0] for image in images)
    width = max(image.shape[1] for image in images)
    columns = ceil(sqrt(len(images)))
    rows = ceil(len(images) / columns)
    canvas = np.zeros((height * rows, width * columns, 3), dtype=np.uint8)
    for index, image in enumerate(images):
        row, column = divmod(index, columns)
        top = row * height + (height - image.shape[0]) // 2
        left = column * width + (width - image.shape[1]) // 2
        canvas[top : top + image.shape[0], left : left + image.shape[1]] = image
    return _jpeg(canvas)


def _thumbnail(path: LocalFile, *, video: bool = False) -> bytes:
    import cv2

    image = _read_video_frame(path) if video else _read_image(path)
    height, width = image.shape[:2]
    if max(width, height) > 1024:
        scale = 1024 / max(width, height)
        image = cv2.resize(
            image,
            (max(1, round(width * scale)), max(1, round(height * scale))),
            interpolation=cv2.INTER_AREA,
        )
    return _jpeg(image)


def _comparison(source: LocalFile, output: LocalFile) -> bytes:
    import cv2

    images = []
    for path in (source, output):
        image = _read_image(path)
        height, width = image.shape[:2]
        side = min(height, width)
        x, y = (width - side) // 2, (height - side) // 2
        square = image[y : y + side, x : x + side]
        interpolation = cv2.INTER_AREA if side >= 1024 else cv2.INTER_LINEAR
        images.append(cv2.resize(square, (1024, 1024), interpolation=interpolation))
    return _jpeg(cv2.hconcat(images))


def write_contact_sheet(
    paths: Iterable[LocalFile],
    *,
    path: Path,
    mime_types: Iterable[str | None] | None = None,
) -> HelperReport:
    """Read multiple still images in order and write a half-size grid to ``path``.

    Images of different sizes keep their proportions, centered in equal cells.
    MIME hints can identify images borrowed under names without extensions.
    Audio, video or fewer than two images produce no contact sheet.
    """
    paths = tuple(paths)
    mimes = tuple(mime_types) if mime_types is not None else (None,) * len(paths)
    if len(paths) < 2 or not all(
        _static_image(source, mime) for source, mime in zip(paths, mimes, strict=True)
    ):
        return HelperReport()
    return _write(path, "contact sheet", lambda: _contact(paths), inputs=paths)


def write_thumbnail(source: LocalFile, *, path: Path, mime_type: str | None = None) -> HelperReport:
    """Write an image/video JPEG preview fitting 1024 pixels without enlarging it.

    Videos use the earlier of one second and a quarter of their duration, falling
    back to the first frame if seeking or decoding fails. MIME hints can identify
    read-only files borrowed under names without extensions.
    """
    mime = (mime_type or input_mime(source) or "").split(";", 1)[0].strip().lower()
    if not mime.startswith(("image/", "video/")):
        return HelperReport()
    return _write(
        path,
        "thumbnail",
        lambda: _thumbnail(source, video=mime.startswith("video/")),
        inputs=(source,),
    )


def write_comparison(
    source: LocalFile,
    output: LocalFile,
    *,
    path: Path,
    source_mime: str | None = None,
    output_mime: str | None = None,
) -> HelperReport:
    """Write source-first centered 1024px square crops to a separate JPEG file."""
    if not _static_image(source, source_mime) or not _static_image(output, output_mime):
        return HelperReport()
    return _write(path, "comparison", lambda: _comparison(source, output), inputs=(source, output))


def _file_field(name: Any) -> bool:
    return isinstance(name, str) and (
        name
        in {
            "image",
            "images",
            "video",
            "videos",
            "audio",
            "audios",
            "document",
            "documents",
            "file",
            "files",
            "path",
            "paths",
            "url",
            "urls",
        }
        or name.endswith(("_path", "_paths", "_url", "_urls"))
    )


def _remote_reference(value: str) -> bool:
    # A colon alone is valid in a local filename. Do not parse retained URLs,
    # which may be malformed during fetch (for example an invalid IPv6 host).
    return value.startswith("data:") or re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", value) is not None


def _described_parameters(value, descriptors, location=()):
    """Copy parameters with the descriptor of each validated input at its position."""
    if location in descriptors:
        return descriptors[location]
    if isinstance(value, BaseModel):
        value = value.model_dump(exclude_unset=True, by_alias=False)
    if isinstance(value, Mapping):
        return {
            key: _described_parameters(item, descriptors, (*location, key))
            for key, item in value.items()
        }
    if isinstance(value, list | tuple):
        return [
            _described_parameters(item, descriptors, (*location, index))
            for index, item in enumerate(value)
        ]
    return value


def _persistent_parameters(job: Job, input_resolver: InputResolver | None):
    saved = {}

    def describe(file: LocalFile):
        descriptor = file.descriptor if isinstance(file, InputFile) else None
        if descriptor is None:
            with file.open("rb") as contents:
                digest = hashlib.file_digest(contents, "sha256").hexdigest()
            descriptor = {
                "digest": f"sha256:{digest}",
                "filename": file.name,
                "mime_type": input_mime(file) or "application/octet-stream",
            }
        saved.setdefault(
            tuple(descriptor[field] for field in ("digest", "filename", "mime_type")),
            {"input": descriptor, "sha256": descriptor["digest"].removeprefix("sha256:")},
        )
        return descriptor

    if job.resolved_inputs is not None:
        descriptors = {entry.location: describe(entry.file) for entry in job.resolved_inputs}
        return _described_parameters(job.parameters, descriptors), list(saved.values())

    # Without validation, only the field names can tell a path from other text.
    def visit(value, location=(), *, file_input=False):
        if isinstance(value, InputFile):
            return describe(value)
        if isinstance(value, dict):
            if file_input and "digest" in value:
                return describe(
                    TypeAdapter(InputFile).validate_python(
                        value, context={"input_resolver": input_resolver}
                    )
                )
            return {
                key: visit(item, (*location, key), file_input=_file_field(key))
                for key, item in value.items()
            }
        if isinstance(value, list | tuple):
            return [
                visit(item, (*location, index), file_input=file_input)
                for index, item in enumerate(value)
            ]
        if isinstance(value, Path):
            return describe(job.base_dir / value)
        if file_input and isinstance(value, str) and value:
            path = Path(value)
            if value.startswith("~"):
                try:
                    path = path.expanduser()
                except RuntimeError:
                    field = "".join(
                        f"[{part}]" if isinstance(part, int) else f".{part}" for part in location
                    ).removeprefix(".")
                    raise JobValidationError(
                        (
                            ValidationIssue(
                                location, f"Could not determine the home directory in {field}."
                            ),
                        )
                    ) from None
            path = job.base_dir / path
            if _remote_reference(value):
                try:
                    # A path-looking URI can still be a literal local filename.
                    if not path.is_file():
                        return value
                except (OSError, RuntimeError, ValueError):
                    return value
            return describe(path)
        return value

    return visit(job.parameters), list(saved.values())


def _default_record_model(record: Mapping[str, Any]) -> type[Model]:
    app_id = record.get("app_id")
    if not isinstance(app_id, str):
        return Model
    generator = record.get("generator")
    provider = generator.get("provider") if isinstance(generator, Mapping) else None
    return next(
        (
            candidate.models[app_id]
            for candidate in default_registry().all()
            if (provider is None or provider == candidate.name) and app_id in candidate.models
        ),
        Model,
    )


def _record_for_destination(
    record: Mapping[str, Any], target: Literal["record", "image"]
) -> dict[str, Any]:
    written = dict(record)
    parameters = written.get("parameters")
    if isinstance(parameters, Mapping | Model):
        model = _default_record_model(written)
        written["parameters"] = model.parameters_for_writeback(parameters, target=target)
    return written


def build_result_record(
    job: Job,
    result: Result,
    *,
    provider: str,
    submitted_at: str | None = None,
    completed_at: str | None = None,
    input_files: Iterable[Mapping[str, Any]] | None = None,
    input_resolver: InputResolver | None = None,
) -> dict[str, Any]:
    """Build one task's replay record using core values and no output settings.

    Supply recorded ``input_files`` to avoid opening inputs again. Otherwise,
    local inputs are hashed relative to ``job.base_dir``; borrowed files use
    their permanent filename, MIME and digest. Explicit timestamps override result
    metadata. Fields declared for omission are left out of the written record.
    The returned record and its seed are independent of the caller's objects.
    """
    if input_files is None:
        parameters, input_files = _persistent_parameters(job, input_resolver)
    else:
        parameters = dict(job.parameters)
    seed = result.metadata.get("seed", parameters.get("seed"))
    if job.resolved_inputs is None and seed is not None:
        parameters.setdefault("seed", seed)
    record = {
        "app_id": job.app_id,
        "parameters": parameters,
        "input_files": [deepcopy(dict(item)) for item in input_files],
        "results": [
            {
                "request_id": result.request_id,
                "status": result.status,
                "reference": asdict(result.reference) if result.reference is not None else None,
                "seed": seed,
                "submitted_at": submitted_at or result.metadata.get("submitted_at"),
                "completed_at": completed_at or result.metadata.get("completed_at"),
                "metadata": deepcopy(result.metadata),
            }
        ],
        "generator": {
            "name": "gevanni",
            "version": version("gevanni"),
            "provider": provider,
            "model": job.app_id,
        },
    }
    return _record_for_destination(record, "record")


def write_result_json(record: Mapping[str, Any], *, path: Path) -> HelperReport:
    """Write one generation's supplied record to a caller-selected JSON file.

    Input spelling and descriptors are retained. This operation does not append
    other generations or discover any destination from the record.
    """
    return _write(
        path,
        "result JSON",
        lambda: (
            json.dumps(
                _record_for_destination(record, "record"),
                ensure_ascii=False,
                allow_nan=False,
                indent=2,
            )
            + "\n"
        ).encode("utf-8"),
    )


def embed_result_metadata(data: bytes, record: Mapping[str, Any]) -> EmbeddingReport:
    """Return PNG/JPEG bytes containing one task's record, without filesystem writes.

    PNG uses iTXt keyword ``gevanni``; JPEG uses ASCII JSON in Exif UserComment.
    The record carries ``schema: gevanni.result`` and ``schema_version: 4``.
    Compressed image data stays unchanged. On failure, return the original bytes
    and a safe warning with no file path.
    """
    try:
        return EmbeddingReport(embed_metadata(data, _record_for_destination(record, "image")))
    except Exception as error:
        return EmbeddingReport(data, (_warning(error, "image metadata"),))
