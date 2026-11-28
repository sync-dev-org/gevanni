"""Provider-independent media storage and take numbering."""

import mimetypes
import re
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from gevanni.jobs import OutputJob

_AUDIO_EXTENSIONS = {"audio/wav": ".wav", "audio/mp3": ".mp3", "audio/mpeg": ".mp3"}


@dataclass(frozen=True)
class Media:
    mime_type: str
    data: bytes | None = None
    url: str | None = None

    def __post_init__(self) -> None:
        if (self.data is None) == (self.url is None):
            raise ValueError("Media requires exactly one of data or url")

    @property
    def extension(self) -> str:
        mime_type = self.mime_type.split(";", 1)[0]
        extension = _AUDIO_EXTENSIONS.get(mime_type) or mimetypes.guess_extension(mime_type)
        if extension is None:
            raise ValueError(f"Unknown media MIME type: {self.mime_type}")
        return ".jpg" if self.mime_type == "image/jpeg" else extension


def next_take(output_dir: Path) -> int:
    takes = [0]
    if output_dir.is_dir():
        for child in output_dir.iterdir():
            match = re.fullmatch(r"v\d+-(\d+)", child.name)
            if child.is_dir() and match:
                takes.append(int(match[1]))
    return max(takes) + 1


async def save_media(
    job: OutputJob,
    media: Sequence[Media],
    *,
    take: int,
    download: Callable[[str], Awaitable[bytes]],
) -> list[Path]:
    directory = job.output_dir / f"v{job.version}-{take}"
    paths = [
        directory / f"{job.slug}_v{job.version}-{take}-{batch}{item.extension}"
        for batch, item in enumerate(media, start=1)
    ]
    directory.mkdir(parents=True, exist_ok=False)
    for item, path in zip(media, paths, strict=True):
        data = item.data if item.data is not None else await download(item.url)
        with path.open("xb") as file:
            file.write(data)
    return paths
