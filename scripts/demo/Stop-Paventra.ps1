<#
.SYNOPSIS
  Stops any tracked public tunnel and optionally stops Paventra containers without touching volumes.
.DESCRIPTION
  NEVER uses -v, NEVER removes Docker volumes, NEVER touches PostgreSQL data or uploaded photos.
#>
param(
    [ValidateSet("auto", "local", "public", "all")]
    [string]$Mode = "auto",
    [string]$EnvFile = "",
    [switch]$IncludeContainers
)
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "_DemoMode.ps1")

$pidFile = Join-Path $env:USERPROFILE ".paventra\tunnel.pid"
$urlFile = Join-Path $env:USERPROFILE ".paventra\tunnel.url"
if (Test-Path $pidFile) {
    $tpid = (Get-Content $pidFile -Raw).Trim()
    if ($tpid -match '^\d+$') {
        $proc = Get-Process -Id ([int]$tpid) -ErrorAction SilentlyContinue
        if ($proc) {
            Stop-Process -Id ([int]$tpid) -Force
            Write-Output "Stopped public tunnel process (PID ${tpid}: $($proc.ProcessName))."
        } else {
            Write-Output "Tunnel PID $tpid is no longer running."
        }
    }
    Remove-Item $pidFile,$urlFile -Force -ErrorAction SilentlyContinue
} else {
    Remove-Item $urlFile -Force -ErrorAction SilentlyContinue
    Write-Output "No tracked tunnel process PID file found at $pidFile."
}

$cf = Get-Process -Name "cloudflared" -ErrorAction SilentlyContinue
if ($cf) {
    Write-Output "NOTE: Another cloudflared process is still running (PID(s): $(($cf | ForEach-Object { $_.Id }) -join ', '))."
}
if (Get-Command tailscale -ErrorAction SilentlyContinue) {
    Write-Output "NOTE: If you started a Tailscale Funnel, stop it with: tailscale funnel reset"
}

if ($IncludeContainers) {
    $docker = Get-DockerCliPath
    if (-not $docker -or -not (Test-Path $docker)) { throw "Docker CLI not found." }
    $targets = if ($Mode -eq "all") { @("paventra_final", "paventra_public") }
               elseif ($Mode -eq "local") { @("paventra_final") }
               elseif ($Mode -eq "public") { @("paventra_public") }
               else { @("paventra_public", "paventra_final") }

    foreach ($proj in $targets) {
        $runningIds = @(& $docker ps --filter "name=${proj}-" --filter "status=running" -q 2>$null)
        if ($runningIds.Count -gt 0 -and $runningIds[0]) {
            Write-Output "Stopping running containers for '$proj' (volumes and data preserved)..."
            & $docker stop @runningIds | Out-Null
        }
    }
    Write-Output "Containers stopped safely. All database, upload, HF, and Ollama volumes are preserved."
} else {
    Write-Output "Local Docker containers left running (use -IncludeContainers to stop them safely)."
}
