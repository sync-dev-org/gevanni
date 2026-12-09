"""Build an unsigned NSIS installer: python scripts/build_windows_installer.py X.Y.Z."""

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from check_package_words import report


def version(value: str) -> str:
    if re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", value) is None:
        raise argparse.ArgumentTypeError("version must have the form X.Y.Z (ASCII digits)")
    return value


def export_constraints(root: Path, release: str, output: Path) -> None:
    """Export runtime pins from the release tag, independent of the working tree."""
    with TemporaryDirectory(prefix="gevanni-installer-") as directory:
        for name in ("pyproject.toml", "uv.lock"):
            result = subprocess.run(
                ["git", "-C", str(root), "show", f"refs/tags/v{release}:{name}"],
                check=True,
                capture_output=True,
            )
            (Path(directory) / name).write_bytes(result.stdout)
        # Preserve platform markers, including Windows-only dependencies on macOS.
        # The root package comes from the public Git tag in the installer itself.
        subprocess.run(
            [
                "uv",
                "export",
                "--project",
                directory,
                "--frozen",
                "--no-default-groups",
                "--extra",
                "server",
                "--extra",
                "media",
                "--no-emit-project",
                "--no-hashes",
                "--format",
                "requirements.txt",
                "--output-file",
                str(output),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )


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
    constraints = output.with_name(f"gevanni-{args.version}-constraints.txt")
    try:
        export_constraints(root, args.version, constraints)
    except (OSError, subprocess.CalledProcessError) as exc:
        detail = (
            exc.stderr.decode(errors="replace")
            if isinstance(exc, subprocess.CalledProcessError)
            else str(exc)
        )
        print(f"Could not export dependencies for v{args.version}: {detail}", file=sys.stderr)
        return 1
    # NSIS compresses what it embeds, so check the embedded files before compiling them.
    sources = root / "installer" / "windows"
    embedded = [constraints, *sorted(p for p in sources.rglob("*") if p.is_file())]
    if report(embedded, root / "noren-words.txt") != 0:
        print("Did not build the installer.", file=sys.stderr)
        return 1
    # The POSIX compiler uses '-' for the documented Windows '/' switches.
    switch = "/" if os.name == "nt" else "-"
    command = [
        compiler,
        f"{switch}WX",
        f"{switch}V4",
        f"{switch}DVERSION={args.version}",
        f"{switch}DOUTPUT_FILE={output}",
        f"{switch}DCONSTRAINTS_FILE={constraints}",
        str(root / "installer" / "windows" / "gevanni.nsi"),
    ]
    result = subprocess.run(command, check=False)
    if result.returncode == 0:
        print(f"Built {output}")
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
