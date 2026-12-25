"""Write streamed artifact bytes and their record to local files."""

import hashlib
import json
import mimetypes
import os
import re
import sys
from collections.abc import AsyncGenerator, Callable, Iterable
from contextlib import contextmanager
from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory, gettempdir
from typing import Any

from gevanni_cli._cleanup import ClosingIterator, TransferResource, preserve_failure

if os.name == "nt":
    import msvcrt
else:
    import fcntl

_EXTENSION = re.compile(r"\.[a-zA-Z0-9]+(?:[._-][a-zA-Z0-9]+)*")
_MIME_TYPES = mimetypes.MimeTypes()
_INPUT_IDS = {"digest", "input_id", "cache_id"}
_INPUT_TEMPORARY = {"cache_id", "path", "local_path", "internal_path"}


def _remove_files(paths: Iterable[Path], failure: BaseException) -> None:
    for path in paths:
        with preserve_failure(failure, removing=path):
            path.unlink(missing_ok=True)


async def write_artifact(path: Path, chunks: AsyncGenerator[bytes, None]) -> str:
    digest = hashlib.sha256()
    created = False
    try:
        async with ClosingIterator(chunks) as incoming:
            with TransferResource(path.open("xb")) as destination:
                created = True
                async for chunk in incoming:
                    destination.write(chunk)
                    digest.update(chunk)
    except BaseException as failure:
        if created:
            _remove_files([path], failure)
        raise
    return digest.hexdigest()


def _filename_suffix(artifact: dict, prefix: str) -> str:
    filename = artifact.get("filename") or ""
    if filename.startswith(prefix):
        suffix = filename[len(prefix) :]
        if _EXTENSION.fullmatch(suffix):
            return suffix
    mime = (artifact.get("mime_type") or "").split(";", 1)[0].strip().lower()
    if mime == "image/jpeg":
        return ".jpg"
    if mime in {"audio/mpeg", "audio/mp3"}:
        return ".mp3"
    if mime and mime != "application/octet-stream":
        suffix = _MIME_TYPES.guess_extension(mime, strict=False)
        if suffix:
            return suffix
    hint = artifact.get("extension_hint") or artifact.get("extension")
    if isinstance(hint, str):
        suffix = "." + hint.removeprefix(".")
        if _EXTENSION.fullmatch(suffix):
            return suffix
    return ".bin"


def _clean_record(value: Any) -> Any:
    if isinstance(value, dict):
        excluded = _INPUT_TEMPORARY if _INPUT_IDS.intersection(value) else ()
        return {key: _clean_record(item) for key, item in value.items() if key not in excluded}
    if isinstance(value, list):
        return [_clean_record(item) for item in value]
    return value


def _file_sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _json_text(record: dict) -> str:
    return json.dumps(record, ensure_ascii=False, allow_nan=False, indent=2) + "\n"


def stdout_json(value: Any, *, indent: int | None = None) -> str:
    """Escape non-ASCII characters if stdout's encoding would reject or change any of them."""
    text = json.dumps(value, ensure_ascii=False, allow_nan=False, indent=indent)
    # stdout is None if it was closed at startup. A replacement may lack an encoding.
    encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
    try:
        if text.encode(encoding).decode(encoding) == text:
            return text
    except UnicodeError:
        pass
    return json.dumps(value, allow_nan=False, indent=indent)


def _replace_record(path: Path, record: dict) -> None:
    if path.is_symlink():
        raise FileExistsError(f"Cannot update a symbolic link at {path.absolute()}")
    with TemporaryDirectory(dir=path.parent) as directory:
        temporary = Path(directory) / path.name
        temporary.write_text(_json_text(record), encoding="utf-8")
        temporary.replace(path)


def _snapshot_record(snapshot: dict) -> dict:
    record = _clean_record(
        {
            "id": snapshot["id"],
            "status": snapshot.get("status"),
            "provider": snapshot.get("provider"),
            "job": snapshot["job"],
            "tasks": snapshot["tasks"],
        }
    )
    # Only these fields route results. Provider parameters and metadata may use the same key.
    record["job"].pop("client_metadata", None)
    for task in record["tasks"]:
        task.pop("client_metadata", None)
        for attempt in task.get("attempts") or ():
            attempt.pop("client_metadata", None)
    return record


def job_destination(out: Path, job_id: str) -> Path:
    if (
        not isinstance(job_id, str)
        or not job_id
        or job_id in {".", ".."}
        or re.search(r'[\\/:*?"<>|\x00-\x1f]', job_id)
        or job_id.endswith((" ", "."))
        or PureWindowsPath(job_id).is_reserved()
    ):
        raise ValueError("The backend returned a job ID that cannot be used as a directory name")
    return out.expanduser() / job_id


async def export_snapshot(
    snapshot: dict, out: Path, download: Callable[[str, int, int], AsyncGenerator[bytes, None]]
) -> list[Path]:
    job_id = snapshot["id"]
    destination = job_destination(out, job_id)
    destination.mkdir(parents=True)
    paths = []
    created_paths = []
    try:
        record = _snapshot_record(snapshot)
        for task in record["tasks"]:
            for identifier in task.get("input_files", []):
                for key in _INPUT_TEMPORARY:
                    identifier.pop(key, None)
            for artifact in task["artifacts"]:
                if not artifact.get("url") and not artifact.get("digest"):
                    continue
                task_number, number = task["number"], artifact["number"]
                if type(task_number) is not int or type(number) is not int:
                    raise ValueError("The backend returned an invalid task or artifact number")
                suffix = _filename_suffix(artifact, f"{job_id}-{task_number}-{number}")
                filename = f"{task_number}-{number}{suffix}"
                path = destination / filename
                checksum = await write_artifact(path, download(job_id, task_number, number))
                created_paths.append(path)
                paths.append(path)
                artifact.update(filename=filename, sha256=checksum)
        path = destination / "job.json"
        contents = _json_text(record)
        with path.open("x", encoding="utf-8") as target:
            created_paths.append(path)
            target.write(contents)
        return [*paths, path]
    except BaseException as failure:
        _remove_files(reversed(created_paths), failure)
        with preserve_failure(failure, removing=destination):
            destination.rmdir()
        raise


@contextmanager
def _lock_record(path: Path):
    # The record inode changes on replacement. Lock its directory on POSIX.
    if os.name == "nt":
        key = hashlib.sha256(os.fsencode(os.path.normcase(path.parent.resolve()))).hexdigest()
        with (Path(gettempdir()) / f"gevanni-recovery-{key}.lock").open("a+b") as lock:
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
            yield
    else:
        descriptor = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX)
            yield
        finally:
            os.close(descriptor)


def saved_filename(entry: dict) -> str | None:
    """Return the local filename from an entry that describes a file written by the CLI."""
    name = entry.get("filename")
    if entry.get("sha256") and isinstance(name, str) and Path(name).name == name:
        return name
    return None


def _new_record(snapshot: dict) -> dict:
    record = _snapshot_record(snapshot)
    for task in record["tasks"]:
        for entry in task.get("artifacts") or ():
            if not entry.get("sha256"):
                # The backend's download name does not refer to a local file.
                entry.pop("filename", None)
    return record


def _load_record(path: Path, snapshot: dict) -> dict:
    if path.is_symlink():
        raise FileExistsError(f"Cannot update a symbolic link at {path.absolute()}")
    if not path.exists():
        return _new_record(snapshot)
    record = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(record, dict) or record.get("id") != snapshot["id"]:
        raise ValueError("The local job.json belongs to a different job or is invalid")
    return record


def _task_entries(record: dict, snapshot: dict, task_number: int) -> list[dict]:
    task = next((item for item in record["tasks"] if item["number"] == task_number), None)
    if task is None:
        task = next(
            item for item in _new_record(snapshot)["tasks"] if item["number"] == task_number
        )
        record["tasks"].append(task)
    return task.setdefault("artifacts", [])


def _find_entry(entries: list[dict], number: int, filename: str) -> dict | None:
    """Prefer the entry for a saved file to one for an artifact that was never saved."""
    for entry in entries:
        name = saved_filename(entry)
        if name and (entry.get("number") == number or name == filename):
            return entry
    for entry in entries:
        name = entry.get("filename")
        if not entry.get("sha256") and (
            name == filename or (name is None and entry.get("number") == number)
        ):
            return entry
    return None


def _publish_artifact(source: Path, target: Path) -> None:
    if os.name == "nt":
        source.rename(target)
    else:
        os.link(source, target)


async def write_recovery(
    response: dict,
    destination: Path,
    download: Callable[[str], AsyncGenerator[bytes, None]],
    *,
    snapshot: dict | None = None,
    task_number: int | None = None,
) -> list[Path]:
    """Publish completed artifacts and update the record only after downloading the bytes."""
    destination.mkdir(parents=True, exist_ok=True)
    if destination.is_symlink():
        raise FileExistsError(
            f"Cannot save a recovery in a symbolic link at {destination.absolute()}"
        )
    record_path = destination / ("job.json" if snapshot is not None else "result.json")
    with TransferResource(TemporaryDirectory(dir=destination)) as directory:
        staged = Path(directory)
        artifacts = []
        numbers = set()
        for artifact in response["artifacts"]:
            number = artifact["number"]
            if type(number) is not int or number < 1:
                raise ValueError("The backend returned an invalid artifact number")
            stem = f"{task_number}-{number}" if task_number is not None else str(number)
            filename = stem + _filename_suffix(artifact, stem)
            if number in numbers:
                raise ValueError("The backend returned duplicate artifact numbers")
            numbers.add(number)
            url = artifact.get("url")
            if not isinstance(url, str) or not url:
                raise ValueError(f"The backend did not return a download URL for artifact {number}")
            checksum = await write_artifact(staged / filename, download(url))
            artifacts.append({"number": number, "filename": filename, "sha256": checksum})

        created = []
        with _lock_record(record_path):
            try:
                if snapshot is None:
                    record, entries = response["result"], []
                else:
                    record = _load_record(record_path, snapshot)
                    entries = _task_entries(record, snapshot, task_number)
                for artifact in artifacts:
                    source = staged / artifact["filename"]
                    entry = _find_entry(entries, artifact["number"], source.name)
                    recorded = saved_filename(entry) if entry is not None else None
                    if recorded:
                        artifact["filename"] = recorded
                    target = destination / artifact["filename"]
                    try:
                        _publish_artifact(source, target)
                        created.append(target)
                    except FileExistsError:
                        checksum = (
                            _file_sha256(target)
                            if target.is_file() and not target.is_symlink()
                            else None
                        )
                        if recorded and checksum == entry["sha256"]:
                            continue
                        if checksum != artifact["sha256"]:
                            raise FileExistsError(
                                f"Existing artifact at {target.absolute()} differs"
                            ) from None
                        if recorded:
                            raise ValueError(
                                f"Existing record for {recorded} has a different SHA-256"
                            ) from None
                    if entry is None:
                        entries.append(artifact)
                    else:
                        entry.update(filename=artifact["filename"], sha256=artifact["sha256"])
                _replace_record(record_path, record)
            except BaseException as failure:
                _remove_files(created, failure)
                raise
    return [*(destination / artifact["filename"] for artifact in artifacts), record_path]
