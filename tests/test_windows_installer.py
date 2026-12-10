"""Build the Windows installer from a versioned NSIS script."""

import os
import re
import shutil
import subprocess
import sys
import tomllib
import uuid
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
        [
            "add",
            "pyproject.toml",
            "uv.lock",
            "README.md",
            "LICENSE",
            "src",
            "installer",
            "noren-words.txt",
        ],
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
@pytest.mark.req("SP-GEVANNI-149")
@pytest.mark.req("SP-GEVANNI-158")
@pytest.mark.parametrize("version", ["0.0.0", "12.34.56"])
@pytest.mark.parametrize("working_tree_change", ["installer", "word-list"])
def test_build_installer_uses_version_for_source_and_exe(
    tmp_path, installer_source, version, working_tree_change
):
    """The EXE uses the tagged installer files, wheel, word list and locked dependencies."""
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
    if working_tree_change == "installer":
        sources = root / "installer" / "windows"
        (sources / "gevanni.nsi").write_text('!error "not the release"\n', encoding="utf-8")
        for helper in ("rollback.ps1", "autostart.ps1", "autostart-task.xml"):
            (sources / helper).unlink()
    else:
        # This working-tree list would reject the release's runtime dependencies.
        (root / "noren-words.txt").write_text("FastAPI\n", encoding="utf-8")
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
    assert 'File: "rollback.ps1"' in result.stdout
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
    if source == "installer-file":
        script = root / "installer" / "windows" / "gevanni.nsi"
        lines = script.read_text(encoding="utf-8").splitlines()
        script.write_text("\n".join([*lines, f"; {WORD.upper()}"]) + "\n", encoding="utf-8")
        location = f"installer/windows/gevanni.nsi at line {len(lines) + 1}."
        word = WORD
    elif source == "constraints":
        # The release's constraints pin fastapi, so a list naming it must stop the build.
        word = "FastAPI"
        (root / "noren-words.txt").write_text(f"{word}\n", encoding="utf-8")
        location = f"{root / 'dist' / 'gevanni-1.2.3-constraints.txt'} at line "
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
    subprocess.run(["git", "-C", str(root), "commit", "-am", "Release content"], check=True)
    subprocess.run(["git", "-C", str(root), "tag", "v1.2.3"], check=True)
    if source == "installer-file":
        # Checking the current checkout would miss the forbidden content in the release.
        script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if source.startswith("wheel"):
        member = "gevanni/__init__.py" if source == "wheel" else "gevanni-1.2.3.dist-info/METADATA"
        location = f"{root / 'dist' / 'gevanni-1.2.3-py3-none-any.whl'} > {member} at line "
        word = WORD
    (root / "noren-words.txt").write_text("Unrelated test word\n", encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(root / "scripts" / BUILD.name), "1.2.3"],
        cwd=tmp_path,
        text=True,
        capture_output=True,
    )
    assert result.returncode != 0
    assert not (root / "dist" / "gevanni-1.2.3-setup.exe").exists()
    assert "Forbidden word in " in result.stdout
    assert location in result.stdout
    assert word.casefold() not in (result.stdout + result.stderr).casefold()


@pytest.mark.req("SP-GEVANNI-149")
def test_build_installer_requires_word_list(tmp_path, installer_source):
    """Without the word list the embedded files cannot be checked, so no installer is built."""
    root = installer_source
    (root / "noren-words.txt").unlink()
    subprocess.run(
        ["git", "-C", str(root), "commit", "-am", "Missing release word list"], check=True
    )
    subprocess.run(["git", "-C", str(root), "tag", "v1.2.3"], check=True)
    (root / "noren-words.txt").write_text(f"{WORD}\n", encoding="utf-8")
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
    assert "RequireInstallSuccess" in command
    assert r"$PROFILE\.local\bin\uv.exe" in command
    assert "XDG_BIN_HOME" in command and "XDG_DATA_HOME" in command
    install = source.split('Section "Install"', 1)[1].split("SectionEnd", 1)[0]
    assert install.index("Call InstallUv") < install.index("tool install")
    tool_install = next(
        line for line in install.splitlines() if "ExecInstall" in line and "tool install" in line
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
    for name in (
        "ValidateEnvironment",
        "WriteEnvironment",
        "un.RemoveEnvironment",
        "RollbackInstall",
        "ShowFailureLog",
    ):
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
        "RollbackDir",
        "RollbackScript",
        "RollbackActive",
        "FailureReason",
        "FailureLog",
        "FailureSummary",
        "ExitCode",
        "AutostartSelected",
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
  StrCpy $RollbackDir ""
  StrCpy $RollbackScript ""
  StrCpy $RollbackActive 0
  StrCpy $FailureReason ""
  StrCpy $FailureLog ""
  StrCpy $FailureSummary ""
  StrCpy $ExitCode ""
  StrCpy $AutostartSelected 0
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
Var RollbackDir
Var RollbackScript
"""
        + "\n".join(re.findall(r"^!macro ExecInstall .*?^!macroend", source, re.M | re.S))
        + "\n"
        + "\n".join(functions)
        + r"""
Section
  StrCpy $RollbackDir ""
  StrCpy $RollbackScript ""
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
    assert '"ClaudeConfigDir"' in install
    uninstall = source.split('Section "Uninstall"', 1)[1]
    assert uninstall.index("Call un.RemoveSkill") < uninstall.index("tool uninstall gevanni")
    remove = re.search(r"^Function un.RemoveSkill\n.*?^FunctionEnd", source, re.M | re.S).group()
    assert 'ReadRegDWORD $0 HKCU "${UNINSTALL_KEY}" "SkillInstalled"' in remove
    assert "${If} $0 == 1" in remove
    assert "skill uninstall" in remove
    assert '"ClaudeConfigDir"' in remove


@pytest.mark.req("SP-GEVANNI-157")
@pytest.mark.req("SP-GEVANNI-142")
def test_failed_skill_install_rolls_back_and_explains_both_retry_choices():
    """Skill setup failures restore the installation and explain fixing or skipping skill setup."""
    source = (ROOT / "installer/windows/gevanni.nsi").read_text(encoding="utf-8")
    install = re.search(r"^Function InstallSkill\n.*?^FunctionEnd", source, re.M | re.S).group()
    failed_command = install.split('${If} $ExitCode != "0"', 1)[1].split("${EndIf}", 1)[0]
    assert "Goto skill_failed" in failed_command
    failure = install.split("  skill_failed:", 1)[1]
    assert (
        failure.index("Call RollbackInstall")
        < failure.index("SetErrorLevel 1")
        < failure.index("Abort")
    )
    assert "gev skill install" in failure and "$SkillOutput" in failure
    assert "Resolve the reported error" in failure and "unchecked" in failure
    assert "will continue" not in install
    # Silent setup reaches the same installation and failure handling as interactive setup.
    assert install.index("IfSilent install_skill") < install.index("  install_skill:")
    display = re.search(r"^Function ShowFailureLog\n.*?^FunctionEnd", source, re.M | re.S).group()
    assert display.index("IfSilent silent_log") < display.index("user32::MessageBoxW")
    runner = (ROOT / "installer/windows/rollback.ps1").read_text(encoding="utf-8")
    capture = runner.split("function Invoke-Native(", 1)[1].split("\nfunction ", 1)[0]
    assert "Write-Log $output" in capture and "Write-Log $errors" in capture
    assert "UndoSkill" not in source and "UndoSkill" not in runner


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
    assert "ExecInstall" in configure.group()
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
    removal = helper.split("if ($record.AutostartTask -ne $taskName)", 1)[1]
    assert removal.index("$task.Stop(0)") < removal.index("$folder.DeleteTask(")
    assert "GetInstances(0).Count" in helper
    assert "$task.Run($null)" in helper
    assert "/SC ONLOGON" not in helper


@pytest.mark.req("SP-GEVANNI-158")
def test_failed_autostart_removes_partial_task_and_ownership_before_returning_failure():
    """Failed registration or startup removes its partial task and ownership record."""
    helper = (ROOT / "installer/windows/autostart.ps1").read_text(encoding="utf-8")
    failure = helper.rsplit("\n} catch {", 1)[1]
    install_failure = failure.split("if ($Mode -in @('Install', 'Probe')) {", 1)[1]
    assert "$null -ne $folder" in install_failure
    assert "$partialTask.Stop(0)" in install_failure
    assert "$folder.DeleteTask($taskName, 0)" in install_failure
    assert "Remove-ItemProperty -LiteralPath $ownership -Name AutostartTask" in install_failure
    assert (
        install_failure.index("$folder.DeleteTask(")
        < install_failure.index("Remove-ItemProperty")
        < install_failure.index("exit 1")
    )
    # Stop / Remove must still succeed without talking to Task Scheduler after cleanup.
    other_modes = helper.split("if ($Mode -in @('Stop', 'Remove')) {", 1)[1]
    assert other_modes.index("if ($null -eq $record)") < other_modes.index("exit 0")
    assert other_modes.index("exit 0") < other_modes.index("$scheduler.Connect()")


@pytest.mark.req("SP-GEVANNI-158")
def test_failed_autostart_logs_complete_exception_chain_in_unicode():
    """The failure log retains exception types, messages, HRESULTs, and inner exceptions."""
    helper = (ROOT / "installer/windows/autostart.ps1").read_text(encoding="utf-8")
    failure = helper.rsplit("\n} catch {", 1)[1]
    assert ".gevanni\\logs" in failure and "autostart-install.log" in failure
    assert "New-Item -ItemType Directory" in failure
    assert "$exception.GetType().FullName" in failure
    assert "$exception.Message" in failure
    assert "$exception.HResult" in failure
    assert "$exception = $exception.InnerException" in failure
    assert "[System.IO.File]::WriteAllText(" in failure
    assert "[System.Text.Encoding]::Unicode" in failure


@pytest.mark.req("SP-GEVANNI-158")
def test_failed_autostart_setup_shows_reason_and_aborts_without_a_manual_shortcut():
    """Failed background setup stops the installation after showing the full failure."""
    source = (ROOT / "installer/windows/gevanni.nsi").read_text(encoding="utf-8")
    configure = re.search(r"^Function ConfigureAutostart\n.*?^FunctionEnd", source, re.M | re.S)
    assert configure is not None
    before_manual, manual = configure.group().split("  manual_mode:", 1)
    assert before_manual.index("IfSilent manual_mode") < before_manual.index("-Mode Install")
    failed = before_manual.split('${If} $ExitCode != "0"', 1)[1].split("${EndIf}", 1)[0]
    assert "Call RollbackInstall" in failed
    assert "SetErrorLevel 1" in failed and "Abort" in failed
    assert "Goto manual_mode" not in failed and "RequireSuccess" not in before_manual
    assert "-Mode Remove" in manual
    assert 'CreateShortcut "$SMPROGRAMS\\gevanni.lnk" "$ToolBin\\gev.exe"' in manual
    assert 'serve --root "$PROFILE\\.gevanni" --port 8716 --open' in manual


@pytest.mark.req("SP-GEVANNI-158")
def test_installer_checks_autostart_before_touching_the_existing_installation():
    """Only interactive background setup probes registration before any install changes."""
    source = (ROOT / "installer/windows/gevanni.nsi").read_text(encoding="utf-8")
    install = source.split('Section "Install"', 1)[1].split("SectionEnd", 1)[0]
    assert install.index("Call CheckAutostartRegistration") < install.index("Call PrepareAutostart")
    assert install.index("Call CheckAutostartRegistration") < install.index("Call InstallUv")
    check = re.search(r"^Function CheckAutostartRegistration\n.*?^FunctionEnd", source, re.M | re.S)
    assert check is not None
    probe = check.group()
    assert probe.index("IfSilent") < probe.index("File ")
    assert probe.index("$AutostartSelected != ${BST_CHECKED}") < probe.index("File ")
    assert 'SetOutPath "$PLUGINSDIR\\autostart-check"' in probe
    assert 'File "autostart.ps1"' in probe and 'File "autostart-task.xml"' in probe
    assert '-Mode Probe -Launcher "$SYSDIR\\WindowsPowerShell\\v1.0\\powershell.exe"' in probe
    assert "Call ShowAutostartFailure" in probe
    assert "SetErrorLevel 1" in probe and "Abort" in probe
    assert "$INSTDIR" not in probe and "WriteReg" not in probe


@pytest.mark.req("SP-GEVANNI-158")
def test_autostart_probe_registers_and_deletes_a_unique_task_without_running_it():
    """The probe reuses the real task definition without running it or recording ownership."""
    helper = (ROOT / "installer/windows/autostart.ps1").read_text(encoding="utf-8")
    assert "[ValidateSet('Install', 'Stop', 'Remove', 'Probe')]" in helper
    assert "$taskName += '-probe-' + [Guid]::NewGuid().ToString('N')" in helper
    assert "if ($Mode -in @('Install', 'Probe')) {" in helper
    registration = helper.split("$task = $folder.RegisterTask(", 1)[1]
    probe = registration.split("if ($Mode -eq 'Probe') {", 1)[1].split("} else {", 1)[0]
    assert "$folder.DeleteTask($taskName, 0)" in probe and ".Run(" not in probe
    assert "$task.Run($null)" in registration.split("} else {", 1)[1]
    ownership = helper.split("# Record ownership", 1)[1].split("# TASK_CREATE_OR_UPDATE", 1)[0]
    assert "if ($Mode -eq 'Install') {" in ownership
    failure = helper.rsplit("\n} catch {", 1)[1]
    assert "if ($Mode -in @('Install', 'Probe')) {" in failure
    assert "$folder.DeleteTask($taskName, 0)" in failure
    assert "schtasks.exe /Delete /TN" in failure
    removal = failure.split("Remove-ItemProperty", 1)[0]
    assert "if ($Mode -eq 'Install') {" in removal


@pytest.mark.req("SP-GEVANNI-158")
def test_autostart_failure_message_uses_entire_log_without_nsis_string_truncation():
    """The warning reads Unicode log chunks for details and the full file for its dialog."""
    source = (ROOT / "installer/windows/gevanni.nsi").read_text(encoding="utf-8")
    show = re.search(r"^Function ShowFailureLog\n.*?^FunctionEnd", source, re.M | re.S)
    assert show is not None
    warning = show.group()
    assert 'FileOpen $0 "$FailureLog" r' in warning
    assert "FileReadUTF16LE" in warning and 'DetailPrint "$1"' in warning
    assert "FileSeek $0 0 END $2" in warning
    assert "System::Alloc" in warning and "System::Free" in warning
    assert "kernel32::ReadFile" in warning
    assert "user32::MessageBoxW" in warning and "p r1" in warning
    assert "Abort" not in warning and "SetErrorLevel" not in warning


@pytest.mark.req("SP-GEVANNI-142")
@pytest.mark.req("SP-GEVANNI-158")
def test_installation_records_changes_and_rolls_back_before_aborting():
    """Each installation stage is protected and failure restores state before Abort."""
    source = (ROOT / "installer/windows/gevanni.nsi").read_text(encoding="utf-8")
    section = source.split('Section "Install"', 1)[1].split("SectionEnd", 1)[0]
    assert (
        section.index("Call CheckAutostartRegistration")
        < section.index("Call BeginInstallTransaction")
        < section.index("Call PrepareAutostart")
    )
    assert section.index("Call ConfigureAutostart") < section.index("Call CommitInstallTransaction")
    assert 'File "rollback.ps1"' in source
    for name in ("PrepareAutostart", "InstallUv", "ConfigureAutostart"):
        body = re.search(rf"^Function {name}\n.*?^FunctionEnd", source, re.M | re.S).group()
        assert "SaveInstallState" in body, name
        assert "RollbackInstall" in body or "RequireInstallSuccess" in body, name
    provider = re.search(
        r"^!macro WriteProviderVariable .*?^!macroend", source, re.M | re.S
    ).group()
    assert provider.index("SaveInstallState") < provider.index("WriteRegStr")
    fail = re.search(r"^Function RollbackInstall\n.*?^FunctionEnd", source, re.M | re.S).group()
    assert "-Mode Rollback" in fail and "ShowFailureLog" in fail
    assert (
        "RollbackInstall" in source.split("Function .onInstFailed", 1)[1].split("FunctionEnd", 1)[0]
    )


@pytest.mark.req("SP-GEVANNI-142")
@pytest.mark.req("SP-GEVANNI-158")
def test_rollback_preserves_prior_files_registry_values_and_task_state():
    """Recovery remembers absent values, value types, task XML, and original running state."""
    helper = (ROOT / "installer/windows/rollback.ps1").read_text(encoding="utf-8")
    assert "SetAccessRuleProtection($true, $false)" in helper
    assert "RegistryValueOptions]::DoNotExpandEnvironmentNames" in helper
    assert "GetValueKind" in helper and "DeleteValue" in helper
    assert "RegistryValueKind]::MultiString" in helper and "[string[]] $Value" in helper
    assert "RegistryValueKind]::Binary" in helper and "[byte[]] $Value" in helper
    assert "RegistryValueKind]::None" in helper
    assert "Export-Clixml" in helper and "Import-Clixml" in helper
    assert "Save-Journal" in helper and ".gevanni-rollback-" in helper
    assert "[System.IO.Directory]::Move" in helper and "[System.IO.File]::Move" in helper
    assert "$task.Xml" in helper and "$task.Enabled" in helper
    assert "$task.GetInstances(0).Count" in helper
    assert "[array]::Reverse($entries)" in helper
    assert "Write-RecoveryHint 'Rollback'" in helper
    assert '-StateDirectory "{2}"' in helper
    assert "uv-receipt.toml" in helper and "install-path" in helper


@pytest.mark.req("SP-GEVANNI-142")
def test_committed_installer_keeps_success_when_backup_cleanup_fails():
    """Cleanup after commit reports retained backups without undoing the installation."""
    source = (ROOT / "installer/windows/gevanni.nsi").read_text(encoding="utf-8")
    commit = re.search(
        r"^Function CommitInstallTransaction\n.*?^FunctionEnd", source, re.M | re.S
    ).group()
    assert "-Mode Commit" in commit
    assert "ShowFailureLog" in commit
    assert "RollbackInstall" not in commit and "Abort" not in commit
    helper = (ROOT / "installer/windows/rollback.ps1").read_text(encoding="utf-8")
    assert "Installation succeeded, but backup cleanup is incomplete." in helper
    assert "Installation failed. The previous state has been restored." in helper
    cleanup = helper.split("function Remove-Journal {", 1)[1].split("\nfunction ", 1)[0]
    assert "catch" in cleanup and "Save-Journal" in cleanup and "recover.ps1" in cleanup


@pytest.mark.req("SP-GEVANNI-142")
@pytest.mark.skipif(os.name != "nt", reason="rollback uses Windows registry and filesystem APIs")
@pytest.mark.parametrize(
    "prior", ["missing", "expanded", "multiple", "binary", "none", "dword", "qword"]
)
def test_windows_rollback_restores_files_and_environment_types_without_logging_values(
    tmp_path, prior
):
    """An interrupted update restores prior bytes and registry kinds, or removes new items."""
    import winreg

    helper = ROOT / "installer/windows/rollback.ps1"
    state = tmp_path / "private state"
    log = tmp_path / "failure.log"
    item = tmp_path / "日本語 previous.txt"
    # tmp_path.name can repeat across xdist workers, which share HKCU\Environment.
    variable = "GEVANNI_INSTALLER_TEST_" + uuid.uuid4().hex
    secret = "test-only-value-that-must-not-be-in-the-log"

    def run(mode, *arguments):
        result = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(helper),
                "-Mode",
                mode,
                "-StateDirectory",
                str(state),
                "-LogPath",
                str(log),
                *arguments,
            ],
            capture_output=True,
            timeout=60,
        )
        assert result.returncode == 0, f"rollback helper {mode} returned {result.returncode}"

    try:
        previous_value, previous_kind = {
            "missing": (None, None),
            "expanded": (secret + "%PATH%", winreg.REG_EXPAND_SZ),
            "multiple": ([secret, "another item"], winreg.REG_MULTI_SZ),
            "binary": (b"\x00\xff\x08", winreg.REG_BINARY),
            "none": (b"\x00\xff\x08", winreg.REG_NONE),
            "dword": (123, winreg.REG_DWORD),
            "qword": (2**40, winreg.REG_QWORD),
        }[prior]
        if prior != "missing":
            item.write_bytes(b"previous-version")
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
                winreg.SetValueEx(key, variable, 0, previous_kind, previous_value)
        run("Begin")
        run("Save", "-Kind", "Path", "-Target", str(item))
        run("Save", "-Kind", "Environment", "-Target", variable)
        assert not item.exists()
        item.write_bytes(b"new-version")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            winreg.SetValueEx(key, variable, 0, winreg.REG_SZ, "new-value")
        run("Rollback", "-Reason", "Injected test failure")
        if prior != "missing":
            assert item.read_bytes() == b"previous-version"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
                restored = winreg.QueryValueEx(key, variable) == (
                    previous_value,
                    previous_kind,
                )
                assert restored, "The prior registry value and kind were not restored"
        else:
            assert not item.exists()
            with (
                winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key,
                pytest.raises(FileNotFoundError),
            ):
                winreg.QueryValueEx(key, variable)
        assert not state.exists()
        assert secret not in log.read_text(encoding="utf-16")
    finally:
        with (
            winreg.CreateKey(winreg.HKEY_CURRENT_USER, "Environment") as key,
            suppress(FileNotFoundError),
        ):
            winreg.DeleteValue(key, variable)


@pytest.mark.req("SP-GEVANNI-142")
def test_journal_replacement_passes_a_native_null_string_for_windows_powershell():
    """Every save after Begin can replace the journal without an empty backup path."""
    source = (ROOT / "installer/windows/rollback.ps1").read_text(encoding="utf-8")
    save = source.split("function Save-Journal {", 1)[1].split("\nfunction ", 1)[0]
    assert "[System.Management.Automation.Language.NullString]::Value" in save
    assert "Replace($temporary, $file, $null)" not in save
    installer = (ROOT / "installer/windows/gevanni.nsi").read_text(encoding="utf-8")
    assert "SetEnvironmentVariable($$_, $$null" not in installer


@pytest.mark.req("SP-GEVANNI-142")
@pytest.mark.req("SP-GEVANNI-74")
def test_recovery_diagnostics_identify_methods_and_lines_without_values():
    """Registry failures disclose method and source location while keeping values private."""
    source = (ROOT / "installer/windows/rollback.ps1").read_text(encoding="utf-8")
    diagnostic = source.split("function Write-OperationError(", 1)[1].split("\nfunction ", 1)[0]
    assert "InvocationInfo" in diagnostic and "ScriptLineNumber" in diagnostic
    assert "ScriptStackTrace" in diagnostic and "TargetSite" in diagnostic
    assert ".Message" not in diagnostic and ".Line" not in diagnostic
    assert "Write-OperationError $_" in source.rsplit("\n} catch {", 1)[1]
    assert "Write-Log $_.Exception.Message" not in source


@pytest.mark.req("SP-GEVANNI-142")
def test_recovery_instructions_only_point_to_retained_final_records():
    """Save errors do not advertise recovery files that a successful rollback removes."""
    helper = (ROOT / "installer/windows/rollback.ps1").read_text(encoding="utf-8")
    hint = helper.split("function Write-RecoveryHint(", 1)[1].split("\ntry {", 1)[0]
    assert "$Mode -notin @('Rollback', 'Commit')" in hint
    assert "Test-RecoveryRecord" in hint
    record = helper.split("function Test-RecoveryRecord {", 1)[1].split("\nfunction ", 1)[0]
    assert "journal.clixml" in record and "recover.ps1" in record
    source = (ROOT / "installer/windows/gevanni.nsi").read_text(encoding="utf-8")
    for name in ("RollbackInstall", "CommitInstallTransaction"):
        body = re.search(rf"^Function {name}\n.*?^FunctionEnd", source, re.M | re.S).group()
        assert body.index('IfFileExists "$RollbackDir\\journal.clixml"') < body.index(
            "Recovery record: $RollbackDir"
        )
    assert "Recovery record (if kept)" not in source


@pytest.mark.req("SP-GEVANNI-142")
def test_tool_backup_enumerates_receipt_paths_on_windows_powershell():
    """An installed tool's executable paths reach GetFullPath one at a time on PowerShell 5.1."""
    source = (ROOT / "installer/windows/rollback.ps1").read_text(encoding="utf-8")
    save = source.split("function Save-Tool {", 1)[1].split("\nfunction ", 1)[0]
    # PowerShell 5.1 otherwise sends the whole JSON array as one pipeline object.
    assert re.search(r"\(\$result\.Output\s*\|\s*ConvertFrom-Json\)\s*\|\s*ForEach-Object", save)


@pytest.mark.req("SP-GEVANNI-142")
def test_rollback_leaves_install_directory_before_removing_new_files():
    """Setup releases its current directory before recovery removes a new installation."""
    source = (ROOT / "installer/windows/gevanni.nsi").read_text(encoding="utf-8")
    rollback = re.search(r"^Function RollbackInstall\n.*?^FunctionEnd", source, re.M | re.S).group()
    assert rollback.index('SetOutPath "$PLUGINSDIR"') < rollback.index("-Mode Rollback")


@pytest.fixture
def rollback_directory_probe(tmp_path):
    """Compile the real NSIS rollback function with only disposable file changes."""
    compiler = shutil.which("makensis")
    if compiler is None:
        pytest.skip("makensis is not installed")
    source = (ROOT / "installer/windows/gevanni.nsi").read_text(encoding="utf-8")
    rollback = re.search(r"^Function RollbackInstall\n.*?^FunctionEnd", source, re.M | re.S).group()
    shutil.copy2(ROOT / "installer/windows/rollback.ps1", tmp_path / "rollback.ps1")
    script = tmp_path / "probe.nsi"
    script.write_text(
        r"""Unicode true
RequestExecutionLevel user
SilentInstall silent
!include "LogicLib.nsh"
Name "gevanni rollback directory test"
OutFile "probe.exe"
Var TestRoot
Var RollbackActive
Var RollbackDir
Var RollbackScript
Var FailureReason
Var FailureSummary
Var FailureLog
Var ExitCode

Function ShowFailureLog
FunctionEnd

!macro ExpectSuccess
  Pop $ExitCode
  ${If} $ExitCode != "0"
    SetErrorLevel 2
    Quit
  ${EndIf}
!macroend

!macro SaveHelper filename
  nsExec::ExecToLog '"$SYSDIR\WindowsPowerShell\v1.0\powershell.exe" \
    -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$RollbackScript" \
    -Mode Save -StateDirectory "$RollbackDir" -Kind Path -Target "$INSTDIR\${filename}"'
  !insertmacro ExpectSuccess
!macroend
"""
        + rollback
        + r"""
Section
  ReadEnvStr $TestRoot "GEVANNI_TEST_ROOT"
  StrCpy $INSTDIR "$TestRoot\Programs\gevanni"
  StrCpy $RollbackDir "$TestRoot\state"
  InitPluginsDir
  SetOutPath "$PLUGINSDIR"
  File "rollback.ps1"
  StrCpy $RollbackScript "$PLUGINSDIR\rollback.ps1"
  nsExec::ExecToLog '"$SYSDIR\WindowsPowerShell\v1.0\powershell.exe" \
    -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$RollbackScript" \
    -Mode Begin -StateDirectory "$RollbackDir" -LogPath "$TestRoot\installer.log"'
  !insertmacro ExpectSuccess
  !insertmacro SaveHelper "autostart.ps1"
  !insertmacro SaveHelper "autostart-task.xml"
  !insertmacro SaveHelper "uninstall.exe"
  SetOutPath "$INSTDIR"
  FileOpen $0 "$INSTDIR\autostart.ps1" w
  FileWrite $0 "temporary helper"
  FileClose $0
  FileOpen $0 "$INSTDIR\autostart-task.xml" w
  FileWrite $0 "temporary task definition"
  FileClose $0
  FileOpen $0 "$INSTDIR\uninstall.exe" w
  FileWrite $0 "temporary uninstaller"
  FileClose $0
  StrCpy $RollbackActive 1
  StrCpy $FailureReason "Injected skill installation failure"
  Call RollbackInstall
  SetErrorLevel $ExitCode
SectionEnd
""",
        encoding="utf-8",
    )
    switch = "/" if os.name == "nt" else "-"
    result = subprocess.run(
        [compiler, f"{switch}WX", f"{switch}V2", str(script)], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return tmp_path / "probe.exe"


@pytest.mark.req("SP-GEVANNI-142")
def test_rollback_directory_probe_compiles(rollback_directory_probe):
    """The directory recovery probe compiles with the installer's actual rollback function."""
    assert rollback_directory_probe.read_bytes().startswith(b"MZ")


@pytest.mark.req("SP-GEVANNI-142")
@pytest.mark.skipif(os.name != "nt", reason="running NSIS installers requires Windows")
def test_windows_rollback_removes_new_install_directory(tmp_path, rollback_directory_probe):
    """A failed first install removes helpers, their new parent directories, and the journal."""
    root = tmp_path / "new installation"
    result = subprocess.run(
        [str(rollback_directory_probe), "/S"],
        env={**os.environ, "GEVANNI_TEST_ROOT": str(root)},
        capture_output=True,
        timeout=60,
    )
    assert result.returncode == 0
    assert not (root / "Programs").exists()
    assert not (root / "state").exists()
    log = (root / "installer.log").read_text(encoding="utf-16")
    assert "The previous state has been restored." in log
    assert "Recovery record:" not in log


@pytest.mark.req("SP-GEVANNI-142")
@pytest.mark.skipif(os.name != "nt", reason="tool recovery requires Windows PowerShell 5.1")
def test_windows_rollback_restores_tool_with_console_and_background_entrypoints(tmp_path):
    """An update can save and restore both launchers and the installed uv tool environment."""
    uv = shutil.which("uv")
    assert uv is not None
    wheel = tmp_path / "gevanni-0.28.0-py3-none-any.whl"
    metadata = "gevanni-0.28.0.dist-info/"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("gevanni_probe.py", "def main():\n    print('previous-version')\n")
        archive.writestr(
            metadata + "METADATA", "Metadata-Version: 2.3\nName: gevanni\nVersion: 0.28.0\n"
        )
        archive.writestr(
            metadata + "WHEEL", "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
        )
        archive.writestr(
            metadata + "entry_points.txt",
            "[console_scripts]\ngev = gevanni_probe:main\n"
            "[gui_scripts]\ngev-background = gevanni_probe:main\n",
        )
        archive.writestr(metadata + "RECORD", "")
    tool_root = tmp_path / "tools"
    tool_bin = tmp_path / "bin with spaces"
    environment = tool_root / "gevanni"
    env = {
        **os.environ,
        "UV_TOOL_DIR": str(tool_root),
        "UV_TOOL_BIN_DIR": str(tool_bin),
        "UV_CACHE_DIR": str(tmp_path / "cache"),
        "UV_PYTHON_DOWNLOADS": "never",
    }
    result = subprocess.run(
        [
            uv,
            "--offline",
            "--no-config",
            "tool",
            "install",
            "--python",
            sys.executable,
            str(wheel),
        ],
        env=env,
        capture_output=True,
        timeout=60,
    )
    assert result.returncode == 0, "Could not prepare the isolated uv tool"
    receipt_path = environment / "uv-receipt.toml"
    receipt = receipt_path.read_bytes()
    entries = tomllib.loads(receipt.decode())["tool"]["entrypoints"]
    executables = [tool_bin / "gev.exe", tool_bin / "gev-background.exe"]
    assert {Path(entry["install-path"]) for entry in entries} == set(executables)
    previous = {path: path.read_bytes() for path in executables}
    state = tmp_path / "state"
    log = tmp_path / "installer.log"

    def run(mode, *arguments):
        result = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(ROOT / "installer/windows/rollback.ps1"),
                "-Mode",
                mode,
                "-StateDirectory",
                str(state),
                "-LogPath",
                str(log),
                *arguments,
            ],
            env=env,
            capture_output=True,
            timeout=60,
        )
        assert result.returncode == 0, f"{mode} returned {result.returncode}; inspect {log}"

    run("Begin")
    run("Save", "-Kind", "Tool", "-UvExe", uv, "-Wheel", str(wheel))
    assert not environment.exists()
    assert all(not path.exists() for path in executables)
    environment.mkdir()
    receipt_path.write_text("replacement receipt", encoding="utf-8")
    for path in executables:
        path.write_bytes(b"replacement executable")
    run("Rollback", "-Reason", "Injected update failure")
    assert receipt_path.read_bytes() == receipt
    assert all(path.read_bytes() == previous[path] for path in executables)
    restored = subprocess.run([str(executables[0])], capture_output=True, timeout=30)
    assert restored.returncode == 0
    assert restored.stdout.strip() == b"previous-version"
    assert not state.exists()
    assert not list(tool_root.glob(".*.gevanni-rollback-*"))
    assert not list(tool_bin.glob(".*.gevanni-rollback-*"))


@pytest.mark.req("SP-GEVANNI-142")
@pytest.mark.skipif(os.name != "nt", reason="registry recovery requires Windows PowerShell 5.1")
@pytest.mark.parametrize("finish", ["Rollback", "Commit"])
def test_windows_registry_save_handles_a_missing_uninstall_key(tmp_path, finish):
    """An absent Uninstall key can be journaled, then rolled back or committed."""
    import winreg

    helper = ROOT / "installer/windows/rollback.ps1"
    state = tmp_path / "state"
    log = tmp_path / "installer.log"
    root_key = rf"Software\gevanni-installer-test\{uuid.uuid4().hex}"
    key_name = root_key + r"\Uninstall\gevanni"

    def run(mode, *arguments):
        result = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(helper),
                "-Mode",
                mode,
                "-StateDirectory",
                str(state),
                "-LogPath",
                str(log),
                *arguments,
            ],
            capture_output=True,
            timeout=60,
        )
        assert result.returncode == 0, f"{mode} returned {result.returncode}; inspect {log}"

    try:
        with pytest.raises(FileNotFoundError):
            winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_name)
        run("Begin")
        run("Save", "-Kind", "Registry", "-Target", key_name)
        assert (state / "journal.clixml").is_file()
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_name) as key:
            winreg.SetValueEx(key, "Installed", 0, winreg.REG_DWORD, 1)
        run(finish)
        if finish == "Rollback":
            with pytest.raises(FileNotFoundError):
                winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_name)
        else:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_name) as key:
                assert winreg.QueryValueEx(key, "Installed") == (1, winreg.REG_DWORD)
        assert not state.exists()
        assert "Recovery record:" not in log.read_text(encoding="utf-16")
    finally:
        for path in (key_name, root_key + r"\Uninstall", root_key):
            with suppress(FileNotFoundError):
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)


@pytest.mark.req("SP-GEVANNI-142")
@pytest.mark.req("SP-GEVANNI-74")
@pytest.mark.skipif(os.name != "nt", reason="journal locks require Windows PowerShell 5.1")
def test_windows_registry_save_failure_logs_location_without_values_or_stale_hints(tmp_path):
    """A locked journal reports the failing call without revealing registry data or stale advice."""
    import winreg

    helper = ROOT / "installer/windows/rollback.ps1"
    state = tmp_path / "state"
    log = tmp_path / "installer.log"
    key_name = rf"Software\gevanni-installer-test\{uuid.uuid4().hex}"
    private_value = "synthetic-registry-value-that-must-not-be-logged"

    def run(mode, *arguments):
        return subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(helper),
                "-Mode",
                mode,
                "-StateDirectory",
                str(state),
                "-LogPath",
                str(log),
                *arguments,
            ],
            capture_output=True,
            timeout=60,
        ).returncode

    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_name) as key:
            winreg.SetValueEx(key, "Private", 0, winreg.REG_SZ, private_value)
        assert run("Begin") == 0
        # Windows denies replacement of a file opened without delete sharing.
        with (state / "journal.clixml").open("rb"):
            assert run("Save", "-Kind", "Registry", "-Target", key_name) != 0
        text = log.read_text(encoding="utf-16")
        assert "Location:" in text and re.search(r"rollback\.ps1:\d+", text)
        assert "Method:" in text and "Exception:" in text
        assert private_value not in text and "Recovery record:" not in text
        assert run("Rollback") == 0
        assert not state.exists()
        assert "Recovery record:" not in log.read_text(encoding="utf-16")
    finally:
        with suppress(FileNotFoundError):
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key_name)
