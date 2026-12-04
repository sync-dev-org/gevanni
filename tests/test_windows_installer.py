"""Build the Windows installer from a versioned NSIS script."""

import os
import re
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
    assert 'Function: "ValidateToolBin"' in result.stdout
    assert 'GetFileAttributesW(w "$ToolBin\\gev.exe")' in result.stdout
    assert 'IfFileExists: "$ToolBin\\gev.exe"' not in result.stdout
    assert "warnings" not in result.stderr.lower()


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
