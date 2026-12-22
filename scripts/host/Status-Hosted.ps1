<#
.SYNOPSIS
  One-screen health check of the Docker-free hosting: server, public address, Google sign-in, backups, disk.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\host\Status-Hosted.ps1
#>
param([int]$Port = 8001)
$home_ = Join-Path $env:USERPROFILE ".paventra"
function Line($ok, $name, $detail) { "{0,-6} {1,-18} {2}" -f $(if ($ok) { "OK" } else { "FIX" }), $name, $detail }

try { $r = Invoke-RestMethod "http://127.0.0.1:$Port/api/ready" -TimeoutSec 5
      Line ($r.status -eq "ready") "Server" "http://localhost:$Port  db=$($r.database) schema_up_to_date=$($r.schema.up_to_date) model=$($r.model_available)" }
catch { Line $false "Server" "not running. Start it with Start-HostedDemo.ps1" }

$urlPath = Join-Path $home_ "tunnel.url"
if (Test-Path $urlPath) {
    $url = (Get-Content $urlPath).Trim(); $hostName = ([uri]$url).Host
    $known = $false; try { $known = [bool](Resolve-DnsName $hostName -Server 1.1.1.1 -Type A -DnsOnly -ErrorAction Stop) } catch { }
    if ($known) { Clear-DnsClientCache }
    try { $h = Invoke-RestMethod "$url/api/ready" -TimeoutSec 15; Line ($h.status -eq "ready") "Public address" "$url" }
    catch { Line $false "Public address" "$url  not reachable yet ($(if ($known) { 'published, retry in a minute' } else { 'Cloudflare has not published it yet; can take 20+ min' }))" }
    try { $c = Invoke-RestMethod "http://127.0.0.1:$Port/api/v1/auth/config" -TimeoutSec 5
          Line $true "Google sign-in" "$(if ($c.google_enabled) { 'ON' } else { 'OFF' }); this address must be listed under Authorized JavaScript origins: $url" } catch { }
} else { Line $false "Public address" "no tunnel running. Start it with Start-Tunnel.ps1" }

$bk = Get-ChildItem (Join-Path $home_ "backups\scheduled") -Directory -ErrorAction SilentlyContinue | Sort-Object Name | Select-Object -Last 1
if ($bk) { $age = [int]((Get-Date) - $bk.LastWriteTime).TotalHours; Line ($age -lt 36) "Last backup" "$($bk.Name) ($age h ago)" } else { Line $false "Last backup" "none. Run Backup-Hosted.ps1" }
$task = Get-ScheduledTask -TaskName "Paventra daily backup" -ErrorAction SilentlyContinue
Line ([bool]$task) "Daily backup task" $(if ($task) { "scheduled" } else { "not scheduled (command in docs/FREE_DEPLOYMENT.md)" })
foreach ($d in "C", "D") { $f = (Get-PSDrive $d -ErrorAction SilentlyContinue).Free; if ($f) { Line ($f -gt 5GB) "Disk $d`:" ("{0:N1} GB free" -f ($f / 1GB)) } }
