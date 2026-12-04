"""Build an unsigned NSIS installer: python scripts/build_windows_installer.py X.Y.Z."""

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path


def version(value: str) -> str:
    if re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", value) is None:
        raise argparse.ArgumentTypeError("version must have the form X.Y.Z (ASCII digits)")
    return value


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", type=version)
    args = parser.parse_args()
    compiler = shutil.which("makensis")
    if compiler is None:
        print(
            "makensis was not found. Install NSIS (brew install nsis on macOS) "
            "and add makensis to PATH.",
            file=sys.stderr,
        )
        return 1
    root = Path(__file__).resolve().parents[1]
    output = root / "dist" / f"gevanni-{args.version}-setup.exe"
    output.parent.mkdir(parents=True, exist_ok=True)
    # The POSIX compiler uses '-' for the documented Windows '/' switches.
    switch = "/" if os.name == "nt" else "-"
    command = [
        compiler,
        f"{switch}WX",
        f"{switch}V4",
        f"{switch}DVERSION={args.version}",
        f"{switch}DOUTPUT_FILE={output}",
        str(root / "installer" / "windows" / "gevanni.nsi"),
    ]
    result = subprocess.run(command, check=False)
    if result.returncode == 0:
        print(f"Built {output}")
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
