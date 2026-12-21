# Tests for the Windows checker. No test framework needed:
#
#     pwsh -NoProfile -File agent/windows/tests/run-tests.ps1
#     powershell -NoProfile -ExecutionPolicy Bypass -File agent\windows\tests\run-tests.ps1
#
# They check the decisions (pass / fail / unknown and their wording) with
# sample values, so they run on any computer with PowerShell. Reading real
# settings is tried on Windows by .github/workflows/windows-checker.yml.
#
# -WriteSample PATH saves a report built from sample values, so the backend's
# tests can check it fits the API.

param([string]$WriteSample)

Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $PSScriptRoot
. (Join-Path $root 'checks.ps1')
. (Join-Path $root 'client.ps1')
. (Join-Path $root 'schedule.ps1')

$script:failures = 0
function Check([string]$Name, [bool]$Condition, $Got = $null) {
    if ($Condition) {
        Write-Output "ok   $Name"
    } else {
        $script:failures++
        Write-Output "FAIL $Name$(if ($null -ne $Got) { "  (got: $Got)" })"
    }
}
function Is($Result, [string]$Status, [string]$Evidence = '') {
    $Result.status -eq $Status -and (-not $Evidence -or $Result.evidence -like "*$Evidence*")
}
function Show($Result) { "$($Result.status): $($Result.evidence)" }

$today = [datetime]'2026-12-21'
$now = [datetime]::SpecifyKind([datetime]'2026-12-21T09:30:00', 'Utc')

# --- Files stay plain ASCII (Windows PowerShell 5.1 misreads anything else) ---
foreach ($file in Get-ChildItem -Path $root -Recurse -Filter '*.ps1') {
    $bytes = [IO.File]::ReadAllBytes($file.FullName)
    Check "$($file.Name) is plain ASCII" (-not ($bytes | Where-Object { $_ -gt 127 } | Select-Object -First 1))
}

# --- Disk encryption ---
$r = ConvertTo-DiskEncryptionCheck @{ Drive = 'C:'; Value = 1 }
Check 'BitLocker on passes' (Is $r 'pass' 'BitLocker is on for C:') (Show $r)
Check 'a pass has no fix' ($null -eq $r.fix)
$r = ConvertTo-DiskEncryptionCheck @{ Drive = 'C:'; Value = 2 }
Check 'BitLocker off fails' (Is $r 'fail' 'off for C:') (Show $r)
Check 'a fail says how to fix it' ($r.fix -like '*Manage BitLocker*')
$r = ConvertTo-DiskEncryptionCheck @{ Drive = 'C:'; Value = 3 }
Check 'encrypting is unknown until done' (Is $r 'unknown' 'being encrypted') (Show $r)
$r = ConvertTo-DiskEncryptionCheck @{ Drive = 'C:'; Value = 5 }
Check 'suspended fails, fix is Resume' ((Is $r 'fail' 'suspended') -and $r.fix -like '*Resume protection*') (Show $r)
$r = ConvertTo-DiskEncryptionCheck @{ Drive = 'C:'; Value = 8 }
Check 'waiting for activation fails' (Is $r 'fail' 'waiting to be turned on') (Show $r)
$r = ConvertTo-DiskEncryptionCheck @{ Drive = 'C:'; Value = $null }
Check 'no value is unknown, with how to look' ((Is $r 'unknown') -and $r.fix -like "Couldn't check automatically. To check yourself:*") (Show $r)
$r = ConvertTo-DiskEncryptionCheck @{ Error = 'Class not registered' }
Check 'a read error is unknown, with the error' (Is $r 'unknown' 'Class not registered') (Show $r)
$r = ConvertTo-DiskEncryptionCheck @{ Drive = 'C:'; Value = 42 }
Check 'a strange value is unknown' (Is $r 'unknown' 'unexpected') (Show $r)

# --- Firewall ---
$on = @(@{ Name = 'Domain'; Enabled = 'True' }, @{ Name = 'Private'; Enabled = 'True' }, @{ Name = 'Public'; Enabled = 'True' })
$r = ConvertTo-FirewallCheck @{ Profiles = $on }
Check 'firewall on everywhere passes' (Is $r 'pass' 'On for Domain, Private, Public networks.') (Show $r)
$r = ConvertTo-FirewallCheck @{ Profiles = @($on[0], $on[1], @{ Name = 'Public'; Enabled = 'False' }) }
Check 'firewall off for Public fails' (Is $r 'fail' 'Off for Public networks.') (Show $r)
$r = ConvertTo-FirewallCheck @{ Profiles = @() }
Check 'no profiles is unknown' (Is $r 'unknown') (Show $r)

# --- Antivirus ---
$r = ConvertTo-AntivirusCheck @{ Products = @(@{ Name = 'Windows Defender'; State = 397568 }) }
Check 'Defender on and current passes' (Is $r 'pass' 'Windows Defender is on and up to date.') (Show $r)
$r = ConvertTo-AntivirusCheck @{ Products = @(@{ Name = 'Windows Defender'; State = 397584 }) }
Check 'out-of-date definitions fail' (Is $r 'fail' 'out of date') (Show $r)
$r = ConvertTo-AntivirusCheck @{ Products = @(@{ Name = 'Windows Defender'; State = 393472 }) }
Check 'Defender off fails' (Is $r 'fail' 'No antivirus is turned on') (Show $r)
$r = ConvertTo-AntivirusCheck @{ Products = @(@{ Name = 'Windows Defender'; State = 393472 }, @{ Name = 'Contoso AV'; State = 266240 }) }
Check 'another antivirus that is on passes' (Is $r 'pass' 'Contoso AV is on') (Show $r)
$r = ConvertTo-AntivirusCheck @{ SecurityCenterError = 'Invalid namespace'; Defender = @{ AntivirusEnabled = $true; RealTimeProtectionEnabled = $true; SignatureAgeDays = 1 } }
Check 'no Security Center: Defender on passes' (Is $r 'pass' 'definitions are 1 day old') (Show $r)
$r = ConvertTo-AntivirusCheck @{ Defender = @{ AntivirusEnabled = $true; RealTimeProtectionEnabled = $true; SignatureAgeDays = 30 } }
Check 'Defender with old definitions fails' (Is $r 'fail' '30 days old') (Show $r)
$r = ConvertTo-AntivirusCheck @{ Defender = @{ AntivirusEnabled = $true; RealTimeProtectionEnabled = $false; SignatureAgeDays = 0 } }
Check 'real-time protection off fails' (Is $r 'fail' 'real-time protection is off') (Show $r)
$r = ConvertTo-AntivirusCheck @{ SecurityCenterError = 'Invalid namespace'; DefenderError = 'Not found' }
Check 'nothing readable is unknown' (Is $r 'unknown' 'Invalid namespace Not found') (Show $r)

# --- Secure Boot ---
Check 'Secure Boot on passes' (Is (ConvertTo-SecureBootCheck @{ Value = 1 }) 'pass')
Check 'Secure Boot off fails' (Is (ConvertTo-SecureBootCheck @{ Value = 0 }) 'fail')
$r = ConvertTo-SecureBootCheck @{ KeyExists = $false; Value = $null }
Check 'no Secure Boot key is unknown' (Is $r 'unknown' 'legacy (BIOS)') (Show $r)

# --- User Account Control ---
Check 'UAC default passes' (Is (ConvertTo-UacCheck @{ EnableLUA = 1; ConsentPromptBehaviorAdmin = 5 }) 'pass')
Check 'UAC off fails' (Is (ConvertTo-UacCheck @{ EnableLUA = 0; ConsentPromptBehaviorAdmin = 5 }) 'fail' 'turned off')
Check 'Never notify fails' (Is (ConvertTo-UacCheck @{ EnableLUA = 1; ConsentPromptBehaviorAdmin = 0 }) 'fail' 'without asking')
Check 'UAC unreadable is unknown' (Is (ConvertTo-UacCheck @{ EnableLUA = $null }) 'unknown')

# --- Windows version ---
function Win($Build, $Edition = 'Professional', $Display = '25H2', $Type = 'Client') {
    @{ Build = "$Build"; Revision = '7462'; DisplayVersion = $Display; EditionID = $Edition; InstallationType = $Type }
}
$r = ConvertTo-OsSupportedCheck (Win 26200 'Core') $today
Check '25H2 Home passes' (Is $r 'pass' 'Windows 11 25H2 (build 26200.7462), Core edition. Gets security updates until Oct 12, 2027 (Home/Pro).') (Show $r)
$r = ConvertTo-OsSupportedCheck (Win 26100 'Professional' '24H2') $today
Check '24H2 Pro fails after Oct 13, 2026' (Is $r 'fail' 'Stopped getting security updates on Oct 13, 2026 (Home/Pro)') (Show $r)
Check '24H2 Pro passes on its last day' (Is (ConvertTo-OsSupportedCheck (Win 26100 'Professional' '24H2') ([datetime]'2026-10-13')) 'pass')
$r = ConvertTo-OsSupportedCheck (Win 26100 'Enterprise' '24H2') $today
Check '24H2 Enterprise still passes' (Is $r 'pass' 'until Oct 12, 2027 (Enterprise/Education)') (Show $r)
$r = ConvertTo-OsSupportedCheck (Win 22631 'Education' '23H2') $today
Check '23H2 Education fails after Nov 10, 2026' (Is $r 'fail' 'Nov 10, 2026') (Show $r)
$r = ConvertTo-OsSupportedCheck (Win 19045 'Professional' '22H2') $today
Check 'Windows 10 fails, and mentions Extended Security Updates' ((Is $r 'fail' 'Windows 10 stopped') -and $r.fix -like '*Extended Security Updates*') (Show $r)
$r = ConvertTo-OsSupportedCheck (Win 26500 'Professional' '26H2') $today
Check 'a newer build than the list is unknown' (Is $r 'unknown' 'newer than this checker') (Show $r)
$r = ConvertTo-OsSupportedCheck (Win 26100 'ServerDatacenter' '24H2' 'Server') $today
Check 'Windows Server is unknown' (Is $r 'unknown' 'Windows Server') (Show $r)
$r = ConvertTo-OsSupportedCheck (Win 26100 'EnterpriseS' '24H2') $today
Check 'LTSC is unknown' (Is $r 'unknown' 'LTSC') (Show $r)
Check 'device name: Windows 11' ((Get-WindowsName (Win 26200)) -eq 'Windows 11')
Check 'device name: Windows 10' ((Get-WindowsName (Win 19045)) -eq 'Windows 10')
Check 'version text' ((Format-WindowsVersion (Win 26200)) -eq '25H2 (build 26200.7462)') (Format-WindowsVersion (Win 26200))

# --- Automatic updates ---
$r = ConvertTo-AutomaticUpdatesCheck @{ ServiceStartType = 'Manual'; NoAutoUpdate = $null; AUOptions = $null; PausedUntil = @() } $now
Check 'default settings pass' (Is $r 'pass' 'automatically') (Show $r)
Check 'disabled service fails' (Is (ConvertTo-AutomaticUpdatesCheck @{ ServiceStartType = 'Disabled' } $now) 'fail' 'service is disabled')
Check 'NoAutoUpdate policy fails' (Is (ConvertTo-AutomaticUpdatesCheck @{ NoAutoUpdate = 1 } $now) 'fail' 'turns automatic updates off')
Check 'notify-only policy fails' (Is (ConvertTo-AutomaticUpdatesCheck @{ AUOptions = 2 } $now) 'fail' 'only notify')
$r = ConvertTo-AutomaticUpdatesCheck @{ PausedUntil = @('2026-12-28T09:00:00Z') } $now
Check 'paused updates fail, with the date' (Is $r 'fail' 'paused until Dec 28, 2026') (Show $r)
Check 'a pause that ended passes' (Is (ConvertTo-AutomaticUpdatesCheck @{ PausedUntil = @('2026-11-01T09:00:00Z') } $now) 'pass')

# --- Updates waiting ---
$r = ConvertTo-PendingUpdatesCheck @{ Skipped = $true; RebootRequired = $false }
Check 'not asked: unknown, says how' (Is $r 'unknown' 'Run with -CheckUpdates') (Show $r)
$r = ConvertTo-PendingUpdatesCheck @{ Skipped = $true; RebootRequired = $true }
Check 'a waiting restart fails even when not asked' ((Is $r 'fail' 'waiting for this PC to restart') -and $r.fix -like '*restart*') (Show $r)
$r = ConvertTo-PendingUpdatesCheck @{ RebootRequired = $false; Updates = @() }
Check 'zero updates found passes' (Is $r 'pass' 'No updates waiting.') (Show $r)
Check 'no answer from Windows Update is unknown' (Is (ConvertTo-PendingUpdatesCheck @{ RebootRequired = $false }) 'unknown' 'didn''t answer')
$r = ConvertTo-PendingUpdatesCheck @{ RebootRequired = $false; Updates = @(@{ Optional = $true; Title = 'Driver' }) }
Check 'only optional updates passes' (Is $r 'pass' 'No updates waiting.') (Show $r)
$r = ConvertTo-PendingUpdatesCheck @{ RebootRequired = $false; Updates = @(@{ Optional = $false; Title = 'KB1' }, @{ Optional = $false; Title = 'KB2' }) }
Check 'waiting updates fail, listed' (Is $r 'fail' '2 waiting: KB1; KB2') (Show $r)
Check 'a timeout is unknown' (Is (ConvertTo-PendingUpdatesCheck @{ RebootRequired = $false; Error = 'no answer' }) 'unknown' 'no answer')

# --- Screen lock ---
$powerEnglish = @'
Power Scheme GUID: 381b4222-f694-41f0-9685-ff5bb260df2e  (Balanced)
  Subgroup GUID: 238c9fa8-0aad-41ed-83f4-97be242c8f20  (Sleep)
    Power Setting GUID: 29f6c1db-86da-48c5-9fdb-f2b67b1f44da  (Sleep after)
      Minimum Possible Setting: 0x00000000
      Maximum Possible Setting: 0xffffffff
      Possible Settings increment: 0x00000001
      Possible Settings units: Seconds
    Current AC Power Setting Index: 0x00000708
    Current DC Power Setting Index: 0x0000012c

'@
$powerGerman = @'
Energieschema-GUID: 381b4222-f694-41f0-9685-ff5bb260df2e  (Ausbalanciert)
  GUID des Untergeordneten: 238c9fa8-0aad-41ed-83f4-97be242c8f20  (Energie sparen)
    Energieeinstellungs-GUID: 29f6c1db-86da-48c5-9fdb-f2b67b1f44da  (Energie sparen nach)
      Minimal moegliche Einstellung: 0x00000000
      Maximal moegliche Einstellung: 0xffffffff
    Aktueller Wechselstrom-Energieeinstellungsindex: 0x00000258
    Aktueller Gleichstrom-Energieeinstellungsindex: 0x0000012c
'@
$values = Get-PowerValues $powerEnglish
Check 'powercfg (English): plugged in, on battery' ($values.PluggedIn -eq 1800 -and $values.OnBattery -eq 300) "$($values.PluggedIn)/$($values.OnBattery)"
$values = Get-PowerValues $powerGerman
Check 'powercfg (German) reads the same way' ($values.PluggedIn -eq 600 -and $values.OnBattery -eq 300)
Check 'powercfg with no values gives nothing' ($null -eq (Get-PowerValues 'nothing here'))

$noSaver = @{ ScreenSaveActive = '1'; ScreenSaveTimeOut = '900' }   # "(None)" chosen
$r = ConvertTo-ScreenLockCheck @{ InactivityTimeoutSecs = 600; ScreenSaver = $noSaver; Sleep = $null; WakePassword = $null }
Check 'a 10-minute lock policy passes' (Is $r 'pass' 'locks after 10 minutes idle') (Show $r)
$saver = @{ ScreenSaveActive = '1'; ScreenSaverIsSecure = '1'; ScreenSaveTimeOut = '300'; 'SCRNSAVE.EXE' = 'C:\Windows\system32\Ribbons.scr' }
$r = ConvertTo-ScreenLockCheck @{ ScreenSaver = $saver }
Check 'a 5-minute screen saver with password passes' (Is $r 'pass' 'starts after 5 minutes and asks for a password') (Show $r)
$r = ConvertTo-ScreenLockCheck @{ ScreenSaver = $noSaver }
Check 'screen saver "(None)" is not a lock' (Is $r 'fail' 'No screen saver is set.') (Show $r)
$slow = $saver.Clone(); $slow.ScreenSaveTimeOut = '1200'
Check 'a 20-minute screen saver fails' (Is (ConvertTo-ScreenLockCheck @{ ScreenSaver = $slow }) 'fail' 'longer than 15 minutes')
$open = $saver.Clone(); $open.ScreenSaverIsSecure = '0'
Check 'a screen saver without password fails' (Is (ConvertTo-ScreenLockCheck @{ ScreenSaver = $open }) 'fail' 'doesn''t ask for a password')
$r = ConvertTo-ScreenLockCheck @{ ScreenSaver = $noSaver; Sleep = @{ PluggedIn = 600; OnBattery = 300 }; WakePassword = @{ PluggedIn = 1; OnBattery = 1 } }
Check 'sleep within 15 minutes plus password on wake passes' (Is $r 'pass' 'sleeps within 10 minutes and asks for a password') (Show $r)
$r = ConvertTo-ScreenLockCheck @{ ScreenSaver = $noSaver; Sleep = @{ PluggedIn = 0; OnBattery = 300 }; WakePassword = @{ PluggedIn = 1; OnBattery = 1 } }
Check 'never sleeping when plugged in fails' (Is $r 'fail' 'No screen saver is set; it doesn''t sleep within 15 minutes') (Show $r)
$r = ConvertTo-ScreenLockCheck @{ ScreenSaver = $noSaver; Sleep = @{ PluggedIn = 600; OnBattery = 300 }; WakePassword = @{ PluggedIn = 0; OnBattery = 1 } }
Check 'no password on wake fails' (Is $r 'fail' 'doesn''t ask for a password when it wakes') (Show $r)
$r = ConvertTo-ScreenLockCheck @{ ScreenSaver = @{ Error = 'x' }; Sleep = @{ Error = 'y' }; WakePassword = $null }
Check 'nothing readable is unknown' (Is $r 'unknown') (Show $r)

# --- Device model ---
Check 'model: maker and model' ((Format-DeviceModel @{ Manufacturer = 'LENOVO'; Model = '20XW00KXUS' }) -eq 'LENOVO 20XW00KXUS')
Check 'model: maker not repeated' ((Format-DeviceModel @{ Manufacturer = 'Dell'; Model = 'Dell XPS 13' }) -eq 'Dell XPS 13')
Check 'model: placeholder maker dropped' ((Format-DeviceModel @{ Manufacturer = 'System manufacturer'; Model = 'System Product Name' }) -eq 'System Product Name')
Check 'model: unknown on error' ((Format-DeviceModel @{ Error = 'x' }) -eq 'unknown')

# --- The whole report ---
$sample = @{
    DiskEncryption   = @{ Drive = 'C:'; Value = 1 }
    Firewall         = @{ Profiles = $on }
    Antivirus        = @{ Products = @(@{ Name = 'Windows Defender'; State = 397568 }) }
    SecureBoot       = @{ KeyExists = $true; Value = 1 }
    Uac              = @{ EnableLUA = 1; ConsentPromptBehaviorAdmin = 5 }
    Windows          = (Win 26200 'Professional')
    AutomaticUpdates = @{ ServiceStartType = 'Manual'; PausedUntil = @() }
    PendingUpdates   = @{ Skipped = $true; RebootRequired = $false }
    ScreenLock       = @{ ScreenSaver = $noSaver; Sleep = @{ PluggedIn = 1800; OnBattery = 900 }; WakePassword = @{ PluggedIn = 1; OnBattery = 1 } }
    Model            = @{ Manufacturer = 'Microsoft Corporation'; Model = 'Surface Laptop 7' }
}
$report = New-HubReport $sample $now
Check 'report: platform windows' ($report.platform -eq 'windows')
Check 'report: time in UTC with Z' ($report.collected_at -eq '2026-12-21T09:30:00Z') $report.collected_at
Check 'report: device' ($report.device.model -eq 'Microsoft Corporation Surface Laptop 7' -and $report.device.os_name -eq 'Windows 11' -and $report.device.os_version -eq '25H2 (build 26200.7462)')
Check 'report: nine checks, unique ids' (@($report.checks).Count -eq 9 -and @($report.checks | ForEach-Object { $_.id } | Select-Object -Unique).Count -eq 9)
Check 'report: summary adds up' ($report.summary['pass'] -eq 7 -and $report.summary['fail'] -eq 1 -and $report.summary['unknown'] -eq 1) ($report.summary | ConvertTo-Json -Compress)
$json = ConvertTo-ReportJson $report
$back = ConvertFrom-Json $json
Check 'report: JSON round-trips, checks stay a list, fix null on a pass' (@($back.checks).Count -eq 9 -and $null -eq $back.checks[0].fix -and $back.summary.pass -eq 7)
$broken = $sample.Clone(); $broken.Firewall = @{ Profiles = @(5) }
$r = (New-HubReport $broken $now).checks[1]
Check 'a bug in one check becomes unknown, not a crash' ((Is $r 'unknown' 'The checker hit an error') -and $r.fix -like '*bug in the checker*') (Show $r)
$sparse = New-HubReport @{ Windows = (Win 26200) } $now
Check 'missing facts are unknown, not bugs' (@($sparse.checks | Where-Object { $_.evidence -like '*checker hit an error*' }).Count -eq 0 -and $sparse.summary['unknown'] -ge 7) (($sparse.checks | ForEach-Object { $_.evidence }) -join ' | ')
$pretty = Format-HubReport $report
Check 'pretty: summary line' ($pretty -like '*7 passed - 1 need fixing - 1 couldn''t be checked*')
Check 'pretty: fixes listed' ($pretty -like '*How to fix:*Screen lock*')

if ($WriteSample) {
    [IO.File]::WriteAllText($WriteSample, $json, (New-Object Text.UTF8Encoding($false)))
    Write-Output "     sample report written to $WriteSample"
}

# --- Server address ---
Check 'https address kept' ((ConvertTo-HubServer ' https://hub.example.com/ ') -eq 'https://hub.example.com')
Check 'trailing /api dropped' ((ConvertTo-HubServer 'https://hub.example.com/api') -eq 'https://hub.example.com')
Check 'http on localhost allowed' ((ConvertTo-HubServer 'http://localhost:5173') -eq 'http://localhost:5173')
Check 'http on 127.0.0.1 allowed' ((ConvertTo-HubServer 'http://127.0.0.1:8000') -eq 'http://127.0.0.1:8000')
foreach ($bad in @('hub.example.com', 'ftp://hub.example.com', 'http://hub.example.com', 'https://me:pw@hub.example.com', 'https://hub.example.com/?x=1', 'https://hub.example.com/a b')) {
    $threw = $false
    try { [void](ConvertTo-HubServer $bad) } catch { $threw = $true }
    Check "refused: $bad" $threw
}

# --- Pairing and sending, with a stand-in server ---
$script:posted = @()
$fakePost = { param($Url, $Json, $Token) $script:posted += @{ Url = $Url; Json = $Json; Token = $Token }; [pscustomobject]@{ token = 'shd_abc123'; name = 'Front desk PC'; device_id = 7 } }
$canStore = $env:OS -eq 'Windows_NT'   # the token is encrypted with Windows' DPAPI
$store = Join-Path ([IO.Path]::GetTempPath()) ("securityhub-test-" + [guid]::NewGuid() + '.xml')
if ($canStore) {
    $paired = Invoke-HubPair 'http://localhost:8000' 'K7QM-3XPD' $report -Post $fakePost -Path $store
    Check 'pair: posts the code and report to /api/devices/pair' ($script:posted[0].Url -eq 'http://localhost:8000/api/devices/pair' -and (ConvertFrom-Json $script:posted[0].Json).code -eq 'K7QM-3XPD' -and (ConvertFrom-Json $script:posted[0].Json).report.platform -eq 'windows')
    Check 'pair: no token sent when pairing' ($null -eq $script:posted[0].Token -or $script:posted[0].Token -eq '')
    Check 'pair: name from the server' ($paired.Name -eq 'Front desk PC')
    $saved = Get-HubPairing $store
    Check 'pair: token saved and read back' ($saved.Server -eq 'http://localhost:8000' -and $saved.Token -eq 'shd_abc123')
    Check 'pair: saved file doesn''t contain the token in plain text' (-not ((Get-Content -Raw -LiteralPath $store) -like '*shd_abc123*'))
    $sentTo = Send-HubReport $report -Post $fakePost -Path $store
    Check 'send: report sent with the token' ($sentTo -eq 'http://localhost:8000' -and $script:posted[1].Url -like '*/api/devices/reports' -and $script:posted[1].Token -eq 'shd_abc123')
    $gone = { param($Url, $Json, $Token) throw 'Security Hub said no (401): Unknown device token' }
    $message = ''
    try { Send-HubReport $report -Post $gone -Path $store } catch { $message = $_.Exception.Message }
    Check 'send: a removed device gets told to pair again' ($message -like '*Pair it again*') $message
    Check 'unpair: deletes the file' ((Remove-HubPairing $store) -and -not (Test-Path -LiteralPath $store))
    Check 'unpair twice: nothing to delete' (-not (Remove-HubPairing $store))
} else {
    Write-Output 'skip pairing storage tests (they need Windows)'
}
$message = ''
try { Send-HubReport $report -Post $fakePost -Path $store } catch { $message = $_.Exception.Message }
Check 'send without pairing says how to pair' ($message -like '*isn''t paired yet*') $message
$noToken = { param($Url, $Json, $Token) [pscustomobject]@{ name = 'x' } }
$message = ''
try { [void](Invoke-HubPair 'http://localhost:8000' 'CODE1234' $report -Post $noToken -Path $store) } catch { $message = $_.Exception.Message }
Check 'pair: no token in the answer is an error' ($message -like '*didn''t send back a device token*') $message
Check 'error detail from FastAPI' ((Get-HubErrorDetail '{"detail":"Code expired"}' 'Bad Request') -eq 'Code expired')
Check 'error detail from validation errors' ((Get-HubErrorDetail '{"detail":[{"msg":"a"},{"msg":"b"}]}' 'x') -eq 'a; b')
Check 'error detail falls back to the reason' ((Get-HubErrorDetail '<html>' 'Bad Gateway') -eq 'Bad Gateway')

# --- Schedule ---
Check 'times: 12:30 and 7:05 ok' ((Test-ScheduleTime '12:30') -and (Test-ScheduleTime '7:05'))
Check 'times: 24:00 and noon refused' (-not (Test-ScheduleTime '24:00') -and -not (Test-ScheduleTime 'noon'))
$arguments = Get-ScheduleArguments 'C:\Security Hub\agent\windows\check.ps1'
Check 'schedule runs -Send -Quiet -CheckUpdates, hidden' ($arguments -eq '-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File "C:\Security Hub\agent\windows\check.ps1" -Send -Quiet -CheckUpdates') $arguments

Write-Output ''
if ($script:failures -gt 0) {
    Write-Output "$($script:failures) failed"
    exit 1
}
Write-Output 'all passed'
exit 0
