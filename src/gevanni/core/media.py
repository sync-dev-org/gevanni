"""Provider output content and MIME or extension information."""

import mimetypes
import re
from dataclasses import dataclass

_AUDIO_EXTENSIONS = {"audio/wav": ".wav", "audio/mp3": ".mp3", "audio/mpeg": ".mp3"}
_EXTENSION_SUFFIX = r"[a-zA-Z0-9]+(?:[._-][a-zA-Z0-9]+)*"


def mime_for_filename(filename: str) -> str | None:
    """Identify a filename using gevanni's MIME associations."""
    return _MIME_TYPES.guess_type(filename)[0]


def extension_for_mime(mime_type: str) -> str | None:
    """Return the preferred extension from the same table used for input filenames."""
    return _MIME_TYPES.guess_extension(mime_type)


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


# MIME associations from CPython 3.12.13 and 3.14.4, with gevanni's media additions.
# https://github.com/python/cpython/blob/v3.12.13/Lib/mimetypes.py
# https://github.com/python/cpython/blob/v3.14.4/Lib/mimetypes.py
# For each MIME, the first extension is preferred for output. When several MIME
# types share an extension, the last row determines its input MIME.
_EXTENSIONS_BY_MIME = {
    "application/epub+zip": (".epub",),
    "application/gzip": (".gz",),
    "application/json": (".json",),
    "application/manifest+json": (".webmanifest",),
    "application/msword": (".doc", ".dot", ".wiz"),
    "application/n-quads": (".nq",),
    "application/n-triples": (".nt",),
    "application/octet-stream": (".bin", ".a", ".dll", ".exe", ".o", ".obj", ".so"),
    "application/oda": (".oda",),
    "application/ogg": (".ogx",),
    "application/pdf": (".pdf",),
    "application/pkcs7-mime": (".p7c",),
    "application/postscript": (".ps", ".ai", ".eps"),
    "application/trig": (".trig",),
    "application/vnd.android.package-archive": (".apk",),
    "application/vnd.apple.mpegurl": (".m3u", ".m3u8"),
    "application/vnd.ms-excel": (".xls", ".xlb"),
    "application/vnd.ms-fontobject": (".eot",),
    "application/vnd.ms-powerpoint": (".ppt", ".pot", ".ppa", ".pps", ".pwz"),
    "application/vnd.oasis.opendocument.graphics": (".odg",),
    "application/vnd.oasis.opendocument.presentation": (".odp",),
    "application/vnd.oasis.opendocument.spreadsheet": (".ods",),
    "application/vnd.oasis.opendocument.text": (".odt",),
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": (".pptx",),
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": (".xlsx",),
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": (".docx",),
    "application/vnd.rar": (".rar",),
    "application/wasm": (".wasm",),
    "application/x-7z-compressed": (".7z",),
    "application/x-bcpio": (".bcpio",),
    "application/x-cpio": (".cpio",),
    "application/x-csh": (".csh",),
    "application/x-debian-package": (".deb",),
    "application/x-dvi": (".dvi",),
    "application/x-gtar": (".gtar",),
    "application/x-hdf": (".hdf",),
    "application/x-hdf5": (".h5",),
    "application/x-httpd-php": (".php",),
    "application/x-latex": (".latex",),
    "application/x-mif": (".mif",),
    "application/x-netcdf": (".cdf", ".nc"),
    "application/x-pkcs12": (".p12", ".pfx"),
    "application/x-pn-realaudio": (".ram",),
    "application/x-python-code": (".pyc", ".pyo"),
    "application/x-rpm": (".rpm",),
    "application/x-sh": (".sh",),
    "application/x-shar": (".shar",),
    "application/x-shockwave-flash": (".swf",),
    "application/x-sv4cpio": (".sv4cpio",),
    "application/x-sv4crc": (".sv4crc",),
    "application/x-tar": (".tar",),
    "application/x-tcl": (".tcl",),
    "application/x-tex": (".tex",),
    "application/x-texinfo": (".texi", ".texinfo"),
    "application/x-troff": (".roff", ".t", ".tr"),
    "application/x-troff-man": (".man",),
    "application/x-troff-me": (".me",),
    "application/x-troff-ms": (".ms",),
    "application/x-ustar": (".ustar",),
    "application/x-wais-source": (".src",),
    "application/xml": (".xsl", ".rdf", ".wsdl", ".xpdl"),
    "application/yaml": (".yaml", ".yml"),
    "application/zip": (".zip",),
    "audio/3gpp": (".3gp", ".3gpp"),
    "audio/3gpp2": (".3g2", ".3gpp2"),
    "audio/aac": (".aac", ".adts", ".loas", ".ass"),
    "audio/basic": (".au", ".snd"),
    "audio/flac": (".flac",),
    "audio/matroska": (".mka",),
    "audio/midi": (".midi", ".mid"),
    "audio/mp4": (".m4a",),
    "audio/mpeg": (".mp3", ".mp2"),
    "audio/ogg": (".ogg",),
    "audio/opus": (".opus",),
    "audio/vnd.wave": (".wav",),
    "audio/webm": (".weba",),
    "audio/x-aiff": (".aif", ".aifc", ".aiff"),
    "audio/x-pn-realaudio": (".ra",),
    "font/otf": (".otf",),
    "font/ttf": (".ttf",),
    "font/woff": (".woff",),
    "font/woff2": (".woff2",),
    "image/apng": (".apng",),
    "image/avif": (".avif",),
    "image/bmp": (".bmp",),
    "image/emf": (".emf",),
    "image/fits": (".fits",),
    "image/g3fax": (".g3",),
    "image/gif": (".gif",),
    "image/heic": (".heic",),
    "image/heif": (".heif",),
    "image/ief": (".ief",),
    "image/jp2": (".jp2",),
    "image/jpg": (".jpg",),
    "image/jpeg": (".jpg", ".jpe", ".jpeg", ".jfif"),
    "image/jpm": (".jpm",),
    "image/jpx": (".jpx",),
    "image/pict": (".pict", ".pct", ".pic"),
    "image/png": (".png",),
    "image/svg+xml": (".svg",),
    "image/t38": (".t38",),
    "image/tiff": (".tiff", ".tif"),
    "image/tiff-fx": (".tfx",),
    "image/vnd.microsoft.icon": (".ico",),
    "image/webp": (".webp",),
    "image/wmf": (".wmf",),
    "image/x-cmu-raster": (".ras",),
    "image/x-portable-anymap": (".pnm",),
    "image/x-portable-bitmap": (".pbm",),
    "image/x-portable-graymap": (".pgm",),
    "image/x-portable-pixmap": (".ppm",),
    "image/x-rgb": (".rgb",),
    "image/x-xbitmap": (".xbm",),
    "image/x-xpixmap": (".xpm",),
    "image/x-xwindowdump": (".xwd",),
    "message/rfc822": (".eml", ".mht", ".mhtml", ".nws"),
    "model/gltf+json": (".gltf",),
    "model/gltf-binary": (".glb",),
    "model/stl": (".stl",),
    "text/css": (".css",),
    "text/csv": (".csv",),
    "text/html": (".html", ".htm"),
    "text/javascript": (".js", ".mjs"),
    "text/markdown": (".md", ".markdown"),
    "text/n3": (".n3",),
    "text/plain": (".txt", ".bat", ".c", ".h", ".ksh", ".pl", ".srt"),
    "text/richtext": (".rtx",),
    "text/rtf": (".rtf",),
    "text/tab-separated-values": (".tsv",),
    "text/vtt": (".vtt",),
    "text/x-python": (".py",),
    "text/x-rst": (".rst",),
    "text/x-setext": (".etx",),
    "text/x-sgml": (".sgm", ".sgml"),
    "text/x-vcard": (".vcf",),
    "text/xml": (".xml",),
    "text/xul": (".xul",),
    "video/3gpp": (".3gp",),
    "video/3gpp2": (".3g2",),
    "video/matroska": (".mkv",),
    "video/matroska-3d": (".mk3d",),
    "video/mp4": (".mp4",),
    "video/mpeg": (".mpeg", ".m1v", ".mpa", ".mpe", ".mpg"),
    "video/ogg": (".ogv",),
    "video/quicktime": (".mov", ".qt"),
    "video/vnd.avi": (".avi",),
    "video/webm": (".webm",),
    "video/x-flv": (".flv",),
    "video/x-m4v": (".m4v",),
    "video/x-ms-wmv": (".wmv",),
    "video/x-sgi-movie": (".movie",),
    # Prefer the MIME associations that gevanni 0.50.2 used on Python 3.12.
    "application/rtf": (".rtf",),
    "audio/x-wav": (".wav",),
    "video/x-msvideo": (".avi",),
}


def _build_mime_types() -> mimetypes.MimeTypes:
    """Use the standard library's filename parsing with gevanni's associations."""
    mime_types = mimetypes.MimeTypes()
    for mapping in (*mime_types.types_map, *mime_types.types_map_inv):
        mapping.clear()
    for mime_type, extensions in _EXTENSIONS_BY_MIME.items():
        for extension in extensions:
            mime_types.add_type(mime_type, extension)
    return mime_types


_MIME_TYPES = _build_mime_types()
