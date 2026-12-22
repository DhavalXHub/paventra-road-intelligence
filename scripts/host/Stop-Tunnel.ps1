<#
.SYNOPSIS
  Stops the Cloudflare tunnel started by Start-Tunnel.ps1 (only that process). The Paventra server keeps running
  on 127.0.0.1; stop it with Stop-HostedDemo.ps1.
#>
$home_ = Join-Path $env:USERPROFILE ".paventra"
$pidPath = Join-Path $home_ "tunnel.pid"
if (-not (Test-Path $pidPath)) { Write-Output "No tunnel.pid found: nothing to stop."; return }
$id = [int](Get-Content $pidPath)
$p = Get-Process -Id $id -ErrorAction SilentlyContinue
if ($p -and $p.ProcessName -match 'cloudflared') { Stop-Process -Id $id -Force; Write-Output "Stopped the tunnel (PID $id)." }
else { Write-Output "Tunnel process $id was not running." }
Remove-Item $pidPath -Force
Remove-Item (Join-Path $home_ "tunnel.url") -Force -ErrorAction SilentlyContinue
