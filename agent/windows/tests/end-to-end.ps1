# End-to-end run of the Windows checker against a real Security Hub, on Windows.
# Used by .github/workflows/windows-checker.yml, on a throwaway Windows machine
# with a fresh, empty database: it creates an owner account, pairs this machine,
# sends a report, schedules and unschedules, and unpairs.
#
#     powershell -NoProfile -ExecutionPolicy Bypass -File agent\windows\tests\end-to-end.ps1 -Server http://127.0.0.1:8000
#
# Don't run it on your own PC: it pairs, adds and removes a scheduled task,
# and deletes the checker's saved pairing.

param([Parameter(Mandatory = $true)][string]$Server)

Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'

$checker = Join-Path (Split-Path -Parent $PSScriptRoot) 'check.ps1'
$powershell = Join-Path $env:SYSTEMROOT 'System32\WindowsPowerShell\v1.0\powershell.exe'
$pairingFile = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'SecurityHub\pairing.xml'
$taskName = 'Security Hub device checker'
$headers = @{ 'X-Requested-With' = 'SecurityHub' }
$script:failures = 0

function Check([string]$Name, [bool]$Condition, $Got = $null) {
    if ($Condition) { Write-Output "ok   $Name" } else { $script:failures++; Write-Output "FAIL $Name$(if ($null -ne $Got) { "  (got: $Got)" })" }
}

# Run check.ps1 in Windows PowerShell 5.1, as people will. Returns its exit code and output.
function Invoke-Checker([string[]]$Arguments) {
    # Windows PowerShell 5.1 treats a program's stderr as errors under 'Stop'.
    $ErrorActionPreference = 'Continue'
    $output = & $powershell -NoProfile -ExecutionPolicy Bypass -File $checker @Arguments 2>&1 | Out-String
    @{ Code = $LASTEXITCODE; Output = $output }
}

Invoke-RestMethod -Method Post -Uri "$Server/api/auth/setup" -Headers $headers -ContentType 'application/json' `
    -Body (@{ name = 'Test Owner'; email = 'owner@example.com'; password = 'a long synthetic passphrase' } | ConvertTo-Json) `
    -SessionVariable session | Out-Null
$code = (Invoke-RestMethod -Method Post -Uri "$Server/api/devices/pairing-codes" -Headers $headers -WebSession $session).code

$run = Invoke-Checker @('-Pretty')
Write-Output $run.Output
Check 'a check on its own works and changes nothing' ($run.Code -eq 0 -and -not (Test-Path -LiteralPath $pairingFile)) $run.Code

$run = Invoke-Checker @('-Pair', $code, '-Server', $Server)
Check 'pairs' ($run.Code -eq 0 -and $run.Output -like '*Paired as*') $run.Output
Check 'pairing saved, token not in plain text' ((Test-Path -LiteralPath $pairingFile) -and -not ((Get-Content -Raw -LiteralPath $pairingFile) -match 'shd_'))

$run = Invoke-Checker @('-Send')
Check 'sends' ($run.Code -eq 0 -and $run.Output -like "*Sent this report to $Server*") $run.Output

$devices = @(Invoke-RestMethod -Uri "$Server/api/devices" -WebSession $session | ForEach-Object { $_ })
Check 'Security Hub lists one Windows device' ($devices.Count -eq 1 -and $devices[0].platform -eq 'windows') ($devices | ConvertTo-Json -Depth 2 -Compress)
$latest = $devices[0].latest_report
Check 'its report has all nine checks' (@($latest.checks).Count -eq 9) (@($latest.checks).Count)
Write-Output "     device: $($devices[0].model) - $($devices[0].os_name) $($devices[0].os_version)"
foreach ($item in $latest.checks) { Write-Output "     $($item.status): $($item.title) - $($item.evidence)" }

$run = Invoke-Checker @('-Schedule', '-At', '03:15')
Check 'schedules' ($run.Code -eq 0) $run.Output
$task = Get-ScheduledTask -TaskName $taskName -TaskPath '\' -ErrorAction SilentlyContinue
Check 'the task runs -Send -Quiet daily at 03:15' ($task -and $task.Actions[0].Arguments -like '*-Send -Quiet -CheckUpdates' -and
    $task.Triggers[0].StartBoundary -like '*T03:15:00*' -and $task.Principal.RunLevel -eq 'Limited')

$run = Invoke-Checker @('-Unschedule')
Check 'unschedules' ($run.Code -eq 0 -and -not (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue)) $run.Output

$run = Invoke-Checker @('-Unpair')
Check 'unpairs' ($run.Code -eq 0 -and -not (Test-Path -LiteralPath $pairingFile)) $run.Output

$run = Invoke-Checker @('-Send')
Check 'sending after unpairing says how to pair' ($run.Code -eq 1 -and $run.Output -like '*isn''t paired yet*') $run.Output

$run = Invoke-Checker @('-Pair', 'ABCD-EFGH', '-Server', 'http://hub.example.com')
Check 'plain http to another computer is refused' ($run.Code -eq 1 -and $run.Output -like '*Use an https:// address*') $run.Output

# --- Adding a device from anywhere: the install command from the Devices page, run as is ---
# Passed as -EncodedCommand, so its quotes reach PowerShell exactly as a person would paste them.
function Invoke-Pasted([string]$Command) {
    $ErrorActionPreference = 'Continue'
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($Command))
    $output = & $powershell -NoProfile -EncodedCommand $encoded 2>&1 | Out-String
    @{ Code = $LASTEXITCODE; Output = $output }
}
function Get-InstallCommand {
    $code = (Invoke-RestMethod -Method Post -Uri "$Server/api/devices/pairing-codes" -Headers $headers -WebSession $session).code
    Invoke-RestMethod -Uri "$Server/api/devices/install-command?platform=windows&code=$code&server=$Server&schedule=true" -WebSession $session
}
$installed = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'SecurityHub\checker'

$install = Get-InstallCommand
$wrong = $install.command.Replace($install.sha256.ToUpper(), ('0' * 64))
$run = Invoke-Pasted $wrong
Check 'install: a download that doesn''t match installs nothing' ($run.Output -like '*nothing was installed*' -and -not (Test-Path -LiteralPath $installed)) $run.Output

$run = Invoke-Pasted $install.command
Write-Output $run.Output
Check 'install: the checker is saved in AppData' (Test-Path -LiteralPath (Join-Path $installed 'check.ps1'))
# Captured stderr is wrapped at the console width, so compare without any whitespace.
$flat = $run.Output -replace '\s', ''
Check 'install: its hints name the installed checker' ($flat -like "*-File`"$($installed -replace '\s', '')\check.ps1`"-Schedule*") $run.Output
Check 'install: no tests are installed' (-not (Test-Path -LiteralPath (Join-Path $installed 'tests')))
$devices = @(Invoke-RestMethod -Uri "$Server/api/devices" -WebSession $session | ForEach-Object { $_ })
Check 'install: paired and reported (a second device now)' ($devices.Count -eq 2 -and @($devices | Where-Object { $_.latest_report }).Count -eq 2) $devices.Count
$task = Get-ScheduledTask -TaskName $taskName -TaskPath '\' -ErrorAction SilentlyContinue
Check 'install: daily task runs the installed checker' ($task -and $task.Actions[0].Arguments -like "*$installed\check.ps1*-Send -Quiet*") $(if ($task) { $task.Actions[0].Arguments })

# --- Updating an installed checker: the update command from the Devices page, run as is ---
. (Join-Path (Split-Path -Parent $PSScriptRoot) 'checks.ps1')
. (Join-Path (Split-Path -Parent $PSScriptRoot) 'client.ps1')
$current = $script:CheckerVersion
$mine = @($devices | Sort-Object id)[-1]
# Make its latest report look like it came from an older checker.
$older = ConvertFrom-Json (Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot 'sample-report.json'))
$older.checker_version = '0.1.0'
[void](Invoke-HubPost "$Server/api/devices/reports" (ConvertTo-Json -InputObject $older -Depth 8) (Get-HubPairing).Token)
$flagged = @(Invoke-RestMethod -Uri "$Server/api/devices" -WebSession $session | ForEach-Object { $_ }) | Where-Object { $_.id -eq $mine.id }
Check 'update: a device on an older checker is flagged' ($flagged.checker_update -eq $current) $flagged.checker_update

$update = Invoke-RestMethod -Uri "$Server/api/devices/$($mine.id)/update-command?server=$Server&schedule=true" -WebSession $session
Check 'update: the command sends, it doesn''t pair' ($update.command -like '*-Send*' -and $update.command -notlike '*-Pair*')
$run = Invoke-Pasted $update.command
$after = @(Invoke-RestMethod -Uri "$Server/api/devices" -WebSession $session | ForEach-Object { $_ })
$updated = $after | Where-Object { $_.id -eq $mine.id }
Check 'update: still two devices (nothing paired again)' ($after.Count -eq 2) $after.Count
Check 'update: its new report comes from the current checker, no longer flagged' ($updated.latest_report.checker_version -eq $current -and $null -eq $updated.checker_update) "$($updated.latest_report.checker_version) / $($updated.checker_update) / $($run.Output)"
$task = Get-ScheduledTask -TaskName $taskName -TaskPath '\' -ErrorAction SilentlyContinue
Check 'update: the daily task still runs the installed checker' ($task -and $task.Actions[0].Arguments -like "*$installed\check.ps1*-Send -Quiet*")

$cleanup = & $powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $installed 'check.ps1') -Unpair 2>&1 | Out-String
Check 'install: the installed checker unpairs and unschedules' (-not (Test-Path -LiteralPath $pairingFile) -and -not (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue)) $cleanup

Write-Output ''
if ($script:failures -gt 0) { Write-Output "$($script:failures) failed"; exit 1 }
Write-Output 'all passed'
exit 0  # not the last program's exit code (the refused pairing above exits 1)
