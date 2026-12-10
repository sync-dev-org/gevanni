"""Opt-in media files and task metadata, independent of server storage layout."""

import hashlib
import json
import os
import re
import tempfile
from collections.abc import Callable, Iterable, Mapping
from contextlib import nullcontext
from dataclasses import asdict, dataclass
from importlib.metadata import version
from math import ceil, sqrt
from pathlib import Path
from typing import Any

from digestore import Store
from pydantic import TypeAdapter

from gevanni.core import InputFile, Job, LocalFile, Result, input_mime, redact_value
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

    images = [_read_image(path) for path in paths]
    sizes = [(round(image.shape[1] * 0.5), round(image.shape[0] * 0.5)) for image in images]
    if len(set(sizes)) != 1:
        raise ValueError("Contact sheet images must have the same cell size")
    width, height = sizes[0]
    columns = ceil(sqrt(len(images)))
    rows = ceil(len(images) / columns)
    canvas = np.zeros((height * rows, width * columns, 3), dtype=np.uint8)
    for index, image in enumerate(images):
        row, column = divmod(index, columns)
        canvas[row * height : (row + 1) * height, column * width : (column + 1) * width] = (
            cv2.resize(image, (width, height), interpolation=cv2.INTER_AREA)
        )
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


def _local_input_paths(value: Any, base_dir: Path, *, file_input: bool = False, store=None):
    if file_input and isinstance(value, dict) and "digest" in value:
        yield TypeAdapter(InputFile).validate_python(value, context={"store": store})
    elif isinstance(value, InputFile):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from _local_input_paths(item, base_dir, file_input=_file_field(key), store=store)
    elif isinstance(value, list | tuple):
        for item in value:
            yield from _local_input_paths(item, base_dir, file_input=file_input, store=store)
    elif isinstance(value, Path):
        yield str(value)
    elif file_input and isinstance(value, str) and value:
        if _remote_reference(value):
            try:
                # Providers with Path inputs can accept literal URI-like filenames.
                if not (base_dir / Path(value).expanduser()).is_file():
                    return
            except (OSError, RuntimeError, ValueError):
                return
        yield str(value)


def _job_inputs(job, store=None):
    if job.resolved_inputs is not None:
        return [(entry.file, entry.written) for entry in job.resolved_inputs]
    return [
        (
            value
            if isinstance(value, InputFile)
            else (job.base_dir / Path(value).expanduser()).resolve(),
            value,
        )
        for value in _local_input_paths(job.parameters, job.base_dir, store=store)
    ]


def _input_files(job: Job, store=None) -> list[dict[str, Any]]:
    files = []
    seen = set()
    for resolved, written in _job_inputs(job, store):
        key = (
            json.dumps(resolved.descriptor, sort_keys=True)
            if isinstance(resolved, InputFile)
            else written
        )
        if key in seen:
            continue
        seen.add(key)
        if isinstance(resolved, InputFile):
            files.append({"input": resolved.descriptor, "sha256": resolved.sha256})
        else:
            with resolved.open("rb") as source:
                digest = hashlib.file_digest(source, "sha256").hexdigest()
            files.append({"path": written, "sha256": digest})
    return files


def build_result_record(
    job: Job,
    result: Result,
    *,
    provider: str,
    submitted_at: str | None = None,
    completed_at: str | None = None,
    input_files: Iterable[Mapping[str, Any]] | None = None,
    secrets: Iterable[str] = (),
    store: Store | None = None,
) -> dict[str, Any]:
    """Build one task's replay record using core values and no output settings.

    Supply recorded ``input_files`` to avoid opening inputs again. Otherwise,
    local inputs are hashed relative to ``job.base_dir``; store descriptors retain
    their written filename, MIME and digest. Explicit timestamps override result
    metadata. Known secret values must be supplied; credentials are never read.
    The returned record and its seed are independent of the caller's objects.
    """
    parameters = job.model_dump(mode="json")["parameters"]
    seed = result.metadata.get("seed", parameters.get("seed"))
    if seed is not None:
        parameters["seed"] = seed
    return redact_value(
        {
            "app_id": job.app_id,
            "parameters": parameters,
            "input_files": [dict(item) for item in input_files]
            if input_files is not None
            else _input_files(job, store),
            "results": [
                {
                    "request_id": result.request_id,
                    "reference": asdict(result.reference) if result.reference is not None else None,
                    "seed": seed,
                    "submitted_at": submitted_at or result.metadata.get("submitted_at"),
                    "completed_at": completed_at or result.metadata.get("completed_at"),
                    "metadata": result.metadata,
                }
            ],
            "generator": {
                "name": "gevanni",
                "version": version("gevanni"),
                "provider": provider,
                "model": job.app_id,
            },
        },
        tuple(secrets),
    )


def write_result_json(
    record: Mapping[str, Any], *, path: Path, secrets: Iterable[str] = ()
) -> HelperReport:
    """Write one generation's supplied record to a caller-selected JSON file.

    Input spelling and descriptors are retained. This operation does not append
    other generations or discover any destination from the record.
    """
    secrets = tuple(secrets)
    return _write(
        path,
        "result JSON",
        lambda: (
            json.dumps(
                redact_value(dict(record), secrets), ensure_ascii=False, allow_nan=False, indent=2
            )
            + "\n"
        ).encode("utf-8"),
    )


def embed_result_metadata(
    data: bytes, record: Mapping[str, Any], *, secrets: Iterable[str] = ()
) -> EmbeddingReport:
    """Return PNG/JPEG bytes containing one task's record, without filesystem writes.

    PNG uses iTXt keyword ``gevanni``; JPEG uses ASCII JSON in Exif UserComment.
    The record carries ``schema: gevanni.result`` and ``schema_version: 3``.
    Compressed image data stays unchanged. On failure, return the original bytes
    and a safe warning with no file path. Known secrets are redacted again here.
    """
    try:
        return EmbeddingReport(embed_metadata(data, redact_value(dict(record), tuple(secrets))))
    except Exception as error:
        return EmbeddingReport(data, (_warning(error, "image metadata"),))
