"""Opt-in previews and reproducible result YAML for already saved generations."""

import mimetypes
import os
import re
import tempfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from io import StringIO
from math import ceil, sqrt
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

from gevanni.jobs import Job, Output, OutputJob
from gevanni.media import _output_identity
from gevanni.results import Artifact, Result, _redact_value


@dataclass(frozen=True)
class HelperWarning:
    """A helper file that could not be written, without changing the generation."""

    file_path: Path
    message: str


@dataclass(frozen=True)
class HelperReport:
    """Successfully written helper paths and warnings, separate from model outputs."""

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
    except Exception as error:
        # Third-party errors may embed parameters or credentials. Report the kind
        # and the intended path, without copying exception text into a public UI.
        return HelperReport(
            warnings=(HelperWarning(path, f"Could not write {label} ({type(error).__name__})"),)
        )
    return HelperReport(paths=(path,))


def _static_image(path: Path, mime_type: str | None = None) -> bool:
    mime = mime_type or mimetypes.guess_type(path.name)[0] or ""
    return mime.split(";", 1)[0].strip().lower().startswith("image/")


def _static_output(artifact: Artifact, folder: Path) -> bool:
    path = artifact.file_path
    return (
        path is not None
        and path.parent.resolve() == folder.resolve()
        and _static_image(path, artifact.mime_type)
    )


def _read_image(path: Path) -> Any:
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


def _thumbnail(path: Path) -> bytes:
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


def _comparison(source: Path, output: Path) -> bytes:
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


def write_thumbnails(result: Result, *, source_image: Path, folder: Path) -> HelperReport:
    """Write output/source previews and a source-first comparison beside each still output.

    The caller supplies the job's single local still image. Previews fit within
    1024 pixels without enlargement; comparisons use two centered 1024px squares.
    """
    source_image, folder = Path(source_image), Path(folder)
    if result.status != "completed" or not _static_image(source_image):
        return HelperReport()
    reports = []
    for artifact in result.artifacts:
        if not _static_output(artifact, folder):
            continue
        path = artifact.file_path
        for suffix, content in (
            ("thumb", lambda path=path: _thumbnail(path)),
            ("diff", lambda path=path: _comparison(source_image, path)),
            ("source_thumb", lambda: _thumbnail(source_image)),
        ):
            reports.append(_write(folder / f"{path.stem}_{suffix}.jpg", suffix, content))
    return _merge(reports)


def _file_field(name: Any) -> bool:
    return isinstance(name, str) and (
        name in {"image", "images", "video", "videos", "file", "files", "path", "paths"}
        or name.endswith(("_path", "_paths", "_url", "_urls"))
    )


def _has_scheme(value: str) -> bool:
    # Input interpretation belongs to the provider; detecting a scheme must not
    # validate a retained URL during fetch (for example an invalid IPv6 host).
    return re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", value) is not None


def _parameter_paths(value: Any, base_dir: Path, *, file_input: bool = False) -> Any:
    if isinstance(value, dict):
        return {
            key: _parameter_paths(item, base_dir, file_input=_file_field(key))
            for key, item in value.items()
        }
    if isinstance(value, list | tuple):
        return [_parameter_paths(item, base_dir, file_input=file_input) for item in value]
    if isinstance(value, Path) or (
        file_input and isinstance(value, str) and value and not _has_scheme(value)
    ):
        return str((base_dir / Path(value).expanduser()).resolve())
    return value


def _source_images(value: Any, *, file_input: bool = False) -> list[Path]:
    if isinstance(value, dict):
        return [
            path
            for key, item in value.items()
            for path in _source_images(item, file_input=_file_field(key))
        ]
    if isinstance(value, list | tuple):
        return [path for item in value for path in _source_images(item, file_input=file_input)]
    if file_input and isinstance(value, str) and not _has_scheme(value):
        path = Path(value)
        if path.is_absolute() and _static_image(path):
            return [path]
    return []


def write_result_yaml(
    job: Job | OutputJob,
    result: Result,
    *,
    output: Output,
    folder: Path,
    submitted_at: str | None = None,
    completed_at: str | None = None,
    secrets: Iterable[str] = (),
    identity_output: Output | None = None,
) -> HelperReport:
    """Write a directly runnable single-generation job and append its result metadata.

    Original input paths are resolved against ``job.base_dir``. Known secrets
    must be supplied by the caller (for example ``session.secrets``); the helper
    never reads credentials or the environment. Explicit times override metadata.
    ``identity_output`` selects only the YAML filename; ``output`` still supplies
    the destination, slug and version retained for replay.
    """
    if result.status != "completed":
        return HelperReport()
    identity = _output_identity(identity_output if identity_output is not None else output)
    target = Path(folder) / f"{identity}.yaml"
    if "parameters" not in job.model_fields_set:
        return HelperReport(
            warnings=(
                HelperWarning(
                    target,
                    "Could not write result YAML: original job parameters are missing",
                ),
            )
        )
    secrets = tuple(secrets)

    def content() -> bytes:
        parameters = _parameter_paths(job.parameters, job.base_dir)
        seed = result.metadata.get("seed", parameters.get("seed"))
        if seed is not None:
            parameters["seed"] = seed
        entry = {
            "request_id": result.request_id,
            "seed": seed,
            "submitted_at": submitted_at or result.metadata.get("submitted_at"),
            "completed_at": completed_at or result.metadata.get("completed_at"),
            "metadata": result.metadata,
        }
        previous = (
            YAML(typ="safe").load(target.read_text(encoding="utf-8")) if target.exists() else {}
        )
        entries = previous.get("results", []) if isinstance(previous, dict) else []
        payload = {
            "app_id": job.app_id,
            "parameters": parameters,
            "output_dir": str((output.base_dir / output.output_dir).resolve()),
            "slug": output.slug,
            "version": output.version,
            "iterations": 1,
            "max_concurrency": getattr(job, "max_concurrency", 8),
            "results": [*entries, entry] if isinstance(entries, list) else [entry],
        }
        yaml = YAML(typ="safe")
        yaml.default_flow_style = False
        yaml.sort_base_mapping_type_on_output = False
        stream = StringIO()
        yaml.dump(_redact_value(payload, secrets), stream)
        return stream.getvalue().encode("utf-8")

    return _write(target, "result YAML", content)


def write_result_helpers(
    job: Job | OutputJob,
    result: Result,
    *,
    output: Output,
    folder: Path,
    source_image: Path | None = None,
    submitted_at: str | None = None,
    completed_at: str | None = None,
    secrets: Iterable[str] = (),
    identity_output: Output | None = None,
) -> HelperReport:
    """Run all applicable saved-result helpers without mutating ``result``.

    When no source is supplied, recognize a single local image in file/path/URL
    input fields of the original job. Call the individual helpers to select only
    one kind of helper. ``folder`` can be any saved take or matrix cell folder.
    ``identity_output`` selects only the result YAML filename, leaving its replay
    settings and all preview names unchanged.
    """
    if result.status != "completed":
        return HelperReport()
    reports = [write_contact_sheet(result, folder=folder)]
    if source_image is None:
        try:
            images = _source_images(_parameter_paths(job.parameters, job.base_dir))
        except (OSError, ValueError, RuntimeError):
            # The YAML helper reports an unresolvable input as a warning below.
            images = []
        source_image = images[0] if len(images) == 1 else None
    if source_image is not None:
        reports.append(write_thumbnails(result, source_image=source_image, folder=folder))
    reports.append(
        write_result_yaml(
            job,
            result,
            output=output,
            folder=folder,
            submitted_at=submitted_at,
            completed_at=completed_at,
            secrets=secrets,
            identity_output=identity_output,
        )
    )
    return _merge(reports)
