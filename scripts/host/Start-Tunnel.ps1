<#
.SYNOPSIS
  Publishes the locally running Paventra server on a free HTTPS address (Cloudflare Quick Tunnel). No Docker.
.DESCRIPTION
  1. Starts `cloudflared tunnel --url http://127.0.0.1:<Port>` (no account, no card) and reads the public address.
  2. Writes that address to PUBLIC_ORIGIN in %USERPROFILE%\.paventra\hosted\hosted.env, so CORS matches exactly.
  3. Restarts the Paventra server (Stop-HostedDemo.ps1 + Start-HostedDemo.ps1) so it picks the new origin up.
  4. Prints the address and the one Google Cloud Console step that sign-in needs.

  The address changes every time the tunnel starts; Google sign-in only works once that exact address is listed under
  "Authorized JavaScript origins" of the OAuth client (docs/GOOGLE_SIGNIN_SETUP.md). The site is offline whenever this
  computer sleeps or loses internet. Stop it with scripts\host\Stop-Tunnel.ps1.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\host\Start-Tunnel.ps1 -Python D:\Paventra_env\venv\Scripts\python.exe
#>
param(
    [int]$Port = 8001,
    [string]$Python = $(if ($env:PAVENTRA_PYTHON) { $env:PAVENTRA_PYTHON } else { "python" }),
    [string]$DataDir = (Join-Path $env:USERPROFILE ".paventra\hosted"),
    [string]$Cloudflared = (Join-Path $env:USERPROFILE ".paventra\bin\cloudflared.exe"),
    [int]$TimeoutSeconds = 60,
    # Cloudflare can take many minutes to publish a brand-new quick-tunnel name; wait this long before giving up.
    [int]$PublicWaitSeconds = 900
)
$ErrorActionPreference = "Stop"
$home_ = Join-Path $env:USERPROFILE ".paventra"
$pidPath = Join-Path $home_ "tunnel.pid"; $urlPath = Join-Path $home_ "tunnel.url"; $errLog = Join-Path $home_ "tunnel.err.log"
$here = $PSScriptRoot

if (-not (Test-Path $Cloudflared)) { throw "cloudflared not found at $Cloudflared. Download cloudflared-windows-amd64.exe from https://github.com/cloudflare/cloudflared/releases and save it there." }
if (Test-Path $pidPath) {
    $old = Get-Content $pidPath -ErrorAction SilentlyContinue
    if ($old -and (Get-Process -Id ([int]$old) -ErrorAction SilentlyContinue)) { throw "A tunnel is already running (PID $old, $(Get-Content $urlPath -ErrorAction SilentlyContinue)). Run Stop-Tunnel.ps1 first." }
}

# the server must be reachable locally before it is published
try { $r = Invoke-RestMethod "http://127.0.0.1:$Port/api/ready" -TimeoutSec 5 } catch { $r = $null }
if (-not $r) {
    Write-Output "Server is not running yet; starting it..."
    & powershell -ExecutionPolicy Bypass -File (Join-Path $here "Start-HostedDemo.ps1") -Python $Python -Port $Port
}

Remove-Item $errLog -ErrorAction SilentlyContinue
$proc = Start-Process -FilePath $Cloudflared -ArgumentList "tunnel", "--no-autoupdate", "--url", "http://127.0.0.1:$Port" `
    -RedirectStandardError $errLog -RedirectStandardOutput (Join-Path $home_ "tunnel.out.log") -PassThru -WindowStyle Hidden
Set-Content $pidPath $proc.Id -Encoding ascii

$url = $null
for ($i = 0; $i -lt $TimeoutSeconds; $i++) {
    Start-Sleep 1
    if ($proc.HasExited) { throw "cloudflared exited. See $errLog" }
    $m = Select-String -Path $errLog -Pattern 'https://[a-z0-9-]+\.trycloudflare\.com' -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($m) { $url = $m.Matches[0].Value; break }
}
if (-not $url) { Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue; throw "No tunnel address after $TimeoutSeconds s. See $errLog" }
Set-Content $urlPath $url -Encoding ascii

# PUBLIC_ORIGIN -> hosted.env (replace the line, or add it)
$envPath = Join-Path $DataDir "hosted.env"
$lines = @(Get-Content $envPath)
if ($lines -match '^\s*PUBLIC_ORIGIN\s*=') { $lines = $lines | ForEach-Object { if ($_ -match '^\s*PUBLIC_ORIGIN\s*=') { "PUBLIC_ORIGIN=$url" } else { $_ } } } else { $lines += "PUBLIC_ORIGIN=$url" }
# a new address is not registered with Google yet, so the button stays off until Set-GoogleSignIn.ps1 -State on
if ($lines -match '^\s*GOOGLE_OAUTH_ENABLED\s*=') { $lines = $lines | ForEach-Object { if ($_ -match '^\s*GOOGLE_OAUTH_ENABLED\s*=') { "GOOGLE_OAUTH_ENABLED=false" } else { $_ } } }
Set-Content $envPath $lines -Encoding ascii

& powershell -ExecutionPolicy Bypass -File (Join-Path $here "Stop-HostedDemo.ps1") | Out-Null
& powershell -ExecutionPolicy Bypass -File (Join-Path $here "Start-HostedDemo.ps1") -Python $Python -Port $Port -PublicOrigin $url

# Cloudflare publishes a new quick-tunnel name after a delay (seconds to 20+ minutes). Ask a public resolver, not this
# computer's, because Windows caches "does not exist" answers and would keep saying the site is down.
$hostName = ([uri]$url).Host
$live = $false
Write-Output "Waiting for Cloudflare to publish $hostName (up to $([int]($PublicWaitSeconds/60)) min). The site already works at http://localhost:$Port meanwhile."
for ($waited = 0; $waited -lt $PublicWaitSeconds -and -not $live; $waited += 5) {
    $known = $false
    try { $known = [bool](Resolve-DnsName $hostName -Server 1.1.1.1 -Type A -DnsOnly -ErrorAction Stop) } catch { }
    if ($known) {
        Clear-DnsClientCache
        try { $h = Invoke-RestMethod "$url/api/ready" -TimeoutSec 10; $live = ($h.status -eq "ready") } catch { }
    }
    if (-not $live) { Start-Sleep 5 }
}
Write-Output ""
if ($live) { Write-Output "Public address : $url   (reachable from the internet: yes)" }
else { Write-Output "Public address : $url   (NOT reachable yet. The tunnel is running; run scripts\host\Status-Hosted.ps1 in a few minutes.)" }
Write-Output "Google sign-in : OFF for this new address. Add exactly this under Authorized JavaScript origins of the OAuth client:"
Write-Output "                 $url"
Write-Output "                 then run: scripts\host\Set-GoogleSignIn.ps1 -State on -Python <python.exe>"
Write-Output "Stop           : scripts\host\Stop-Tunnel.ps1   (and Stop-HostedDemo.ps1 to stop the server)"
