# Security Hub device checker for Windows: the checks.
#
# Every check is two functions:
#   Read-*      asks Windows for a setting (registry values, built-in cmdlets
#               and commands). Reading only: nothing here changes anything.
#   ConvertTo-* decides pass / fail / unknown from what was read, and says how
#               to fix it. These are pure, so tests feed them sample values.
#
# The report has the same shape as the Mac checker's (agent/checker/report.py),
# so Security Hub treats both the same way.
#
# Keep this file plain ASCII: Windows PowerShell 5.1 misreads other
# characters in scripts saved without a byte-order mark.

Set-StrictMode -Version 2.0

$script:CheckerVersion = '0.1.0'
$script:MaxEvidence = 200

. (Join-Path $PSScriptRoot 'supported_windows.ps1')

# -----------------------------------------
# Results
# -----------------------------------------

function New-CheckDef([string]$Id, [string]$Title, [string]$Fix, [string]$Look) {
    [pscustomobject]@{ Id = $Id; Title = $Title; Fix = $Fix; Look = $Look }
}

function Get-ShortText([string]$Text) {
    $flat = (($Text -split '\s+') | Where-Object { $_ }) -join ' '
    if ($flat.Length -le $script:MaxEvidence) { return $flat }
    return $flat.Substring(0, $script:MaxEvidence - 3) + '...'
}

function New-CheckResult($Def, [string]$Status, [string]$Evidence, $Fix) {
    [ordered]@{
        id       = $Def.Id
        title    = $Def.Title
        status   = $Status
        evidence = (Get-ShortText $Evidence)
        fix      = $Fix
    }
}

function CheckPass($Def, [string]$Evidence) { New-CheckResult $Def 'pass' $Evidence $null }

function CheckFail($Def, [string]$Evidence, [string]$Fix = '') {
    if (-not $Fix) { $Fix = $Def.Fix }
    New-CheckResult $Def 'fail' $Evidence $Fix
}

function CheckUnknown($Def, [string]$Evidence) {
    New-CheckResult $Def 'unknown' $Evidence "Couldn't check automatically. To check yourself: $($Def.Look)"
}

# Run one read; an error becomes part of the facts instead of stopping the checker.
function Invoke-Read([scriptblock]$Read) {
    try {
        return & $Read
    } catch {
        return @{ Error = (Get-ShortText $_.Exception.Message) }
    }
}

function Get-Fact($Facts, [string]$Name) {
    if ($null -eq $Facts) { return $null }
    if ($Facts -is [System.Collections.IDictionary]) {
        if ($Facts.Contains($Name)) { return $Facts[$Name] }
        return $null
    }
    $property = $Facts.PSObject.Properties[$Name]
    if ($property) { return $property.Value }
    return $null
}

# Whether a fact was read at all, even as an empty list (which Get-Fact,
# like any PowerShell function, hands back as nothing).
function Test-Fact($Facts, [string]$Name) {
    if ($null -eq $Facts) { return $false }
    if ($Facts -is [System.Collections.IDictionary]) { return $Facts.Contains($Name) }
    return [bool]$Facts.PSObject.Properties[$Name]
}

# A registry value, or $null when the key or value isn't there.
function Read-RegistryValue([string]$Path, [string]$Name) {
    $item = Get-ItemProperty -LiteralPath $Path -Name $Name -ErrorAction SilentlyContinue
    if ($null -eq $item) { return $null }
    return $item.$Name
}

function Format-Minutes([int]$Seconds) {
    $minutes = [math]::Round($Seconds / 60, 1)
    if ($minutes -eq 1) { return '1 minute' }
    return "$minutes minutes"
}

# -----------------------------------------
# Disk encryption (BitLocker)
# -----------------------------------------
#
# Read through the same property File Explorer uses for its padlock icon, which
# works without administrator rights (manage-bde and Get-BitLockerVolume need
# them). The values are documented by the community rather than by Microsoft:
#   1 on, 2 off, 3 encrypting, 4 decrypting, 5 suspended, 6 on (locked),
#   8 encrypted but waiting for activation (Device Encryption not finished).

$script:DiskEncryption = New-CheckDef 'disk_encryption' 'Disk encryption (BitLocker)' `
    ('Search the Start menu for "Manage BitLocker" and turn it on for the C: drive, or on Windows Home ' +
     'open Settings > Privacy & security > Device encryption and turn it on. Keep the recovery key ' +
     'somewhere safe that isn''t this PC, such as your Microsoft account or a printed copy.') `
    'Search the Start menu for "Manage BitLocker", or open Settings > Privacy & security > Device encryption.'

function Read-DiskEncryption {
    $drive = $env:SystemDrive
    if (-not $drive) { $drive = 'C:' }
    $shell = New-Object -ComObject Shell.Application
    $value = $shell.NameSpace("$drive\").Self.ExtendedProperty('System.Volume.BitLockerProtection')
    @{ Drive = $drive; Value = $value }
}

function ConvertTo-DiskEncryptionCheck($Facts) {
    $def = $script:DiskEncryption
    if ($null -eq $Facts) { return CheckUnknown $def 'Windows didn''t report this setting.' }
    $error_ = Get-Fact $Facts 'Error'
    if ($error_) { return CheckUnknown $def $error_ }
    $drive = Get-Fact $Facts 'Drive'
    $value = Get-Fact $Facts 'Value'
    if ($null -eq $value -or "$value" -eq '') {
        return CheckUnknown $def "Windows didn't say whether $drive is encrypted."
    }
    switch ([int]$value) {
        1 { return CheckPass $def "BitLocker is on for $drive." }
        6 { return CheckPass $def "BitLocker is on for $drive." }
        2 { return CheckFail $def "BitLocker is off for $drive." }
        3 { return CheckUnknown $def "$drive is being encrypted. Check again when it finishes." }
        4 { return CheckFail $def "$drive is being decrypted (BitLocker is being turned off)." }
        5 {
            return CheckFail $def "BitLocker is suspended on $drive, so the drive isn't protected." `
                'Search the Start menu for "Manage BitLocker" and click Resume protection.'
        }
        8 {
            return CheckFail $def "$drive is encrypted, but protection is waiting to be turned on." `
                ('Open Settings > Privacy & security > Device encryption and turn it on. On Windows Home ' +
                 'this usually means signing in with a Microsoft account, so the recovery key is saved there.')
        }
        default { return CheckUnknown $def "Windows gave an unexpected encryption state for ${drive}: $value." }
    }
}

# -----------------------------------------
# Firewall
# -----------------------------------------

$script:Firewall = New-CheckDef 'firewall' 'Windows Firewall' `
    ('Open Windows Security > Firewall & network protection and turn the firewall on for Domain, ' +
     'Private and Public networks. If another security app runs your firewall instead, you can ignore this.') `
    'Windows Security > Firewall & network protection.'

function Read-Firewall {
    $profiles = Get-NetFirewallProfile -PolicyStore ActiveStore -ErrorAction Stop
    @{ Profiles = @($profiles | ForEach-Object { @{ Name = "$($_.Name)"; Enabled = "$($_.Enabled)" } }) }
}

function ConvertTo-FirewallCheck($Facts) {
    $def = $script:Firewall
    if ($null -eq $Facts) { return CheckUnknown $def 'Windows didn''t report this setting.' }
    $error_ = Get-Fact $Facts 'Error'
    if ($error_) { return CheckUnknown $def $error_ }
    $profiles = @(Get-Fact $Facts 'Profiles' | Where-Object { $_ })
    if ($profiles.Count -eq 0) { return CheckUnknown $def 'Windows listed no firewall profiles.' }
    $off = @($profiles | Where-Object { $_.Enabled -ne 'True' } | ForEach-Object { $_.Name })
    if ($off.Count -eq 0) {
        return CheckPass $def ("On for " + (($profiles | ForEach-Object { $_.Name }) -join ', ') + ' networks.')
    }
    return CheckFail $def ("Off for " + ($off -join ', ') + ' networks.')
}

# -----------------------------------------
# Antivirus
# -----------------------------------------
#
# Windows Security Center lists every antivirus app and its state, Microsoft
# Defender or another. Its productState number is undocumented but widely
# decoded: the middle byte has 0x10 set when the app is on, and the low byte
# has 0x10 set when its virus definitions are out of date. Windows Server has
# no Security Center, so there the checker asks Defender directly.

$script:Antivirus = New-CheckDef 'antivirus' 'Antivirus' `
    ('Open Windows Security > Virus & threat protection, make sure real-time protection is on, and ' +
     'click Protection updates > Check for updates. If you use another antivirus app, open it and ' +
     'make sure it''s on and up to date.') `
    'Windows Security > Virus & threat protection.'

$script:MaxSignatureAgeDays = 7

function Read-Antivirus {
    $facts = @{}
    try {
        $products = Get-CimInstance -Namespace 'root/SecurityCenter2' -ClassName AntivirusProduct -ErrorAction Stop
        $facts.Products = @($products | ForEach-Object { @{ Name = "$($_.displayName)"; State = [int64]$_.productState } })
    } catch {
        $facts.SecurityCenterError = Get-ShortText $_.Exception.Message
    }
    if (-not $facts.Contains('Products') -or @($facts.Products).Count -eq 0) {
        try {
            $status = Get-MpComputerStatus -ErrorAction Stop
            $facts.Defender = @{
                AntivirusEnabled          = [bool]$status.AntivirusEnabled
                RealTimeProtectionEnabled = [bool]$status.RealTimeProtectionEnabled
                SignatureAgeDays          = [int]$status.AntivirusSignatureAge
            }
        } catch {
            $facts.DefenderError = Get-ShortText $_.Exception.Message
        }
    }
    $facts
}

function Get-AntivirusState([int64]$State) {
    @{
        On      = ((($State -shr 8) -band 0x10) -ne 0)
        Current = (($State -band 0x10) -eq 0)
    }
}

function ConvertTo-AntivirusCheck($Facts) {
    $def = $script:Antivirus
    if ($null -eq $Facts) { return CheckUnknown $def 'Windows didn''t report this setting.' }
    $products = @(Get-Fact $Facts 'Products' | Where-Object { $_ })
    if ($products.Count -gt 0) {
        $on = @($products | Where-Object { (Get-AntivirusState $_.State).On })
        $good = @($on | Where-Object { (Get-AntivirusState $_.State).Current })
        if ($good.Count -gt 0) {
            return CheckPass $def ((($good | ForEach-Object { $_.Name }) -join ', ') + ' is on and up to date.')
        }
        if ($on.Count -gt 0) {
            return CheckFail $def ((($on | ForEach-Object { $_.Name }) -join ', ') + ' is on, but its virus definitions are out of date.')
        }
        return CheckFail $def ('No antivirus is turned on. Windows lists: ' + (($products | ForEach-Object { "$($_.Name) (off)" }) -join ', ') + '.')
    }
    $defender = Get-Fact $Facts 'Defender'
    if ($defender) {
        if (-not $defender.AntivirusEnabled -or -not $defender.RealTimeProtectionEnabled) {
            return CheckFail $def 'Microsoft Defender real-time protection is off.'
        }
        $age = [int]$defender.SignatureAgeDays
        $days = if ($age -eq 1) { '1 day' } else { "$age days" }
        if ($age -le $script:MaxSignatureAgeDays) {
            return CheckPass $def "Microsoft Defender is on; its virus definitions are $days old."
        }
        return CheckFail $def "Microsoft Defender is on, but its virus definitions are $days old."
    }
    $why = @(Get-Fact $Facts 'SecurityCenterError'; Get-Fact $Facts 'DefenderError') | Where-Object { $_ }
    if ($why) { return CheckUnknown $def ($why -join ' ') }
    return CheckUnknown $def 'Windows listed no antivirus app.'
}

# -----------------------------------------
# Secure Boot
# -----------------------------------------

$script:SecureBoot = New-CheckDef 'secure_boot' 'Secure Boot' `
    ('Secure Boot stops harmful software loading before Windows starts. It''s turned on in the PC''s ' +
     'firmware settings: Settings > System > Recovery > Advanced startup > Restart now, then ' +
     'Troubleshoot > Advanced options > UEFI Firmware Settings. If you''re not comfortable doing this, ' +
     'ask whoever looks after your PCs.') `
    'Start menu > System Information, and look for "Secure Boot State".'

function Read-SecureBoot {
    $path = 'HKLM:\SYSTEM\CurrentControlSet\Control\SecureBoot\State'
    @{ KeyExists = (Test-Path -LiteralPath $path); Value = (Read-RegistryValue $path 'UEFISecureBootEnabled') }
}

function ConvertTo-SecureBootCheck($Facts) {
    $def = $script:SecureBoot
    if ($null -eq $Facts) { return CheckUnknown $def 'Windows didn''t report this setting.' }
    $error_ = Get-Fact $Facts 'Error'
    if ($error_) { return CheckUnknown $def $error_ }
    $value = Get-Fact $Facts 'Value'
    if ($null -eq $value) {
        return CheckUnknown $def ("Windows didn't report Secure Boot. That usually means this PC starts in " +
            'legacy (BIOS) mode, or it''s a virtual machine.')
    }
    if ([int]$value -eq 1) { return CheckPass $def 'Secure Boot is on.' }
    return CheckFail $def 'Secure Boot is off.'
}

# -----------------------------------------
# User Account Control
# -----------------------------------------

$script:Uac = New-CheckDef 'uac' 'User Account Control' `
    ('Search the Start menu for "Change User Account Control settings" and set the slider to one of ' +
     'the top two levels (the second is the default), then restart. Windows will then ask before an ' +
     'app makes changes to this PC.') `
    'Search the Start menu for "Change User Account Control settings".'

function Read-Uac {
    $path = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System'
    @{
        EnableLUA                  = (Read-RegistryValue $path 'EnableLUA')
        ConsentPromptBehaviorAdmin = (Read-RegistryValue $path 'ConsentPromptBehaviorAdmin')
    }
}

function ConvertTo-UacCheck($Facts) {
    $def = $script:Uac
    if ($null -eq $Facts) { return CheckUnknown $def 'Windows didn''t report this setting.' }
    $error_ = Get-Fact $Facts 'Error'
    if ($error_) { return CheckUnknown $def $error_ }
    $lua = Get-Fact $Facts 'EnableLUA'
    if ($null -eq $lua) { return CheckUnknown $def 'Windows didn''t report the User Account Control setting.' }
    if ([int]$lua -eq 0) { return CheckFail $def 'User Account Control is turned off.' }
    $consent = Get-Fact $Facts 'ConsentPromptBehaviorAdmin'
    if ($null -ne $consent -and [int]$consent -eq 0) {
        return CheckFail $def 'Apps can get administrator rights without asking ("Never notify").'
    }
    return CheckPass $def 'Windows asks before apps make changes to this PC.'
}

# -----------------------------------------
# Windows version still supported
# -----------------------------------------

$script:OsSupported = New-CheckDef 'os_supported' 'Windows version still gets security updates' `
    ('Open Settings > Windows Update and install the newest version of Windows 11. It''s free and keeps ' +
     'your files and apps. If this PC can''t run a supported version, plan to replace it.') `
    ('Settings > System > About shows your version and edition; compare it with Microsoft''s list at ' +
     $script:WindowsSupportSource + '.')

function Read-WindowsVersion {
    $path = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
    $item = Get-ItemProperty -LiteralPath $path -ErrorAction Stop
    $get = { param($name) $p = $item.PSObject.Properties[$name]; if ($p) { "$($p.Value)" } else { $null } }
    @{
        Build            = (& $get 'CurrentBuild')
        Revision         = (& $get 'UBR')
        DisplayVersion   = (& $get 'DisplayVersion')
        EditionID        = (& $get 'EditionID')
        InstallationType = (& $get 'InstallationType')
    }
}

function Get-WindowsName($Facts) {
    $type = "$(Get-Fact $Facts 'InstallationType')"
    $edition = "$(Get-Fact $Facts 'EditionID')"
    if ($type -like 'Server*' -or $edition -like 'Server*') { return 'Windows Server' }
    $build = 0
    if (-not [int]::TryParse("$(Get-Fact $Facts 'Build')", [ref]$build)) { return 'Windows' }
    if ($build -ge 22000) { return 'Windows 11' }
    return 'Windows 10'
}

function Format-WindowsVersion($Facts) {
    $build = "$(Get-Fact $Facts 'Build')"
    $revision = "$(Get-Fact $Facts 'Revision')"
    $display = "$(Get-Fact $Facts 'DisplayVersion')"
    $number = if ($revision) { "$build.$revision" } else { $build }
    if ($display) { return "$display (build $number)" }
    return "build $number"
}

function Format-Day([datetime]$Day) {
    $Day.ToString('MMM d, yyyy', [Globalization.CultureInfo]::InvariantCulture)
}

function ConvertTo-OsSupportedCheck($Facts, [datetime]$Today) {
    $def = $script:OsSupported
    if ($null -eq $Facts) { return CheckUnknown $def 'Windows didn''t report this setting.' }
    $error_ = Get-Fact $Facts 'Error'
    if ($error_) { return CheckUnknown $def $error_ }
    $build = 0
    if (-not [int]::TryParse("$(Get-Fact $Facts 'Build')", [ref]$build)) {
        return CheckUnknown $def 'Windows didn''t report its build number.'
    }
    $name = Get-WindowsName $Facts
    $edition = "$(Get-Fact $Facts 'EditionID')"
    $evidence = "$name $(Format-WindowsVersion $Facts)"
    if ($edition) { $evidence += ", $edition edition" }
    $asOf = $script:WindowsSupportAsOf

    if ($name -eq 'Windows Server') {
        return CheckUnknown $def "$evidence. This checker doesn't track Windows Server support dates yet."
    }
    if ($edition -match 'EnterpriseS|IoT') {
        return CheckUnknown $def "$evidence. Long-term servicing (LTSC) and IoT editions have their own support dates, which this checker doesn't track yet."
    }
    if ($build -lt 22000) {
        return CheckFail $def "$evidence. Windows 10 stopped getting regular security updates on $(Format-Day $script:Windows10End)." `
            ('Open Settings > Windows Update and upgrade to Windows 11 if this PC can run it (it''s free); ' +
             'otherwise plan to replace it. If you pay for Extended Security Updates for this PC, it still ' +
             'gets fixes for now, but this checker can''t see that.')
    }

    $enterprise = $edition -match '^(Enterprise|Education|ProfessionalEducation|ServerRdsh)'
    $family = if ($enterprise) { 'Enterprise/Education' } else { 'Home/Pro' }
    $row = $script:Windows11Releases | Where-Object { $_.Build -eq $build } | Select-Object -First 1
    if (-not $row) {
        $newest = ($script:Windows11Releases | Measure-Object -Property Build -Maximum).Maximum
        if ($build -gt $newest) {
            return CheckUnknown $def "$evidence is newer than this checker's list (as of $asOf). The checker needs updating."
        }
        return CheckUnknown $def "$evidence isn't in this checker's list (as of $asOf)."
    }
    $end = if ($enterprise) { $row.EnterpriseEnd } else { $row.HomeProEnd }
    if ($Today.Date -le $end) {
        return CheckPass $def "$evidence. Gets security updates until $(Format-Day $end) ($family)."
    }
    return CheckFail $def "$evidence. Stopped getting security updates on $(Format-Day $end) ($family)."
}

# -----------------------------------------
# Automatic updates
# -----------------------------------------
#
# Windows updates itself by default. It doesn't when the Windows Update
# service is disabled, a policy turns automatic updates off or to "notify
# only", or someone has paused updates in Settings.

$script:AutoUpdates = New-CheckDef 'automatic_updates' 'Automatic updates' `
    ('Open Settings > Windows Update. If updates are paused, click Resume updates. If it says some ' +
     'settings are managed by your organization and you don''t have an IT team, a setting or an app has ' +
     'turned automatic updates off: ask whoever set up this PC.') `
    'Settings > Windows Update.'

function Read-AutomaticUpdates {
    $policy = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU'
    $ux = 'HKLM:\SOFTWARE\Microsoft\WindowsUpdate\UX\Settings'
    $service = $null
    try { $service = "$((Get-Service -Name wuauserv -ErrorAction Stop).StartType)" } catch { $service = $null }
    @{
        ServiceStartType = $service
        NoAutoUpdate     = (Read-RegistryValue $policy 'NoAutoUpdate')
        AUOptions        = (Read-RegistryValue $policy 'AUOptions')
        PausedUntil      = @(
            (Read-RegistryValue $ux 'PauseUpdatesExpiryTime'),
            (Read-RegistryValue $ux 'PauseQualityUpdatesEndTime')
        ) | Where-Object { $_ }
    }
}

function ConvertFrom-UpdateTime($Text) {
    $styles = [Globalization.DateTimeStyles]'AssumeUniversal, AdjustToUniversal'
    $parsed = [datetime]::MinValue
    if ([datetime]::TryParse("$Text", [Globalization.CultureInfo]::InvariantCulture, $styles, [ref]$parsed)) {
        return $parsed
    }
    return $null
}

function ConvertTo-AutomaticUpdatesCheck($Facts, [datetime]$NowUtc) {
    $def = $script:AutoUpdates
    if ($null -eq $Facts) { return CheckUnknown $def 'Windows didn''t report this setting.' }
    $error_ = Get-Fact $Facts 'Error'
    if ($error_) { return CheckUnknown $def $error_ }
    if ((Get-Fact $Facts 'ServiceStartType') -eq 'Disabled') {
        return CheckFail $def 'The Windows Update service is disabled.'
    }
    $noAuto = Get-Fact $Facts 'NoAutoUpdate'
    if ($null -ne $noAuto -and [int]$noAuto -eq 1) {
        return CheckFail $def 'A policy on this PC turns automatic updates off.'
    }
    $options = Get-Fact $Facts 'AUOptions'
    if ($null -ne $options -and [int]$options -eq 2) {
        return CheckFail $def 'A policy on this PC makes Windows only notify about updates, not download them.'
    }
    foreach ($text in @(Get-Fact $Facts 'PausedUntil')) {
        $until = ConvertFrom-UpdateTime $text
        if ($until -and $until -gt $NowUtc) {
            return CheckFail $def "Updates are paused until $(Format-Day $until)."
        }
    }
    return CheckPass $def 'Windows downloads and installs updates automatically.'
}

# -----------------------------------------
# Updates waiting to install
# -----------------------------------------
#
# Only with -CheckUpdates: it asks Microsoft's servers through the Windows
# Update Agent (a search, which installs nothing) and can take a minute.
# A restart that an installed update is waiting for is noticed either way.

$script:PendingUpdates = New-CheckDef 'pending_updates' 'Updates waiting to install' `
    'Open Settings > Windows Update and click Download & install all.' `
    'Settings > Windows Update.'

$script:UpdatesTimeout = 120

function Read-RebootRequired {
    Test-Path -LiteralPath 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired'
}

function Read-PendingUpdates([int]$TimeoutSeconds) {
    $facts = @{ RebootRequired = (Read-RebootRequired) }
    $job = Start-Job -ScriptBlock {
        $session = New-Object -ComObject Microsoft.Update.Session
        $result = $session.CreateUpdateSearcher().Search("IsInstalled=0 and IsHidden=0 and Type='Software'")
        foreach ($update in $result.Updates) { "$([int][bool]$update.BrowseOnly)|$($update.Title)" }
    }
    try {
        if (-not (Wait-Job -Job $job -Timeout $TimeoutSeconds)) {
            $facts.Error = "Windows Update didn't answer within $TimeoutSeconds seconds."
            return $facts
        }
        $lines = @(Receive-Job -Job $job -ErrorAction Stop)
        $facts.Updates = @($lines | ForEach-Object {
            $parts = "$_".Split('|', 2)
            @{ Optional = ($parts[0] -eq '1'); Title = $parts[1] }
        })
    } finally {
        Remove-Job -Job $job -Force -ErrorAction SilentlyContinue
    }
    $facts
}

function ConvertTo-PendingUpdatesCheck($Facts) {
    $def = $script:PendingUpdates
    if ($null -eq $Facts) { return CheckUnknown $def 'Windows didn''t report this setting.' }
    if (Get-Fact $Facts 'RebootRequired') {
        return CheckFail $def 'An update is installed and waiting for this PC to restart.' `
            'Save your work and restart this PC (Start > Power > Update and restart).'
    }
    $error_ = Get-Fact $Facts 'Error'
    if ($error_) { return CheckUnknown $def $error_ }
    if (Get-Fact $Facts 'Skipped') {
        return CheckUnknown $def ('Not checked. Run with -CheckUpdates (it asks Microsoft''s servers, so it ' +
            'needs internet and can take a minute).')
    }
    if (-not (Test-Fact $Facts 'Updates')) { return CheckUnknown $def 'Windows Update didn''t answer.' }
    $waiting = @(Get-Fact $Facts 'Updates' | Where-Object { $_ -and -not $_.Optional })
    if ($waiting.Count -eq 0) { return CheckPass $def 'No updates waiting.' }
    return CheckFail $def ("$($waiting.Count) waiting: " + (($waiting | ForEach-Object { $_.Title }) -join '; '))
}

# -----------------------------------------
# Screen lock
# -----------------------------------------
#
# The screen counts as locking when any of these is true:
#   - a policy locks the PC after at most 15 minutes idle;
#   - the screen saver starts within 15 minutes and asks for a password
#     (Group Policy settings win over the person's own);
#   - the PC sleeps within 15 minutes, plugged in and on battery, and asks
#     for a password when it wakes.
# powercfg's /query output is translated, but its values are the last two
# hex numbers in the output (plugged in, then on battery), whatever the language.

$script:MaxIdleSeconds = 900

$script:ScreenLock = New-CheckDef 'screen_lock' 'Screen lock' `
    ('Search the Start menu for "Change screen saver", pick a screen saver, set Wait to 5 minutes ' +
     '(15 at most) and tick "On resume, display logon screen". Or set this PC to sleep within 15 ' +
     'minutes in Settings > System > Power, and set Settings > Accounts > Sign-in options > "If you''ve ' +
     'been away, when should Windows require you to sign in again?" to "When PC wakes up from sleep".') `
    'Start menu > "Change screen saver", and Settings > System > Power.'

function Read-ScreenSaver {
    $settings = @{}
    foreach ($path in @('HKCU:\Control Panel\Desktop', 'HKCU:\Software\Policies\Microsoft\Windows\Control Panel\Desktop')) {
        foreach ($name in @('ScreenSaveActive', 'ScreenSaverIsSecure', 'ScreenSaveTimeOut', 'SCRNSAVE.EXE')) {
            $value = Read-RegistryValue $path $name
            if ($null -ne $value -and "$value" -ne '') { $settings[$name] = "$value" }  # the policy, read second, wins
        }
    }
    $settings
}

function Get-PowerValues([string]$Text) {
    $found = [regex]::Matches($Text, '0x([0-9a-fA-F]{8})\s*$', [Text.RegularExpressions.RegexOptions]::Multiline)
    if ($found.Count -lt 2) { return $null }
    $ac = [Convert]::ToInt64($found[$found.Count - 2].Groups[1].Value, 16)
    $dc = [Convert]::ToInt64($found[$found.Count - 1].Groups[1].Value, 16)
    @{ PluggedIn = $ac; OnBattery = $dc }
}

function Read-PowerSetting([string]$Subgroup, [string]$Setting) {
    $powercfg = Join-Path $env:SystemRoot 'System32\powercfg.exe'
    $ErrorActionPreference = 'Continue'  # Windows PowerShell 5.1 treats a program's stderr as errors under 'Stop'
    $output = & $powercfg /query SCHEME_CURRENT $Subgroup $Setting 2>$null
    if ($LASTEXITCODE -ne 0) { return $null }
    Get-PowerValues (($output | Out-String))
}

function Read-ScreenLock {
    @{
        InactivityTimeoutSecs = (Read-RegistryValue 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System' 'InactivityTimeoutSecs')
        ScreenSaver           = (Invoke-Read { Read-ScreenSaver })
        Sleep                 = (Invoke-Read { Read-PowerSetting 'SUB_SLEEP' 'STANDBYIDLE' })
        WakePassword          = (Invoke-Read { Read-PowerSetting 'SUB_NONE' 'CONSOLELOCK' })
    }
}

function Test-WithinIdleLimit($Seconds) {
    $number = 0
    if (-not [int64]::TryParse("$Seconds", [ref]$number)) { return $false }
    return ($number -gt 0 -and $number -le $script:MaxIdleSeconds)
}

function ConvertTo-ScreenLockCheck($Facts) {
    $def = $script:ScreenLock
    if ($null -eq $Facts) { return CheckUnknown $def 'Windows didn''t report this setting.' }
    $error_ = Get-Fact $Facts 'Error'
    if ($error_) { return CheckUnknown $def $error_ }
    $seen = @()

    $inactivity = Get-Fact $Facts 'InactivityTimeoutSecs'
    if (Test-WithinIdleLimit $inactivity) {
        return CheckPass $def "Windows locks after $(Format-Minutes $inactivity) idle (set by policy)."
    }

    $saver = Get-Fact $Facts 'ScreenSaver'
    if ($saver -and -not (Get-Fact $saver 'Error')) {
        # Windows leaves ScreenSaveActive at 1 even with "(None)" chosen, which
        # removes SCRNSAVE.EXE: then no screen saver ever starts.
        $active = (Get-Fact $saver 'ScreenSaveActive') -eq '1' -and [bool](Get-Fact $saver 'SCRNSAVE.EXE')
        $secure = (Get-Fact $saver 'ScreenSaverIsSecure') -eq '1'
        $wait = Get-Fact $saver 'ScreenSaveTimeOut'
        if ($active -and $secure -and (Test-WithinIdleLimit $wait)) {
            return CheckPass $def "The screen saver starts after $(Format-Minutes $wait) and asks for a password."
        }
        if (-not $active) { $seen += 'no screen saver is set' }
        elseif (-not $secure) { $seen += 'the screen saver doesn''t ask for a password' }
        else { $seen += 'the screen saver waits longer than 15 minutes' }
    }

    $sleep = Get-Fact $Facts 'Sleep'
    $wake = Get-Fact $Facts 'WakePassword'
    $sleepKnown = $sleep -and -not (Get-Fact $sleep 'Error')
    $wakeKnown = $wake -and -not (Get-Fact $wake 'Error')
    if ($sleepKnown) {
        $sleepsSoon = (Test-WithinIdleLimit $sleep.PluggedIn) -and (Test-WithinIdleLimit $sleep.OnBattery)
        $asks = $wakeKnown -and $wake.PluggedIn -eq 1 -and $wake.OnBattery -eq 1
        if ($sleepsSoon -and $asks) {
            $longest = [math]::Max([int64]$sleep.PluggedIn, [int64]$sleep.OnBattery)
            return CheckPass $def "This PC sleeps within $(Format-Minutes $longest) and asks for a password when it wakes."
        }
        if (-not $sleepsSoon) {
            $seen += 'it doesn''t sleep within 15 minutes, both plugged in and on battery'
        } elseif ($wakeKnown -and -not $asks) {
            $seen += 'it doesn''t ask for a password when it wakes from sleep'
        }
    }

    if ($seen.Count -eq 0) { return CheckUnknown $def 'Windows didn''t report its screen saver or sleep settings.' }
    $text = ($seen -join '; ')
    return CheckFail $def ($text.Substring(0, 1).ToUpper() + $text.Substring(1) + '.')
}

# -----------------------------------------
# Device identity
# -----------------------------------------

function Read-DeviceModel {
    $system = Get-CimInstance -ClassName Win32_ComputerSystem -ErrorAction Stop
    @{ Manufacturer = "$($system.Manufacturer)".Trim(); Model = "$($system.Model)".Trim() }
}

function Format-DeviceModel($Facts) {
    if ($null -eq $Facts -or (Get-Fact $Facts 'Error')) { return 'unknown' }
    $maker = "$(Get-Fact $Facts 'Manufacturer')"
    $model = "$(Get-Fact $Facts 'Model')"
    if ($maker -match '^(System manufacturer|To be filled by O\.E\.M\.)$') { $maker = '' }
    $text = if ($maker -and -not $model.StartsWith($maker, [StringComparison]::OrdinalIgnoreCase)) { "$maker $model" } else { $model }
    $text = $text.Trim()
    if (-not $text) { return 'unknown' }
    if ($text.Length -gt 120) { $text = $text.Substring(0, 120) }
    return $text
}

# -----------------------------------------
# The report
# -----------------------------------------

function Invoke-Safely($Def, [scriptblock]$Check) {
    try {
        return & $Check
    } catch {
        return New-CheckResult $Def 'unknown' "The checker hit an error: $($_.Exception.Message)" `
            'This is a bug in the checker, not a problem with your PC.'
    }
}

# Everything the checks need, read from this PC.
function Read-HubFacts([switch]$CheckUpdates, [int]$UpdatesTimeout = $script:UpdatesTimeout) {
    $pending = if ($CheckUpdates) {
        Invoke-Read { Read-PendingUpdates $UpdatesTimeout }
    } else {
        @{ Skipped = $true; RebootRequired = (Invoke-Read { Read-RebootRequired }) -eq $true }
    }
    @{
        DiskEncryption   = (Invoke-Read { Read-DiskEncryption })
        Firewall         = (Invoke-Read { Read-Firewall })
        Antivirus        = (Invoke-Read { Read-Antivirus })
        SecureBoot       = (Invoke-Read { Read-SecureBoot })
        Uac              = (Invoke-Read { Read-Uac })
        Windows          = (Invoke-Read { Read-WindowsVersion })
        AutomaticUpdates = (Invoke-Read { Read-AutomaticUpdates })
        PendingUpdates   = $pending
        ScreenLock       = (Invoke-Read { Read-ScreenLock })
        Model            = (Invoke-Read { Read-DeviceModel })
    }
}

function Format-UtcTime([datetime]$Time) {
    $Time.ToUniversalTime().ToString("yyyy-MM-dd'T'HH:mm:ss'Z'", [Globalization.CultureInfo]::InvariantCulture)
}

# The report, from facts (read from this PC, or sample values in the tests).
function New-HubReport($Facts, [datetime]$Now) {
    $nowUtc = $Now.ToUniversalTime()
    $windows = Get-Fact $Facts 'Windows'
    $checks = @(
        (Invoke-Safely $script:DiskEncryption { ConvertTo-DiskEncryptionCheck (Get-Fact $Facts 'DiskEncryption') }),
        (Invoke-Safely $script:Firewall { ConvertTo-FirewallCheck (Get-Fact $Facts 'Firewall') }),
        (Invoke-Safely $script:Antivirus { ConvertTo-AntivirusCheck (Get-Fact $Facts 'Antivirus') }),
        (Invoke-Safely $script:SecureBoot { ConvertTo-SecureBootCheck (Get-Fact $Facts 'SecureBoot') }),
        (Invoke-Safely $script:Uac { ConvertTo-UacCheck (Get-Fact $Facts 'Uac') }),
        # Support ends on a date in Microsoft's (US) calendar; this PC's own date is close enough.
        (Invoke-Safely $script:OsSupported { ConvertTo-OsSupportedCheck $windows $Now.Date }),
        (Invoke-Safely $script:AutoUpdates { ConvertTo-AutomaticUpdatesCheck (Get-Fact $Facts 'AutomaticUpdates') $nowUtc }),
        (Invoke-Safely $script:PendingUpdates { ConvertTo-PendingUpdatesCheck (Get-Fact $Facts 'PendingUpdates') }),
        (Invoke-Safely $script:ScreenLock { ConvertTo-ScreenLockCheck (Get-Fact $Facts 'ScreenLock') })
    )
    $summary = [ordered]@{}
    foreach ($status in @('pass', 'fail', 'unknown')) {
        $summary[$status] = @($checks | Where-Object { $_.status -eq $status }).Count
    }
    $osVersion = if ($windows -and -not (Get-Fact $windows 'Error') -and (Get-Fact $windows 'Build')) {
        Format-WindowsVersion $windows
    } else { 'unknown' }
    if ($osVersion.Length -gt 40) { $osVersion = $osVersion.Substring(0, 40) }
    [ordered]@{
        checker_version = $script:CheckerVersion
        collected_at    = (Format-UtcTime $Now)
        platform        = 'windows'
        device          = [ordered]@{
            model      = (Format-DeviceModel (Get-Fact $Facts 'Model'))
            os_name    = $(if ($windows -and -not (Get-Fact $windows 'Error')) { Get-WindowsName $windows } else { 'Windows' })
            os_version = $osVersion
        }
        summary         = $summary
        checks          = $checks
    }
}

function ConvertTo-ReportJson($Report) {
    ConvertTo-Json -InputObject $Report -Depth 8
}

function Format-HubReport($Report) {
    $marks = @{ pass = '[ok] '; fail = '[fix]'; unknown = '[?]  ' }
    $device = $Report.device
    $lines = @(
        "Security Hub device check $($Report.checker_version)",
        "$($device.model) - $($device.os_name) $($device.os_version) - $($Report.collected_at)",
        ''
    )
    foreach ($check in $Report.checks) {
        $lines += "$($marks[$check.status]) $($check.title)"
        $lines += "      $($check.evidence)"
    }
    $summary = $Report.summary
    $lines += ''
    $lines += "$($summary['pass']) passed - $($summary['fail']) need fixing - $($summary['unknown']) couldn't be checked"
    $toFix = @($Report.checks | Where-Object { $_.status -eq 'fail' })
    if ($toFix.Count -gt 0) {
        $lines += ''
        $lines += 'How to fix:'
        foreach ($check in $toFix) { $lines += "[fix] $($check.title)"; $lines += "      $($check.fix)" }
    }
    $unsure = @($Report.checks | Where-Object { $_.status -eq 'unknown' })
    if ($unsure.Count -gt 0) {
        $lines += ''
        $lines += "Couldn't check:"
        foreach ($check in $unsure) { $lines += "[?]   $($check.title)"; $lines += "      $($check.fix)" }
    }
    $lines -join [Environment]::NewLine
}
