"""Bounded, expiring storage for the standard server's file inputs and results."""

import json
import logging
import re
import shutil
from collections import Counter
from collections.abc import AsyncIterator, Callable, Iterable
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock
from time import time
from typing import Literal
from uuid import uuid4

from gevanni.server.contracts import ResultAcknowledgement, ResultDelivery
from gevanni.server.failures import CAPACITY_EXCEEDED_MESSAGE, ResultDeliveryError

_TTL = 24 * 60 * 60
_KEY = re.compile(r"[0-9a-f]{32}")
_LOG = logging.getLogger(__name__)


class CacheCapacityError(ResultDeliveryError):
    def __init__(self) -> None:
        super().__init__(CAPACITY_EXCEEDED_MESSAGE, reason="capacity_exceeded")


@dataclass(frozen=True)
class CacheEntry:
    key: str
    path: Path
    kind: Literal["input", "artifact"]
    written_at: float
    size: int
    mime_type: str | None
    filename: str | None
    extension_hint: str | None
    digest: str | None


@dataclass(frozen=True)
class _IncomingFile:
    chunks: AsyncIterator[bytes]
    mime_type: str | None
    filename: str | None = None
    extension_hint: str | None = None


class DiskCache:
    """Publish complete streams, retaining files held by playing or queued jobs."""

    def __init__(
        self,
        root: Path,
        *,
        max_bytes: int,
        artifact_url: Callable[[str], str],
        clock: Callable[[], float] = time,
    ) -> None:
        if max_bytes < 1:
            raise ValueError("Cache capacity must be positive")
        self._root = root
        self._max_bytes = max_bytes
        self._artifact_url = artifact_url
        self._clock = clock
        self._lock = RLock()
        self._entries: dict[str, CacheEntry] = {}
        self._readers: Counter[str] = Counter()
        self._used = 0
        root.mkdir(parents=True, exist_ok=True)
        for directory in root.iterdir():
            if not directory.is_dir() or directory.is_symlink():
                continue
            if directory.name.startswith(".pending-"):
                shutil.rmtree(directory)
                continue
            if _KEY.fullmatch(directory.name):
                key = directory.name
                with (directory / "metadata.json").open(encoding="utf-8") as source:
                    entry = CacheEntry(key, directory / key, **json.load(source))
                self._entries[key] = entry
                self._used += entry.size
        self.sweep()

    async def __call__(self, delivery: ResultDelivery) -> ResultAcknowledgement:
        files = (
            _IncomingFile(value.chunks, value.mime_type, extension_hint=value.extension_hint)
            for value in delivery.artifacts
        )
        entries = await self._store(files, kind="artifact")
        return ResultAcknowledgement(tuple(self._artifact_url(entry.key) for entry in entries))

    async def store_input(
        self, chunks: AsyncIterator[bytes], *, filename: str, mime_type: str
    ) -> CacheEntry:
        (entry,) = await self._store((_IncomingFile(chunks, mime_type, filename),), kind="input")
        return entry

    def open_input(self, key: str):
        return self._open(key, kind="input")

    def open_artifact(self, key: str):
        return self._open(key, kind="artifact")

    @contextmanager
    def _open(self, key: str, *, kind: Literal["input", "artifact"]):
        with self._lock:
            entry = self._entries.get(key)
            if entry is None or entry.kind != kind:
                raise FileNotFoundError(key)
            if self._expired(entry, self._clock()):
                self._delete_if_unused(entry)
                raise FileNotFoundError(key)
            self._readers[key] += 1
        try:
            yield entry
        finally:
            with self._lock:
                self._readers[key] -= 1
                if not self._readers[key]:
                    del self._readers[key]
                    if self._expired(entry, self._clock()):
                        self._delete_if_unused(entry)

    @staticmethod
    def _expired(entry: CacheEntry, now: float) -> bool:
        return now >= entry.written_at + _TTL

    def sweep(self) -> None:
        """Delete expired entries after their last reader has released them."""
        with self._lock:
            now = self._clock()
            for entry in tuple(self._entries.values()):
                if self._expired(entry, now):
                    self._delete_if_unused(entry)

    def _delete_if_unused(self, entry: CacheEntry) -> None:
        if self._readers[entry.key]:
            return
        try:
            shutil.rmtree(entry.path.parent)
        except FileNotFoundError:
            pass
        except OSError:
            _LOG.warning("Could not remove an expired file from the server cache")
            return
        del self._entries[entry.key]
        self._used -= entry.size

    def _reserve(self, size: int) -> None:
        with self._lock:
            if self._used + size > self._max_bytes:
                self.sweep()
            if self._used + size > self._max_bytes:
                raise CacheCapacityError()
            self._used += size

    async def _store(
        self,
        files: Iterable[_IncomingFile],
        *,
        kind: Literal["input", "artifact"],
    ) -> list[CacheEntry]:
        entries = []
        moved = []
        with TemporaryDirectory(prefix=".pending-", dir=self._root) as temporary:
            directory = Path(temporary)
            try:
                for file in files:
                    entries.append(await self._write(directory, file, kind=kind))
                with self._lock:
                    for entry in entries:
                        (directory / entry.key).rename(entry.path.parent)
                        moved.append(entry)
                    self._entries.update((entry.key, entry) for entry in entries)
            except BaseException:
                with self._lock:
                    for entry in moved:
                        shutil.rmtree(entry.path.parent)
                    self._used -= sum(entry.size for entry in entries)
                raise
        return entries

    async def _write(
        self,
        directory: Path,
        incoming: _IncomingFile,
        *,
        kind: Literal["input", "artifact"],
    ) -> CacheEntry:
        key = uuid4().hex
        staged = directory / key
        staged.mkdir()
        size = 0
        digest = sha256() if kind == "input" else None
        try:
            with (staged / key).open("xb") as destination:
                async for chunk in incoming.chunks:
                    self._reserve(len(chunk))
                    size += len(chunk)
                    destination.write(chunk)
                    if digest is not None:
                        digest.update(chunk)
            metadata = {
                "kind": kind,
                "written_at": self._clock(),
                "size": size,
                "mime_type": incoming.mime_type,
                "filename": incoming.filename,
                "extension_hint": incoming.extension_hint,
                "digest": f"sha256:{digest.hexdigest()}" if digest is not None else None,
            }
            (staged / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
            return CacheEntry(key, self._root / key / key, **metadata)
        except BaseException:
            with self._lock:
                self._used -= size
            raise
