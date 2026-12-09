# Called without a console by NSIS. Uses only Windows' built-in Task Scheduler COM API.
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('Install', 'Stop', 'Remove')]
    [string] $Mode,
    [string] $Launcher
)

$ErrorActionPreference = 'Stop'
$ownership = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\gevanni'

try {
    if ($Mode -ne 'Install') {
        $record = Get-ItemProperty -LiteralPath $ownership -Name AutostartTask `
            -ErrorAction SilentlyContinue
        if ($null -eq $record) {
            exit 0
        }
    }
    $sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    $taskName = 'gevanni-' + $sid
    $scheduler = New-Object -ComObject Schedule.Service
    $scheduler.Connect()
    $folder = $scheduler.GetFolder('\')

    if ($Mode -eq 'Install') {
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
        if (-not (Test-Path -LiteralPath $ownership)) {
            New-Item -Path $ownership -Force | Out-Null
        }
        New-ItemProperty -LiteralPath $ownership -Name AutostartTask -Value $taskName `
            -PropertyType String -Force | Out-Null
        # TASK_CREATE_OR_UPDATE=6, TASK_LOGON_INTERACTIVE_TOKEN=3. No password or elevation.
        $task = $folder.RegisterTask($taskName, $definition.OuterXml, 6, $sid, $null, 3, $null)
        $task.Run($null) | Out-Null
        Write-Output 'Registered and started the gevanni logon task.'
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
    Write-Error $_
    exit 1
}
