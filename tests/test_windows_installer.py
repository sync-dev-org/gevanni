"""Build the Windows installer from a versioned NSIS script."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "scripts" / "build_windows_installer.py"


@pytest.mark.req("SP-GEVANNI-142")
@pytest.mark.parametrize("version", ["v1.2.3", "1.2", "1.2.3-rc1", "1.2.3/../../x", "１.２.３"])
def test_installer_rejects_invalid_version_before_compiling(tmp_path, version):
    """Only an ASCII X.Y.Z version reaches the compiler."""
    result = subprocess.run(
        [sys.executable, str(BUILD), version],
        env={**os.environ, "PATH": str(tmp_path)},
        text=True,
        capture_output=True,
    )
    assert result.returncode != 0
    assert "X.Y.Z" in result.stderr


@pytest.mark.req("SP-GEVANNI-142")
def test_installer_explains_missing_compiler(tmp_path):
    """A missing makensis stops the build with installation guidance."""
    result = subprocess.run(
        [sys.executable, str(BUILD), "1.2.3"],
        env={**os.environ, "PATH": str(tmp_path)},
        text=True,
        capture_output=True,
    )
    assert result.returncode != 0
    assert "makensis" in result.stderr
    assert "NSIS" in result.stderr


@pytest.mark.req("SP-GEVANNI-142")
@pytest.mark.parametrize("version", ["0.0.0", "12.34.56"])
def test_build_installer_uses_version_for_source_and_exe(tmp_path, version):
    """The real compiler builds an EXE installing the same version's public Git tag."""
    compiler = shutil.which("makensis")
    if compiler is None:
        pytest.skip("makensis is not installed")
    root = tmp_path / "source with spaces"
    (root / "scripts").mkdir(parents=True)
    shutil.copy2(BUILD, root / "scripts" / BUILD.name)
    shutil.copytree(ROOT / "installer", root / "installer")
    result = subprocess.run(
        [sys.executable, str(root / "scripts" / BUILD.name), version],
        cwd=tmp_path,
        text=True,
        capture_output=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    output = root / "dist" / f"gevanni-{version}-setup.exe"
    assert output.read_bytes().startswith(b"MZ")
    assert f"git+https://github.com/sync-dev-org/gevanni.git@v{version}" in result.stdout
    assert "gevanni[server,media]" in result.stdout
    assert "warnings" not in result.stderr.lower()
