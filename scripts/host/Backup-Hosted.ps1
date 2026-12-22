<#
.SYNOPSIS
  Makes a consistent backup of the hosted database and uploaded photos while the server keeps running.
.DESCRIPTION
  * The SQLite database is copied with SQLite's online backup API (safe while the server is writing) and the copy is
    checked with PRAGMA integrity_check. A plain file copy of a live database can be corrupt.
  * Uploads (report photos, completion photos, inspection videos) are zipped next to it.
  * Backups go to %USERPROFILE%\.paventra\backups\scheduled\<timestamp>\ and only the newest -Keep ones are kept.
  * hosted.env (secrets) is NOT copied; keep it safe separately.
  Restore: stop the server (Stop-HostedDemo.ps1), copy paventra.db over %USERPROFILE%\.paventra\hosted\paventra.db,
  expand uploads.zip into the hosted\uploads folder, start the server again.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\host\Backup-Hosted.ps1 -Python D:\Paventra_env\venv\Scripts\python.exe
#>
param(
    [string]$Python = $(if ($env:PAVENTRA_PYTHON) { $env:PAVENTRA_PYTHON } else { "python" }),
    [string]$DataDir = (Join-Path $env:USERPROFILE ".paventra\hosted"),
    [string]$BackupRoot = (Join-Path $env:USERPROFILE ".paventra\backups\scheduled"),
    [int]$Keep = 14
)
$ErrorActionPreference = "Stop"
$db = Join-Path $DataDir "paventra.db"
if (-not (Test-Path $db)) { throw "No database at $db." }

$dest = Join-Path $BackupRoot (Get-Date -Format "yyyyMMdd-HHmmss")
New-Item -ItemType Directory -Force $dest | Out-Null
$copy = Join-Path $dest "paventra.db"

$out = & $Python (Join-Path $PSScriptRoot "sqlite_backup.py") $db $copy
if ($LASTEXITCODE -ne 0) { Remove-Item $dest -Recurse -Force; throw "Backup failed the integrity check ($out)." }

$uploads = Join-Path $DataDir "uploads"
$files = if (Test-Path $uploads) { @(Get-ChildItem $uploads -Recurse -File -ErrorAction SilentlyContinue) } else { @() }
if ($files.Count -gt 0) { Compress-Archive -Path (Join-Path $uploads "*") -DestinationPath (Join-Path $dest "uploads.zip") -CompressionLevel Fastest }

# keep only the newest $Keep backups
Get-ChildItem $BackupRoot -Directory | Sort-Object Name -Descending | Select-Object -Skip $Keep | Remove-Item -Recurse -Force

$mb = [math]::Round(((Get-ChildItem $dest -Recurse -File | Measure-Object Length -Sum).Sum) / 1MB, 2)
Write-Output "Backup OK: $dest ($mb MB, integrity: $out, uploads: $($files.Count) files)"
