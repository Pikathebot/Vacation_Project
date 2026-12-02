param([switch]$UseEdge)

$ErrorActionPreference = 'Stop'
$python = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Create .venv and install requirements.txt first.' }
if ($UseEdge) {
    $action = New-ScheduledTaskAction -Execute 'powershell.exe' -WorkingDirectory $PSScriptRoot -Argument (
        '-NoProfile -NonInteractive -Command "& { $env:APX_BROWSER_CHANNEL = ''msedge''; & ''.\.venv\Scripts\python.exe'' -m airfare.cli --today; exit $LASTEXITCODE }"'
    )
} else {
    $action = New-ScheduledTaskAction -Execute $python -WorkingDirectory $PSScriptRoot -Argument '-m airfare.cli --today'
}
$utcStart = [DateTime]::UtcNow.Date.AddHours(3).AddMinutes(30)
if ($utcStart -le [DateTime]::UtcNow) { $utcStart = $utcStart.AddDays(1) }
$trigger = New-ScheduledTaskTrigger -Daily -At $utcStart.ToLocalTime()
$trigger.StartBoundary = $utcStart.ToString("yyyy-MM-dd'T'HH:mm:ss'Z'")
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable
$task = @{
    TaskName = 'APIx Demo Collection'
    Action = $action
    Trigger = $trigger
    Settings = $settings
    Description = 'Collect local synthetic airfare fixtures at 09:00 IST (03:30 UTC).'
}
Register-ScheduledTask @task
