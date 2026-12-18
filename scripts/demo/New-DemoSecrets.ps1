<#
.SYNOPSIS
  Creates secrets files for the local private stack (demo.env) or public synthetic demo stack (public-demo.env)
  OUTSIDE the repository. Never prints any generated passwords or keys.
.DESCRIPTION
  Writes %USERPROFILE%\.paventra\demo.env (-Mode local) or %USERPROFILE%\.paventra\public-demo.env (-Mode public).
  Refuses to overwrite an existing file so existing database volumes are never orphaned.
#>
param(
    [ValidateSet("local", "public")]
    [string]$Mode = "local",
    [string]$Path = ""
)

. (Join-Path $PSScriptRoot "_DemoMode.ps1")
$ctx = Resolve-PaventraMode -Mode $Mode -EnvFile $Path
$targetPath = $ctx.EnvFile

if (Test-Path $targetPath) { Write-Output "Already exists, left untouched: $targetPath"; return }
New-Item -ItemType Directory -Force (Split-Path $targetPath) | Out-Null

function New-Secret([int]$Bytes) {
    $b = New-Object byte[] $Bytes
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b)
    return ([System.BitConverter]::ToString($b) -replace '-', '').ToLower()
}

$lines = @(
    "# Paventra $Mode secrets. Keep this file private; never commit it or paste it in chat.",
    "SECRET_KEY=$(New-Secret 48)",
    "POSTGRES_PASSWORD=$(New-Secret 24)",
    "SEED_ADMIN_PASSWORD=$(New-Secret 12)",
    "SEED_COORDINATOR_PASSWORD=$(New-Secret 12)",
    "SEED_TEAM_PASSWORD=$(New-Secret 12)"
)
if ($Mode -eq "public") {
    $lines += "SEED_CITIZEN_PASSWORD=$(New-Secret 12)"
    $lines += "PAVENTRA_API_IMAGE=paventra-api:public"
    $lines += "INSTALL_YOLO=false"
    $lines += "MODEL_ENABLED=false"
    $lines += "PUBLIC_ORIGIN="
    $lines += "PRIVACY_CONTACT="
    $lines += "LLM_PROVIDER=openai_compatible"
    $lines += "LLM_BASE_URL=http://ollama:11434/v1"
    $lines += "LLM_MODEL=qwen2.5:3b-instruct"
    $lines += "LLM_API_KEY="
    $lines += "DATA_RETENTION_DAYS=365"
    $lines += "RETENTION_POLICY_APPROVED=true"
    $lines += "DEMO_DATA_APPROVED_FOR_PUBLIC=false"
    $lines += "LICENSE_DECISION_APPROVED=false"
    $lines += "DEMO_HOSTED_NOTICE=Public Demo Mode: Synthetic demo data only; automatic YOLOv8 (AGPL-3.0) detection is disabled and omitted here (available in the private/local edition). Hosted from a laptop; availability depends on host uptime."
} else {
    $lines += "PUBLIC_ORIGIN="
    $lines += "LLM_PROVIDER=none"
    $lines += "LLM_API_KEY="
    $lines += "DATA_RETENTION_DAYS=365"
    $lines += "RETENTION_POLICY_APPROVED=true"
}

Set-Content -Path $targetPath -Value $lines -Encoding ascii
icacls $targetPath /inheritance:r /grant:r "$($env:USERNAME):(R,W)" | Out-Null
Write-Output "Created $targetPath (values were not printed). Open it directly in Notepad if you need a demo account password."
