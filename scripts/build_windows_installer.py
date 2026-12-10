"""Build an unsigned NSIS installer: python scripts/build_windows_installer.py X.Y.Z."""

import argparse
import os
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from check_package_words import report


def version(value: str) -> str:
    if re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", value) is None:
        raise argparse.ArgumentTypeError("version must have the form X.Y.Z (ASCII digits)")
    return value


def export_constraints(source: Path, output: Path) -> None:
    """Export runtime pins from the extracted release source."""
    # Preserve platform markers, including Windows-only dependencies on macOS.
    # The root package comes from the wheel embedded in the installer itself.
    subprocess.run(
        [
            "uv",
            "export",
            "--project",
            str(source),
            "--frozen",
            "--no-default-groups",
            "--extra",
            "server",
            "--extra",
            "media",
            "--no-emit-project",
            "--no-hashes",
            # The header records the command line, including paths of the build machine.
            "--no-header",
            "--format",
            "requirements.txt",
            "--output-file",
            str(output),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )


def build_wheel(source: Path, release: str, output: Path) -> None:
    """Build the extracted release source with its explicit hatch-vcs version."""
    subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(output.parent), str(source)],
        env={**os.environ, "SETUPTOOLS_SCM_PRETEND_VERSION": release},
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    with zipfile.ZipFile(output) as wheel:
        if "gevanni/skills/gevanni/SKILL.md" not in wheel.namelist():
            raise ValueError("The release wheel does not contain the Claude Code Skill SKILL.md.")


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
    wheel = output.with_name(f"gevanni-{args.version}-py3-none-any.whl")
    try:
        snapshot = subprocess.run(
            ["git", "-C", str(root), "archive", "--format=tar", f"refs/tags/v{args.version}"],
            check=True,
            capture_output=True,
        )
        # Keep one release tree for every build input, including NSIS's relative File paths.
        with TemporaryDirectory(prefix="gevanni-installer-") as directory:
            source = Path(directory)
            with tarfile.open(fileobj=BytesIO(snapshot.stdout)) as archive:
                archive.extractall(source, filter="data")
            export_constraints(source, constraints)
            build_wheel(source, args.version, wheel)
            # NSIS compresses what it embeds, so check the files before compiling them.
            sources = source / "installer" / "windows"
            embedded = [wheel, constraints, *sorted(p for p in sources.rglob("*") if p.is_file())]
            if report(embedded, source / "noren-words.txt") != 0:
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
                f"{switch}DWHEEL_FILE={wheel}",
                str(sources / "gevanni.nsi"),
            ]
            result = subprocess.run(command, check=False)
    except (OSError, ValueError, subprocess.CalledProcessError, tarfile.TarError) as exc:
        detail = (
            exc.stderr.decode(errors="replace")
            if isinstance(exc, subprocess.CalledProcessError)
            else str(exc)
        )
        print(f"Could not prepare release files for v{args.version}: {detail}", file=sys.stderr)
        return 1
    if result.returncode == 0:
        print(f"Built {output}")
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
