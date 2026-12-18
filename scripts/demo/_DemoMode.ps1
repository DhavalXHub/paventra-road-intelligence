# Shared Compose/mode resolver for scripts/demo/*.ps1 (Windows PowerShell 5.1 compatible).
function Resolve-PaventraMode {
    param(
        [ValidateSet("local", "public")]
        [string]$Mode = "local",
        [string]$EnvFile = ""
    )
    $repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
    $paventraHome = Join-Path $env:USERPROFILE ".paventra"

    if ($Mode -eq "public") {
        $resolvedEnv = if ($EnvFile) { $EnvFile } else { Join-Path $paventraHome "public-demo.env" }
        return [PSCustomObject]@{
            Mode            = "public"
            ProjectName     = "paventra_public"
            EnvFile         = $resolvedEnv
            ComposeFiles    = @(
                (Join-Path $repoRoot "docker-compose.demo.yml"),
                (Join-Path $repoRoot "docker-compose.public.yml")
            )
            ApiContainer    = "paventra_public-api-1"
            DbContainer     = "paventra_public-db-1"
            OllamaContainer = "paventra_public-ollama-1"
            RequiredVolumes = @("paventra_public_demo_pgdata", "paventra_public_demo_uploads", "paventra_final_demo_hfcache")
            OtherProject    = "paventra_final"
            OtherEnvFile    = Join-Path $paventraHome "demo.env"
            OtherFiles      = @((Join-Path $repoRoot "docker-compose.demo.yml"))
        }
    }

    $resolvedEnvLocal = if ($EnvFile) { $EnvFile } else { Join-Path $paventraHome "demo.env" }
    return [PSCustomObject]@{
        Mode            = "local"
        ProjectName     = "paventra_final"
        EnvFile         = $resolvedEnvLocal
        ComposeFiles    = @((Join-Path $repoRoot "docker-compose.demo.yml"))
        ApiContainer    = "paventra_final-api-1"
        DbContainer     = "paventra_final-db-1"
        OllamaContainer = "paventra_final-ollama-1"
        RequiredVolumes = @("paventra_final_demo_pgdata", "paventra_final_demo_uploads", "paventra_final_demo_hfcache")
        OtherProject    = "paventra_public"
        OtherEnvFile    = Join-Path $paventraHome "public-demo.env"
        OtherFiles      = @(
            (Join-Path $repoRoot "docker-compose.demo.yml"),
            (Join-Path $repoRoot "docker-compose.public.yml")
        )
    }
}

function Read-EnvMapSafe([string]$Path) {
    $map = @{}
    if (Test-Path $Path) {
        foreach ($line in Get-Content $Path) {
            if ($line -match '^\s*([A-Z0-9_]+)=(.*)$') {
                $map[$matches[1]] = $matches[2].Trim()
            }
        }
    }
    return $map
}

function Get-DockerCliPath {
    $cli = (Get-Command docker -ErrorAction SilentlyContinue).Source
    if (-not $cli) { $cli = Join-Path $env:LOCALAPPDATA "Programs\DockerDesktop\resources\bin\docker.exe" }
    return $cli
}
