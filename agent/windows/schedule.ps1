# Running the checker once a day with Task Scheduler, the scheduler built into Windows.
#
# `check.ps1 -Schedule` registers one task, "Security Hub device checker", that
# runs `check.ps1 -Send -Quiet -CheckUpdates` every day. It runs as you, only
# while you're signed in (so it can read its saved pairing), and if the PC was
# off or asleep at that time, it runs as soon as it can.
#
# Nothing runs as an administrator. The task only does what -Send does: read
# settings and send the report.
#
# What it writes:
#   the task, in Task Scheduler's top folder
#   %LOCALAPPDATA%\SecurityHub\checker.log   errors only, one line each
#
# `check.ps1 -Unschedule` (or -Unpair) removes the task. The log stays, so you
# can still read why past runs failed; it's safe to delete.

Set-StrictMode -Version 2.0

$script:TaskName = 'Security Hub device checker'
$script:DefaultTime = '12:30'  # midday: a time most PCs are on
$script:LogPath = Join-Path $script:HubFolder 'checker.log'

function Test-ScheduleTime([string]$Time) {
    $Time -match '^([01]?[0-9]|2[0-3]):[0-5][0-9]$'
}

# The command line the task runs.
function Get-ScheduleArguments([string]$ScriptPath) {
    if ($ScriptPath.Contains('"')) { throw 'The checker''s folder name contains a quote, which the schedule can''t handle.' }
    '-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + $ScriptPath + '" -Send -Quiet -CheckUpdates'
}

function Install-HubSchedule([string]$ScriptPath, [string]$Time = $script:DefaultTime, [string]$TaskName = $script:TaskName) {
    if (-not (Test-ScheduleTime $Time)) { throw "'$Time' isn't a time. Use HH:MM, e.g. 12:30" }
    $powershell = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $action = New-ScheduledTaskAction -Execute $powershell -Argument (Get-ScheduleArguments $ScriptPath) `
        -WorkingDirectory (Split-Path -Parent $ScriptPath)
    $at = [datetime]::ParseExact($Time.PadLeft(5, '0'), 'HH:mm', [Globalization.CultureInfo]::InvariantCulture)
    $trigger = New-ScheduledTaskTrigger -Daily -At $at
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
        -ExecutionTimeLimit (New-TimeSpan -Minutes 15) -MultipleInstances IgnoreNew
    $me = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $principal = New-ScheduledTaskPrincipal -UserId $me -LogonType Interactive -RunLevel Limited
    [void](Register-ScheduledTask -TaskName $TaskName -TaskPath '\' -Action $action -Trigger $trigger `
        -Settings $settings -Principal $principal -Force `
        -Description 'Sends this PC''s security check to Security Hub once a day. Read-only.')
    @{ Time = $at.ToString('HH:mm'); Task = $TaskName; Log = $script:LogPath }
}

# Remove the task. $true if there was one.
function Uninstall-HubSchedule([string]$TaskName = $script:TaskName) {
    $task = Get-ScheduledTask -TaskName $TaskName -TaskPath '\' -ErrorAction SilentlyContinue
    if (-not $task) { return $false }
    Unregister-ScheduledTask -TaskName $TaskName -TaskPath '\' -Confirm:$false
    return $true
}

# One line in the log, for a scheduled run that failed.
function Write-HubLog([string]$Message, [string]$Path = $script:LogPath) {
    $folder = Split-Path -Parent $Path
    if (-not (Test-Path -LiteralPath $folder)) { [void](New-Item -ItemType Directory -Path $folder) }
    $stamp = (Get-Date).ToUniversalTime().ToString("yyyy-MM-dd'T'HH:mm:ss'Z'", [Globalization.CultureInfo]::InvariantCulture)
    Add-Content -LiteralPath $Path -Value "$stamp $Message" -Encoding UTF8
}
