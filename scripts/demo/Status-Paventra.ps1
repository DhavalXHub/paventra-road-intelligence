<#
.SYNOPSIS
  Reports active mode, container health, ports, volumes, AI readiness, and tunnel state without printing secrets.
#>
param(
    [ValidateSet("auto", "local", "public")]
    [string]$Mode = "auto",
    [string]$EnvFile = ""
)
$ErrorActionPreference = "Continue"
. (Join-Path $PSScriptRoot "_DemoMode.ps1")

if ($Mode -eq "auto") {
    $pubRunning = [bool](docker ps --filter "name=paventra_public-api-1" --filter "status=running" -q 2>$null)
    $Mode = if ($pubRunning) { "public" } else { "local" }
}
$ctx = Resolve-PaventraMode -Mode $Mode -EnvFile $EnvFile
$envMap = Read-EnvMapSafe $ctx.EnvFile
$port = if ($envMap["PAVENTRA_PORT"]) { $envMap["PAVENTRA_PORT"] } else { "8001" }

Write-Output "=== ACTIVE TARGET MODE: $($ctx.Mode) ($($ctx.ProjectName)) ==="
Write-Output "=== CONTAINERS ==="
docker ps -a --filter "name=paventra_" --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"

Write-Output "`n=== PERSISTENT VOLUMES ==="
docker volume ls --filter "name=paventra_" --format "table {{.Name}}\t{{.Driver}}"

Write-Output "`n=== API HEALTH & READINESS (http://127.0.0.1:$port) ==="
try {
    $h = Invoke-RestMethod "http://127.0.0.1:$port/api/health" -TimeoutSec 5
    Write-Output "health: $($h.status) | version: $($h.version) | env: $($h.environment)"
} catch {
    Write-Output "health: UNREACHABLE ($($_.Exception.Message))"
}
try {
    $r = Invoke-RestMethod "http://127.0.0.1:$port/api/ready" -TimeoutSec 5
    Write-Output "ready:  $($r.status) | db: $($r.database) | schema: $($r.schema.current) (up_to_date=$($r.schema.up_to_date)) | model: enabled=$($r.model_enabled), available=$($r.model_available)"
} catch {
    Write-Output "ready:  UNREACHABLE ($($_.Exception.Message))"
}
try {
    $p = Invoke-RestMethod "http://127.0.0.1:$port/api/v1/privacy/policy" -TimeoutSec 5
    Write-Output "privacy: public_photos=$($p.photos_publicly_accessible) | public_gps=$($p.public_tracking_exposes_exact_gps) | retention=$($p.retention_days)d (approved=$($p.retention_policy_approved)) | llm=$($p.llm_provider)"
} catch {
    Write-Output "privacy: endpoint unavailable (rebuild api image to activate)"
}

Write-Output "`n=== OLLAMA MODELS ==="
$ollamaRunning = docker ps --filter "name=$($ctx.OllamaContainer)" --filter "status=running" -q 2>$null
if ($ollamaRunning) {
    docker exec $ctx.OllamaContainer ollama ps
} else {
    Write-Output "$($ctx.OllamaContainer) not running."
}

Write-Output "`n=== TUNNEL STATUS ==="
$pidFile = Join-Path $env:USERPROFILE ".paventra\tunnel.pid"
$urlFile = Join-Path $env:USERPROFILE ".paventra\tunnel.url"
if (Test-Path $pidFile) {
    $tpid = (Get-Content $pidFile -Raw).Trim()
    $proc = if ($tpid -match '^\d+$') { Get-Process -Id ([int]$tpid) -ErrorAction SilentlyContinue } else { $null }
    if ($proc) {
        Write-Output "Tracked tunnel RUNNING (PID ${tpid}: $($proc.ProcessName))"
        if (Test-Path $urlFile) {
            Write-Output "Public URL: $((Get-Content $urlFile -Raw).Trim())"
        }
    } else {
        Write-Output "Stale tunnel PID file ($tpid not running)."
    }
} else {
    Write-Output "No tracked public tunnel running (local-only mode)."
}
