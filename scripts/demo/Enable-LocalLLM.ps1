<#
.SYNOPSIS
  Gives the AI Copilot a free, local language model (Ollama) so that document answers are written in sentences
  with citations instead of showing passages only. Live-data answers (counts, status) never use a model.
#>
param(
    [ValidateSet("local", "public")]
    [string]$Mode = "local",
    [string]$Model = "qwen2.5:3b-instruct",
    [string]$EnvFile = "",
    [switch]$Disable
)
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "_DemoMode.ps1")

$ctx = Resolve-PaventraMode -Mode $Mode -EnvFile $EnvFile
$targetEnv = $ctx.EnvFile
$docker = Get-DockerCliPath
if (-not $docker -or -not (Test-Path $docker)) { throw "Docker CLI not found. Start Docker Desktop first." }
if (-not (Test-Path $targetEnv)) { throw "Secrets file not found: $targetEnv. Run scripts\demo\New-DemoSecrets.ps1 -Mode $Mode first." }

function Set-EnvLine([string]$Name, [string]$Value) {
    $lines = Get-Content $targetEnv
    if ($lines -match "^$Name=") { $lines = $lines | ForEach-Object { if ($_ -match "^$Name=") { "$Name=$Value" } else { $_ } } }
    else { $lines += "$Name=$Value" }
    Set-Content -Path $targetEnv -Value $lines -Encoding ascii
}

$gpu = [bool](Get-Command nvidia-smi -ErrorAction SilentlyContinue)
$composeArgs = @("compose", "-p", $ctx.ProjectName)
foreach ($cf in $ctx.ComposeFiles) { $composeArgs += @("-f", $cf) }
if ($gpu -and -not $Disable) { $composeArgs += @("-f", (Join-Path (Split-Path $ctx.ComposeFiles[0] -Parent) "docker-compose.gpu.yml")) }
$composeArgs += @("--env-file", $targetEnv)

if ($Disable) {
    Set-EnvLine "LLM_PROVIDER" "none"
    & $docker @composeArgs --profile llm stop ollama
    & $docker @composeArgs up -d api
    Write-Output "Local model switched off for mode '$($ctx.Mode)': Copilot shows cited passages only."
    return
}

Set-EnvLine "LLM_PROVIDER" "openai_compatible"
Set-EnvLine "LLM_BASE_URL" "http://ollama:11434/v1"
Set-EnvLine "LLM_MODEL" $Model
Set-EnvLine "LLM_API_KEY" ""
Write-Output ("Starting local model server for '$($ctx.Mode)' ({0})..." -f $(if ($gpu) { "NVIDIA GPU found" } else { "no GPU found, CPU mode" }))
& $docker @composeArgs --profile llm up -d ollama
Write-Output "Ensuring model '$Model' is available in persistent volume..."
& $docker @composeArgs --profile llm exec -T ollama ollama pull $Model
if ($LASTEXITCODE -ne 0) { throw "The model download failed. Run this script again; the download resumes." }
& $docker @composeArgs --profile llm up -d api
Write-Output "Done for '$($ctx.Mode)'. Open Copilot: document answers use '$Model'."
