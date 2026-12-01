"""Opt-in previews, result JSON and embedded metadata for saved generations."""

import hashlib
import json
import mimetypes
import os
import re
import tempfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from importlib.metadata import version
from math import ceil, sqrt
from pathlib import Path
from typing import Any

from digestore import Store
from pydantic import TypeAdapter

from gevanni.core import InputFile, Job, LocalFile, input_mime, redact_value
from gevanni.helper._image_metadata import ExifCapacityError, ExifPreservationError, embed_metadata
from gevanni.helper._naming import _output_identity
from gevanni.helper._types import Artifact, Output, OutputJob, Result

__all__ = [
    "HelperReport",
    "HelperWarning",
    "embed_result_metadata",
    "write_contact_sheet",
    "write_result_helpers",
    "write_result_json",
    "write_thumbnails",
]


@dataclass(frozen=True)
class HelperWarning:
    """A helper file that could not be written, without changing the generation."""

    file_path: Path
    message: str


@dataclass(frozen=True)
class HelperReport:
    """Written helper files or updated image paths, and warnings, separate from results."""

    paths: tuple[Path, ...] = ()
    warnings: tuple[HelperWarning, ...] = ()


def _merge(reports: Iterable[HelperReport]) -> HelperReport:
    reports = tuple(reports)
    return HelperReport(
        tuple(path for report in reports for path in report.paths),
        tuple(warning for report in reports for warning in report.warnings),
    )


def _write_file(path: Path, data: bytes) -> None:
    # Encode before creating a temporary file; replace only after the entire write.
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as file:
            file.write(data)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def _write(path: Path, label: str, content: Callable[[], bytes]) -> HelperReport:
    try:
        _write_file(path, content())
    except ImportError:
        return HelperReport(
            warnings=(HelperWarning(path, f"Skipped {label}: install gevanni[media]"),)
        )
    except _MissingJobParameters:
        return HelperReport(
            warnings=(
                HelperWarning(
                    path, f"Could not write {label}: original job parameters are missing"
                ),
            )
        )
    except ExifCapacityError:
        return HelperReport(
            warnings=(HelperWarning(path, "Skipped image metadata: Exif exceeds 65533 bytes"),)
        )
    except ExifPreservationError:
        return HelperReport(
            warnings=(HelperWarning(path, "Skipped image metadata: cannot preserve Exif IFD1"),)
        )
    except Exception as error:
        # Third-party errors may embed parameters or credentials. Report the kind
        # and the intended path, without copying exception text into a public UI.
        return HelperReport(
            warnings=(HelperWarning(path, f"Could not write {label} ({type(error).__name__})"),)
        )
    return HelperReport(paths=(path,))


def _static_image(path: LocalFile, mime_type: str | None = None) -> bool:
    mime = mime_type or input_mime(path) or ""
    return mime.split(";", 1)[0].strip().lower().startswith("image/")


def _static_output(artifact: Artifact, folder: Path) -> bool:
    path = getattr(artifact, "file_path", None)
    return (
        path is not None
        and path.parent.resolve() == folder.resolve()
        and _static_image(path, artifact.mime_type)
    )


def _read_image(path: LocalFile) -> Any:
    import cv2
    import numpy as np

    image = cv2.imdecode(np.frombuffer(path.read_bytes(), dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("Could not read static image")
    return image


def _jpeg(image: Any) -> bytes:
    import cv2

    ok, data = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
    if not ok:
        raise ValueError("Could not encode JPEG")
    return data.tobytes()


def _contact(paths: tuple[Path, ...]) -> bytes:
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


def write_contact_sheet(result: Result, *, folder: Path) -> HelperReport:
    """Write a half-size image grid when all saved outputs are multiple still images.

    ``folder`` is one saved take or matrix cell folder. Videos, audio and other
    output types exclude the entire generation from contact sheet creation.
    """
    folder = Path(folder)
    if (
        result.status != "completed"
        or len(result.artifacts) < 2
        or not all(_static_output(item, folder) for item in result.artifacts)
    ):
        return HelperReport()
    paths = tuple(item.file_path for item in result.artifacts)
    stem = re.sub(r"-\d+$", "", paths[0].stem)
    return _write(folder / f"{stem}_contact.jpg", "contact sheet", lambda: _contact(paths))


def _thumbnail(path: LocalFile) -> bytes:
    import cv2

    image = _read_image(path)
    height, width = image.shape[:2]
    if max(width, height) > 1024:
        scale = 1024 / max(width, height)
        image = cv2.resize(
            image,
            (max(1, round(width * scale)), max(1, round(height * scale))),
            interpolation=cv2.INTER_AREA,
        )
    return _jpeg(image)


def _comparison(source: LocalFile, output: Path) -> bytes:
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


def write_thumbnails(result: Result, *, source_image: LocalFile, folder: Path) -> HelperReport:
    """Write output/source previews and a source-first comparison beside each still output.

    The caller supplies the job's single local still image. Previews fit within
    1024 pixels without enlargement; comparisons use two centered 1024px squares.
    """
    source_image = source_image if isinstance(source_image, InputFile) else Path(source_image)
    folder = Path(folder)
    if result.status != "completed" or not _static_image(source_image):
        return HelperReport()
    reports = []
    for artifact in result.artifacts:
        if not _static_output(artifact, folder):
            continue
        path = getattr(artifact, "file_path", None)
        for suffix, content in (
            ("thumb", lambda path=path: _thumbnail(path)),
            ("diff", lambda path=path: _comparison(source_image, path)),
            ("source_thumb", lambda: _thumbnail(source_image)),
        ):
            reports.append(_write(folder / f"{path.stem}_{suffix}.jpg", suffix, content))
    return _merge(reports)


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


def _input_files(job: Job | OutputJob, store=None) -> list[dict[str, Any]]:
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


class _MissingJobParameters(ValueError):
    pass


def _result_record(
    job, result, output, submitted_at, completed_at, secrets, store=None
) -> dict[str, Any]:
    if "parameters" not in job.model_fields_set:
        raise _MissingJobParameters
    parameters = job.model_dump(mode="json")["parameters"]
    seed = result.metadata.get("seed", parameters.get("seed"))
    if seed is not None:
        parameters["seed"] = seed
    return redact_value(
        {
            "app_id": job.app_id,
            "parameters": parameters,
            "output_dir": output.output_dir_value,
            "slug": output.slug,
            "version": output.version,
            "iterations": 1,
            "max_concurrency": getattr(job, "max_concurrency", 8),
            "input_files": _input_files(job, store),
            "results": [
                {
                    "request_id": result.request_id,
                    "seed": seed,
                    "submitted_at": submitted_at or result.metadata.get("submitted_at"),
                    "completed_at": completed_at or result.metadata.get("completed_at"),
                    "metadata": result.metadata,
                }
            ],
        },
        secrets,
    )


def _write_result_record(
    job, result, output, folder, submitted_at, completed_at, secrets, identity_output, store=None
):
    identity = _output_identity(identity_output if identity_output is not None else output)
    target = Path(folder) / f"{identity}.json"
    record = None

    def content() -> bytes:
        nonlocal record
        record = _result_record(job, result, output, submitted_at, completed_at, secrets, store)
        previous = json.loads(target.read_text(encoding="utf-8")) if target.exists() else {}
        entries = previous.get("results", []) if isinstance(previous, dict) else []
        history = {
            **record,
            "results": [*entries, *record["results"]]
            if isinstance(entries, list)
            else record["results"],
        }
        history = redact_value(history, secrets)
        return (json.dumps(history, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode(
            "utf-8"
        )

    report = _write(target, "result JSON", content)
    return report, record


def write_result_json(
    job: Job | OutputJob,
    result: Result,
    *,
    output: Output,
    folder: Path,
    submitted_at: str | None = None,
    completed_at: str | None = None,
    secrets: Iterable[str] = (),
    identity_output: Output | None = None,
    store: Store | None = None,
) -> HelperReport:
    """Write a single-generation job and append its result metadata.

    Written paths are retained; local inputs are hashed against ``job.base_dir``. Known secrets
    must be supplied by the caller (for example ``session.secrets``); the helper
    never reads credentials or the environment. Explicit times override metadata.
    ``identity_output`` selects only the JSON filename; ``output`` still supplies
    the destination, slug and version retained for replay.
    """
    if result.status != "completed":
        return HelperReport()
    return _write_result_record(
        job,
        result,
        output,
        folder,
        submitted_at,
        completed_at,
        tuple(secrets),
        identity_output,
        store,
    )[0]


def _embed_result_record(
    job,
    result,
    provider,
    output,
    folder,
    submitted_at,
    completed_at,
    secrets,
    record=None,
    store=None,
):
    reports = []
    folder = Path(folder)
    for artifact in result.artifacts:
        path = getattr(artifact, "file_path", None)
        if path is None or path.parent.resolve() != folder.resolve():
            continue
        mime = artifact.mime_type or mimetypes.guess_type(path.name)[0] or ""
        if mime.split(";", 1)[0].strip().lower() not in {"image/png", "image/jpeg"}:
            continue

        def content(path=path):
            payload = (
                record
                if record is not None
                else _result_record(job, result, output, submitted_at, completed_at, secrets, store)
            )
            generator = redact_value(
                {
                    "name": "gevanni",
                    "version": version("gevanni"),
                    "provider": provider,
                    "model": job.app_id,
                },
                secrets,
            )
            return embed_metadata(path.read_bytes(), {**payload, "generator": generator})

        reports.append(_write(path, "image metadata", content))
    return _merge(reports)


def embed_result_metadata(
    job: Job | OutputJob,
    result: Result,
    *,
    provider: str,
    output: Output,
    folder: Path,
    submitted_at: str | None = None,
    completed_at: str | None = None,
    secrets: Iterable[str] = (),
    store: Store | None = None,
) -> HelperReport:
    """Embed a safe runnable result record into saved PNG/JPEG metadata in place.

    PNG uses UTF-8 iTXt ``gevanni``; JPEG uses Exif UserComment with an ASCII
    identifier and escaped JSON. Compressed image bytes are retained. The record
    adds ``schema: gevanni.result``, ``schema_version: 2`` and ``generator`` to the
    result JSON structure. ``provider`` is the generating provider's CLI name,
    such as ``gemini`` or ``vertex-ai``. Generator hints include the installed
    package version and job model. This helper needs ``media`` but never needs a
    result JSON file.
    """
    if result.status != "completed":
        return HelperReport()
    return _embed_result_record(
        job,
        result,
        provider,
        output,
        folder,
        submitted_at,
        completed_at,
        tuple(secrets),
        store=store,
    )


def write_result_helpers(
    job: Job | OutputJob,
    result: Result,
    *,
    provider: str,
    output: Output,
    folder: Path,
    source_image: LocalFile | None = None,
    submitted_at: str | None = None,
    completed_at: str | None = None,
    secrets: Iterable[str] = (),
    identity_output: Output | None = None,
    store: Store | None = None,
) -> HelperReport:
    """Run all applicable saved-result helpers without mutating ``result``.

    Updates PNG/JPEG metadata in place, preserving compressed image data. The
    result JSON appends history; each image embeds only its own generation's record.
    Only the embedded payload adds generator hints; ``provider`` supplies the
    generating provider's CLI name.
    When no source is supplied, recognize a single local image in file/path/URL
    input fields of the original job. Call the individual helpers to select only
    one kind of helper. ``folder`` can be any saved take or matrix cell folder.
    ``identity_output`` selects only the result JSON filename, leaving its replay
    settings and all preview names unchanged.
    """
    if result.status != "completed":
        return HelperReport()
    reports = [write_contact_sheet(result, folder=folder)]
    if source_image is None:
        try:
            images = [value for value, _ in _job_inputs(job, store) if _static_image(value)]
        except (OSError, ValueError, RuntimeError):
            # The JSON helper reports an unresolvable input as a warning below.
            images = []
        source_image = images[0] if len(images) == 1 else None
    if source_image is not None:
        reports.append(write_thumbnails(result, source_image=source_image, folder=folder))
    secrets = tuple(secrets)
    json_report, record = _write_result_record(
        job, result, output, folder, submitted_at, completed_at, secrets, identity_output, store
    )
    reports.append(json_report)
    reports.append(
        _embed_result_record(
            job,
            result,
            provider,
            output,
            folder,
            submitted_at,
            completed_at,
            secrets,
            record,
            store,
        )
    )
    return _merge(reports)
