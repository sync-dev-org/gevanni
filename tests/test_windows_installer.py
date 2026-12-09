"""Build the Windows installer from a versioned NSIS script."""

import os
import re
import shutil
import subprocess
import sys
import tomllib
import xml.etree.ElementTree as ET
import zipfile
from contextlib import suppress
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
    for name in ("README.md", "LICENSE"):
        shutil.copy2(ROOT / name, root / name)
    package = root / "src" / "gevanni"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text('RELEASE_CONTENT = "from the tag"\n', encoding="utf-8")
    shutil.copytree(ROOT / "src/gevanni/skills", package / "skills")
    for args in (
        ["init", "--quiet"],
        ["config", "user.name", "Installer test"],
        ["config", "user.email", "installer@example.invalid"],
        ["config", "commit.gpgsign", "false"],
        ["config", "core.hooksPath", str(tmp_path / "no-hooks")],
        ["add", "pyproject.toml", "uv.lock", "README.md", "LICENSE", "src"],
        ["commit", "--quiet", "-m", "Release source and dependencies"],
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
@pytest.mark.req("SP-GEVANNI-158")
@pytest.mark.parametrize("version", ["0.0.0", "12.34.56"])
def test_build_installer_uses_version_for_source_and_exe(tmp_path, installer_source, version):
    """The EXE embeds the tagged wheel and installs it with the release's locked dependencies."""
    root = installer_source
    subprocess.run(["git", "-C", str(root), "tag", f"v{version}"], check=True)
    locked = tomllib.loads((root / "uv.lock").read_text(encoding="utf-8"))
    pins = {
        package["name"]: package["version"] for package in locked["package"] if "version" in package
    }
    # Neither a later checkout nor an uncommitted lock may change the release's pins.
    (root / "uv.lock").write_text("not a lockfile", encoding="utf-8")
    (root / "pyproject.toml").write_text("not project metadata", encoding="utf-8")
    (root / "src" / "gevanni" / "__init__.py").write_text("not the release", encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(root / "scripts" / BUILD.name), version],
        cwd=tmp_path,
        text=True,
        capture_output=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    output = root / "dist" / f"gevanni-{version}-setup.exe"
    assert output.read_bytes().startswith(b"MZ")
    wheel_name = f"gevanni-{version}-py3-none-any.whl"
    with zipfile.ZipFile(root / "dist" / wheel_name) as wheel:
        assert wheel.read("gevanni/__init__.py") == b'RELEASE_CONTENT = "from the tag"\n'
        assert "gevanni/skills/gevanni/SKILL.md" in wheel.namelist()
        metadata = wheel.read(f"gevanni-{version}.dist-info/METADATA").decode()
        assert f"Version: {version}\n" in metadata
        assert "Provides-Extra: server\n" in metadata
        assert "Provides-Extra: media\n" in metadata
    assert f'File: "{wheel_name}"->"{wheel_name}"' in result.stdout
    assert f'"$PLUGINSDIR\\{wheel_name}[server,media]"' in result.stdout
    assert "https://astral.sh/uv/install.ps1" in result.stdout
    assert "--system-certs" in result.stdout
    assert '--python "$PythonVersion"' in result.stdout
    assert "SearchPath $GitExe" not in result.stdout
    assert "git.exe" not in result.stdout and "GitHub" not in result.stdout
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
    # The embedded file must not carry paths of the machine that built the installer.
    assert str(root) not in constraints
    assert "/var/folders" not in constraints and "gevanni-installer-" not in constraints
    # The compiler must embed the exported file and pass it to the actual install command.
    assert 'File: "gevanni-' + version + '-constraints.txt"->"constraints.txt"' in result.stdout
    assert 'tool install --reinstall --constraints "$PLUGINSDIR\\constraints.txt"' in result.stdout
    assert 'Function: "ValidateToolBin"' in result.stdout
    assert 'GetFileAttributesW(w "$ToolBin\\gev.exe")' in result.stdout
    assert 'IfFileExists: "$ToolBin\\gev.exe"' not in result.stdout
    assert "warnings" not in result.stderr.lower()
    assert 'File: "autostart.ps1"' in result.stdout
    assert 'File: "autostart-task.xml"' in result.stdout
    assert '-Mode Install -Launcher "$ToolBin\\gev-background.exe"' in result.stdout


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
@pytest.mark.parametrize("source", ["installer-file", "constraints", "wheel", "wheel-metadata"])
def test_build_installer_checks_embedded_files_before_compiling(tmp_path, installer_source, source):
    """A listed word in an embedded file stops the build before makensis, without the word."""
    root = installer_source
    if source == "wheel":
        (root / "src" / "gevanni" / "__init__.py").write_text(
            f'PUBLISHER = "{WORD}"\n', encoding="utf-8"
        )
    elif source == "wheel-metadata":
        project = root / "pyproject.toml"
        project.write_text(
            project.read_text(encoding="utf-8").replace(
                'description = "Generate and save media from JSON jobs with provider APIs"',
                f'description = "{WORD}"',
            ),
            encoding="utf-8",
        )
    if source.startswith("wheel"):
        subprocess.run(["git", "-C", str(root), "commit", "-am", "Package content"], check=True)
    subprocess.run(["git", "-C", str(root), "tag", "v1.2.3"], check=True)
    if source == "installer-file":
        script = root / "installer" / "windows" / "gevanni.nsi"
        lines = script.read_text(encoding="utf-8").splitlines()
        script.write_text("\n".join([*lines, f"; {WORD.upper()}"]) + "\n", encoding="utf-8")
        location = f"{script} at line {len(lines) + 1}."
        word = WORD
    elif source == "constraints":
        # The release's constraints pin fastapi, so a list naming it must stop the build.
        word = "FastAPI"
        (root / "noren-words.txt").write_text(f"{word}\n", encoding="utf-8")
        location = f"{root / 'dist' / 'gevanni-1.2.3-constraints.txt'} at line "
    else:
        member = "gevanni/__init__.py" if source == "wheel" else "gevanni-1.2.3.dist-info/METADATA"
        location = f"{root / 'dist' / 'gevanni-1.2.3-py3-none-any.whl'} > {member} at line "
        word = WORD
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


@pytest.mark.req("SP-GEVANNI-142")
def test_installer_bootstraps_latest_uv_before_installing_wheel():
    """Each install updates uv with PowerShell and uses system certificates for downloads."""
    source = (ROOT / "installer/windows/gevanni.nsi").read_text(encoding="utf-8")
    bootstrap = re.search(r"^Function InstallUv\n.*?^FunctionEnd", source, re.M | re.S)
    assert bootstrap is not None
    command = bootstrap.group()
    assert "powershell.exe" in command and "-NoProfile" in command
    assert "https://astral.sh/uv/install.ps1" in command
    assert "https://docs.astral.sh/uv/getting-started/installation/" in command
    assert "RequireSuccess" in command
    assert r"$PROFILE\.local\bin\uv.exe" in command
    assert "XDG_BIN_HOME" in command and "XDG_DATA_HOME" in command
    install = source.split('Section "Install"', 1)[1].split("SectionEnd", 1)[0]
    assert install.index("Call InstallUv") < install.index("tool install")
    tool_install = next(
        line for line in install.splitlines() if "nsExec::" in line and "tool install" in line
    )
    assert "--system-certs" in tool_install
    assert not re.search(r"WriteReg\w+.*UV_(?:SYSTEM_CERTS|NATIVE_TLS)", source)


@pytest.mark.req("SP-GEVANNI-142")
def test_installer_offers_only_tested_python_versions_and_passes_selection():
    """The Python choice defaults to the tested 3.12 version and controls the tool environment."""
    source = (ROOT / "installer/windows/gevanni.nsi").read_text(encoding="utf-8")
    versions = re.search(r"^!macro PythonVersions action\n(.*?)^!macroend", source, re.M | re.S)
    assert versions is not None
    assert re.findall(r'"([0-9]+\.[0-9]+)"', versions.group(1)) == ["3.12"]
    assert "${NSD_CreateDropList}" in source
    assert "Page custom PythonPageCreate PythonPageLeave" in source
    assert '--python "$PythonVersion"' in source
    # NSIS's built-in install/uninstall buttons use the explicitly selected language.
    assert 'English.nlf"' in source


PROVIDERS = {
    "Gemini": ("GEMINI_API_KEY",),
    "Fal": ("FAL_KEY",),
    "Topaz": ("TOPAZ_API_KEY",),
    "OpenAI": ("OPENAI_API_KEY",),
    "Litellm": ("LITELLM_API_KEY", "LITELLM_BASE_URL"),
}


@pytest.mark.req("SP-GEVANNI-142")
def test_provider_choices_require_selected_fields_and_explain_adc():
    """Providers start unselected; selected keys are required, masked, and tracked for uninstall."""
    source = (ROOT / "installer/windows/gevanni.nsi").read_text(encoding="utf-8")
    for provider, names in PROVIDERS.items():
        assert f"StrCpy ${provider}Selected 0" in source
        assert "${NSD_CreateCheckbox}" in source
        assert f"${{NSD_GetState}} ${provider}Check ${provider}Selected" in source
        for name in names:
            assert f'"{name}"' in source
    for variable in ("GeminiKey", "FalKey", "TopazKey", "OpenAIKey", "LitellmApiKey"):
        assert re.search(rf'\$\{{NSD_CreatePassword\}}.*"\${variable}"', source)
    assert "gcloud auth application-default login" in source
    assert "vertex-ai" in source
    for name in (
        "GOOGLE_GEMINI_BASE_URL",
        "GOOGLE_VERTEX_BASE_URL",
        "FAL_RUN_HOST",
        "FAL_QUEUE_RUN_HOST",
        "TOPAZ_BASE_URL",
        "OPENAI_BASE_URL",
    ):
        assert name not in source
    validate = re.search(r"^Function ValidateEnvironment\n.*?^FunctionEnd", source, re.M | re.S)
    assert validate is not None
    assert "RequireProviderVariable" in validate.group()
    assert "Call ValidateEnvironment" in source
    assert 'WriteRegDWORD HKCU "${UNINSTALL_KEY}\\Environment"' in source
    assert 'ReadRegDWORD $0 HKCU "${UNINSTALL_KEY}\\Environment"' in source


@pytest.mark.req("SP-GEVANNI-142")
def test_uninstall_removes_data_only_after_opt_in_and_confirmation():
    """Default and silent uninstall keep data; deletion needs a check and confirmation."""
    source = (ROOT / "installer/windows/gevanni.nsi").read_text(encoding="utf-8")
    assert "UninstPage custom un.DataPageCreate un.DataPageLeave" in source
    assert "StrCpy $RemoveData 0" in source
    page = re.search(r"^Function un.DataPageCreate\n.*?^FunctionEnd", source, re.M | re.S)
    leave = re.search(r"^Function un.DataPageLeave\n.*?^FunctionEnd", source, re.M | re.S)
    remove = re.search(r"^Function un.RemoveData\n.*?^FunctionEnd", source, re.M | re.S)
    assert page is not None and leave is not None and remove is not None
    assert "${NSD_CreateCheckbox}" in page.group()
    assert "${NSD_GetState}" in leave.group()
    assert "MB_YESNO" in leave.group() and "/SD IDNO" in leave.group()
    assert "${BST_CHECKED}" in leave.group() and "Abort" in leave.group()
    assert "IfSilent" in remove.group() and "${BST_CHECKED}" in remove.group()
    assert 'RMDir /r "$PROFILE\\.gevanni"' in remove.group()
    assert "LOCALAPPDATA\\gevanni" not in source
    uninstall = source.split('Section "Uninstall"', 1)[1]
    assert "Call un.RemoveData" in uninstall
    assert "python uninstall" not in uninstall and "cache clean" not in uninstall


@pytest.fixture
def environment_probe(tmp_path):
    compiler = shutil.which("makensis")
    if compiler is None:
        pytest.skip("makensis is not installed")
    source = (ROOT / "installer/windows/gevanni.nsi").read_text(encoding="utf-8")
    functions = []
    for name in ("ValidateEnvironment", "WriteEnvironment", "un.RemoveEnvironment"):
        match = re.search(rf"^Function {re.escape(name)}\n.*?^FunctionEnd", source, re.M | re.S)
        assert match is not None
        functions.append(
            match.group().replace("Function un.RemoveEnvironment", "Function RemoveEnvironment")
        )
    macros = "\n".join(re.findall(r"^!macro .*?^!macroend", source, re.M | re.S))
    names = (
        "GeminiSelected",
        "FalSelected",
        "TopazSelected",
        "OpenAISelected",
        "LitellmSelected",
        "GeminiKey",
        "FalKey",
        "TopazKey",
        "OpenAIKey",
        "LitellmApiKey",
        "LitellmBaseUrl",
        "InvalidVariable",
    )
    variables = "\n".join(f"Var {name}" for name in names)
    key = "Software\\gevanni-installer-test\\" + tmp_path.name
    code = (macros + "\n" + "\n".join(functions)).replace('HKCU "Environment"', f'HKCU "{key}"')
    script = tmp_path / "environment-probe.nsi"
    script.write_text(
        r"""Unicode true
RequestExecutionLevel user
!include "LogicLib.nsh"
!include "nsDialogs.nsh"
!include "WinMessages.nsh"
Name "gevanni environment test"
OutFile "environment-probe.exe"
"""
        + f'!define UNINSTALL_KEY "{key}\\Ownership"\n'
        + variables
        + "\n"
        + code
        + r"""
Section
  ReadEnvStr $GeminiSelected "GEVANNI_TEST_GEMINI"
  ReadEnvStr $FalSelected "GEVANNI_TEST_FAL"
  ReadEnvStr $TopazSelected "GEVANNI_TEST_TOPAZ"
  ReadEnvStr $OpenAISelected "GEVANNI_TEST_OPENAI"
  ReadEnvStr $LitellmSelected "GEVANNI_TEST_LITELLM"
  ReadEnvStr $GeminiKey "GEVANNI_TEST_VALUE"
  StrCpy $FalKey $GeminiKey
  StrCpy $TopazKey $GeminiKey
  StrCpy $OpenAIKey $GeminiKey
  StrCpy $LitellmApiKey $GeminiKey
  ReadEnvStr $LitellmBaseUrl "GEVANNI_TEST_URL"
  ReadEnvStr $0 "GEVANNI_TEST_MODE"
  ${If} $0 == "remove"
    Call RemoveEnvironment
  ${Else}
    ${If} $0 != "silent"
      SetSilent normal
      Call ValidateEnvironment
      IfErrors invalid
    ${EndIf}
    Call WriteEnvironment
  ${EndIf}
  Quit
  invalid:
  SetErrorLevel 2
SectionEnd
""",
        encoding="utf-8",
    )
    switch = "/" if os.name == "nt" else "-"
    result = subprocess.run(
        [compiler, f"{switch}WX", f"{switch}V4", str(script)], text=True, capture_output=True
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "STR:Environment" in result.stdout
    return tmp_path / "environment-probe.exe", key


@pytest.mark.req("SP-GEVANNI-142")
def test_provider_environment_functions_compile(environment_probe):
    """The real validation, ownership recording, and selective removal functions compile."""
    probe, _ = environment_probe
    assert probe.read_bytes().startswith(b"MZ")


@pytest.mark.req("SP-GEVANNI-142")
@pytest.mark.skipif(os.name != "nt", reason="running NSIS installers requires Windows")
@pytest.mark.parametrize("provider", [*PROVIDERS, "none", "silent", "empty", "missing-url"])
def test_installer_writes_selected_provider_values_and_removes_only_owned_variables(
    environment_probe, provider
):
    """Selected values overwrite; empty fields block; unselected and unowned values survive."""
    import winreg

    probe, key_name = environment_probe
    all_names = [name for names in PROVIDERS.values() for name in names]
    selected = "Litellm" if provider in ("silent", "empty", "missing-url") else provider
    value = "" if provider == "empty" else "%GEVANNI_LITERAL% & 日本語"
    url = "" if provider == "missing-url" else "https://api.example.invalid/v1"
    env = {
        **os.environ,
        **{f"GEVANNI_TEST_{name.upper()}": "1" if name == selected else "0" for name in PROVIDERS},
        "GEVANNI_TEST_VALUE": value,
        "GEVANNI_TEST_URL": url,
        "GEVANNI_TEST_MODE": "silent" if provider == "silent" else "interactive",
    }
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_name) as key:
            for name in [*all_names, "UNRELATED"]:
                winreg.SetValueEx(key, name, 0, winreg.REG_SZ, "previous-value")
        result = subprocess.run([str(probe), "/S"], env=env, timeout=30)
        assert result.returncode == (2 if provider in ("empty", "missing-url") else 0)
        written = set(PROVIDERS.get(provider, ()))
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_name) as key:
            for name in [*all_names, "UNRELATED"]:
                expected = (
                    (url if name == "LITELLM_BASE_URL" else value)
                    if name in written
                    else "previous-value"
                )
                assert winreg.QueryValueEx(key, name) == (expected, winreg.REG_SZ)
        if written:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, key_name + r"\Ownership\Environment"
            ) as key:
                for name in written:
                    assert winreg.QueryValueEx(key, name) == (1, winreg.REG_DWORD)
        result = subprocess.run(
            [str(probe), "/S"], env={**env, "GEVANNI_TEST_MODE": "remove"}, timeout=30
        )
        assert result.returncode == 0
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_name) as key:
            for name in [*all_names, "UNRELATED"]:
                if name in written:
                    with pytest.raises(FileNotFoundError):
                        winreg.QueryValueEx(key, name)
                else:
                    assert winreg.QueryValueEx(key, name)[0] == "previous-value"
    finally:
        for suffix in (r"\Ownership\Environment", r"\Ownership", ""):
            with suppress(FileNotFoundError):
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key_name + suffix)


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


@pytest.mark.req("SP-GEVANNI-142")
def test_shortcut_starts_the_service_in_the_user_gevanni_directory():
    """The Start menu shortcut uses ~/.gevanni, the same root as gev serve without --root."""
    source = (ROOT / "installer" / "windows" / "gevanni.nsi").read_text(encoding="utf-8")
    assert 'serve --root "$PROFILE\\.gevanni"' in source


@pytest.mark.req("SP-GEVANNI-157")
def test_installer_offers_skill_by_default_and_uninstalls_it_before_the_tool():
    """Interactive and silent installs offer the skill; only a recorded install is removed."""
    source = (ROOT / "installer/windows/gevanni.nsi").read_text(encoding="utf-8")
    assert "Page custom SkillPageCreate SkillPageLeave" in source
    init = re.search(r"^Function \.onInit\n.*?^FunctionEnd", source, re.M | re.S).group()
    assert "StrCpy $SkillSelected ${BST_CHECKED}" in init
    install = re.search(r"^Function InstallSkill\n.*?^FunctionEnd", source, re.M | re.S).group()
    assert "skill install" in install
    assert "IfSilent" in install
    assert 'WriteRegDWORD HKCU "${UNINSTALL_KEY}" "SkillInstalled" 1' in install
    assert "MessageBox" in install and "$SkillOutput" in install
    assert "Abort" not in install
    assert '"ClaudeConfigDir"' in install
    uninstall = source.split('Section "Uninstall"', 1)[1]
    assert uninstall.index("Call un.RemoveSkill") < uninstall.index("tool uninstall gevanni")
    remove = re.search(r"^Function un.RemoveSkill\n.*?^FunctionEnd", source, re.M | re.S).group()
    assert 'ReadRegDWORD $0 HKCU "${UNINSTALL_KEY}" "SkillInstalled"' in remove
    assert "${If} $0 == 1" in remove
    assert "skill uninstall" in remove
    assert '"ClaudeConfigDir"' in remove


@pytest.mark.req("SP-GEVANNI-156")
@pytest.mark.req("SP-GEVANNI-157")
def test_installer_build_rejects_a_wheel_without_the_bundled_skill(tmp_path, installer_source):
    """An installer cannot advertise skill delivery when the tagged wheel lacks it."""
    root = installer_source
    shutil.rmtree(root / "src/gevanni/skills")
    subprocess.run(["git", "-C", str(root), "add", "-u"], check=True)
    subprocess.run(
        ["git", "-C", str(root), "commit", "-m", "Missing skill"], check=True, capture_output=True
    )
    subprocess.run(["git", "-C", str(root), "tag", "v1.2.3"], check=True)
    result = subprocess.run(
        [sys.executable, str(root / "scripts" / BUILD.name), "1.2.3"],
        cwd=tmp_path,
        text=True,
        capture_output=True,
    )
    assert result.returncode != 0
    assert "Skill" in result.stderr
    assert not (root / "dist/gevanni-1.2.3-setup.exe").exists()


@pytest.mark.req("SP-GEVANNI-158")
def test_autostart_task_runs_as_its_logon_user_without_a_time_limit():
    """The task selects one user's logon and runs indefinitely with failure recovery."""
    task = ET.parse(ROOT / "installer/windows/autostart-task.xml")
    ns = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}

    def value(path):
        return task.findtext(path, namespaces=ns)

    assert (
        value("t:Triggers/t:LogonTrigger/t:UserId")
        == value("t:Principals/t:Principal/t:UserId")
        == "USER_SID"
    )
    assert value("t:Principals/t:Principal/t:LogonType") == "InteractiveToken"
    assert value("t:Principals/t:Principal/t:RunLevel") == "LeastPrivilege"
    assert value("t:Settings/t:ExecutionTimeLimit") == "PT0S"
    assert value("t:Settings/t:RestartOnFailure/t:Interval") == "PT1M"
    assert int(value("t:Settings/t:RestartOnFailure/t:Count")) > 0
    assert value("t:Settings/t:DisallowStartIfOnBatteries") == "false"
    assert value("t:Settings/t:StopIfGoingOnBatteries") == "false"
    assert value("t:Settings/t:MultipleInstancesPolicy") == "IgnoreNew"


@pytest.mark.req("SP-GEVANNI-158")
def test_installer_selects_windowless_autostart_and_browser_only_shortcut():
    """Opt-in setup registers the task invisibly; silent setup and manual mode do not."""
    source = (ROOT / "installer/windows/gevanni.nsi").read_text(encoding="utf-8")
    assert "Page custom AutostartPageCreate AutostartPageLeave" in source
    assert "StrCpy $AutostartSelected 0" in source
    configure = re.search(r"^Function ConfigureAutostart\n.*?^FunctionEnd", source, re.M | re.S)
    assert configure is not None
    assert "IfSilent" in configure.group()
    assert "${BST_CHECKED}" in configure.group()
    assert "nsExec::ExecToLog" in configure.group()
    assert '-Mode Install -Launcher "$ToolBin\\gev-background.exe"' in configure.group()
    assert 'WriteINIStr "$SMPROGRAMS\\gevanni.url" "InternetShortcut" "URL"' in source
    install = source.split('Section "Install"', 1)[1].split("SectionEnd", 1)[0]
    assert install.index("Call PrepareAutostart") < install.index("tool install")
    assert install.index("Call WriteEnvironment") < install.index("Call ConfigureAutostart")
    uninstall = source.split('Section "Uninstall"', 1)[1]
    assert uninstall.index("Call un.RemoveAutostart") < uninstall.index("tool uninstall")
    remove = re.search(r"^Function un.RemoveAutostart\n.*?^FunctionEnd", source, re.M | re.S)
    assert remove is not None and "nsExec::ExecToLog" in remove.group()


@pytest.mark.req("SP-GEVANNI-158")
def test_task_helper_records_ownership_and_waits_for_stop_before_removal():
    """The helper identifies the current user and stops only setup's recorded task."""
    helper = (ROOT / "installer/windows/autostart.ps1").read_text(encoding="utf-8")
    assert "[System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value" in helper
    assert "RegisterTask(" in helper and "AutostartTask" in helper
    assert "SelectNodes('//t:UserId'" in helper
    assert ".InnerText = $sid" in helper
    assert "$task.Enabled = $false" in helper
    assert helper.index("$task.Stop(0)") < helper.index("$folder.DeleteTask(")
    assert "GetInstances(0).Count" in helper
    assert "$task.Run($null)" in helper
    assert "/SC ONLOGON" not in helper
