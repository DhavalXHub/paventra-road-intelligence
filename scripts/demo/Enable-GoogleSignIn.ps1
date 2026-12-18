<#
.SYNOPSIS
  Turns Google sign-in on (or off) for the public or local Docker stack.
.DESCRIPTION
  Google sign-in needs ONLY the OAuth client ID (it is public by design, not a secret). It works only if the address the
  site is opened from is listed under "Authorized JavaScript origins" for that client in Google Cloud Console.
  This script writes GOOGLE_OAUTH_ENABLED / GOOGLE_CLIENT_ID into the stack's secrets file, recreates ONLY the API
  container (database, photos and model volumes are kept), and prints the exact origin you must have registered.
  See docs\GOOGLE_SIGNIN_SETUP.md. Use -Disable to switch it off again.
#>
param(
    [ValidateSet("public", "local")][string]$Mode = "public",
    [string]$ClientId = "",
    [switch]$Disable
)
$ErrorActionPreference = "Stop"
$repo = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$envFile = Join-Path $env:USERPROFILE ".paventra\$(if ($Mode -eq 'public') { 'public-demo.env' } else { 'demo.env' })"
if (-not (Test-Path $envFile)) { throw "Secrets file not found: $envFile" }
if (-not $Disable -and -not $ClientId) {
    $dev = Join-Path $repo "backend\.env"
    if (Test-Path $dev) { $ClientId = ((Get-Content $dev | Where-Object { $_ -match '^GOOGLE_CLIENT_ID=' }) -replace '^GOOGLE_CLIENT_ID=', '').Trim() }
}
if (-not $Disable -and $ClientId -notmatch '^\d{6,}-[a-z0-9]+\.apps\.googleusercontent\.com$') {
    throw "Pass -ClientId '<id>.apps.googleusercontent.com' (from Google Cloud Console > Credentials)."
}
function Set-EnvLine([string]$Name, [string]$Value) {
    $lines = @(Get-Content $envFile)
    if ($lines -match "^$Name=") { $lines = $lines | ForEach-Object { if ($_ -match "^$Name=") { "$Name=$Value" } else { $_ } } } else { $lines += "$Name=$Value" }
    Set-Content -Path $envFile -Value $lines -Encoding ascii
}
Set-EnvLine "GOOGLE_OAUTH_ENABLED" $(if ($Disable) { "false" } else { "true" })
Set-EnvLine "GOOGLE_CLIENT_ID" $(if ($Disable) { "" } else { $ClientId })

& (Join-Path $PSScriptRoot "Start-Paventra.ps1") -Mode $Mode
if (-not $Disable) {
    $origin = if ($Mode -eq "public" -and (Test-Path (Join-Path $env:USERPROFILE ".paventra\tunnel.url"))) { (Get-Content (Join-Path $env:USERPROFILE ".paventra\tunnel.url") -TotalCount 1).Trim() } else { "http://localhost:8001" }
    Write-Output ""
    Write-Output "Google sign-in is ON. It works only if this exact origin is listed in Google Cloud Console"
    Write-Output "(APIs & Services > Credentials > your OAuth client > Authorized JavaScript origins):"
    Write-Output "    $origin"
    Write-Output "A Cloudflare quick-tunnel address changes whenever the tunnel restarts: add the new one then."
}
