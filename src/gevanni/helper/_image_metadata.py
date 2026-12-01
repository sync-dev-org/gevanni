"""Insert image metadata while copying the compressed image bytes unchanged."""

import io
import json
import struct
import zlib
from typing import Any


class ExifCapacityError(ValueError):
    """The entire Exif APP1 payload exceeds JPEG's 16-bit segment capacity."""


class ExifPreservationError(ValueError):
    """The writer cannot retain the image's thumbnail directory."""


def _png(data: bytes, text: bytes) -> bytes:
    body = b"gevanni\0\0\0\0\0" + text
    kind = b"iTXt"
    chunk = struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    chunks = [data[:8]]
    offset = 8
    while offset + 12 <= len(data):
        length = struct.unpack_from(">I", data, offset)[0]
        end = offset + length + 12
        if end > len(data):
            raise ValueError("Truncated PNG chunk")
        kind = data[offset + 4 : offset + 8]
        body = data[offset + 8 : end - 4]
        if struct.unpack_from(">I", data, end - 4)[0] != zlib.crc32(kind + body):
            raise ValueError("Invalid PNG checksum")
        if kind == b"IEND":
            return b"".join(chunks) + chunk + data[offset:]
        if not (kind in {b"tEXt", b"zTXt", b"iTXt"} and body.split(b"\0", 1)[0] == b"gevanni"):
            chunks.append(data[offset:end])
        offset = end
    raise ValueError("Missing PNG end chunk")


def _jpeg(data: bytes, text: bytes) -> bytes:
    from PIL import ExifTags, Image

    with Image.open(io.BytesIO(data)) as image:
        exif = image.getexif()
        if exif.get_ifd(ExifTags.IFD.IFD1):
            raise ExifPreservationError
        private = exif.get_ifd(0x8769)
        private[0x9286] = b"ASCII\0\0\0" + text
        # Keep an existing pointer so Pillow resolves nested Interop offsets
        # when serializing. A new Exif IFD needs the dictionary assigned here.
        if 0x8769 not in exif:
            exif[0x8769] = private
        encoded = exif.tobytes()
    # T.81: length includes its own two bytes, excluding the marker.
    if len(encoded) > 65533:
        raise ExifCapacityError
    app1 = b"\xff\xe1" + struct.pack(">H", len(encoded) + 2) + encoded
    segments = [data[:2]]
    offset = 2
    inserted = False
    while offset < len(data):
        start = offset
        if data[offset] != 0xFF:
            raise ValueError("Invalid JPEG marker")
        while offset < len(data) and data[offset] == 0xFF:
            offset += 1
        if offset >= len(data):
            break
        marker = data[offset]
        offset += 1
        if marker == 0xDA:
            # All scans (including progressive JPEG scans) remain a single
            # untouched tail. Do not interpret entropy-coded marker escapes.
            return b"".join(segments) + (b"" if inserted else app1) + data[start:]
        if marker in {0x00, 0xD8, 0xD9}:
            raise ValueError("Unexpected JPEG marker")
        if marker == 0x01 or 0xD0 <= marker <= 0xD7:
            segments.append(data[start:offset])
            continue
        length = struct.unpack_from(">H", data, offset)[0]
        end = offset + length
        if length < 2 or end > len(data):
            raise ValueError("Truncated JPEG segment")
        if marker == 0xE1 and data[offset + 2 : end].startswith(b"Exif\0\0"):
            if not inserted:
                segments.append(app1)
                inserted = True
        else:
            segments.append(data[start:end])
        offset = end
    raise ValueError("Missing JPEG scan")


def embed_metadata(data: bytes, record: dict[str, Any]) -> bytes:
    # Keep media optional, including for PNG's standard-library chunk writer.
    from PIL import Image  # noqa: F401

    payload = {**record, "schema": "gevanni.result", "schema_version": 3}
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return _png(data, json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8"))
    if data.startswith(b"\xff\xd8"):
        return _jpeg(data, json.dumps(payload, ensure_ascii=True, allow_nan=False).encode("ascii"))
    raise ValueError("Expected a PNG or JPEG image")
