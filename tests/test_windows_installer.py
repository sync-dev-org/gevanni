"""Build the Windows installer from a versioned NSIS script."""

import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "scripts" / "build_windows_installer.py"
CHECK = ROOT / "scripts" / "check_package_words.py"
# A fictional word list; the real list stays out of public files.
WORD = "Quillfeather Labs"


@pytest.fixture
def installer_source(tmp_path):
    if shutil.which("makensis") is None:
        pytest.skip("makensis is not installed")
    root = tmp_path / "source with spaces"
    (root / "scripts").mkdir(parents=True)
    for script in (BUILD, CHECK):
        shutil.copy2(script, root / "scripts" / script.name)
    shutil.copytree(ROOT / "installer", root / "installer")
    (root / "noren-words.txt").write_text(f"{WORD}\n", encoding="utf-8")
    for name in ("pyproject.toml", "uv.lock"):
        shutil.copy2(ROOT / name, root / name)
    for args in (
        ["init", "--quiet"],
        ["config", "user.name", "Installer test"],
        ["config", "user.email", "installer@example.invalid"],
        ["config", "commit.gpgsign", "false"],
        ["config", "core.hooksPath", str(tmp_path / "no-hooks")],
        ["add", "pyproject.toml", "uv.lock"],
        ["commit", "--quiet", "-m", "Release dependencies"],
    ):
        subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)
    return root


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
@pytest.mark.req("SP-GEVANNI-144")
@pytest.mark.parametrize("version", ["0.0.0", "12.34.56"])
def test_build_installer_uses_version_for_source_and_exe(tmp_path, installer_source, version):
    """The EXE installs the public tag with its locked runtime dependencies, including Windows."""
    root = installer_source
    subprocess.run(["git", "-C", str(root), "tag", f"v{version}"], check=True)
    locked = tomllib.loads((root / "uv.lock").read_text(encoding="utf-8"))
    pins = {
        package["name"]: package["version"] for package in locked["package"] if "version" in package
    }
    # Neither a later checkout nor an uncommitted lock may change the release's pins.
    (root / "uv.lock").write_text("not a lockfile", encoding="utf-8")
    (root / "pyproject.toml").write_text("not project metadata", encoding="utf-8")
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
    constraints_path = root / "dist" / f"gevanni-{version}-constraints.txt"
    constraints = constraints_path.read_text(encoding="utf-8")
    requirements = [
        line for line in constraints.splitlines() if line and not line.lstrip().startswith("#")
    ]
    for name in ("fastapi", "opentelemetry-api", "uvicorn", "pillow", "opencv-python-headless"):
        assert f"{name}=={pins[name]}" in requirements
    assert f"colorama=={pins['colorama']} ; sys_platform == 'win32'" in requirements
    assert not any(
        line.startswith(("gevanni", "-e ", "pytest", "ruff", "tach")) for line in requirements
    )
    assert all("==" in line for line in requirements)
    assert "--hash" not in constraints
    # The compiler must embed the exported file and pass it to the actual install command.
    assert 'File: "gevanni-' + version + '-constraints.txt"->"constraints.txt"' in result.stdout
    assert 'tool install --reinstall --constraints "$PLUGINSDIR\\constraints.txt"' in result.stdout
    assert 'Function: "ValidateToolBin"' in result.stdout
    assert 'GetFileAttributesW(w "$ToolBin\\gev.exe")' in result.stdout
    assert 'IfFileExists: "$ToolBin\\gev.exe"' not in result.stdout
    assert "warnings" not in result.stderr.lower()


@pytest.mark.req("SP-GEVANNI-144")
@pytest.mark.parametrize("failure", ["missing-tag", "invalid-lock"])
def test_build_installer_stops_without_release_dependencies(tmp_path, installer_source, failure):
    """An unavailable or unreadable release lock cannot produce an unconstrained installer."""
    root = installer_source
    if failure == "invalid-lock":
        (root / "uv.lock").write_text("invalid lock", encoding="utf-8")
        subprocess.run(["git", "-C", str(root), "commit", "-am", "Invalid lock"], check=True)
        subprocess.run(["git", "-C", str(root), "tag", "v1.2.3"], check=True)
    result = subprocess.run(
        [sys.executable, str(root / "scripts" / BUILD.name), "1.2.3"],
        cwd=tmp_path,
        text=True,
        capture_output=True,
    )
    assert result.returncode != 0
    assert not (root / "dist" / "gevanni-1.2.3-setup.exe").exists()
    assert "uv.lock" in result.stderr or "v1.2.3" in result.stderr


@pytest.mark.req("SP-GEVANNI-149")
@pytest.mark.parametrize("source", ["installer-file", "constraints"])
def test_build_installer_checks_embedded_files_before_compiling(tmp_path, installer_source, source):
    """A listed word in an embedded file stops the build before makensis, without the word."""
    root = installer_source
    subprocess.run(["git", "-C", str(root), "tag", "v1.2.3"], check=True)
    if source == "installer-file":
        script = root / "installer" / "windows" / "gevanni.nsi"
        lines = script.read_text(encoding="utf-8").splitlines()
        script.write_text("\n".join([*lines, f"; {WORD.upper()}"]) + "\n", encoding="utf-8")
        location = f"{script} at line {len(lines) + 1}."
        word = WORD
    else:
        # The release's constraints pin fastapi, so a list naming it must stop the build.
        word = "FastAPI"
        (root / "noren-words.txt").write_text(f"{word}\n", encoding="utf-8")
        location = f"{root / 'dist' / 'gevanni-1.2.3-constraints.txt'} at line "
    result = subprocess.run(
        [sys.executable, str(root / "scripts" / BUILD.name), "1.2.3"],
        cwd=tmp_path,
        text=True,
        capture_output=True,
    )
    assert result.returncode != 0
    assert not (root / "dist" / "gevanni-1.2.3-setup.exe").exists()
    assert f"Forbidden word in {location}" in result.stdout
    assert word.casefold() not in (result.stdout + result.stderr).casefold()


@pytest.mark.req("SP-GEVANNI-149")
def test_build_installer_requires_word_list(tmp_path, installer_source):
    """Without the word list the embedded files cannot be checked, so no installer is built."""
    root = installer_source
    subprocess.run(["git", "-C", str(root), "tag", "v1.2.3"], check=True)
    (root / "noren-words.txt").unlink()
    result = subprocess.run(
        [sys.executable, str(root / "scripts" / BUILD.name), "1.2.3"],
        cwd=tmp_path,
        text=True,
        capture_output=True,
    )
    assert result.returncode != 0
    assert not (root / "dist" / "gevanni-1.2.3-setup.exe").exists()
    assert "Could not read the word list" in result.stderr


@pytest.fixture
def tool_bin_probe(tmp_path):
    compiler = shutil.which("makensis")
    if compiler is None:
        pytest.skip("makensis is not installed")
    source = (ROOT / "installer" / "windows" / "gevanni.nsi").read_text(encoding="utf-8")
    functions = []
    for name in ("ReadToolBin", "ValidateToolBin"):
        match = re.search(rf"^Function {name}\n.*?^FunctionEnd", source, re.M | re.S)
        assert match is not None
        functions.append(match.group())
    script = tmp_path / "probe.nsi"
    script.write_text(
        r"""Unicode true
RequestExecutionLevel user
SilentInstall silent
!include "LogicLib.nsh"
!include "TextFunc.nsh"
Name "gevanni installer path test"
OutFile "probe.exe"
Var UvExe
Var ToolBin
Var ExitCode
"""
        + "\n".join(functions)
        + r"""
Section
  ReadEnvStr $ToolBin "GEVANNI_TEST_TOOL_BIN"
  ${If} $ToolBin == ""
    ReadEnvStr $UvExe "GEVANNI_TEST_UV"
    Call ReadToolBin
    ${If} $ExitCode != "0"
      SetErrorLevel 2
      Quit
    ${EndIf}
  ${EndIf}
  FileOpen $9 "$EXEDIR\tool-bin.txt" w
  FileWriteUTF16LE /BOM $9 "$ToolBin"
  FileClose $9
  Call ValidateToolBin
  IfErrors invalid
  SetErrorLevel 0
  Goto done
  invalid:
  SetErrorLevel 1
  done:
SectionEnd
""",
        encoding="utf-8",
    )
    switch = "/" if os.name == "nt" else "-"
    result = subprocess.run(
        [compiler, f"{switch}WX", f"{switch}V2", str(script)], text=True, capture_output=True
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return tmp_path / "probe.exe"


@pytest.mark.req("SP-GEVANNI-142")
def test_tool_bin_probe_compiles(tool_bin_probe):
    """The Windows path checks use the installer's actual NSIS functions."""
    assert tool_bin_probe.read_bytes().startswith(b"MZ")


@pytest.mark.req("SP-GEVANNI-142")
@pytest.mark.skipif(os.name != "nt", reason="running NSIS installers requires Windows")
def test_tool_bin_reader_keeps_unicode_from_uv(tmp_path, tool_bin_probe):
    """UTF-8 output from uv keeps Japanese and spaces through literal file validation."""
    uv = shutil.which("uv")
    assert uv is not None
    tool_bin = tmp_path / "ツール 置き場" / "bin"
    tool_bin.mkdir(parents=True)
    (tool_bin / "gev.exe").write_bytes(b"test executable")
    result = subprocess.run(
        [str(tool_bin_probe), "/S"],
        env={
            **os.environ,
            "UV_TOOL_BIN_DIR": str(tool_bin),
            "GEVANNI_TEST_UV": uv,
            "GEVANNI_TEST_TOOL_BIN": "",
        },
        timeout=30,
    )
    assert result.returncode == 0
    assert (tmp_path / "tool-bin.txt").read_text(encoding="utf-16") == str(tool_bin)


@pytest.mark.req("SP-GEVANNI-142")
@pytest.mark.skipif(os.name != "nt", reason="running NSIS installers requires Windows")
@pytest.mark.parametrize("case", ["file", "missing", "directory", "question", "star"])
def test_tool_bin_validation_requires_literal_file(tmp_path, tool_bin_probe, case):
    """Missing files, directories, and wildcard paths cannot pass the executable check."""
    tool_bin = tmp_path / "ツール 置き場" / "bin"
    tool_bin.mkdir(parents=True)
    executable = tool_bin / "gev.exe"
    if case == "directory":
        executable.mkdir()
    elif case != "missing":
        executable.write_bytes(b"test executable")
    value = str(tool_bin)
    if case == "question":
        value = value.replace("ツール 置き場", "??? ???")
    elif case == "star":
        value = value.replace("ツール 置き場", "*")
    result = subprocess.run(
        [str(tool_bin_probe), "/S"],
        env={**os.environ, "GEVANNI_TEST_TOOL_BIN": value},
        timeout=30,
    )
    assert result.returncode == (0 if case == "file" else 1)
