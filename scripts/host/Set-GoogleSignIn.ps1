<#
.SYNOPSIS
  Switches the "Continue with Google" button on or off for the hosted server, without touching the tunnel.
.DESCRIPTION
  Google only accepts sign-in from addresses listed under "Authorized JavaScript origins" of the OAuth client
  (docs/GOOGLE_SIGNIN_SETUP.md). Until the current public address is listed there, the button would fail for every
  visitor, so keep it off. Once it is listed, run this script with -State on.
  Only GOOGLE_OAUTH_ENABLED in hosted.env changes; the server restarts, the tunnel address stays the same.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\host\Set-GoogleSignIn.ps1 -State on -Python D:\Paventra_env\venv\Scripts\python.exe
#>
param(
    [Parameter(Mandatory = $true)][ValidateSet("on", "off")][string]$State,
    [int]$Port = 8001,
    [string]$Python = $(if ($env:PAVENTRA_PYTHON) { $env:PAVENTRA_PYTHON } else { "python" }),
    [string]$DataDir = (Join-Path $env:USERPROFILE ".paventra\hosted")
)
$ErrorActionPreference = "Stop"
$envPath = Join-Path $DataDir "hosted.env"
$value = if ($State -eq "on") { "true" } else { "false" }
$lines = @(Get-Content $envPath)
if ($State -eq "on" -and -not ($lines -match '^\s*GOOGLE_CLIENT_ID\s*=\s*\S')) { throw "GOOGLE_CLIENT_ID is not set in $envPath." }
if ($lines -match '^\s*GOOGLE_OAUTH_ENABLED\s*=') { $lines = $lines | ForEach-Object { if ($_ -match '^\s*GOOGLE_OAUTH_ENABLED\s*=') { "GOOGLE_OAUTH_ENABLED=$value" } else { $_ } } }
else { $lines += "GOOGLE_OAUTH_ENABLED=$value" }
Set-Content $envPath $lines -Encoding ascii

$here = $PSScriptRoot
& powershell -ExecutionPolicy Bypass -File (Join-Path $here "Stop-HostedDemo.ps1") -DataDir $DataDir | Out-Null
& powershell -ExecutionPolicy Bypass -File (Join-Path $here "Start-HostedDemo.ps1") -Python $Python -Port $Port -DataDir $DataDir
$cfg = Invoke-RestMethod "http://127.0.0.1:$Port/api/v1/auth/config"
Write-Output "Google sign-in is now $State (server reports google_enabled=$($cfg.google_enabled))."
