import mimetypes
import os
from pathlib import Path

import pytest

from gevanni.core import input_mime
from gevanni.core.media import extension_for_mime, mime_for_filename


@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.parametrize("uppercase", [False, True], ids=["lowercase", "uppercase"])
@pytest.mark.parametrize(
    ("extension", "mime_type"),
    [
        (".3gp", "video/3gpp"),
        (".3g2", "video/3gpp2"),
        (".apng", "image/apng"),
        (".jfif", "image/jpeg"),
        (".jp2", "image/jp2"),
        (".mkv", "video/matroska"),
        (".mka", "audio/matroska"),
        (".flv", "video/x-flv"),
        (".flac", "audio/flac"),
        (".m4a", "audio/mp4"),
        (".avi", "video/x-msvideo"),
        (".rtf", "application/rtf"),
        (".wav", "audio/x-wav"),
    ],
)
def test_input_filenames_determine_media_types(monkeypatch, extension, mime_type, uppercase):
    """Local filenames use fixed MIME associations regardless of host or extension case."""
    host_types = mimetypes.MimeTypes()
    host_types.add_type("application/x-host", extension)
    monkeypatch.setattr(mimetypes, "_db", host_types)
    filename = f"input{extension.upper() if uppercase else extension}"

    assert mime_for_filename(filename) == mime_type
    assert input_mime(Path(filename)) == mime_type


@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.skipif(os.name == "nt", reason="These names contain literal POSIX filename characters")
@pytest.mark.parametrize(
    "filename",
    [r"frame\.png", r"frame\.PNG", r"frame\.png.gz", "x:.pdf"],
)
def test_posix_input_filenames_follow_the_standard_library_parsing(tmp_path, filename):
    """POSIX filenames with literal backslashes and colons are read as this Python reads them.

    gevanni keeps its own extension table, but leaves filename parsing to the standard
    library's ``mimetypes``. The extensions in these names map to the same MIME type in
    both tables, so gevanni returns what the standard library returns on this Python.
    """
    source = tmp_path / filename
    source.touch()
    expected = mimetypes.MimeTypes().guess_type(filename)[0]

    assert mime_for_filename(filename) == expected
    assert input_mime(source) == expected


@pytest.mark.req("SP-GEVANNI-51")
@pytest.mark.parametrize(
    ("mime_type", "extension"),
    [
        ("video/3gpp", ".3gp"),
        ("video/3gpp2", ".3g2"),
        ("image/apng", ".apng"),
        ("audio/3gpp", ".3gp"),
        ("audio/3gpp2", ".3g2"),
        ("image/jpeg", ".jpg"),
        ("image/jpg", ".jpg"),
        ("image/jp2", ".jp2"),
        ("video/matroska", ".mkv"),
        ("audio/matroska", ".mka"),
        ("video/x-flv", ".flv"),
        ("audio/flac", ".flac"),
        ("audio/mp4", ".m4a"),
        ("audio/x-wav", ".wav"),
        ("audio/vnd.wave", ".wav"),
        ("application/rtf", ".rtf"),
        ("text/rtf", ".rtf"),
        ("video/x-msvideo", ".avi"),
        ("video/vnd.avi", ".avi"),
    ],
)
def test_output_media_types_determine_extensions(mime_type, extension):
    """Output MIME types have a preferred suffix even when multiple types share it."""
    assert extension_for_mime(mime_type) == extension


@pytest.mark.req("SP-GEVANNI-106")
@pytest.mark.parametrize(
    ("filename", "mime_type"),
    [
        ("archive.TGZ", "application/x-tar"),
        ("picture.svgz", "image/svg+xml"),
        ("picture.jpg.gz", "image/jpeg"),
        ("picture.jpg.GZ", "application/gzip"),
    ],
)
def test_compressed_filenames_determine_the_underlying_media_type(filename, mime_type):
    """Compressed suffixes preserve the existing underlying format and case rules."""
    assert mime_for_filename(filename) == mime_type
