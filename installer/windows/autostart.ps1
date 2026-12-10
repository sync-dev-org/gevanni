# Called without a console by NSIS. Uses only Windows' built-in Task Scheduler COM API.
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('Install', 'Stop', 'Remove', 'Probe')]
    [string] $Mode,
    [string] $Launcher
)

$ErrorActionPreference = 'Stop'
$ownership = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\gevanni'
$folder = $null
$taskName = $null

try {
    if ($Mode -in @('Stop', 'Remove')) {
        $record = Get-ItemProperty -LiteralPath $ownership -Name AutostartTask `
            -ErrorAction SilentlyContinue
        if ($null -eq $record) {
            exit 0
        }
    }
    $sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    $taskName = 'gevanni-' + $sid
    if ($Mode -eq 'Probe') {
        $taskName += '-probe-' + [Guid]::NewGuid().ToString('N')
    }
    $scheduler = New-Object -ComObject Schedule.Service
    $scheduler.Connect()
    $folder = $scheduler.GetFolder('\')

    if ($Mode -in @('Install', 'Probe')) {
        if (-not (Test-Path -LiteralPath $Launcher -PathType Leaf)) {
            throw 'The gevanni GUI launcher was not installed. Reinstall gevanni and retry.'
        }
        [xml] $definition = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'autostart-task.xml') -Raw
        $namespace = New-Object System.Xml.XmlNamespaceManager($definition.NameTable)
        $namespace.AddNamespace('t', 'http://schemas.microsoft.com/windows/2004/02/mit/task')
        foreach ($user in $definition.SelectNodes('//t:UserId', $namespace)) {
            $user.InnerText = $sid
        }
        $definition.SelectSingleNode('//t:Exec/t:Command', $namespace).InnerText =
            [System.IO.Path]::GetFullPath($Launcher)
        $definition.SelectSingleNode('//t:Exec/t:WorkingDirectory', $namespace).InnerText =
            $PSScriptRoot
        # Record ownership first, so a later registration or start failure can be cleaned up.
        if ($Mode -eq 'Install') {
            if (-not (Test-Path -LiteralPath $ownership)) {
                New-Item -Path $ownership -Force | Out-Null
            }
            New-ItemProperty -LiteralPath $ownership -Name AutostartTask -Value $taskName `
                -PropertyType String -Force | Out-Null
        }
        # TASK_CREATE_OR_UPDATE=6, TASK_LOGON_INTERACTIVE_TOKEN=3. No password or elevation.
        $task = $folder.RegisterTask($taskName, $definition.OuterXml, 6, $sid, $null, 3, $null)
        if ($Mode -eq 'Probe') {
            $folder.DeleteTask($taskName, 0)
            Write-Output 'Task Scheduler registration check succeeded.'
        } else {
            $task.Run($null) | Out-Null
            Write-Output 'Registered and started the gevanni logon task.'
        }
    } else {
        if ($record.AutostartTask -ne $taskName) {
            throw 'The recorded gevanni task does not belong to the current user.'
        }
        $task = $null
        try {
            $task = $folder.GetTask($taskName)
        } catch {
            # A task already removed by the user needs no stop or delete operation.
            if ($_.Exception.GetBaseException().HResult -ne -2147024894) { throw }
        }
        if ($null -ne $task) {
            # Prevent failure recovery while stopping or updating the installed runtime.
            $task.Enabled = $false
            $task.Stop(0)
            $deadline = [DateTime]::UtcNow.AddSeconds(30)
            while ($task.GetInstances(0).Count -gt 0) {
                if ([DateTime]::UtcNow -ge $deadline) {
                    throw 'The gevanni task did not stop. Its tool environment was kept.'
                }
                Start-Sleep -Milliseconds 100
            }
            if ($Mode -eq 'Remove') {
                $folder.DeleteTask($taskName, 0)
            }
        }
        if ($Mode -eq 'Remove') {
            Remove-ItemProperty -LiteralPath $ownership -Name AutostartTask
        }
        Write-Output 'Stopped the gevanni logon task.'
    }
    exit 0
} catch {
    if ($Mode -in @('Install', 'Probe')) {
        # Save the original exception before cleanup operations can replace $_.
        $exception = $_.Exception
        $logDirectory = Join-Path ([Environment]::GetFolderPath('UserProfile')) '.gevanni\logs'
        $logPath = Join-Path $logDirectory 'autostart-install.log'
        $details = @(
            'gevanni background mode setup failed.'
            'Setup has been stopped.'
            "Log: $logPath"
            ''
        )
        if ($Mode -eq 'Probe') {
            $details += 'The Task Scheduler registration check failed before changing the existing gevanni installation.'
            $details += ''
        }
        while ($null -ne $exception) {
            $details += "Exception: $($exception.GetType().FullName)"
            $details += "Message: $($exception.Message)"
            $details += ('HRESULT: 0x{0:X8}' -f $exception.HResult)
            $details += ''
            $exception = $exception.InnerException
        }
        if ($null -ne $folder -and $null -ne $taskName) {
            try {
                if ($Mode -eq 'Install') {
                    $partialTask = $folder.GetTask($taskName)
                    $partialTask.Enabled = $false
                    $partialTask.Stop(0)
                }
            } catch {
                if ($_.Exception.GetBaseException().HResult -ne -2147024894) {
                    $details += "Could not stop the partial task: $($_.Exception.ToString())"
                }
            }
            # Attempt deletion even if disabling or stopping the task failed.
            try {
                $folder.DeleteTask($taskName, 0)
            } catch {
                if ($_.Exception.GetBaseException().HResult -ne -2147024894) {
                    $details += "Could not delete task '$taskName': $($_.Exception.ToString())"
                    $details += ('To remove it manually, run: schtasks.exe /Delete /TN "{0}" /F' -f $taskName)
                }
            }
        }
        if ($Mode -eq 'Install') {
            try {
                $record = Get-ItemProperty -LiteralPath $ownership -Name AutostartTask `
                    -ErrorAction SilentlyContinue
                if ($null -ne $record) {
                    Remove-ItemProperty -LiteralPath $ownership -Name AutostartTask
                }
            } catch {
                $details += "Could not remove the task ownership record: $($_.Exception.ToString())"
                $details += 'In Registry Editor, remove the AutostartTask value under HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\gevanni.'
            }
        }
        try {
            New-Item -ItemType Directory -Path $logDirectory -Force | Out-Null
            # UTF-16LE with a BOM is read directly by the Unicode NSIS installer.
            [System.IO.File]::WriteAllText(
                $logPath, ($details -join [Environment]::NewLine), [System.Text.Encoding]::Unicode
            )
        } catch {
            $details += "Could not write the background setup log: $($_.Exception.ToString())"
        }
        [Console]::Error.WriteLine(($details -join [Environment]::NewLine))
        exit 1
    }
    Write-Error $_
    exit 1
}
