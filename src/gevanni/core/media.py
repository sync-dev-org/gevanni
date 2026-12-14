"""Provider output content and MIME or extension information."""

import mimetypes
import re
from dataclasses import dataclass

_AUDIO_EXTENSIONS = {"audio/wav": ".wav", "audio/mp3": ".mp3", "audio/mpeg": ".mp3"}
_EXTENSION_SUFFIX = r"[a-zA-Z0-9]+(?:[._-][a-zA-Z0-9]+)*"
# Keep one built-in table independent of host files and registry entries.
_MIME_TYPES = mimetypes.MimeTypes()


def mime_for_filename(filename: str) -> str | None:
    """Identify a filename using Python's built-in and common MIME associations."""
    return _MIME_TYPES.guess_type(filename, strict=False)[0]


def extension_for_mime(mime_type: str) -> str | None:
    """Choose an extension from the same portable table used for input filenames."""
    return _MIME_TYPES.guess_extension(mime_type, strict=False)


@dataclass(frozen=True)
class Media:
    mime_type: str | None
    data: bytes | None = None
    url: str | None = None
    extension_hint: str | None = None
    _authenticated_download: bool = False

    def __post_init__(self) -> None:
        if (self.data is None) == (self.url is None):
            raise ValueError("Media requires exactly one of data or url")

    @property
    def extension(self) -> str:
        mime_type = (self.mime_type or "").split(";", 1)[0]
        extension = _AUDIO_EXTENSIONS.get(mime_type) or extension_for_mime(mime_type)
        if extension is None and self.extension_hint is not None:
            if not re.fullmatch(rf"\.?{_EXTENSION_SUFFIX}", self.extension_hint):
                raise ValueError("Media extension must be a filename suffix")
            extension = "." + self.extension_hint.lstrip(".")
        if extension is None:
            raise ValueError(f"Unknown media MIME type: {self.mime_type}")
        return ".jpg" if mime_type == "image/jpeg" else extension
