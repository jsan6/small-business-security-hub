# A trial for docs/plans/sign-the-checker.md: can Windows check a signature by itself?
#
#     powershell -NoProfile -ExecutionPolicy Bypass -File agent\windows\tests\signature-trial.ps1
#
# The keys are made here, in memory, for this run only. Nothing in the checker uses this.
# It isn't part of the download: only agent\windows\*.ps1 is.

Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'

$script:failures = 0
function Check([string]$Name, [bool]$Condition) {
    if ($Condition) { Write-Output "ok   $Name" } else { $script:failures++; Write-Output "FAIL $Name" }
}

# What the checker would hold: the public half as two lines of text. Everything it needs is part of .NET.
function Test-Signature([byte[]]$Signed, [byte[]]$Signature, [string]$Modulus, [string]$Exponent) {
    $numbers = New-Object Security.Cryptography.RSAParameters
    $numbers.Modulus = [Convert]::FromBase64String($Modulus)
    $numbers.Exponent = [Convert]::FromBase64String($Exponent)
    $key = New-Object Security.Cryptography.RSACng
    try {
        $key.ImportParameters($numbers)
        return $key.VerifyData($Signed, $Signature, [Security.Cryptography.HashAlgorithmName]::SHA256, [Security.Cryptography.RSASignaturePadding]::Pss)
    } catch [Security.Cryptography.CryptographicException] {
        return $false
    } finally {
        $key.Dispose()
    }
}
function New-MadeUpKey {
    $key = New-Object Security.Cryptography.RSACng 3072
    $public = $key.ExportParameters($false)
    @{ Key = $key; Modulus = [Convert]::ToBase64String($public.Modulus); Exponent = [Convert]::ToBase64String($public.Exponent) }
}
function New-Signature($Made, [byte[]]$Content) {
    , $Made.Key.SignData($Content, [Security.Cryptography.HashAlgorithmName]::SHA256, [Security.Cryptography.RSASignaturePadding]::Pss)
}

Write-Output "PowerShell $($PSVersionTable.PSVersion), $([Environment]::OSVersion.VersionString)"
$release = New-MadeUpKey
$thief = New-MadeUpKey
$text = "security-hub-checker 1`nplatform windows`nversion 99.1.0`nsha256 $('0' * 64)`ndate 2027-02-01`n"
$content = [Text.Encoding]::ASCII.GetBytes($text)
$changed = [Text.Encoding]::ASCII.GetBytes($text.Replace('99.1.0', '99.2.0'))
$signature = New-Signature $release $content

Check 'the right signature is accepted' (Test-Signature $content $signature $release.Modulus $release.Exponent)
Check 'a changed file is refused' (-not (Test-Signature $changed $signature $release.Modulus $release.Exponent))
Check 'another key is refused' (-not (Test-Signature $content (New-Signature $thief $content) $release.Modulus $release.Exponent))
Check 'no signature is refused' (-not (Test-Signature $content ([byte[]]@(0)) $release.Modulus $release.Exponent))

# Only to know, not to rely on: this machine isn't everybody's.
$ssh = Get-Command ssh-keygen.exe -All -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source
Write-Output "ssh-keygen here: $(if ($ssh) { $ssh -join ', ' } else { 'none' })"

$release.Key.Dispose(); $thief.Key.Dispose()
if ($script:failures -gt 0) { Write-Output "$($script:failures) failed"; exit 1 }
Write-Output 'all passed'
exit 0
