<#
.SYNOPSIS
  Stops the server started by Start-HostedDemo.ps1 (only that process tree). Data, uploads and secrets stay in place.
#>
param([string]$DataDir = (Join-Path $env:USERPROFILE ".paventra\hosted"))
$pidPath = Join-Path $DataDir "server.pid"
if (-not (Test-Path $pidPath)) { Write-Output "No server.pid found: nothing to stop."; return }
$id = [int](Get-Content $pidPath)
if (Get-Process -Id $id -ErrorAction SilentlyContinue) {
    taskkill /PID $id /T /F | Out-Null
    Write-Output "Stopped Paventra (PID $id)."
} else {
    Write-Output "Process $id was not running."
}
Remove-Item $pidPath -Force
