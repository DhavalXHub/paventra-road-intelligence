<#
.SYNOPSIS
  Runs Paventra in production mode directly on this computer (no Docker), with real YOLO detection, a persistent
  SQLite database and the built frontend, ready to be exposed by a tunnel that forwards to 127.0.0.1:<Port>.
.DESCRIPTION
  * Data and secrets live OUTSIDE the repository, in -DataDir (default %USERPROFILE%\.paventra\hosted):
        hosted.env   secrets and settings (created on first run; never printed)
        paventra.db  the persistent shared database (synthetic demo data on first run, then real users' data)
        uploads\     uploaded photos        logs\   server logs        server.pid   process id of the server
  * First run: applies the Alembic migrations, creates the demo accounts and the synthetic PAV-DEMO reports, and
    ingests the Copilot documents if any are present. Later runs only apply pending migrations.
  * Needs a Python environment with backend/requirements.txt installed (including ultralytics, torch) and
    ml/weights/rdd2022_yolov8n.pt (python ml/weights/download_weights.py fetches it).
  * Needs frontend/dist (npm run build in frontend/). It is built automatically when missing and Node is available.
  * Paventra is AGPL-3.0 software; the source link shown in the app must keep working while this is public.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\host\Start-HostedDemo.ps1 -Python D:\path\to\python.exe
#>
param(
    [int]$Port = 8001,
    [string]$Python = $(if ($env:PAVENTRA_PYTHON) { $env:PAVENTRA_PYTHON } else { "python" }),
    [string]$DataDir = (Join-Path $env:USERPROFILE ".paventra\hosted"),
    [string]$PublicOrigin = "",
    [int]$TimeoutSeconds = 180
)
$ErrorActionPreference = "Stop"
$repo = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$backend = Join-Path $repo "backend"
$dist = Join-Path $repo "frontend\dist"

function Read-EnvFile([string]$Path) {
    $map = [ordered]@{}
    if (Test-Path $Path) {
        foreach ($line in Get-Content $Path) {
            if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$') { $map[$Matches[1]] = $Matches[2].Trim().Trim('"') }
        }
    }
    return $map
}
# Native tools write warnings to stderr; that must not abort the script (success is judged by the exit code).
function Invoke-Quiet([scriptblock]$Command) {
    $previous = $ErrorActionPreference; $ErrorActionPreference = "Continue"
    try { & $Command 2>&1 | Out-Null } finally { $ErrorActionPreference = $previous }
}
function New-Secret([int]$Length) { -join ((48..57) + (65..90) + (97..122) | Get-Random -Count $Length | ForEach-Object { [char]$_ }) }

New-Item -ItemType Directory -Force $DataDir, (Join-Path $DataDir "uploads"), (Join-Path $DataDir "logs") | Out-Null
$envPath = Join-Path $DataDir "hosted.env"
$pidPath = Join-Path $DataDir "server.pid"

if (Test-Path $pidPath) {
    $old = Get-Content $pidPath -ErrorAction SilentlyContinue
    if ($old -and (Get-Process -Id ([int]$old) -ErrorAction SilentlyContinue)) { throw "Paventra is already running (PID $old). Run Stop-HostedDemo.ps1 first." }
}
if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) {
    throw "Port $Port is already in use. Stop whatever listens there (for example the Docker public API container) or pass -Port."
}

# ---- first run: create hosted.env (secrets are generated or taken from an existing public-demo.env; never printed) ----
if (-not (Test-Path $envPath)) {
    $prev = Read-EnvFile (Join-Path $env:USERPROFILE ".paventra\public-demo.env")
    $lines = @("# Paventra hosted demo settings. Keep this file private; it is outside the repository on purpose.", "SECRET_KEY=$(New-Secret 64)")
    foreach ($k in "SEED_ADMIN_PASSWORD", "SEED_COORDINATOR_PASSWORD", "SEED_TEAM_PASSWORD", "SEED_CITIZEN_PASSWORD") {
        $v = if ($prev.Contains($k) -and $prev[$k].Length -ge 12) { $prev[$k] } else { New-Secret 18 }
        $lines += "$k=$v"
    }
    foreach ($k in "PUBLIC_ORIGIN", "PRIVACY_CONTACT", "DATA_RETENTION_DAYS", "RETENTION_POLICY_APPROVED",
                   "GOOGLE_OAUTH_ENABLED", "GOOGLE_CLIENT_ID", "LLM_PROVIDER", "LLM_MODEL", "LLM_API_KEY", "LLM_BASE_URL") {
        if ($prev.Contains($k)) {
            $v = $prev[$k]
            if ($k -eq "LLM_BASE_URL") { $v = $v -replace '://ollama:', '://127.0.0.1:' }   # the Docker service name -> this computer
            $lines += "$k=$v"
        }
    }
    Set-Content -Path $envPath -Value $lines -Encoding ascii
    Write-Output "Created $envPath (secrets not shown)."
}
$cfg = Read-EnvFile $envPath

# ---- process environment for the server and its helper commands ----
$origin = if ($PublicOrigin) { $PublicOrigin } elseif ($cfg.Contains("PUBLIC_ORIGIN")) { $cfg["PUBLIC_ORIGIN"] } else { "https://paventra-demo.example.com" }
$settings = [ordered]@{
    ENVIRONMENT = "production"; DATABASE_URL = "sqlite+aiosqlite:///" + (Join-Path $DataDir "paventra.db").Replace('\', '/')
    UPLOAD_DIR = (Join-Path $DataDir "uploads"); FRONTEND_DIST_DIR = $dist; CORS_ORIGINS = $origin
    MODEL_ENABLED = "true"; MODEL_CONFIDENCE_THRESHOLD = "0.35"; HOTSPOT_ANALYSIS_ENABLED = "true"; AI_COPILOT_ENABLED = "true"
    BEHIND_TRUSTED_PROXY = "true"; TRUSTED_PROXY_HOPS = "1"; PUBLIC_UPLOADS_ENABLED = "false"; ENABLE_API_DOCS = "false"
    LLM_PROVIDER = "none"
    DEMO_HOSTED_NOTICE = "Public demo hosted from a laptop: it may be offline at times. It starts with synthetic reports only. Photos you upload are analysed by a YOLOv8 road-damage model (AGPL-3.0; the source code is linked at the bottom of every page) and stored on that laptop, so do not upload photos showing people, faces, number plates or private property."
    PYTHONDONTWRITEBYTECODE = "1"
}
foreach ($k in $settings.Keys) { Set-Item -Path "Env:$k" -Value $settings[$k] }
foreach ($k in $cfg.Keys) { Set-Item -Path "Env:$k" -Value $cfg[$k] }          # hosted.env wins over the defaults above
if ($cfg.Contains("PUBLIC_ORIGIN") -and -not $PublicOrigin) { $env:CORS_ORIGINS = $cfg["PUBLIC_ORIGIN"] }

# ---- frontend build (served by the backend) ----
if (-not (Test-Path (Join-Path $dist "index.html"))) {
    if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { throw "frontend/dist is missing and npm is not installed. Run 'npm ci; npm run build' in frontend/." }
    Write-Output "Building the frontend..."
    Push-Location (Join-Path $repo "frontend")
    try { cmd /c "npm run build 2>&1" | Out-Null } finally { Pop-Location }
    if (-not (Test-Path (Join-Path $dist "index.html"))) { throw "Frontend build failed." }
}

# ---- database: migrate, and on the very first run seed the demo accounts and synthetic reports ----
$firstRun = -not (Test-Path (Join-Path $DataDir "paventra.db"))
Push-Location $backend
try {
    Invoke-Quiet { & $Python -m alembic upgrade head }
    if ($LASTEXITCODE -ne 0) { throw "Database migration failed (run 'python -m alembic upgrade head' in backend/ to see why)." }
    if ($firstRun) {
        Write-Output "First run: creating demo accounts and synthetic demo reports..."
        Invoke-Quiet { & $Python -m app.seed }
        if ($LASTEXITCODE -ne 0) { throw "app.seed failed." }
        Invoke-Quiet { & $Python -m app.seed_public_demo }
        if ($LASTEXITCODE -ne 0) { throw "app.seed_public_demo failed." }
        $corpus = Get-ChildItem (Join-Path $repo "knowledge\corpus") -Filter *.pdf -ErrorAction SilentlyContinue
        if ($corpus) { Invoke-Quiet { & $Python -m app.services.copilot.cli ingest } }
    }
    $log = Join-Path $DataDir "logs\server.log"
    $proc = Start-Process -FilePath $Python -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "$Port" `
        -WorkingDirectory $backend -RedirectStandardOutput $log -RedirectStandardError (Join-Path $DataDir "logs\server.err.log") -PassThru -WindowStyle Hidden
} finally { Pop-Location }
Set-Content -Path $pidPath -Value $proc.Id -Encoding ascii

$ready = $null
for ($i = 0; $i -lt ($TimeoutSeconds / 2); $i++) {
    Start-Sleep 2
    try { $ready = Invoke-RestMethod "http://127.0.0.1:$Port/api/ready" -TimeoutSec 3; if ($ready.status -eq "ready") { break } } catch { }
}
if (-not $ready -or $ready.status -ne "ready") { throw "Server did not become ready within $TimeoutSeconds s. See $DataDir\logs\server.err.log" }
Write-Output "Paventra is READY on http://127.0.0.1:$Port (PID $($proc.Id)); model_enabled=$($ready.model_enabled) model_available=$($ready.model_available)"
Write-Output "Data: $DataDir   Stop with: scripts\host\Stop-HostedDemo.ps1"
