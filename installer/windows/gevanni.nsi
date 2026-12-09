; Build with scripts/build_windows_installer.py X.Y.Z.
Unicode true
RequestExecutionLevel user

!include "LogicLib.nsh"
!include "TextFunc.nsh"
!include "nsDialogs.nsh"
!include "WinMessages.nsh"
LoadLanguageFile "${NSISDIR}\Contrib\Language files\English.nlf"

!ifndef VERSION
  !error "Pass VERSION in X.Y.Z form with the build script."
!endif
!ifndef OUTPUT_FILE
  !error "Pass OUTPUT_FILE with the build script."
!endif
!ifndef CONSTRAINTS_FILE
  !error "Pass CONSTRAINTS_FILE exported from the release tag with the build script."
!endif
!ifndef WHEEL_FILE
  !error "Pass WHEEL_FILE built from the release tag with the build script."
!endif

!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\gevanni"
!define WHEEL_NAME "gevanni-${VERSION}-py3-none-any.whl"

Name "gevanni ${VERSION}"
OutFile "${OUTPUT_FILE}"
InstallDir "$LOCALAPPDATA\Programs\gevanni"
ShowInstDetails show
ShowUninstDetails show
Page custom PythonPageCreate PythonPageLeave
Page custom ProvidersPageCreate ProvidersPageLeave
Page custom EnvironmentPageCreate EnvironmentPageLeave
Page custom SkillPageCreate SkillPageLeave
Page custom AutostartPageCreate AutostartPageLeave
Page instfiles
UninstPage uninstConfirm
UninstPage custom un.DataPageCreate un.DataPageLeave
UninstPage instfiles

Var UvExe
Var ToolBin
Var ExitCode
Var ApiKeyInput
Var BaseUrlInput
Var LitellmApiKey
Var LitellmBaseUrl
Var PythonVersion
Var PythonInput
Var GeminiSelected
Var FalSelected
Var TopazSelected
Var OpenAISelected
Var LitellmSelected
Var GeminiCheck
Var FalCheck
Var TopazCheck
Var OpenAICheck
Var LitellmCheck
Var GeminiInput
Var FalInput
Var TopazInput
Var OpenAIInput
Var GeminiKey
Var FalKey
Var TopazKey
Var OpenAIKey
Var InvalidVariable
Var RemoveDataCheck
Var RemoveData
Var SkillSelected
Var SkillCheck
Var SkillOutput
Var SkillConfigDir
Var GevExe
Var AutostartSelected
Var AutostartCheck

; Keep the tested versions here; the first entry is the default, including /S.
!macro PythonVersions action
  !insertmacro ${action} "3.12"
!macroend

!macro DefaultPython version
  ${If} $PythonVersion == ""
    StrCpy $PythonVersion "${version}"
  ${EndIf}
!macroend

!macro AddPythonChoice version
  ${NSD_CB_AddString} $PythonInput "${version}"
!macroend

; One row per variable: selection, registry name, and submitted value.
!macro ProviderVariables action
  !insertmacro ${action} $GeminiSelected "GEMINI_API_KEY" $GeminiKey
  !insertmacro ${action} $FalSelected "FAL_KEY" $FalKey
  !insertmacro ${action} $TopazSelected "TOPAZ_API_KEY" $TopazKey
  !insertmacro ${action} $OpenAISelected "OPENAI_API_KEY" $OpenAIKey
  !insertmacro ${action} $LitellmSelected "LITELLM_API_KEY" $LitellmApiKey
  !insertmacro ${action} $LitellmSelected "LITELLM_BASE_URL" $LitellmBaseUrl
!macroend

!macro RequireProviderVariable selected name value
  ${If} ${selected} == ${BST_CHECKED}
  ${AndIf} ${value} == ""
    StrCpy $InvalidVariable "${name}"
    SetErrors
    Return
  ${EndIf}
!macroend

!macro WriteProviderVariable selected name value
  ${If} ${selected} == ${BST_CHECKED}
    ClearErrors
    WriteRegStr HKCU "Environment" "${name}" "${value}"
    IfErrors failed
    WriteRegDWORD HKCU "${UNINSTALL_KEY}\Environment" "${name}" 1
    IfErrors failed
  ${EndIf}
!macroend

!macro RemoveProviderVariable selected name value
  ReadRegDWORD $0 HKCU "${UNINSTALL_KEY}\Environment" "${name}"
  ${If} $0 == 1
    DeleteRegValue HKCU "Environment" "${name}"
  ${EndIf}
!macroend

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
  StrCpy $PythonVersion ""
  !insertmacro PythonVersions DefaultPython
  StrCpy $GeminiSelected 0
  StrCpy $FalSelected 0
  StrCpy $TopazSelected 0
  StrCpy $OpenAISelected 0
  StrCpy $LitellmSelected 0
  StrCpy $SkillSelected ${BST_CHECKED}
  StrCpy $AutostartSelected 0
FunctionEnd

Function AutostartPageCreate
  nsDialogs::Create 1018
  Pop $0
  ${If} $0 == error
    Abort
  ${EndIf}
  ${NSD_CreateLabel} 0 0 100% 40u "Choose how to start gevanni. Background mode starts when you sign in, without a console window. Your Start menu shortcut will only open the WebUI."
  Pop $0
  ${NSD_CreateCheckbox} 0 50u 100% 20u "Run gevanni in the background when I sign in"
  Pop $AutostartCheck
  ${NSD_SetState} $AutostartCheck $AutostartSelected
  ${NSD_CreateLabel} 0 82u 100% 50u "If unchecked, the Start menu shortcut starts the service in a console. Close that console to stop it.$\r$\nBackground logs: $PROFILE\.gevanni\logs\serve.log"
  Pop $0
  nsDialogs::Show
FunctionEnd

Function AutostartPageLeave
  ${NSD_GetState} $AutostartCheck $AutostartSelected
FunctionEnd

Function PrepareAutostart
  ; Keep these helpers available to uninstall even if a later installation step fails.
  SetOutPath "$INSTDIR"
  ClearErrors
  File "autostart.ps1"
  File "autostart-task.xml"
  IfErrors 0 helpers_ready
    MessageBox MB_OK|MB_ICONSTOP "Could not extract gevanni's background setup files. Check your install directory and retry." /SD IDOK
    SetErrorLevel 1
    Abort
  helpers_ready:
  ; Only an owned task is stopped. Do so before uv replaces its executable environment.
  nsExec::ExecToLog '"$SYSDIR\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$INSTDIR\autostart.ps1" -Mode Stop'
  !insertmacro RequireSuccess "Stopping gevanni background mode" "The existing tool environment was kept. Check Task Scheduler and retry."
FunctionEnd

Function ConfigureAutostart
  IfSilent manual_mode
  ${If} $AutostartSelected == ${BST_CHECKED}
    nsExec::ExecToLog '"$SYSDIR\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$INSTDIR\autostart.ps1" -Mode Install -Launcher "$ToolBin\gev-background.exe"'
    !insertmacro RequireSuccess "Registering gevanni background mode" "Check Task Scheduler permissions and retry, or reinstall with background mode unchecked."
    Delete "$SMPROGRAMS\gevanni.lnk"
    ClearErrors
    WriteINIStr "$SMPROGRAMS\gevanni.url" "InternetShortcut" "URL" "http://127.0.0.1:8716/"
    IfErrors shortcut_failed
    Return
  ${EndIf}
  manual_mode:
  nsExec::ExecToLog '"$SYSDIR\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$INSTDIR\autostart.ps1" -Mode Remove'
  !insertmacro RequireSuccess "Removing gevanni background mode" "Check Task Scheduler and retry."
  Delete "$SMPROGRAMS\gevanni.url"
  ClearErrors
  CreateShortcut "$SMPROGRAMS\gevanni.lnk" "$ToolBin\gev.exe" \
    'serve --root "$PROFILE\.gevanni" --port 8716 --open' \
    "$ToolBin\gev.exe" 0 SW_SHOWNORMAL "" "Start gevanni. Close its console to stop the service."
  IfErrors shortcut_failed
  Return
  shortcut_failed:
    MessageBox MB_OK|MB_ICONSTOP "Could not create gevanni's Start menu shortcut. Check your Start menu permissions and retry." /SD IDOK
    SetErrorLevel 1
    Abort
FunctionEnd

Function un.RemoveAutostart
  ReadRegStr $0 HKCU "${UNINSTALL_KEY}" "AutostartTask"
  ${If} $0 != ""
    nsExec::ExecToLog '"$SYSDIR\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$INSTDIR\autostart.ps1" -Mode Remove'
    !insertmacro RequireSuccess "Removing gevanni background mode" "The tool environment and your generated files were kept. Check Task Scheduler and retry uninstalling."
  ${EndIf}
FunctionEnd

Function InstallUv
  DetailPrint "Installing or updating uv. Network access is required."
  ; Ignore installer-location overrides in this child only; retain the documented
  ; XDG defaults. The official script owns PATH registration and its TLS handling.
  nsExec::ExecToLog `"$SYSDIR\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "$$ErrorActionPreference = 'Stop'; 'UV_INSTALL_DIR','CARGO_DIST_FORCE_INSTALL_DIR','UV_UNMANAGED_INSTALL','UV_NO_MODIFY_PATH','INSTALLER_NO_MODIFY_PATH' | ForEach-Object { [Environment]::SetEnvironmentVariable($$_, $$null, 'Process') }; irm https://astral.sh/uv/install.ps1 | iex"`
  !insertmacro RequireSuccess "uv installation" "Install uv manually using https://docs.astral.sh/uv/getting-started/installation/ and retry. Your system policy or network may have blocked its PowerShell script."
  ; https://docs.astral.sh/uv/reference/storage/#executable-directory
  ReadEnvStr $0 "XDG_BIN_HOME"
  ${If} $0 != ""
    GetFullPathName $UvExe "$0\uv.exe"
  ${Else}
    ReadEnvStr $0 "XDG_DATA_HOME"
    ${If} $0 != ""
      GetFullPathName $UvExe "$0\..\bin\uv.exe"
    ${Else}
      StrCpy $UvExe "$PROFILE\.local\bin\uv.exe"
    ${EndIf}
  ${EndIf}
  IfFileExists "$UvExe" uv_installed
    MessageBox MB_OK|MB_ICONSTOP "uv installation did not create uv.exe in its default directory. Install uv manually using https://docs.astral.sh/uv/getting-started/installation/ and retry." /SD IDOK
    SetErrorLevel 1
    Abort
  uv_installed:
FunctionEnd

Function PythonPageCreate
  nsDialogs::Create 1018
  Pop $0
  ${If} $0 == error
    Abort
  ${EndIf}
  ${NSD_CreateLabel} 0 0 100% 30u "Choose the Python version for gevanni. Only tested versions are listed. Python and dependencies will be downloaded if needed."
  Pop $0
  ${NSD_CreateLabel} 0 42u 100% 12u "Python version"
  Pop $0
  ${NSD_CreateDropList} 0 58u 100% 60u ""
  Pop $PythonInput
  !insertmacro PythonVersions AddPythonChoice
  ${NSD_CB_SelectString} $PythonInput "$PythonVersion"
  nsDialogs::Show
FunctionEnd

Function PythonPageLeave
  ${NSD_GetText} $PythonInput $PythonVersion
FunctionEnd

Function ProvidersPageCreate
  nsDialogs::Create 1018
  Pop $0
  ${If} $0 == error
    Abort
  ${EndIf}
  ${NSD_CreateLabel} 0 0 100% 28u "Choose which providers to configure. Selected values replace your user environment variables and are stored as plain text. Unselected providers keep their current values."
  Pop $0
  ${NSD_CreateCheckbox} 0 32u 100% 12u "Configure gev gemini"
  Pop $GeminiCheck
  ${NSD_SetState} $GeminiCheck $GeminiSelected
  ${NSD_CreateCheckbox} 0 47u 100% 12u "Configure gev fal"
  Pop $FalCheck
  ${NSD_SetState} $FalCheck $FalSelected
  ${NSD_CreateCheckbox} 0 62u 100% 12u "Configure gev topaz"
  Pop $TopazCheck
  ${NSD_SetState} $TopazCheck $TopazSelected
  ${NSD_CreateCheckbox} 0 77u 100% 12u "Configure gev openai"
  Pop $OpenAICheck
  ${NSD_SetState} $OpenAICheck $OpenAISelected
  ${NSD_CreateCheckbox} 0 92u 100% 12u "Configure gev litellm"
  Pop $LitellmCheck
  ${NSD_SetState} $LitellmCheck $LitellmSelected
  ${NSD_CreateLabel} 0 108u 100% 28u "For gev vertex-ai, create Google credentials separately with:$\r$\ngcloud auth application-default login"
  Pop $0
  nsDialogs::Show
FunctionEnd

Function ProvidersPageLeave
  ${NSD_GetState} $GeminiCheck $GeminiSelected
  ${NSD_GetState} $FalCheck $FalSelected
  ${NSD_GetState} $TopazCheck $TopazSelected
  ${NSD_GetState} $OpenAICheck $OpenAISelected
  ${NSD_GetState} $LitellmCheck $LitellmSelected
FunctionEnd

Function EnvironmentPageCreate
  ${If} $GeminiSelected != ${BST_CHECKED}
  ${AndIf} $FalSelected != ${BST_CHECKED}
  ${AndIf} $TopazSelected != ${BST_CHECKED}
  ${AndIf} $OpenAISelected != ${BST_CHECKED}
  ${AndIf} $LitellmSelected != ${BST_CHECKED}
    Abort
  ${EndIf}
  nsDialogs::Create 1018
  Pop $0
  ${If} $0 == error
    Abort
  ${EndIf}
  ${NSD_CreateLabel} 0 0 100% 24u "Enter every field for the selected providers. Keys are masked. These values will overwrite existing user environment variables."
  Pop $0
  ${NSD_CreateLabel} 0 28u 48% 12u "GEMINI_API_KEY"
  Pop $0
  ${NSD_CreatePassword} 0 42u 48% 12u "$GeminiKey"
  Pop $GeminiInput
  ${NSD_CreateLabel} 0 66u 48% 12u "FAL_KEY"
  Pop $0
  ${NSD_CreatePassword} 0 80u 48% 12u "$FalKey"
  Pop $FalInput
  ${NSD_CreateLabel} 0 104u 48% 12u "TOPAZ_API_KEY"
  Pop $0
  ${NSD_CreatePassword} 0 118u 48% 12u "$TopazKey"
  Pop $TopazInput
  ${NSD_CreateLabel} 52% 28u 48% 12u "OPENAI_API_KEY"
  Pop $0
  ${NSD_CreatePassword} 52% 42u 48% 12u "$OpenAIKey"
  Pop $OpenAIInput
  ${NSD_CreateLabel} 52% 66u 48% 12u "LITELLM_API_KEY"
  Pop $0
  ${NSD_CreatePassword} 52% 80u 48% 12u "$LitellmApiKey"
  Pop $ApiKeyInput
  ${NSD_CreateLabel} 52% 104u 48% 12u "LITELLM_BASE_URL"
  Pop $0
  ${NSD_CreateText} 52% 118u 48% 12u "$LitellmBaseUrl"
  Pop $BaseUrlInput
  ${If} $GeminiSelected != ${BST_CHECKED}
    EnableWindow $GeminiInput 0
  ${EndIf}
  ${If} $FalSelected != ${BST_CHECKED}
    EnableWindow $FalInput 0
  ${EndIf}
  ${If} $TopazSelected != ${BST_CHECKED}
    EnableWindow $TopazInput 0
  ${EndIf}
  ${If} $OpenAISelected != ${BST_CHECKED}
    EnableWindow $OpenAIInput 0
  ${EndIf}
  ${If} $LitellmSelected != ${BST_CHECKED}
    EnableWindow $ApiKeyInput 0
    EnableWindow $BaseUrlInput 0
  ${EndIf}
  nsDialogs::Show
FunctionEnd

Function EnvironmentPageLeave
  ${NSD_GetText} $GeminiInput $GeminiKey
  ${NSD_GetText} $FalInput $FalKey
  ${NSD_GetText} $TopazInput $TopazKey
  ${NSD_GetText} $OpenAIInput $OpenAIKey
  ${NSD_GetText} $ApiKeyInput $LitellmApiKey
  ${NSD_GetText} $BaseUrlInput $LitellmBaseUrl
  Call ValidateEnvironment
  IfErrors 0 valid
    MessageBox MB_OK|MB_ICONEXCLAMATION "Enter $InvalidVariable or go back and uncheck its provider." /SD IDOK
    Abort
  valid:
FunctionEnd

Function ValidateEnvironment
  !insertmacro ProviderVariables RequireProviderVariable
  ClearErrors
FunctionEnd

Function WriteEnvironment
  IfSilent done
  !insertmacro ProviderVariables WriteProviderVariable
  SendMessage ${HWND_BROADCAST} ${WM_SETTINGCHANGE} 0 "STR:Environment" /TIMEOUT=5000
  Goto done
  failed:
    MessageBox MB_OK|MB_ICONSTOP "gevanni is installed, but its user environment variables could not be saved or recorded. Check your user registry permissions and retry this installer." /SD IDOK
    SetErrorLevel 1
    Abort
  done:
FunctionEnd

Function SkillPageCreate
  nsDialogs::Create 1018
  Pop $0
  ${If} $0 == error
    Abort
  ${EndIf}
  ${NSD_CreateLabel} 0 0 100% 36u "The gevanni skill teaches Claude Code how to choose models, submit jobs, and retrieve generated files. Claude Code does not need to be installed yet."
  Pop $0
  ${NSD_CreateCheckbox} 0 46u 100% 20u "Install the gevanni skill for Claude Code"
  Pop $SkillCheck
  ${NSD_SetState} $SkillCheck $SkillSelected
  ${NSD_CreateLabel} 0 78u 100% 52u "The skill is installed under CLAUDE_CONFIG_DIR when set, otherwise under your home directory in .claude\skills\gevanni. An existing skill without gevanni's ownership marker is preserved. You can also run gev skill install later."
  Pop $0
  nsDialogs::Show
FunctionEnd

Function SkillPageLeave
  ${NSD_GetState} $SkillCheck $SkillSelected
FunctionEnd

Function InstallSkill
  ; Silent installation always includes the skill. Interactive installation uses the checkbox.
  IfSilent install_skill
  ${If} $SkillSelected != ${BST_CHECKED}
    Return
  ${EndIf}
  install_skill:
  ; Retain the selected configuration for uninstall, even if the user's environment changes.
  ReadEnvStr $SkillConfigDir "CLAUDE_CONFIG_DIR"
  ${If} $SkillConfigDir == ""
    StrCpy $SkillConfigDir "$PROFILE\.claude"
  ${EndIf}
  GetFullPathName $SkillConfigDir "$SkillConfigDir"
  System::Call 'kernel32::SetEnvironmentVariableW(w "CLAUDE_CONFIG_DIR", w "$SkillConfigDir") i.r0'
  ${If} $0 == 0
    StrCpy $SkillOutput "Could not select the Claude Code configuration directory. Check directory permissions."
    Goto skill_failed
  ${EndIf}
  nsExec::ExecToStack '"$ToolBin\gev.exe" skill install'
  Pop $ExitCode
  Pop $SkillOutput
  DetailPrint "$SkillOutput"
  ${If} $ExitCode != "0"
    Goto skill_failed
  ${EndIf}
  ClearErrors
  WriteRegStr HKCU "${UNINSTALL_KEY}" "GevExecutable" "$ToolBin\gev.exe"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "ClaudeConfigDir" "$SkillConfigDir"
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "SkillInstalled" 1
  IfErrors 0 skill_done
    StrCpy $SkillOutput "The skill was installed, but its uninstall record could not be saved. Check your user registry permissions."
  skill_failed:
    DetailPrint "Claude Code skill installation failed. $SkillOutput"
    MessageBox MB_OK|MB_ICONEXCLAMATION "gevanni is installed, but Claude Code skill setup failed.$\r$\n$SkillOutput$\r$\nSee gev skill install --help, resolve the error, then run gev skill install or retry setup." /SD IDOK
  skill_done:
FunctionEnd

Function un.RemoveSkill
  ReadRegDWORD $0 HKCU "${UNINSTALL_KEY}" "SkillInstalled"
  ${If} $0 == 1
    ReadRegStr $GevExe HKCU "${UNINSTALL_KEY}" "GevExecutable"
    ReadRegStr $SkillConfigDir HKCU "${UNINSTALL_KEY}" "ClaudeConfigDir"
    System::Call 'kernel32::SetEnvironmentVariableW(w "CLAUDE_CONFIG_DIR", w "$SkillConfigDir") i.r0'
    ${If} $0 == 0
      MessageBox MB_OK|MB_ICONSTOP "Could not select the recorded Claude Code configuration. gevanni has been kept. Retry uninstalling." /SD IDOK
      SetErrorLevel 1
      Abort
    ${EndIf}
    nsExec::ExecToStack '"$GevExe" skill uninstall'
    Pop $ExitCode
    Pop $SkillOutput
    DetailPrint "$SkillOutput"
    ${If} $ExitCode != "0"
      MessageBox MB_OK|MB_ICONSTOP "Claude Code skill removal failed. gevanni has been kept.$\r$\n$SkillOutput$\r$\nResolve the error using gev skill uninstall --help, then retry uninstalling." /SD IDOK
      SetErrorLevel 1
      Abort
    ${EndIf}
  ${EndIf}
FunctionEnd

Function un.RemoveEnvironment
  !insertmacro ProviderVariables RemoveProviderVariable
  SendMessage ${HWND_BROADCAST} ${WM_SETTINGCHANGE} 0 "STR:Environment" /TIMEOUT=5000
FunctionEnd

Function un.onInit
  SetShellVarContext current
  StrCpy $RemoveData 0
FunctionEnd

Function un.DataPageCreate
  nsDialogs::Create 1018
  Pop $0
  ${If} $0 == error
    Abort
  ${EndIf}
  ${NSD_CreateLabel} 0 0 100% 44u "Uninstalling removes gevanni, its shortcut, and only the environment variables recorded by this installer. uv, Python, and the uv cache are kept."
  Pop $0
  ${NSD_CreateCheckbox} 0 54u 100% 16u "Also delete generated files and records"
  Pop $RemoveDataCheck
  ${NSD_SetState} $RemoveDataCheck $RemoveData
  ${NSD_CreateLabel} 0 80u 100% 40u "This optional deletion affects only:$\r$\n$PROFILE\.gevanni$\r$\nA storage directory configured elsewhere will be kept."
  Pop $0
  nsDialogs::Show
FunctionEnd

Function un.DataPageLeave
  ${NSD_GetState} $RemoveDataCheck $RemoveData
  ${If} $RemoveData == ${BST_CHECKED}
    MessageBox MB_YESNO|MB_ICONEXCLAMATION|MB_DEFBUTTON2 "Permanently delete all generated files and records in $PROFILE\.gevanni? This cannot be undone." /SD IDNO IDYES confirmed
    StrCpy $RemoveData 0
    Abort
  ${EndIf}
  confirmed:
FunctionEnd

Function un.RemoveData
  IfSilent done
  ${If} $RemoveData == ${BST_CHECKED}
    RMDir /r "$PROFILE\.gevanni"
  ${EndIf}
  done:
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
  Call PrepareAutostart
  Call InstallUv
  nsExec::ExecToLog '"$UvExe" --version'
  !insertmacro RequireSuccess "uv --version" "Repair your uv installation and reopen this installer."

  DetailPrint "Installing gevanni ${VERSION}. This requires network access to download dependencies."
  InitPluginsDir
  SetOutPath "$PLUGINSDIR"
  ClearErrors
  File /oname=constraints.txt "${CONSTRAINTS_FILE}"
  IfErrors 0 constraints_ready
    MessageBox MB_OK|MB_ICONSTOP "Could not extract gevanni dependency constraints. Check your temporary directory and retry this installer." /SD IDOK
    SetErrorLevel 1
    Abort
  constraints_ready:
  ClearErrors
  File /oname=${WHEEL_NAME} "${WHEEL_FILE}"
  IfErrors 0 wheel_ready
    MessageBox MB_OK|MB_ICONSTOP "Could not extract the gevanni wheel. Check your temporary directory and retry this installer." /SD IDOK
    SetErrorLevel 1
    Abort
  wheel_ready:
  ; Reinstall also repairs an existing tool environment with different dependencies.
  nsExec::ExecToLog '"$UvExe" tool install --reinstall --constraints "$PLUGINSDIR\constraints.txt" --system-certs --python "$PythonVersion" "$PLUGINSDIR\${WHEEL_NAME}[server,media]"'
  !insertmacro RequireSuccess "uv tool install" "Check network access, close any running gevanni console, then retry. See the details above."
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

  ; Keep installer files separate from the service's data in the user's .gevanni directory.
  ; The service creates its root at startup, including on the first launch.
  SetOutPath "$INSTDIR"
  ClearErrors
  WriteUninstaller "$INSTDIR\uninstall.exe"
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
  Call WriteEnvironment
  Call InstallSkill
  Call ConfigureAutostart
  DetailPrint "Installed. Open gevanni from the Start menu, or open a new terminal to use gev."
  Goto done
  registration_failed:
    MessageBox MB_OK|MB_ICONSTOP "gevanni is installed, but its shortcut or uninstall registration could not be created. Close any running gevanni console and retry this installer." /SD IDOK
    SetErrorLevel 1
    Abort
  done:
SectionEnd

Section "Uninstall"
  SetShellVarContext current
  Call un.RemoveAutostart
  ReadRegStr $UvExe HKCU "${UNINSTALL_KEY}" "UvExecutable"
  IfFileExists "$UvExe" uv_found
    SearchPath $UvExe "uv.exe"
    ${If} $UvExe == ""
      MessageBox MB_OK|MB_ICONSTOP "uv was not found. Restore uv from https://docs.astral.sh/uv/getting-started/installation/ and retry uninstalling gevanni." /SD IDOK
      SetErrorLevel 1
      Abort
    ${EndIf}
  uv_found:
  Call un.RemoveSkill
  nsExec::ExecToLog '"$UvExe" tool uninstall gevanni'
  !insertmacro RequireSuccess "uv tool uninstall gevanni" "Close any running gevanni console, check uv in a terminal, then retry uninstalling. Your generated files and records have not been removed."
  Call un.RemoveEnvironment
  Call un.RemoveData
  Delete "$SMPROGRAMS\gevanni.lnk"
  Delete "$SMPROGRAMS\gevanni.url"
  DeleteRegKey HKCU "${UNINSTALL_KEY}"
  Delete "$INSTDIR\autostart.ps1"
  Delete "$INSTDIR\autostart-task.xml"
  Delete "$INSTDIR\uninstall.exe"
  RMDir "$INSTDIR"
  ; uv, its Python installations, its cache, and other uv tools are kept.
SectionEnd
