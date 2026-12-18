<#
.SYNOPSIS
  Automated pre-launch safety gate for exposing Paventra via a free HTTPS tunnel.
.DESCRIPTION
  Enforces strict isolation: public tunnels may ONLY target '-Mode public' backed by
  isolated synthetic demo volumes (paventra_public_demo_*), NEVER local/private volumes.
  Runs all required health, migration, YOLO, frontend/API, volume, security, privacy,
  synthetic-data, licensing, and tunnel checks. Exits non-zero if any critical check fails.
#>
param(
    [ValidateSet("public", "local")]
    [string]$Mode = "public",
    [string]$EnvFile = "",
    [ValidateSet("cloudflare_quick", "tailscale_funnel")]
    [string]$Tunnel = "cloudflare_quick",
    [switch]$ConfirmPublicLaunch,
    [switch]$Foreground
)
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "_DemoMode.ps1")

$ctx = Resolve-PaventraMode -Mode $Mode -EnvFile $EnvFile
$results = New-Object System.Collections.Generic.List[object]
$script:criticalFailed = $false

function Record-Check([string]$Name, [bool]$Passed, [string]$Detail, [bool]$Critical = $true) {
    $status = if ($Passed) { "PASS" } elseif ($Critical) { "FAIL" } else { "WARN" }
    $results.Add([PSCustomObject]@{ Check = $Name; Status = $status; Critical = $Critical; Detail = $Detail })
    if (-not $Passed -and $Critical) { $script:criticalFailed = $true }
}

$envMap = Read-EnvMapSafe $ctx.EnvFile
$port = if ($envMap["PAVENTRA_PORT"]) { $envMap["PAVENTRA_PORT"] } else { "8001" }
$base = "http://127.0.0.1:$port"

# 1. Docker daemon health
$dockerOk = $false
try { docker info 2>&1 | Out-Null; $dockerOk = ($LASTEXITCODE -eq 0) } catch { $dockerOk = $false }
Record-Check "1. Docker health" $dockerOk $(if ($dockerOk) { "Docker daemon reachable" } else { "Docker daemon unavailable" })

# 2. Required containers & private port bindings
$apiUp = [bool](docker ps --filter "name=$($ctx.ApiContainer)" --filter "status=running" -q 2>$null)
$dbUp = [bool](docker ps --filter "name=$($ctx.DbContainer)" --filter "status=running" -q 2>$null)
$ollamaUp = [bool](docker ps --filter "name=$($ctx.OllamaContainer)" --filter "status=running" -q 2>$null)
Record-Check "2. Required containers" ($apiUp -and $dbUp) "$($ctx.ApiContainer)=$apiUp, $($ctx.DbContainer)=$dbUp, $($ctx.OllamaContainer)=$ollamaUp"

$apiPorts = (docker port $ctx.ApiContainer 2>$null) -join "; "
$dbPorts = (docker port $ctx.DbContainer 2>$null) -join "; "
$ollamaPorts = if ($ollamaUp) { (docker port $ctx.OllamaContainer 2>$null) -join "; " } else { "" }
$portsSafe = $apiUp -and ($apiPorts -match "127\.0\.0\.1:$port") -and (-not $dbPorts) -and (-not $ollamaPorts)
Record-Check "2b. Only localhost API exposed" $portsSafe "api=[$apiPorts] db=[$dbPorts] ollama=[$ollamaPorts]"

# 3-5. Database, Alembic migration status, YOLO readiness
$ready = $null
try { $ready = Invoke-RestMethod "$base/api/ready" -TimeoutSec 8 } catch { $ready = $null }
$dbOk = $dbUp -and ($null -ne $ready) -and ($ready.database -eq "connected")
Record-Check "3. Database health" $dbOk $(if ($dbOk) { "connected ($($ctx.DbContainer))" } else { "/api/ready database check failed" })

$migOk = ($null -ne $ready) -and ($ready.schema.up_to_date -eq $true)
Record-Check "4. Alembic migrations" $migOk $(if ($null -ne $ready) { "current=$($ready.schema.current), head=$($ready.schema.head)" } else { "unavailable" })

$yoloOk = $false
if ($null -ne $ready) {
    if ($ctx.Mode -eq "public") {
        $yoloOk = ($ready.model_enabled -eq $false) -and ($ready.model_available -eq $false)
    } else {
        $yoloOk = ($ready.model_enabled -eq $true) -and ($ready.model_available -eq $true)
    }
}
Record-Check "5. YOLO readiness ($($ctx.Mode))" $yoloOk $(if ($null -ne $ready) { "enabled=$($ready.model_enabled), available=$($ready.model_available)" } else { "unavailable" })

# 6. Frontend & API
$frontOk = $false
$secHeadersOk = $false
try {
    $resp = Invoke-WebRequest "$base/" -UseBasicParsing -TimeoutSec 8
    $frontOk = ($resp.StatusCode -eq 200) -and ($resp.Content -match "Paventra")
    $nosniff = $resp.Headers["X-Content-Type-Options"] -eq "nosniff"
    $xfo = $resp.Headers["X-Frame-Options"] -eq "DENY"
    $csp = [bool]$resp.Headers["Content-Security-Policy"]
    $secHeadersOk = $nosniff -and $xfo -and $csp
} catch {
    $frontOk = $false
    $secHeadersOk = $false
}
Record-Check "6. Frontend & API reachable" $frontOk $(if ($frontOk) { "GET / returned 200 SPA shell" } else { "GET / failed" })

# 7. Persistent volumes for target mode
$vols = (docker volume ls --format "{{.Name}}" 2>$null) -split "`n"
$missingVols = $ctx.RequiredVolumes | Where-Object { $vols -notcontains $_ }
Record-Check "7. Persistent storage volumes" ($missingVols.Count -eq 0) $(if ($missingVols.Count -eq 0) { ($ctx.RequiredVolumes -join ", ") } else { "Missing: $($missingVols -join ', ')" })

# 8. Security checks (never print secret values!)
$secretLen = if ($envMap.ContainsKey("SECRET_KEY")) { $envMap["SECRET_KEY"].Length } else { 0 }
$docsStatus = 0
$uploadsStatus = 0
try { $null = Invoke-WebRequest "$base/api/docs" -UseBasicParsing -TimeoutSec 5; $docsStatus = 200 } catch { if ($_.Exception.Response) { $docsStatus = [int]$_.Exception.Response.StatusCode } }
try { $null = Invoke-WebRequest "$base/uploads/" -UseBasicParsing -TimeoutSec 5; $uploadsStatus = 200 } catch { if ($_.Exception.Response) { $uploadsStatus = [int]$_.Exception.Response.StatusCode } }
$secOk = ($secretLen -ge 32) -and $secHeadersOk -and ($docsStatus -eq 404) -and ($uploadsStatus -eq 404)
Record-Check "8. Security config & headers" $secOk "secret_len_ok=$($secretLen -ge 32), headers=$secHeadersOk, /api/docs=$docsStatus, /uploads/=$uploadsStatus"

# 9. Privacy, Licensing approval configuration, and Synthetic Data Isolation
$policy = $null
try { $policy = Invoke-RestMethod "$base/api/v1/privacy/policy" -TimeoutSec 5 } catch { $policy = $null }
$privTechOk = ($null -ne $policy) -and ($policy.photos_publicly_accessible -eq $false) -and ($policy.public_tracking_exposes_exact_gps -eq $false) -and ($policy.llm_receives_submitter_pii -eq $false) -and ($policy.auto_deletion_enabled -eq $false)
Record-Check "9a. Technical privacy controls" $privTechOk $(if ($null -ne $policy) { "private_photos=$(-not $policy.photos_publicly_accessible), no_public_gps=$(-not $policy.public_tracking_exposes_exact_gps), no_llm_pii=$(-not $policy.llm_receives_submitter_pii), auto_del=$($policy.auto_deletion_enabled)" } else { "/api/v1/privacy/policy unavailable" })

$licApproved = ($envMap["LICENSE_DECISION_APPROVED"] -eq "true")
$retApproved = ($envMap["RETENTION_POLICY_APPROVED"] -eq "true") -and ($null -ne $policy) -and ($policy.retention_policy_approved -eq $true)
$dataApproved = ($envMap["DEMO_DATA_APPROVED_FOR_PUBLIC"] -eq "true")
Record-Check "9b. Owner approvals (license/retention/data)" ($licApproved -and $retApproved -and $dataApproved) "LICENSE_DECISION_APPROVED=$licApproved, RETENTION_POLICY_APPROVED=$retApproved, DEMO_DATA_APPROVED_FOR_PUBLIC=$dataApproved"

$synthOk = $false
$synthDetail = "Refusing public gate on -Mode local (must run -Mode public with synthetic volumes)"
if ($ctx.Mode -eq "public" -and $dbUp) {
    $q = "SELECT COUNT(*) FILTER (WHERE email NOT LIKE '%.local') || ',' || (SELECT COUNT(*) FROM reports WHERE public_ref NOT LIKE 'PAV-DEMO%') || ',' || (SELECT COUNT(*) FROM reports) FROM users;"
    $countsRaw = (& docker exec $ctx.DbContainer psql -U paventra -d paventra -t -A -c $q 2>$null)
    if ($LASTEXITCODE -eq 0 -and ($countsRaw -match '^(\d+),(\d+),(\d+)$')) {
        $nonLocal = [int]$matches[1]
        $nonDemoRep = [int]$matches[2]
        $totalRep = [int]$matches[3]
        $synthOk = ($nonLocal -eq 0) -and ($nonDemoRep -eq 0) -and ($totalRep -ge 1)
        $synthDetail = "mode=public, non_local_emails=$nonLocal, non_demo_reports=$nonDemoRep, demo_reports=$totalRep"
    } else {
        $synthDetail = "Unable to audit $($ctx.DbContainer) synthetic tables"
    }
}
Record-Check "9c. Synthetic public data isolation" $synthOk $synthDetail

$noAgplOk = $false
$noAgplDetail = "Skipped outside -Mode public"
if ($ctx.Mode -eq "public" -and $apiUp) {
    $specOut = (& docker exec $ctx.ApiContainer python -c "import importlib.util, pathlib; pt=[str(p) for p in pathlib.Path('/app').rglob('*.pt')]; u=bool(importlib.util.find_spec('ultralytics') or importlib.util.find_spec('ultralytics_thop')); print(f'ultra={u}|pt={len(pt)}')" 2>$null)
    if ($LASTEXITCODE -eq 0 -and $specOut -match '^ultra=False\|pt=0$') {
        $noAgplOk = $true
        $noAgplDetail = "ultralytics=False, pt_weights=0 inside $($ctx.ApiContainer)"
    } else {
        $noAgplDetail = "Unexpected AGPL check output: $specOut"
    }
}
Record-Check "9d. Zero AGPL YOLO in public runtime" $noAgplOk $noAgplDetail

# 10. Tunnel binary availability
$tunnelCmd = if ($Tunnel -eq "cloudflare_quick") { "cloudflared" } else { "tailscale" }
$tunnelBin = (Get-Command $tunnelCmd -ErrorAction SilentlyContinue).Source
if (-not $tunnelBin -and $Tunnel -eq "cloudflare_quick") {
    $localCf = Join-Path $env:USERPROFILE ".paventra\bin\cloudflared.exe"
    if (Test-Path $localCf) { $tunnelBin = $localCf }
}
Record-Check "10. Tunnel configured ($Tunnel)" ([bool]$tunnelBin) $(if ($tunnelBin) { $tunnelBin } else { "$tunnelCmd not installed" })

# 11. Pre-launch report
Write-Output "`n================ PAVENTRA PRE-LAUNCH GATE REPORT ($($ctx.Mode.ToUpper())) ================"
$results | Format-Table -AutoSize
Write-Output "==============================================================================="

if ($script:criticalFailed) {
    Write-Output "GATE RESULT: BLOCKED. One or more critical checks failed. No public tunnel was started."
    exit 1
}

Write-Output "GATE RESULT: ALL CHECKS PASSED."
if (-not $ConfirmPublicLaunch) {
    Write-Output "No tunnel started (dry run). To launch after owner approval, re-run with -ConfirmPublicLaunch."
    exit 0
}

# 12. Explicit interactive confirmation before exposing anything publicly
$typed = Read-Host "Type 'YES LAUNCH PUBLIC' to start $Tunnel pointing to $base"
if ($typed -ne "YES LAUNCH PUBLIC") {
    Write-Output "Aborted by operator. No public tunnel was started."
    exit 2
}

$logDir = Join-Path $env:USERPROFILE ".paventra"
New-Item -ItemType Directory -Force $logDir | Out-Null
$pidFile = Join-Path $logDir "tunnel.pid"
$urlFile = Join-Path $logDir "tunnel.url"
$outLog = Join-Path $logDir "tunnel.out.log"
$errLog = Join-Path $logDir "tunnel.err.log"

if ($Tunnel -eq "cloudflare_quick") {
    Remove-Item $outLog,$errLog,$urlFile -Force -ErrorAction SilentlyContinue
    $proc = Start-Process -FilePath $tunnelBin -ArgumentList @("tunnel", "--no-autoupdate", "--url", $base) -PassThru -RedirectStandardOutput $outLog -RedirectStandardError $errLog -WindowStyle Hidden
    Set-Content -Path $pidFile -Value $proc.Id -Encoding ascii
    Write-Output "Started Cloudflare Quick Tunnel (PID $($proc.Id)). Checking logs for trycloudflare.com URL..."
    $issuedUrl = $null
    for ($i = 0; $i -lt 15; $i++) {
        Start-Sleep -Seconds 1
        $content = (Get-Content $outLog,$errLog -ErrorAction SilentlyContinue) -join "`n"
        if ($content -match 'https://[a-z0-9-]+\.trycloudflare\.com') {
            $issuedUrl = $matches[0]
            break
        }
    }
    if ($issuedUrl) {
        Set-Content -Path $urlFile -Value $issuedUrl -Encoding ascii
        Write-Output "Public URL: $issuedUrl"
        Write-Output "Set PUBLIC_ORIGIN=$issuedUrl in $($ctx.EnvFile) and run Start-Paventra.ps1 -Mode public for exact CORS matching."
    } else {
        Write-Output "Tunnel started (PID $($proc.Id)); inspect $errLog for the generated URL."
    }
    if ($Foreground) {
        Wait-Process -Id $proc.Id
    }
} else {
    Write-Output "Starting Tailscale Funnel on port 443 -> $base (requires prior Tailscale login & HTTPS enabled)..."
    & $tunnelBin funnel --bg $port
    if ($LASTEXITCODE -ne 0) { throw "Tailscale Funnel failed. Verify Tailscale login and Funnel permissions." }
}
