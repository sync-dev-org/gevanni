"""Provider-independent media storage and take numbering."""

import json
import logging
import mimetypes
import os
import re
import tempfile
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from gevanni.jobs import Output
from gevanni.results import ExternalReceipt

_AUDIO_EXTENSIONS = {"audio/wav": ".wav", "audio/mp3": ".mp3", "audio/mpeg": ".mp3"}
_EXTENSION_SUFFIX = r"[a-zA-Z0-9]+(?:[._-][a-zA-Z0-9]+)*"
_ENTRY_NAME = re.compile(r"(G-[0-9]{4})_.+")


@dataclass(frozen=True)
class Media:
    mime_type: str | None
    data: bytes | None = None
    url: str | None = None
    extension_hint: str | None = None

    def __post_init__(self) -> None:
        if (self.data is None) == (self.url is None):
            raise ValueError("Media requires exactly one of data or url")

    @property
    def extension(self) -> str:
        mime_type = (self.mime_type or "").split(";", 1)[0]
        extension = _AUDIO_EXTENSIONS.get(mime_type) or mimetypes.guess_extension(mime_type)
        if extension is None and self.extension_hint is not None:
            if not re.fullmatch(rf"\.?{_EXTENSION_SUFFIX}", self.extension_hint):
                raise ValueError("Media extension must be a filename suffix")
            extension = "." + self.extension_hint.lstrip(".")
        if extension is None:
            raise ValueError(f"Unknown media MIME type: {self.mime_type}")
        return ".jpg" if mime_type == "image/jpeg" else extension


def next_take(output_dir: Path) -> int:
    takes = [0]
    if output_dir.is_dir():
        for child in output_dir.iterdir():
            match = re.fullmatch(r"v\d+-(\d+)", child.name)
            if child.is_dir() and match:
                takes.append(int(match[1]))
    return max(takes) + 1


async def save_media(
    job: Output,
    media: Sequence[Media],
    *,
    take: int,
    download: Callable[[str], Awaitable[bytes]],
) -> list[Path]:
    paths, _ = await save_outputs(job, media, take=take, download=download)
    return paths


def _output_entry_id(job: Output) -> str | None:
    match = _ENTRY_NAME.fullmatch(job.output_dir.parent.name)
    return match[1] if match is not None else None


def _output_identity(job: Output) -> str:
    return job.output_dir.parent.name if _output_entry_id(job) is not None else job.slug


def _output_stem(job: Output, take: int, *, cell: int | None = None) -> Path:
    identity = _output_identity(job)
    if cell is not None:
        folder = job.output_dir / f"c{cell}-v{job.version}-{take}"
        return folder / f"{identity}_c{cell}_v{job.version}-{take}"
    return job.output_dir / f"v{job.version}-{take}" / f"{identity}_v{job.version}-{take}"


def _saved_output_exists(job: Output, take: int, *, cell: int | None = None) -> bool:
    """Recognize generated files by the same stem, directory and suffix rules as saving."""
    stem = _output_stem(job, take, cell=cell)
    if not stem.parent.is_dir():
        return False
    identity = _output_identity(job)
    # Completion belongs to the folder, even after changing a G-entry alias or slug.
    suffix = re.escape(stem.name[len(identity) :])
    pattern = re.compile(
        rf"(?P<identity>.+){suffix}(?:-[1-9][0-9]*\.{_EXTENSION_SUFFIX}|\.external\.(?:json|yaml))"
    )
    for path in stem.parent.iterdir():
        match = pattern.fullmatch(path.name)
        if not path.is_file() or match is None:
            continue
        if _ENTRY_NAME.fullmatch(match["identity"]) is None:
            try:
                Output.filename_component(match["identity"])
            except ValueError:
                continue
        return True
    return False


async def save_outputs(
    job: Output,
    media: Sequence[Media],
    *,
    take: int,
    download: Callable[[str], Awaitable[bytes]],
    receipt: ExternalReceipt | None = None,
    request_id: str | None = None,
    cell: int | None = None,
    reuse: bool = False,
) -> tuple[list[Path], ExternalReceipt | None]:
    """Reserve one take and store its media and external delivery receipt together."""
    stem = _output_stem(job, take, cell=cell)
    paths = [
        stem.parent / f"{stem.name}-{batch}{item.extension}"
        for batch, item in enumerate(media, start=1)
    ]
    _make_output_dir(stem.parent, exist_ok=cell is not None or reuse)
    for item, path in zip(media, paths, strict=True):
        if reuse and path.is_file():
            continue
        data = item.data if item.data is not None else await download(item.url)
        _save_file(path, data)
    if receipt is not None:
        path = stem.parent / f"{stem.name}.external.json"
        if not (reuse and path.is_file()):
            content = json.dumps(
                {
                    "request_id": request_id,
                    "status": "completed",
                    "destination": receipt.destination,
                    "metadata": receipt.metadata,
                },
                ensure_ascii=False,
                allow_nan=False,
                indent=2,
            )
            _save_file(path, (content + "\n").encode("utf-8"))
        receipt = replace(receipt, file_path=path)
    return paths, receipt


def _sync_directory(path: Path) -> None:
    """Sync directory entries on platforms that support opening directories."""
    if os.name == "nt":
        return
    descriptor = os.open(path, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _make_output_dir(path: Path, *, exist_ok: bool = False) -> None:
    """Create output folders and sync each new entry in its parent directory."""
    try:
        path.mkdir()
    except FileNotFoundError:
        _make_output_dir(path.parent, exist_ok=True)
        _make_output_dir(path, exist_ok=exist_ok)
    except FileExistsError:
        if not exist_ok or not path.is_dir():
            raise
    else:
        _sync_directory(path.parent)


def _save_file(path: Path, data: bytes) -> None:
    """Expose a complete file atomically and never replace an existing output."""
    file = tempfile.NamedTemporaryFile(  # noqa: SIM115 -- cleanup must follow the file context
        dir=path.parent, prefix=".gevanni-", delete=False
    )
    temporary = Path(file.name)
    try:
        with file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.link(temporary, path)
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError as error:
            logging.getLogger(__name__).warning(
                "Unable to remove temporary output file %s: %s", temporary, error
            )
    _sync_directory(path.parent)
