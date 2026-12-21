<#
.SYNOPSIS
Check this PC's security settings, read-only, and print a report.

.DESCRIPTION
    check.ps1                     JSON report
    check.ps1 -Pretty             readable summary
    check.ps1 -CheckUpdates       also ask Microsoft for waiting updates (slow, needs internet)

    check.ps1 -Pair CODE -Server URL   pair with Security Hub (see the Devices page)
    check.ps1 -Send                    check, then send the report to Security Hub
    check.ps1 -Unpair                  forget the pairing on this PC (and any schedule)
    check.ps1 -Schedule [-At HH:MM]    send a report every day (default 12:30)
    check.ps1 -Unschedule              stop sending every day

Run it with:
    powershell -NoProfile -ExecutionPolicy Bypass -File agent\windows\check.ps1 -Pretty
(-ExecutionPolicy Bypass applies to this one run only; it changes no setting.)

Checking writes nothing to disk and sends nothing. Pairing saves one file
(the device's token, encrypted for your Windows account); -Pair and -Send
send exactly the JSON report this prints without -Pretty. -Schedule adds a
Task Scheduler task and an errors-only log (see schedule.ps1).
#>
[CmdletBinding()]
param(
    [switch]$Pretty,
    [switch]$CheckUpdates,
    [int]$UpdatesTimeout = 120,
    [string]$Pair,
    [string]$Server,
    [switch]$Send,
    [switch]$Unpair,
    [switch]$Schedule,
    [string]$At,
    [switch]$Unschedule,
    [switch]$Quiet,
    [switch]$Version
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'

. (Join-Path $PSScriptRoot 'checks.ps1')
. (Join-Path $PSScriptRoot 'client.ps1')
. (Join-Path $PSScriptRoot 'schedule.ps1')

# How to run this checker again, wherever it is (the project folder, or installed in AppData).
$runAs = "powershell -NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""

function Write-Message([string]$Text) { [Console]::Error.WriteLine($Text) }

function Stop-WithUsage([string]$Text) {
    Write-Message "check.ps1: $Text"
    Write-Message "See: Get-Help $PSCommandPath -Detailed"
    exit 2
}

if ($Version) { Write-Output "check.ps1 $($script:CheckerVersion)"; exit 0 }

$actions = @(@($Pair, $Send, $Unpair, $Schedule, $Unschedule) | Where-Object { $_ })
if ($actions.Count -gt 1) { Stop-WithUsage 'use only one of -Pair, -Send, -Unpair, -Schedule and -Unschedule.' }
if ($Server -and -not $Pair) { Stop-WithUsage '-Server is only used with -Pair.' }
if ($Pair -and -not $Server) { Stop-WithUsage '-Pair needs -Server, e.g. -Server https://hub.example.com' }
if ($Quiet -and -not $Send) { Stop-WithUsage '-Quiet is only used with -Send.' }
if ($At -and -not $Schedule) { Stop-WithUsage '-At is only used with -Schedule.' }

if ($env:OS -ne 'Windows_NT') {
    Write-Message 'This checker is for Windows. On a Mac, run: python3 agent/check.py'
    exit 2
}

if ($Unpair) {
    $unscheduled = Uninstall-HubSchedule
    if (Remove-HubPairing) {
        Write-Output 'This PC''s pairing was deleted. To stop it showing in Security Hub, remove it on the Devices page.'
    } else {
        Write-Output 'This PC wasn''t paired.'
    }
    if ($unscheduled) { Write-Output 'The daily schedule was removed too.' }
    exit 0
}

if ($Unschedule) {
    if (Uninstall-HubSchedule) { Write-Output 'The daily schedule was removed.' } else { Write-Output 'There was no daily schedule.' }
    exit 0
}

if ($Schedule) {
    try {
        if ($null -eq (Get-HubPairing)) {
            throw 'Pair this PC first: on the Devices page, click Add a device and run the command it shows.'
        }
        $time = if ($At) { $At } else { $script:DefaultTime }
        $done = Install-HubSchedule $PSCommandPath $time
    } catch {
        Write-Message "Not scheduled: $($_.Exception.Message)"
        exit 1
    }
    Write-Output "This PC will send a report every day at $($done.Time) (or as soon as it can, if it was off or asleep)."
    Write-Output "Schedule: Task Scheduler > Task Scheduler Library > $($done.Task)"
    Write-Output "Errors, if any, are written to: $($done.Log)"
    Write-Output "To stop: $runAs -Unschedule"
    exit 0
}

if ($Pair) {
    try {  # check the address before spending time on the checks
        [void](ConvertTo-HubServer $Server)
    } catch {
        Write-Message "Not paired: $($_.Exception.Message)"
        exit 1
    }
}

$facts = Read-HubFacts -CheckUpdates:$CheckUpdates -UpdatesTimeout $UpdatesTimeout
$report = New-HubReport $facts (Get-Date)
if (-not $Quiet) {
    if ($Pretty) { Write-Output (Format-HubReport $report) } else { Write-Output (ConvertTo-ReportJson $report) }
}

try {
    if ($Pair) {
        $paired = Invoke-HubPair $Server $Pair $report
        Write-Message ''
        Write-Message "Paired as `"$($paired.Name)`" and sent this report to $($paired.Server)."
        Write-Message "To send a report every day: $runAs -Schedule"
    } elseif ($Send) {
        $sentTo = Send-HubReport $report
        if (-not $Quiet) {
            Write-Message ''
            Write-Message "Sent this report to $sentTo."
        }
    }
} catch {
    $text = "$($_.Exception.Message)"
    if ($Quiet) {  # one line in the schedule's log, with the time
        Write-HubLog "Not sent: $text"
    } else {
        Write-Message ''
        Write-Message "Not sent: $text"
    }
    exit 1
}
exit 0
