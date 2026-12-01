"""Embed and store complete task outputs; lend files for the full HTTP response."""

import asyncio
import io
import shutil
from contextlib import suppress
from pathlib import Path

from starlette.responses import FileResponse, Response

from gevanni.core import Media
from gevanni.helper import build_result_record, embed_result_metadata
from gevanni.server.paths import resolve_path


async def file_work(function, *args, **kwargs):
    """Drain file work before cancellation releases execution capacity."""
    task = asyncio.create_task(asyncio.to_thread(function, *args, **kwargs))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        with suppress(Exception):
            await task
        raise


def extension(artifact):
    """Use the original format information, with a binary name for unknown formats."""
    try:
        return Media(
            artifact.get("mime_type"), data=b"", extension_hint=artifact.get("extension_hint")
        ).extension
    except ValueError:
        return ".bin"


def _export_path(root, path):
    resolved = resolve_path(root, path)
    if any(part.is_symlink() for part in (path, *path.parents)):
        raise ValueError("Export destinations must not use symlinks")
    return resolved


def export_artifacts(store, root, record, directory):
    """Copy recorded bytes to new files, never writing through a store lease."""
    if Path(directory).is_absolute():
        raise ValueError("Export directory must be relative to the service root")
    destination = _export_path(root, root / directory / record["id"])
    planned = [
        (destination / f"{task['number']}-{artifact['number']}{extension(artifact)}", artifact)
        for task in sorted(record["tasks"], key=lambda task: task["number"])
        for artifact in sorted(task["artifacts"], key=lambda artifact: artifact["number"])
        if "digest" in artifact
    ]
    for path, _ in planned:
        _export_path(root, path)
        if path.exists():
            raise FileExistsError("Export file already exists")
    if not planned:
        return []
    destination.mkdir(parents=True, exist_ok=True)
    created = []
    try:
        for path, artifact in planned:
            _export_path(root, path)
            with (
                store.materialize(
                    artifact["digest"].removeprefix("sha256:"), suffix=extension(artifact)
                ) as source,
                source.open("rb") as incoming,
                path.open("xb") as outgoing,
            ):
                created.append(path)
                shutil.copyfileobj(incoming, outgoing)
    except BaseException:
        for path in created:
            path.unlink(missing_ok=True)
        raise
    return [path.relative_to(root).as_posix() for path, _ in planned]


def store_artifacts(store, record, task, job, result, *, secrets=()):
    """Put all bytes before committing completion; never edit borrowed files."""
    artifacts, warnings = [], []
    embedded_record = None
    for number, artifact in enumerate(result.artifacts, 1):
        data = artifact.data
        if (artifact.mime_type or "").startswith("image/"):
            try:
                if embedded_record is None:
                    embedded_record = build_result_record(
                        job,
                        result,
                        provider=record["provider"],
                        secrets=secrets,
                        store=store,
                        submitted_at=result.metadata.get("submitted_at")
                        or (task["attempts"][-1]["started_at"] if task["attempts"] else None),
                        completed_at=task["completed_at"],
                        input_files=task.get("input_files"),
                    )
                report = embed_result_metadata(data, embedded_record, secrets=secrets)
                data = report.data
                warnings.extend({"message": w.message} for w in report.warnings)
            except Exception as error:
                warnings.append(
                    {"message": f"Could not write image metadata ({type(error).__name__})"}
                )
        saved = store.put(io.BytesIO(data))
        artifacts.append(
            {
                "number": number,
                "digest": "sha256:" + saved.sha256,
                "mime_type": artifact.mime_type,
                "size_bytes": saved.size,
                "extension_hint": artifact.extension_hint,
            }
        )
    if result.receipt:
        artifacts.append(
            {
                "number": len(artifacts) + 1,
                "receipt": {
                    "destination": result.receipt.destination,
                    "metadata": result.receipt.metadata,
                },
            }
        )
    return artifacts, warnings


class ArtifactResponse(Response):
    """The path lease covers headers, body, ranges, disconnects and send errors."""

    def __init__(self, store, artifact, *, filename):
        super().__init__()
        self.store, self.artifact, self.filename = store, artifact, filename

    async def __call__(self, scope, receive, send):
        with self.store.materialize(
            self.artifact["digest"].removeprefix("sha256:"), suffix=extension(self.artifact)
        ) as path:
            response = FileResponse(
                path,
                media_type=self.artifact["mime_type"] or "application/octet-stream",
                filename=self.filename,
                content_disposition_type="inline",
            )
            await response(scope, receive, send)
