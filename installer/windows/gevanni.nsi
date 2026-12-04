; Build with scripts/build_windows_installer.py X.Y.Z.
Unicode true
RequestExecutionLevel user

!include "LogicLib.nsh"
!include "TextFunc.nsh"

!ifndef VERSION
  !error "Pass VERSION in X.Y.Z form with the build script."
!endif
!ifndef OUTPUT_FILE
  !error "Pass OUTPUT_FILE with the build script."
!endif
!ifndef CONSTRAINTS_FILE
  !error "Pass CONSTRAINTS_FILE exported from the release tag with the build script."
!endif

!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\gevanni"
!define SOURCE "gevanni[server,media] @ git+https://github.com/sync-dev-org/gevanni.git@v${VERSION}"

Name "gevanni ${VERSION}"
OutFile "${OUTPUT_FILE}"
InstallDir "$LOCALAPPDATA\Programs\gevanni"
ShowInstDetails show
ShowUninstDetails show
Page instfiles
UninstPage uninstConfirm
UninstPage instfiles

Var UvExe
Var GitExe
Var ToolBin
Var ExitCode

!macro RequireSuccess operation guidance
  Pop $ExitCode
  ${If} $ExitCode != "0"
    DetailPrint "${operation} failed (exit code: $ExitCode). ${guidance}"
    MessageBox MB_OK|MB_ICONSTOP "${operation} failed (exit code: $ExitCode).$\r$\n${guidance}" /SD IDOK
    SetErrorLevel 1
    Abort
  ${EndIf}
!macroend

Function .onInit
  SetShellVarContext current
  SearchPath $UvExe "uv.exe"
  SearchPath $GitExe "git.exe"
  ${If} $UvExe == ""
    MessageBox MB_OK|MB_ICONSTOP "uv was not found. Install uv from https://docs.astral.sh/uv/getting-started/installation/ and add it to PATH. Then reopen this installer." /SD IDOK
    SetErrorLevel 1
    Abort
  ${EndIf}
  ${If} $GitExe == ""
    MessageBox MB_OK|MB_ICONSTOP "Git was not found. Install Git for Windows from https://git-scm.com/downloads/win and add it to PATH. Then reopen this installer." /SD IDOK
    SetErrorLevel 1
    Abort
  ${EndIf}
FunctionEnd

Function ReadToolBin
  StrCpy $ToolBin ""
  StrCpy $ExitCode "not run"
  InitPluginsDir
  ; cmd redirects the bytes unchanged; nsExec's text decoding is codepage-dependent.
  ; Expand paths from environment variables once, with delayed expansion disabled.
  System::Call 'kernel32::SetEnvironmentVariableW(w "GEVANNI_INSTALL_UV", w "$UvExe") i.r0'
  ${If} $0 == 0
    Goto cleanup_tool_bin
  ${EndIf}
  System::Call 'kernel32::SetEnvironmentVariableW(w "GEVANNI_INSTALL_BIN_OUTPUT", w "$PLUGINSDIR\tool-bin.txt") i.r0'
  ${If} $0 == 0
    Goto cleanup_tool_bin
  ${EndIf}
  nsExec::ExecToLog '"$SYSDIR\cmd.exe" /D /V:OFF /S /C ""%GEVANNI_INSTALL_UV%" tool dir --bin > "%GEVANNI_INSTALL_BIN_OUTPUT%""'
  Pop $ExitCode
  ${If} $ExitCode != "0"
    Goto cleanup_tool_bin
  ${EndIf}
  ClearErrors
  FileOpen $0 "$PLUGINSDIR\tool-bin.txt" r
  IfErrors cleanup_tool_bin
  FileSeek $0 0 END $2
  FileSeek $0 0 SET
  ; At most four UTF-8 bytes per UTF-16 character, bounded by NSIS's string size.
  IntOp $3 ${NSIS_MAX_STRLEN} * 4
  ${If} $2 > 0
  ${AndIf} $2 <= $3
    System::Alloc $2
    Pop $1
    ${If} $1 P<> 0
      ; NSIS FileOpen returns the native Windows file handle.
      System::Call 'kernel32::ReadFile(p r0, p r1, i r2, *i .r3, p 0) i.r4'
      ${If} $4 != 0
      ${AndIf} $3 == $2
        ; CP_UTF8=65001, MB_ERR_INVALID_CHARS=8. Check length before conversion.
        System::Call 'kernel32::MultiByteToWideChar(i 65001, i 8, p r1, i r3, p 0, i 0) i.r2'
        ${If} $2 > 0
        ${AndIf} $2 < ${NSIS_MAX_STRLEN}
          System::Call 'kernel32::MultiByteToWideChar(i 65001, i 8, p r1, i r3, w .r4, i ${NSIS_MAX_STRLEN}) i.r2'
          ${If} $2 > 0
            StrCpy $ToolBin $4
          ${EndIf}
        ${EndIf}
      ${EndIf}
      System::Free $1
    ${EndIf}
  ${EndIf}
  FileClose $0
  cleanup_tool_bin:
  System::Call 'kernel32::SetEnvironmentVariableW(w "GEVANNI_INSTALL_UV", p 0)'
  System::Call 'kernel32::SetEnvironmentVariableW(w "GEVANNI_INSTALL_BIN_OUTPUT", p 0)'
  Delete "$PLUGINSDIR\tool-bin.txt"
  ${TrimNewLines} $ToolBin $ToolBin
FunctionEnd

Function ValidateToolBin
  ; A damaged path must not match a different file through '?' or '*' wildcards.
  StrCpy $0 0
  ${If} $ToolBin == ""
    Goto invalid_tool_bin
  ${EndIf}
  check_tool_bin_character:
    StrCpy $1 $ToolBin 1 $0
    StrCmp $1 "?" invalid_tool_bin
    StrCmp $1 "*" invalid_tool_bin
    StrCmp $1 "" check_executable
    IntOp $0 $0 + 1
    Goto check_tool_bin_character
  check_executable:
    ; GetFileAttributesW checks one literal path, unlike IfFileExists/FindFirstFile.
    System::Call 'kernel32::GetFileAttributesW(w "$ToolBin\gev.exe") i.r0'
    ${If} $0 == -1
      Goto invalid_tool_bin
    ${EndIf}
    IntOp $0 $0 & 0x10 ; FILE_ATTRIBUTE_DIRECTORY
    ${If} $0 != 0
      Goto invalid_tool_bin
    ${EndIf}
    ClearErrors
    Return
  invalid_tool_bin:
    SetErrors
FunctionEnd

Section "Install"
  nsExec::ExecToLog '"$UvExe" --version'
  !insertmacro RequireSuccess "uv --version" "Repair your uv installation and reopen this installer."
  nsExec::ExecToLog '"$GitExe" --version'
  !insertmacro RequireSuccess "git --version" "Repair your Git installation and reopen this installer."

  DetailPrint "Installing gevanni ${VERSION}. This requires network access and GitHub access to sync-dev-org/gevanni."
  InitPluginsDir
  SetOutPath "$PLUGINSDIR"
  ClearErrors
  File /oname=constraints.txt "${CONSTRAINTS_FILE}"
  IfErrors 0 constraints_ready
    MessageBox MB_OK|MB_ICONSTOP "Could not extract gevanni dependency constraints. Check your temporary directory and retry this installer." /SD IDOK
    SetErrorLevel 1
    Abort
  constraints_ready:
  ; Reinstall also repairs an existing tool environment with different dependencies.
  nsExec::ExecToLog '"$UvExe" tool install --reinstall --constraints "$PLUGINSDIR\constraints.txt" "${SOURCE}"'
  !insertmacro RequireSuccess "uv tool install" "Check network access and GitHub authentication for sync-dev-org/gevanni, close any running gevanni console, then retry. See the details above."
  nsExec::ExecToLog '"$UvExe" tool update-shell'
  !insertmacro RequireSuccess "uv tool update-shell" "gevanni is installed, but PATH setup failed. Run uv tool update-shell in a terminal, then retry this installer."

  ; Ask uv for the executable directory; do not copy its directory-selection rules.
  Call ReadToolBin
  ${If} $ExitCode != "0"
    MessageBox MB_OK|MB_ICONSTOP "uv tool dir --bin failed (exit code: $ExitCode). Repair uv and retry this installer." /SD IDOK
    SetErrorLevel 1
    Abort
  ${EndIf}
  Call ValidateToolBin
  IfErrors 0 executable_found
    MessageBox MB_OK|MB_ICONSTOP "Could not read a valid uv executable directory or find gev.exe. Paths containing ? or * cannot be used. Run uv tool dir --bin in a terminal, check that gev.exe exists there, then retry this installer." /SD IDOK
    SetErrorLevel 1
    Abort
  executable_found:

  ; Keep installer files separate from the service's data in LOCALAPPDATA\gevanni.
  ; The service creates its root at startup, including on the first launch.
  SetOutPath "$INSTDIR"
  ClearErrors
  WriteUninstaller "$INSTDIR\uninstall.exe"
  IfErrors registration_failed
  CreateShortcut "$SMPROGRAMS\gevanni.lnk" "$ToolBin\gev.exe" \
    'serve --root "$LOCALAPPDATA\gevanni" --port 8716 --open' \
    "$ToolBin\gev.exe" 0 SW_SHOWNORMAL "" "Start gevanni. Close its console to stop the service."
  IfErrors registration_failed
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayName" "gevanni"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "Publisher" "sync-dev-org"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "UninstallString" '$\"$INSTDIR\uninstall.exe$\"'
  WriteRegStr HKCU "${UNINSTALL_KEY}" "QuietUninstallString" '$\"$INSTDIR\uninstall.exe$\" /S'
  WriteRegStr HKCU "${UNINSTALL_KEY}" "UvExecutable" "$UvExe"
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoRepair" 1
  IfErrors registration_failed
  DetailPrint "Installed. Open gevanni from the Start menu, or open a new terminal to use gev. Close the service console to stop gevanni."
  Goto done
  registration_failed:
    MessageBox MB_OK|MB_ICONSTOP "gevanni is installed, but its shortcut or uninstall registration could not be created. Close any running gevanni console and retry this installer." /SD IDOK
    SetErrorLevel 1
    Abort
  done:
SectionEnd

Section "Uninstall"
  SetShellVarContext current
  ReadRegStr $UvExe HKCU "${UNINSTALL_KEY}" "UvExecutable"
  IfFileExists "$UvExe" uv_found
    SearchPath $UvExe "uv.exe"
    ${If} $UvExe == ""
      MessageBox MB_OK|MB_ICONSTOP "uv was not found. Restore uv from https://docs.astral.sh/uv/getting-started/installation/ and retry uninstalling gevanni." /SD IDOK
      SetErrorLevel 1
      Abort
    ${EndIf}
  uv_found:
  nsExec::ExecToLog '"$UvExe" tool uninstall gevanni'
  !insertmacro RequireSuccess "uv tool uninstall gevanni" "Close any running gevanni console, check uv in a terminal, then retry uninstalling. Your generated files and records are kept."
  Delete "$SMPROGRAMS\gevanni.lnk"
  DeleteRegKey HKCU "${UNINSTALL_KEY}"
  Delete "$INSTDIR\uninstall.exe"
  RMDir "$INSTDIR"
  ; Never remove LOCALAPPDATA\gevanni, the artifact store, uv, or other uv tools.
SectionEnd
