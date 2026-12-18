<#
.SYNOPSIS
  Safely starts Paventra Docker containers in either 'local' (private data) or 'public' (isolated synthetic data) mode.
  NEVER starts a public tunnel automatically.
.DESCRIPTION
  Reads secrets outside the repository from %USERPROFILE%\.paventra\demo.env (local) or
  %USERPROFILE%\.paventra\public-demo.env (public). Safely stops the other mode's running containers
  without removing any Docker volumes so port 8001 and GPU VRAM never conflict.
#>
param(
    [ValidateSet("local", "public")]
    [string]$Mode = "local",
    [string]$EnvFile = "",
    [switch]$Rebuild,
    [int]$TimeoutSeconds = 120
)
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "_DemoMode.ps1")

$ctx = Resolve-PaventraMode -Mode $Mode -EnvFile $EnvFile
if (-not (Test-Path $ctx.EnvFile)) {
    throw "Secrets file not found: $($ctx.EnvFile). Run: powershell -ExecutionPolicy Bypass -File scripts\demo\New-DemoSecrets.ps1 -Mode $Mode"
}

$docker = Get-DockerCliPath
if (-not $docker -or -not (Test-Path $docker)) { throw "Docker CLI not found. Start Docker Desktop first." }
& $docker info 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Docker daemon is not running. Open Docker Desktop and wait until it is ready." }

# Safely pause the other mode's containers (if running) without touching its volumes.
$otherRunning = @(& $docker ps --filter "name=$($ctx.OtherProject)-" --filter "status=running" -q 2>$null)
if ($otherRunning.Count -gt 0 -and $otherRunning[0]) {
    Write-Output "Pausing running '$($ctx.OtherProject)' containers first (all volumes & data preserved)..."
    & $docker stop @otherRunning | Out-Null
}

$envMap = Read-EnvMapSafe $ctx.EnvFile
$useOllama = ($envMap["LLM_PROVIDER"] -eq "openai_compatible") -and ($envMap["LLM_BASE_URL"] -like "*ollama*")
$hasGpu = [bool](Get-Command nvidia-smi -ErrorAction SilentlyContinue)
$port = if ($envMap["PAVENTRA_PORT"]) { $envMap["PAVENTRA_PORT"] } else { "8001" }

$argsList = @("compose", "-p", $ctx.ProjectName)
foreach ($cf in $ctx.ComposeFiles) { $argsList += @("-f", $cf) }
$argsList += @("--env-file", $ctx.EnvFile)
if ($useOllama) {
    $argsList += @("--profile", "llm")
    if ($hasGpu) { $argsList += @("-f", (Join-Path (Split-Path $ctx.ComposeFiles[0] -Parent) "docker-compose.gpu.yml")) }
}
$argsList += @("up", "-d")
if ($Rebuild) { $argsList += "--build" }

Write-Output "Starting Paventra [$($ctx.Mode)] stack ($($ctx.ProjectName), Ollama=$useOllama, GPU=$hasGpu, Rebuild=$Rebuild)..."
& $docker @argsList
if ($LASTEXITCODE -ne 0) { throw "docker compose up failed with exit code $LASTEXITCODE." }

Write-Output "Waiting for http://127.0.0.1:$port/api/ready ..."
$deadline = (Get-Date).AddSeconds($TimeoutSeconds)
$ready = $false
while ((Get-Date) -lt $deadline) {
    try {
        $r = Invoke-RestMethod "http://127.0.0.1:$port/api/ready" -TimeoutSec 5
        if ($r.status -eq "ready") { $ready = $true; break }
    } catch { }
    Start-Sleep -Seconds 3
}
if (-not $ready) {
    throw "API did not become ready within $TimeoutSeconds seconds. Check: docker logs $($ctx.ApiContainer) --tail 50"
}

Write-Output "Paventra [$($ctx.Mode)] is READY locally at http://127.0.0.1:$port (not exposed publicly)."
Write-Output "To check status:  powershell -ExecutionPolicy Bypass -File scripts\demo\Status-Paventra.ps1"
if ($ctx.Mode -eq "public") {
    Write-Output "To verify gate:   powershell -ExecutionPolicy Bypass -File scripts\demo\Invoke-LaunchGate.ps1 -Mode public"
}
