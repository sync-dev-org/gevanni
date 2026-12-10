# Installation journal and recovery. No environment variable values are written to the log.
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('Begin', 'Save', 'Run', 'Rollback', 'Commit')]
    [string] $Mode,
    [string] $StateDirectory,
    [ValidateSet('Path', 'Registry', 'Environment', 'Task', 'Tool', 'Skill')]
    [string] $Kind,
    [string] $Target,
    [string] $UvExe,
    [string] $Wheel,
    [int] $IncludeTask = 0,
    [string] $CommandFile,
    [string] $OutputFile,
    [string] $Reason,
    [string] $LogPath
)

$ErrorActionPreference = 'Stop'
$script:journal = $null
$script:recoverySource = [System.IO.File]::ReadAllText($PSCommandPath)
if (-not $LogPath) {
    $LogPath = Join-Path ([Environment]::GetFolderPath('UserProfile')) '.gevanni\logs\installer.log'
}

function Write-Log([string] $Text) {
    [System.IO.Directory]::CreateDirectory((Split-Path -Parent $LogPath)) | Out-Null
    Add-Content -LiteralPath $LogPath -Value $Text -Encoding Unicode
}

function Write-OperationError($Failure) {
    # Error messages and source text can contain registry values. Emit metadata only.
    $location = $Failure.InvocationInfo
    if ($null -ne $location) {
        Write-Log ('Location: {0}:{1}' -f $location.ScriptName, $location.ScriptLineNumber)
    }
    if ($Failure.ScriptStackTrace) { Write-Log ('Stack: ' + $Failure.ScriptStackTrace) }
    $exception = $Failure.Exception
    while ($null -ne $exception) {
        Write-Log ('Exception: {0}; HRESULT: 0x{1:X8}' -f $exception.GetType().FullName, $exception.HResult)
        $method = $exception.TargetSite
        if ($null -ne $method -and $null -ne $method.DeclaringType) {
            Write-Log ('Method: {0}.{1}' -f $method.DeclaringType.FullName, $method.Name)
        }
        $exception = $exception.InnerException
    }
}

function Save-Journal {
    $file = Join-Path $StateDirectory 'journal.clixml'
    $temporary = $file + '.new'
    $script:journal | Export-Clixml -LiteralPath $temporary -Depth 50
    if ([System.IO.File]::Exists($file)) {
        # Windows PowerShell coerces $null to an empty string for this string parameter.
        [System.IO.File]::Replace($temporary, $file,
            [System.Management.Automation.Language.NullString]::Value)
    } else {
        [System.IO.File]::Move($temporary, $file)
    }
}

function New-PrivateDirectory([string] $Path) {
    $directory = [System.IO.Directory]::CreateDirectory($Path)
    $sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User
    $acl = New-Object System.Security.AccessControl.DirectorySecurity
    $acl.SetAccessRuleProtection($true, $false)
    $acl.SetOwner($sid)
    $rule = New-Object System.Security.AccessControl.FileSystemAccessRule(
        $sid, 'FullControl', 'ContainerInherit, ObjectInherit', 'None', 'Allow')
    $acl.AddAccessRule($rule)
    $directory.SetAccessControl($acl)
}

function Remove-Journal {
    try {
        Remove-Item -LiteralPath $StateDirectory -Recurse -Force
    } catch {
        # Deletion can remove some files before failing. Retain a usable recovery record.
        New-PrivateDirectory $StateDirectory
        Save-Journal
        [System.IO.File]::WriteAllText((Join-Path $StateDirectory 'recover.ps1'),
            $script:recoverySource, [System.Text.Encoding]::UTF8)
        throw
    }
}

function Add-Entry($Entry) {
    $script:journal.Entries += $Entry
    # Persist the destination before any rename: recovery also handles an interrupted save.
    Save-Journal
}

function Get-PathItem([string] $Path) {
    try { return Get-Item -LiteralPath $Path -Force -ErrorAction Stop } catch {
        if ($_.CategoryInfo.Category -eq 'ObjectNotFound') { return $null }
        throw
    }
}

function Remove-Path([string] $Path) {
    $item = Get-PathItem $Path
    if ($null -eq $item) { return }
    if ($item.PSIsContainer) {
        # Directory.Delete removes a junction itself rather than its destination.
        $reparse = ($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0
        [System.IO.Directory]::Delete($Path, -not $reparse)
    } else {
        [System.IO.File]::Delete($Path)
    }
}

function Move-Path([string] $Source, [string] $Destination, [bool] $Directory) {
    if ($Directory) {
        [System.IO.Directory]::Move($Source, $Destination)
    } else {
        [System.IO.File]::Move($Source, $Destination)
    }
}

function Save-Path([string] $Path) {
    $Path = [System.IO.Path]::GetFullPath($Path)
    if (@($script:journal.Entries | Where-Object { $_.Kind -eq 'Path' -and $_.Target -eq $Path }).Count) {
        return
    }
    $item = Get-PathItem $Path
    $parents = @()
    $parent = Split-Path -Parent $Path
    while ($parent -and $null -eq (Get-PathItem $parent)) {
        $parents += $parent
        $parent = Split-Path -Parent $parent
    }
    $entry = @{
        Kind = 'Path'; Target = $Path; Existed = ($null -ne $item)
        Directory = ($null -ne $item -and $item.PSIsContainer)
        # A leading dot also prevents uv from treating a saved environment as another tool.
        Backup = Join-Path (Split-Path -Parent $Path) ('.' + [System.IO.Path]::GetFileName($Path) + '.gevanni-rollback-' + $script:journal.Id)
        MissingParents = $parents; Restored = $false
    }
    Add-Entry $entry
    if ($entry.Existed) { Move-Path $Path $entry.Backup $entry.Directory }
}

function Read-RegistryTree($Key) {
    $values = @()
    foreach ($name in $Key.GetValueNames()) {
        $values += @{
            Name = $name; Kind = [int] $Key.GetValueKind($name)
            Value = $Key.GetValue($name, $null,
                [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
        }
    }
    $children = @{}
    foreach ($name in $Key.GetSubKeyNames()) {
        $child = $Key.OpenSubKey($name)
        try { $children[$name] = Read-RegistryTree $child } finally { $child.Dispose() }
    }
    return @{ Values = $values; Children = $children }
}

function Set-RegistryValue($Key, [string] $Name, $Value, [int] $Kind) {
    # CLIXML may deserialize an array as object[]; SetValue needs the original CLR type.
    switch ($Kind) {
        ([int] [Microsoft.Win32.RegistryValueKind]::MultiString) { $Value = [string[]] $Value }
        ([int] [Microsoft.Win32.RegistryValueKind]::Binary) { $Value = [byte[]] $Value }
        ([int] [Microsoft.Win32.RegistryValueKind]::None) { $Value = [byte[]] $Value }
        ([int] [Microsoft.Win32.RegistryValueKind]::DWord) { $Value = [int] $Value }
        ([int] [Microsoft.Win32.RegistryValueKind]::QWord) { $Value = [long] $Value }
        default { $Value = [string] $Value }
    }
    $Key.SetValue($Name, $Value, [Microsoft.Win32.RegistryValueKind] $Kind)
}

function Write-RegistryTree($Key, $Tree) {
    foreach ($value in $Tree['Values']) {
        Set-RegistryValue $Key $value.Name $value.Value $value.Kind
    }
    foreach ($name in $Tree['Children'].Keys) {
        $child = $Key.CreateSubKey($name)
        try { Write-RegistryTree $child $Tree['Children'][$name] } finally { $child.Dispose() }
    }
}

function Save-Registry([string] $Path) {
    $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey($Path)
    $tree = $null
    if ($null -ne $key) {
        try { $tree = Read-RegistryTree $key } finally { $key.Dispose() }
    }
    Add-Entry @{ Kind = 'Registry'; Target = $Path; Tree = $tree; Restored = $false }
}

function Save-Environment([string] $Name) {
    if (@($script:journal.Entries | Where-Object { $_.Kind -eq 'Environment' -and $_.Target -eq $Name }).Count) {
        return
    }
    $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Environment')
    $entry = @{ Kind = 'Environment'; Target = $Name; Existed = $false; Restored = $false }
    if ($null -ne $key) {
        try {
            if ($key.GetValueNames() -contains $Name) {
                $entry.Existed = $true
                $entry.ValueKind = [int] $key.GetValueKind($Name)
                $entry.Value = $key.GetValue($Name, $null,
                    [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
            }
        } finally { $key.Dispose() }
    }
    Add-Entry $entry
}

function Get-TaskFolder {
    $scheduler = New-Object -ComObject Schedule.Service
    $scheduler.Connect()
    return $scheduler.GetFolder('\')
}

function Get-RecordedTask($Folder, [string] $Name) {
    try { return $Folder.GetTask($Name) } catch {
        if ($_.Exception.GetBaseException().HResult -eq -2147024894) { return $null }
        throw
    }
}

function Save-Task {
    $ownership = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\gevanni'
    $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey($ownership)
    $recorded = $null
    if ($null -ne $key) {
        try { $recorded = $key.GetValue('AutostartTask') } finally { $key.Dispose() }
    }
    if (-not $recorded -and -not $IncludeTask) { return }
    $sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    $name = 'gevanni-' + $sid
    if ($recorded -and $recorded -ne $name) { throw 'The recorded task belongs to another user.' }
    $task = Get-RecordedTask (Get-TaskFolder) $name
    $entry = @{ Kind = 'Task'; Target = $name; Sid = $sid; Existed = ($null -ne $task); Restored = $false }
    if ($null -ne $task) {
        $entry.Xml = $task.Xml
        $entry.Enabled = $task.Enabled
        $entry.Running = ($task.GetInstances(0).Count -gt 0)
    }
    Add-Entry $entry
}

function Stop-Task($Folder, [string] $Name) {
    $task = Get-RecordedTask $Folder $Name
    if ($null -eq $task) { return }
    $task.Enabled = $false
    $task.Stop(0)
    $deadline = [DateTime]::UtcNow.AddSeconds(30)
    while ($task.GetInstances(0).Count -gt 0) {
        if ([DateTime]::UtcNow -ge $deadline) { throw 'The installed task could not be stopped.' }
        Start-Sleep -Milliseconds 100
    }
    $Folder.DeleteTask($Name, 0)
}

function Invoke-Native([string] $Program, [string] $Arguments) {
    $start = New-Object System.Diagnostics.ProcessStartInfo
    $start.FileName = $Program
    $start.Arguments = $Arguments
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    $start.StandardOutputEncoding = [System.Text.Encoding]::UTF8
    $start.StandardErrorEncoding = [System.Text.Encoding]::UTF8
    $process = [System.Diagnostics.Process]::Start($start)
    try {
        $stdout = $process.StandardOutput.ReadToEndAsync()
        $stderr = $process.StandardError.ReadToEndAsync()
        $process.WaitForExit()
        $output = $stdout.Result
        $errors = $stderr.Result
        if ($process.ExitCode -ne 0) {
            if ($output) { Write-Log $output }
            if ($errors) { Write-Log $errors }
        }
        if ($output) { [Console]::Out.Write($output) }
        if ($errors) { [Console]::Error.Write($errors) }
        return @{ Code = $process.ExitCode; Output = $output }
    } finally { $process.Dispose() }
}

function Get-UvDirectory([string] $Arguments) {
    $result = Invoke-Native $UvExe $Arguments
    if ($result.Code -ne 0) { throw 'uv could not locate its tool directories. See the command output in this log.' }
    $path = $result.Output.TrimEnd([char[]] "`r`n")
    if (-not [System.IO.Path]::IsPathRooted($path)) { throw 'uv returned an invalid tool directory.' }
    return [System.IO.Path]::GetFullPath($path)
}

function Save-Tool {
    # uv-tool/src/lib.rs: tool_dir(name) = root/name; the receipt is inside the environment.
    $environment = Join-Path (Get-UvDirectory 'tool dir') 'gevanni'
    $bin = Get-UvDirectory 'tool dir --bin'
    $owned = @()
    if ($null -ne (Get-PathItem $environment)) {
        # gevanni requires Python 3.12, whose stdlib tomllib reads the complete uv receipt.
        $python = Join-Path $environment 'Scripts\python.exe'
        $receipt = Join-Path $environment 'uv-receipt.toml'
        $code = 'import json,sys,tomllib; d=tomllib.load(open(sys.argv[1],''rb'')); print(json.dumps([e[''install-path''] for e in d[''tool''][''entrypoints'']]))'
        $result = Invoke-Native $python ('-I -c "' + $code + '" "' + $receipt + '"')
        if ($result.Code -ne 0) { throw 'Could not read the existing uv tool receipt before replacing the environment.' }
        # Windows PowerShell 5.1 emits a JSON array as one object unless explicitly enumerated.
        $owned = @(($result.Output | ConvertFrom-Json) | ForEach-Object { [System.IO.Path]::GetFullPath($_) })
    }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $archive = [System.IO.Compression.ZipFile]::OpenRead($Wheel)
    $names = @()
    try {
        $metadata = @($archive.Entries | Where-Object { $_.FullName -match '\.dist-info/entry_points.txt$' })
        if ($metadata.Count -ne 1) { throw 'The wheel does not have a unique entry point definition.' }
        $reader = New-Object System.IO.StreamReader($metadata[0].Open())
        try { $text = $reader.ReadToEnd() } finally { $reader.Dispose() }
        $section = ''
        foreach ($line in ($text -split '\r?\n')) {
            if ($line -match '^\s*\[([^]]+)\]') { $section = $Matches[1]; continue }
            if ($section -in @('console_scripts', 'gui_scripts') -and $line -match '^\s*([^=\s]+)\s*=') {
                $name = $Matches[1] + '.exe'
                if ([System.IO.Path]::GetFileName($name) -ne $name) { throw 'An entry point name contains a directory.' }
                $names += Join-Path $bin $name
            }
        }
    } finally { $archive.Dispose() }
    foreach ($path in $names) {
        if ($null -ne (Get-PathItem $path) -and $owned -notcontains $path) {
            throw "An executable not owned by this uv tool already exists: $path. Move it yourself before retrying."
        }
    }
    foreach ($path in @($owned + $names | Select-Object -Unique)) { Save-Path $path }
    Save-Path $environment
}

function Restore-Entry($Entry) {
    switch ($Entry.Kind) {
        'Path' {
            if ($null -ne (Get-PathItem $Entry.Backup)) {
                Remove-Path $Entry.Target
                Move-Path $Entry.Backup $Entry.Target $Entry.Directory
            } elseif (-not $Entry.Existed) {
                Remove-Path $Entry.Target
            } elseif ($null -eq (Get-PathItem $Entry.Target)) {
                throw 'Both the original path and its backup are missing.'
            }
            foreach ($parent in $Entry.MissingParents) {
                if ([System.IO.Directory]::Exists($parent) -and @(Get-ChildItem -LiteralPath $parent -Force).Count -eq 0) {
                    [System.IO.Directory]::Delete($parent)
                }
            }
        }
        'Environment' {
            $key = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey('Environment')
            try {
                if ($Entry.Existed) {
                    Set-RegistryValue $key $Entry.Target $Entry.Value $Entry.ValueKind
                } else { $key.DeleteValue($Entry.Target, $false) }
            } finally { $key.Dispose() }
        }
        'Registry' {
            [Microsoft.Win32.Registry]::CurrentUser.DeleteSubKeyTree($Entry.Target, $false)
            if ($null -ne $Entry.Tree) {
                $key = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey($Entry.Target)
                try { Write-RegistryTree $key $Entry.Tree } finally { $key.Dispose() }
            }
        }
        'Task' {
            if ($Entry.Existed) {
                $folder = Get-TaskFolder
                $task = $folder.RegisterTask($Entry.Target, $Entry.Xml, 6, $Entry.Sid, $null, 3, $null)
                if ($Entry.Running) {
                    $task.Enabled = $true
                    $task.Run($null) | Out-Null
                }
                $task.Enabled = $Entry.Enabled
            }
        }
    }
    $Entry.Restored = $true
    Save-Journal
}

function Test-RecoveryRecord {
    if (-not $StateDirectory) { return $false }
    return ([System.IO.File]::Exists((Join-Path $StateDirectory 'journal.clixml')) -and
        [System.IO.File]::Exists((Join-Path $StateDirectory 'recover.ps1')))
}

function Write-RecoveryHint([string] $RecoveryMode) {
    # Save/Run failures are followed by rollback, which can remove this record entirely.
    if ($Mode -notin @('Rollback', 'Commit')) { return }
    if (-not (Test-RecoveryRecord)) { return }
    Write-Log "Recovery record: $StateDirectory"
    Write-Log ('Close any running gevanni process, resolve the reported permissions or file locks, then run: powershell.exe -NoProfile -ExecutionPolicy Bypass -File "{0}" -Mode {1} -StateDirectory "{2}"' -f (Join-Path $StateDirectory 'recover.ps1'), $RecoveryMode, $StateDirectory)
}

try {
    if ($Mode -eq 'Begin') {
        if (-not $StateDirectory) {
            $StateDirectory = Join-Path $env:LOCALAPPDATA ('gevanni\installer-rollback\' + [Guid]::NewGuid().ToString('N'))
        }
        if (Test-Path -LiteralPath $StateDirectory) { throw 'The recovery directory already exists.' }
        New-PrivateDirectory $StateDirectory
        $script:journal = @{ Id = [Guid]::NewGuid().ToString('N'); Entries = @(); LogPath = $LogPath; Committed = $false; Started = [DateTime]::UtcNow }
        Save-Journal
        Copy-Item -LiteralPath $PSCommandPath -Destination (Join-Path $StateDirectory 'recover.ps1')
        [System.IO.Directory]::CreateDirectory((Split-Path -Parent $LogPath)) | Out-Null
        [System.IO.File]::WriteAllText($LogPath, '', [System.Text.Encoding]::Unicode)
        if ($OutputFile) { [System.IO.File]::WriteAllText($OutputFile, $StateDirectory, [System.Text.Encoding]::Unicode) }
        exit 0
    }
    if (-not $StateDirectory) {
        Write-Log $Reason
        Write-Log 'Setup stopped before changing the existing gevanni installation.'
        exit 0
    }
    $script:journal = Import-Clixml -LiteralPath (Join-Path $StateDirectory 'journal.clixml')
    $LogPath = $script:journal.LogPath
    switch ($Mode) {
        'Save' {
            switch ($Kind) {
                'Path' { Save-Path $Target }
                'Registry' { Save-Registry $Target }
                'Environment' { Save-Environment $Target }
                'Task' { Save-Task }
                'Tool' { Save-Tool }
                'Skill' {
                    $item = Get-PathItem $Target
                    # Keep an unowned skill visible so gev skill install still refuses it.
                    if ($null -eq $item -or (($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -eq 0 -and
                        (Test-Path -LiteralPath (Join-Path $Target '.gevanni-skill') -PathType Leaf))) {
                        Save-Path $Target
                    }
                }
            }
        }
        'Run' {
            $command = Get-Content -LiteralPath $CommandFile -Raw -Encoding Unicode
            if ($command -notmatch '^"([^"]+)"\s*(.*)$') { throw 'The installer command has no quoted executable path.' }
            $result = Invoke-Native $Matches[1] $Matches[2]
            exit $result.Code
        }
        'Rollback' {
            if ($script:journal.Committed) { throw 'Installation is committed. Use -Mode Commit to retry backup cleanup.' }
            Write-Log $Reason
            $autostartLog = Join-Path ([Environment]::GetFolderPath('UserProfile')) '.gevanni\logs\autostart-install.log'
            if ((Test-Path -LiteralPath $autostartLog) -and (Get-Item -LiteralPath $autostartLog).LastWriteTimeUtc -ge $script:journal.Started) {
                Write-Log (Get-Content -LiteralPath $autostartLog -Raw -Encoding Unicode)
            }
            $failures = @()
            $entries = @($script:journal.Entries)
            [array]::Reverse($entries)
            foreach ($entry in $entries) {
                if ($entry.Kind -eq 'Task' -and -not $entry.Restored) {
                    try { Stop-Task (Get-TaskFolder) $entry.Target } catch {
                        $failures += $entry.Target
                        Write-Log "Could not stop task '$($entry.Target)' before restoring files. Close gevanni and retry recovery."
                        Write-OperationError $_
                    }
                }
            }
            foreach ($entry in $entries) {
                if ($entry.Restored) { continue }
                try {
                    if ($entry.Kind -eq 'Task' -and $failures.Count) { throw 'Restore the other items before restarting the previous task.' }
                    Restore-Entry $entry
                } catch {
                    $failures += $entry.Target
                    # Registry API errors can contain values. Report only type and HRESULT here.
                    Write-Log ("Could not restore {0}: {1}. Exception: {2}; HRESULT: 0x{3:X8}" -f $entry.Kind, $entry.Target, $_.Exception.GetType().FullName, $_.Exception.HResult)
                    Write-OperationError $_
                    if ($entry.Kind -eq 'Path') { Write-Log "Backup: $($entry.Backup)" }
                }
            }
            if ($failures.Count) {
                Write-Log 'Installation failed. Recovery is incomplete; the remaining backups have been kept.'
                Write-RecoveryHint 'Rollback'
                exit 1
            }
            Remove-Journal
            Write-Log 'Installation failed. The previous state has been restored.'
        }
        'Commit' {
            $script:journal.Committed = $true
            Save-Journal
            $failures = @()
            foreach ($entry in $script:journal.Entries) {
                if ($entry.Kind -ne 'Path' -or $entry.Restored) { continue }
                try { Remove-Path $entry.Backup } catch {
                    $failures += $entry.Backup
                    Write-Log "Could not delete backup: $($entry.Backup)"
                    Write-OperationError $_
                }
            }
            if (-not $failures.Count) {
                try { Remove-Journal } catch {
                    $failures += $StateDirectory
                    Write-OperationError $_
                }
            }
            if ($failures.Count) {
                Write-Log 'Installation succeeded, but backup cleanup is incomplete.'
                Write-RecoveryHint 'Commit'
                exit 1
            }
        }
    }
    exit 0
} catch {
    # Never serialize the journal or registry values into diagnostics.
    if ($Mode -eq 'Commit') { Write-Log 'Installation succeeded, but backup cleanup is incomplete.' }
    Write-Log ("Installer recovery operation failed. Exception: {0}; HRESULT: 0x{1:X8}" -f $_.Exception.GetType().FullName, $_.Exception.HResult)
    Write-OperationError $_
    if ($StateDirectory) { Write-RecoveryHint $(if ($Mode -eq 'Commit') { 'Commit' } else { 'Rollback' }) }
    exit 1
}
