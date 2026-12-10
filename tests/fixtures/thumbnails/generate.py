"""Regenerate the small, synthetic videos with ffmpeg; tests only read the saved files."""

import struct
import subprocess
from pathlib import Path

DIRECTORY = Path(__file__).parent
COLORS = [
    (255, 0, 0),
    (255, 0, 255),
    (0, 255, 0),
    (0, 255, 255),
    (0, 0, 255),
    (255, 255, 255),
    (255, 255, 0),
]
CODECS = {
    "h264.mp4": ["-c:v", "libx264", "-g", "1", "-bf", "0", "-pix_fmt", "yuv420p"],
    "hevc.mp4": [
        "-c:v",
        "libx265",
        "-x265-params",
        "pools=1:frame-threads=1:log-level=error",
        "-tag:v",
        "hvc1",
        "-pix_fmt",
        "yuv420p",
    ],
    "vp9.webm": ["-c:v", "libvpx-vp9", "-pix_fmt", "yuv420p"],
    "prores.mov": ["-c:v", "prores_ks", "-profile:v", "0", "-pix_fmt", "yuv422p10le"],
}


def generate():
    for duration in (2, 6):
        frames = b"".join(
            bytes(COLORS[index] if index < len(COLORS) else (0, 0, 0)) * (160 * 90)
            for index in range(duration * 4)
        )
        for name, options in CODECS.items():
            target = DIRECTORY / f"{duration}s-{name}"
            subprocess.run(
                [
                    "ffmpeg",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-y",
                    "-f",
                    "rawvideo",
                    "-pixel_format",
                    "rgb24",
                    "-video_size",
                    "160x90",
                    "-framerate",
                    "4",
                    "-i",
                    "pipe:0",
                    "-an",
                    "-threads",
                    "1",
                    *options,
                    "-movflags",
                    "+faststart",
                    str(target),
                ],
                input=frames,
                check=True,
            )

    # Keep the complete index but only the first sample: seeking to 0.5s cannot decode.
    data = (DIRECTORY / "2s-h264.mp4").read_bytes()
    stsz = data.index(b"stsz")
    sample_size = struct.unpack_from(">I", data, stsz + 8)[0]
    if not sample_size:
        sample_size = struct.unpack_from(">I", data, stsz + 16)[0]
    mdat = data.index(b"mdat")
    (DIRECTORY / "first-frame-only.mp4").write_bytes(data[: mdat + 4 + sample_size])


if __name__ == "__main__":
    generate()
