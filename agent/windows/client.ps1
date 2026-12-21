# Talking to Security Hub: pairing this PC, sending reports, and keeping its token.
#
# Only two kinds of request are made, both POSTs to the address given when
# pairing: /api/devices/pair and /api/devices/reports. Nothing else is sent, and
# what's sent is exactly the report the checker prints without -Pretty.
#
# The device token is kept in one file, %LOCALAPPDATA%\SecurityHub\pairing.xml,
# encrypted with Windows Data Protection (DPAPI): only your Windows account,
# on this PC, can read it. That file is the only thing the checker stores, and
# only when you pair.

Set-StrictMode -Version 2.0

$script:RequestTimeoutSeconds = 30
$script:HubFolder = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'SecurityHub'
$script:PairingPath = Join-Path $script:HubFolder 'pairing.xml'

# -----------------------------------------
# The server address
# -----------------------------------------

function Test-LocalHost([string]$HostName) {
    if ($HostName -eq 'localhost') { return $true }
    $address = $null
    if ([Net.IPAddress]::TryParse($HostName, [ref]$address)) { return [Net.IPAddress]::IsLoopback($address) }
    return $false
}

# Check the address people paste from the Devices page, e.g. "https://hub.example.com".
# HTTPS is required, except for this computer itself (localhost), so the
# device token never crosses a network unencrypted.
function ConvertTo-HubServer([string]$Server) {
    $text = "$Server".Trim().TrimEnd('/')
    $uri = $null
    if (-not [Uri]::TryCreate($text, [UriKind]::Absolute, [ref]$uri) -or
        ($uri.Scheme -ne 'http' -and $uri.Scheme -ne 'https') -or -not $uri.Host) {
        throw "'$Server' isn't a web address. Copy it from the Devices page, e.g. https://hub.example.com"
    }
    if ($uri.UserInfo -or $text.Contains('?') -or $text.Contains('#')) {
        throw "The server address shouldn't contain a user name, password, ? or #."
    }
    if ($uri.Scheme -eq 'http' -and -not (Test-LocalHost $uri.DnsSafeHost)) {
        throw ("Use an https:// address. Plain http:// is only allowed for this computer (localhost), " +
            "so the device's token isn't sent over the network unencrypted.")
    }
    if ($text -match '[\s"\\]') {
        throw "The server address can't contain spaces, quotes or backslashes."
    }
    if ($text.EndsWith('/api')) { $text = $text.Substring(0, $text.Length - 4) }
    return $text
}

function Get-HubApiUrl([string]$Server, [string]$Path) { "$Server/api$Path" }

# -----------------------------------------
# HTTP
# -----------------------------------------

function Get-HubErrorDetail([string]$Body, [string]$Reason) {
    try {
        $detail = (ConvertFrom-Json $Body).detail
    } catch {
        $detail = $null
    }
    if ($detail -is [array]) {  # FastAPI validation errors
        $detail = (@($detail | Select-Object -First 3 | ForEach-Object {
            if ($_.PSObject.Properties['msg']) { $_.msg } else { "$_" }
        }) -join '; ')
    }
    if ($detail) { return "$detail" }
    return $Reason
}

# POST a JSON body; the answer as an object. Redirects are refused, so the
# Authorization header can't be carried to another address.
function Invoke-HubPost([string]$Url, [string]$Json, [string]$Token) {
    Add-Type -AssemblyName System.Net.Http
    # Windows PowerShell 5.1 may not offer TLS 1.2 unless asked (this process only).
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

    $handler = New-Object System.Net.Http.HttpClientHandler
    $handler.AllowAutoRedirect = $false
    $handler.UseCookies = $false
    $client = New-Object System.Net.Http.HttpClient($handler)
    $client.Timeout = [TimeSpan]::FromSeconds($script:RequestTimeoutSeconds)
    try {
        $request = New-Object System.Net.Http.HttpRequestMessage([System.Net.Http.HttpMethod]::Post, $Url)
        [void]$request.Headers.TryAddWithoutValidation('Accept', 'application/json')
        [void]$request.Headers.TryAddWithoutValidation('User-Agent', "SecurityHubChecker/$($script:CheckerVersion) (Windows)")
        [void]$request.Headers.TryAddWithoutValidation('X-Requested-With', 'SecurityHub')  # required by the API on every POST
        if ($Token) {
            $request.Headers.Authorization = New-Object System.Net.Http.Headers.AuthenticationHeaderValue('Bearer', $Token)
        }
        $request.Content = New-Object System.Net.Http.StringContent($Json, [Text.Encoding]::UTF8, 'application/json')
        try {
            $response = $client.SendAsync($request).GetAwaiter().GetResult()
        } catch {
            $inner = $_.Exception
            while ($inner.InnerException) { $inner = $inner.InnerException }
            throw "Couldn't reach Security Hub at ${Url}: $($inner.Message)"
        }
        $body = $response.Content.ReadAsStringAsync().GetAwaiter().GetResult()
        $code = [int]$response.StatusCode
        if ($code -ge 300 -and $code -lt 400) {
            throw "The server redirected to $($response.Headers.Location). Check the address on the Devices page."
        }
        if (-not $response.IsSuccessStatusCode) {
            throw "Security Hub said no ($code): $(Get-HubErrorDetail $body $response.ReasonPhrase)"
        }
        if (-not $body) { return [pscustomobject]@{} }
        try {
            return ConvertFrom-Json $body
        } catch {
            throw "Security Hub sent back something unexpected from $Url."
        }
    } finally {
        $client.Dispose()
    }
}

# -----------------------------------------
# The saved pairing
# -----------------------------------------

# Keep the server and token, encrypted for this Windows account, replacing any earlier pairing.
function Save-HubPairing([string]$Server, [string]$Token, [string]$Path = $script:PairingPath) {
    if ($Token -match '[\s"\\]') { throw 'The server sent a token in an unexpected format.' }
    $folder = Split-Path -Parent $Path
    if (-not (Test-Path -LiteralPath $folder)) { [void](New-Item -ItemType Directory -Path $folder) }
    $secret = ConvertTo-SecureString -String $Token -AsPlainText -Force
    $credential = New-Object System.Management.Automation.PSCredential($Server, $secret)
    $credential | Export-Clixml -LiteralPath $Path -Force
}

# @{ Server; Token } if this PC is paired, else $null.
function Get-HubPairing([string]$Path = $script:PairingPath) {
    if (-not (Test-Path -LiteralPath $Path)) { return $null }
    try {
        $credential = Import-Clixml -LiteralPath $Path
        $token = $credential.GetNetworkCredential().Password
    } catch {
        return $null
    }
    if (-not $credential.UserName -or -not $token) { return $null }
    @{ Server = $credential.UserName; Token = $token }
}

# Delete the saved pairing. $true if there was one.
function Remove-HubPairing([string]$Path = $script:PairingPath) {
    if (-not (Test-Path -LiteralPath $Path)) { return $false }
    Remove-Item -LiteralPath $Path -Force
    return $true
}

# -----------------------------------------
# Pairing and sending
# -----------------------------------------

# Trade a one-time code for a token, send the first report, and save the token.
function Invoke-HubPair([string]$Server, [string]$Code, $Report,
                        [scriptblock]$Post = ${function:Invoke-HubPost}, [string]$Path = $script:PairingPath) {
    $Server = ConvertTo-HubServer $Server
    $json = ConvertTo-Json -InputObject ([ordered]@{ code = $Code; report = $Report }) -Depth 8
    $answer = & $Post (Get-HubApiUrl $Server '/devices/pair') $json $null
    $token = $null
    if ($answer -and $answer.PSObject.Properties['token']) { $token = $answer.token }
    if (-not ($token -is [string]) -or -not $token.StartsWith('shd_')) {
        throw "Security Hub didn't send back a device token."
    }
    try {
        Save-HubPairing $Server $token $Path
    } catch {
        throw ("$($_.Exception.Message) This PC now shows on the Devices page but can't send reports: " +
            'remove it there and pair again.')
    }
    $name = $null
    if ($answer.PSObject.Properties['name']) { $name = $answer.name }
    @{ Server = $Server; Name = $name }
}

# Send a report with the saved token. Returns the server address.
function Send-HubReport($Report, [scriptblock]$Post = ${function:Invoke-HubPost}, [string]$Path = $script:PairingPath) {
    $pairing = Get-HubPairing $Path
    if ($null -eq $pairing) {
        throw "This PC isn't paired yet. On the Devices page, click Add a device and run the command it shows."
    }
    $json = ConvertTo-Json -InputObject $Report -Depth 8
    try {
        [void](& $Post (Get-HubApiUrl $pairing.Server '/devices/reports') $json $pairing.Token)
    } catch {
        if ("$($_.Exception.Message)" -like '*(401)*') {
            throw ("Security Hub doesn't recognise this PC any more (it may have been removed). " +
                'Pair it again from the Devices page.')
        }
        throw
    }
    $pairing.Server
}
