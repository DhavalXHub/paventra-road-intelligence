# Free (₹0) deployment of Paventra

**Status:** both local private mode (`-Mode local`, `http://127.0.0.1:8001` with YOLOv8) and the isolated non-AGPL synthetic public demo (`-Mode public`, `MODEL_ENABLED=false`) are built, hardened, and verified locally and over a live Cloudflare Quick Tunnel HTTPS URL (`https://*.trycloudflare.com`).
`cloudflared` (`2026.12.1`) is verified at `%USERPROFILE%\.paventra\bin\cloudflared.exe`. Public exposure runs **only** through `Invoke-LaunchGate.ps1 -Mode public ... -ConfirmPublicLaunch` and shuts down cleanly via `Stop-Paventra.ps1`.

## 0. Docker-free route (current, works without Docker Desktop installed)

`scripts\host\Start-HostedDemo.ps1` runs the API with the real YOLOv8 model, a persistent SQLite database and the
built frontend straight on Windows (`http://127.0.0.1:8001`), and `scripts\host\Start-Tunnel.ps1` publishes it on a
free `https://*.trycloudflare.com` address, writes that address to `PUBLIC_ORIGIN` and restarts the server so CORS
matches. `Stop-Tunnel.ps1` and `Stop-HostedDemo.ps1` undo both. Install the Python packages with
`pip install -r backend/requirements.txt -c backend/constraints.txt` (CPU PyTorch from
`https://download.pytorch.org/whl/cpu`). Google sign-in needs the printed address added under *Authorized JavaScript
origins* each time the tunnel address changes ([`GOOGLE_SIGNIN_SETUP.md`](GOOGLE_SIGNIN_SETUP.md)); until then the
button is off (`Set-GoogleSignIn.ps1 -State on|off`). The Docker sections below describe the older, optional route.

**Is everything running?** `scripts\host\Status-Hosted.ps1` shows the server, the public address, Google sign-in,
the last backup and free disk space on one screen, and marks anything that needs fixing.

**A new public address can take a long time to appear.** Cloudflare publishes a fresh quick-tunnel name after a delay
that ranged from seconds to about 20 minutes. Until then the address answers "could not be resolved" even though the
tunnel is connected, and Windows caches that answer. `Start-Tunnel.ps1` therefore waits up to 15 minutes, asks a
public resolver directly, and clears the local cache once the name exists. Do not keep restarting the tunnel while
you wait: every restart creates a new name that has to be published again. The site works at
`http://localhost:8001` the whole time.

**Backups.** `scripts\host\Backup-Hosted.ps1` copies the live database with SQLite's online backup API, checks the
copy and zips the uploads into `%USERPROFILE%\.paventra\backups\scheduled\<time>\`, keeping the newest 14. Run it
yourself, or schedule it once with
`schtasks /Create /TN "Paventra daily backup" /SC DAILY /ST 03:00 /TR "powershell -NoProfile -ExecutionPolicy Bypass -File D:\Paventra_Final\scripts\host\Backup-Hosted.ps1 -Python D:\Paventra_env\venv\Scripts\python.exe"`.
The laptop must be awake at that time; the site itself is offline whenever the laptop sleeps.

## 1. Architecture decision (total budget: ₹0)

| Candidate | Cost / card | Stability & limits | Suitability for full Paventra |
|---|---|---|---|
| Hugging Face Docker Spaces | Paid (requires paid plan) | N/A | **Excluded** (paid) |
| Render Free | ₹0 (card policy varies) | 512 MB RAM, 0.1 CPU, sleeps after 15 min, ephemeral disk | Too tight (`api` peaks 450–638 MiB with YOLO + Copilot) |
| Fly.io / Cloud Run / Oracle Cloud / Koyeb | Requires payment card or no free allowance | N/A | **Excluded** (no-card rule) |
| Vercel Hobby | ₹0 | Static frontend only; non-commercial only | Cannot run FastAPI/PyTorch/PostgreSQL |
| **Laptop-hosted Docker + free HTTPS tunnel** | **₹0, no card** | Online only while laptop & internet are on | **Chosen.** Full YOLO, fuzzy engine, PostgreSQL, uploads, Copilot |

Measured container memory on this machine (running together, after live YOLO inference + real embeddings + Ollama):
- `paventra_final-api-1`: **~450 MiB** RAM (CPU PyTorch + YOLOv8n + `all-MiniLM-L6-v2` embeddings)
- `paventra_final-ollama-1`: **~925 MiB** RAM + **~2.2 GB** GPU VRAM (`qwen2.5:3b-instruct` 100% GPU)
- `paventra_final-db-1`: **~29 MiB** RAM (PostgreSQL 16)

## 2. Free HTTPS tunnel comparison

| Tunnel | Cost / card | URL stability | Account | Limits & notes |
|---|---|---|---|---|
| **Cloudflare Quick Tunnel** (`cloudflared tunnel --url http://127.0.0.1:8001`) | ₹0, **no card** | Random `*.trycloudflare.com`, changes every restart | **None** | No uptime guarantee; meant for temporary demos/testing; high edge bandwidth; **best immediate zero-account demo option** |
| **Cloudflare Named Tunnel** | ₹0 tunnel, requires a domain on Cloudflare | Stable custom subdomain | Cloudflare account + domain (domain usually costs money unless you already own one) | Best if you already own a domain |
| **Tailscale Funnel** | ₹0 Personal plan (non-commercial) | Stable `*.ts.net` | Tailscale account (no card) | Labelled beta; non-configurable unpublished bandwidth limits ("funnel, not a hose"); ports 443/8443/10000; **best if you want a stable free URL without owning a domain** |
| **ngrok Free** | ₹0 | 1 static domain | Account required | Small monthly bandwidth cap (~1 GB/month); card requirement varies by region/policy |

> **Why does the Quick Tunnel URL change cleanly every restart?**
> A Cloudflare Quick Tunnel costs ₹0 and requires **no Cloudflare account, no payment card, and no purchased custom domain**. Because you have not registered a custom DNS zone with Cloudflare, `cloudflared` requests an ephemeral one-time subdomain from `api.trycloudflare.com` (for example `https://word-word-word-word.trycloudflare.com`) on Cloudflare's shared `trycloudflare.com` domain. When you stop the tunnel, that temporary DNS route is removed, and starting it again generates a new random subdomain. Keeping this setup keeps total deployment cost at ₹0; a permanent URL only makes sense later if you already own a custom domain or choose Tailscale Funnel (`*.ts.net`).
>
> **Important disclosure:** Any laptop-hosted tunnel deployment goes offline whenever the laptop sleeps, shuts down,
> or loses internet connectivity. Paventra discloses this notice via `DEMO_HOSTED_NOTICE` on `/privacy`.

## 3. Safe operations (start, stop, status, launch gate)

All scripts live in `scripts/demo/`, never print secrets, and **never** pass `-v` or delete Docker volumes.

Two isolated modes keep existing real/local data completely separate from public synthetic demo data:
- **`-Mode local` (default):** Uses `demo.env` + `paventra_final_demo_pgdata` / `paventra_final_demo_uploads`. Launch Gate Check `9c` blocks public tunnels against local mode.
- **`-Mode public`:** Uses `public-demo.env` + `docker-compose.public.yml` + dedicated synthetic volumes (`paventra_public_demo_pgdata`, `paventra_public_demo_uploads`), while reusing the cached HF and Ollama volumes.

```powershell
cd D:\Paventra_Final

# Start the local private stack OR the isolated synthetic public demo stack (NEVER opens a tunnel)
powershell -ExecutionPolicy Bypass -File scripts\demo\Start-Paventra.ps1 -Mode local
powershell -ExecutionPolicy Bypass -File scripts\demo\Start-Paventra.ps1 -Mode public

# Seed strictly synthetic public demo data (refuses non-.local accounts) + ingest Copilot docs
docker exec paventra_public-api-1 python -m app.seed_public_demo
docker exec paventra_public-api-1 python -m app.services.copilot.cli ingest

# Check active mode, containers, volumes, readiness, privacy config, Ollama, and tunnel status
powershell -ExecutionPolicy Bypass -File scripts\demo\Status-Paventra.ps1

# Run the pre-launch safety gate (dry run — enforces synthetic isolation & aborts on any failure)
powershell -ExecutionPolicy Bypass -File scripts\demo\Invoke-LaunchGate.ps1 -Mode public

# ONLY AFTER owner approves licensing in %USERPROFILE%\.paventra\public-demo.env:
powershell -ExecutionPolicy Bypass -File scripts\demo\Invoke-LaunchGate.ps1 -Mode public -Tunnel cloudflare_quick -ConfirmPublicLaunch
# (You must also type 'YES LAUNCH PUBLIC' interactively.)

# Stop the public tunnel while keeping local data & containers running:
powershell -ExecutionPolicy Bypass -File scripts\demo\Stop-Paventra.ps1

# Stop tunnel AND containers safely (all PostgreSQL, upload, HF, and Ollama volumes preserved):
powershell -ExecutionPolicy Bypass -File scripts\demo\Stop-Paventra.ps1 -IncludeContainers
```

## 4. Security & privacy defaults in `docker-compose.demo.yml`

- Only `127.0.0.1:8001->8000/tcp` is bound on the host. PostgreSQL (`5432`) and Ollama (`11434`) have **no** host ports.
- `PUBLIC_UPLOADS_ENABLED=false`: unauthenticated `/uploads/` returns `404`; photos require an authorized session or
  a short-lived HMAC-signed `/api/v1/media/{folder}/{filename}?exp=...&sig=...` link (`MEDIA_URL_TTL_SECONDS=3600`).
- `ENABLE_API_DOCS=false`: `/api/docs`, `/api/redoc`, and `/openapi.json` return `404`.
- Security headers enabled: `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`,
  `Cross-Origin-Opener-Policy`, `Content-Security-Policy`, and `Strict-Transport-Security` (when served over HTTPS).
- Public `/api/v1/reports/track/{ref}` omits exact `latitude`, `longitude`, and `submitter_email`.
- `DATA_RETENTION_DAYS=365`, `RETENTION_POLICY_APPROVED=true` (approved by owner; **automatic deletion disabled**).

## 5. Owner approval status before first public launch

In `%USERPROFILE%\.paventra\public-demo.env`:
1. **`RETENTION_POLICY_APPROVED=true`** (`DATA_RETENTION_DAYS=365`, auto-deletion disabled, `PRIVACY_CONTACT` confirmed by owner) — **Approved**.
2. **`DEMO_DATA_APPROVED_FOR_PUBLIC=true`** — **Isolated synthetic data (`-Mode public`)**: uses only `@paventra.local` accounts, fictional sector locations, and generated `ml/dataset/synthetic_samples/` images (real data preserved separately + backed up to `%USERPROFILE%\.paventra\backups\real-data-2026-12-17\`).
3. **Option A1 non-AGPL container verified:** `paventra-api:public` (`INSTALL_YOLO=false`, `MODEL_ENABLED=false`, verified `0` `ultralytics` packages and `0` `.pt` weights via Check `9d`; verbatim notices served at `/THIRD_PARTY_NOTICES.txt`).
4. Tunnel binary: `cloudflared` `2026.12.1` is verified at `%USERPROFILE%\.paventra\bin\cloudflared.exe`.
5. Set `PUBLIC_ORIGIN=https://<your-tunnel-url>` in `public-demo.env` once issued and run `Start-Paventra.ps1 -Mode public` for exact CORS matching.

## 5b. Verified tests & recovery (2026-12-17)

- **Backend inside `paventra-api:public` (no `ultralytics`/weights) against disposable PostgreSQL 16:** **395 passed, 2 `xfail`, 0 failed** (`4` local-only `ml/`/`Dockerfile` hygiene tests ignored on the stripped public image and separately verified **45 passed, 0 failed** inside `paventra-api:local` -> **440 passed, 2 `xfail`, 0 failed** combined).
- **Playwright E2E against `paventra-api:public` (`MODEL_ENABLED=false`, Hotspots + Copilot ON, PostgreSQL 16):** **76 passed, 2 skipped** (expected feature-off checks), **0 failed** (verified YOLO-disabled manual severity override -> Mamdani fuzzy prioritization, auth/RBAC, privacy/notices, signed media, team completion, admin deletion, BDA tabs, accessibility).
- **Stop & restart recovery (local + external HTTPS):** Verified container stop/restart (`Stop-Paventra.ps1 -IncludeContainers` → `Start-Paventra.ps1`, and `docker stop paventra_public-api-1 paventra_public-db-1` → `Start-Paventra.ps1 -Mode public`) while confirming PostgreSQL rows, Copilot knowledge base (`1` doc / `73` chunks), and signed media photos (`200`, rejected tampered signature `403`) persisted cleanly over the live Cloudflare HTTPS tunnel.
- **Live public HTTPS tunnel checks (`https://*.trycloudflare.com`):** All 11 Chromium + API checks passed with 0 console errors and 0 server 5xx responses (`Public Demo Mode` homepage notice, `/privacy` displaying the confirmed privacy contact and 365-day approved retention with auto-deletion disabled, `/THIRD_PARTY_NOTICES.txt` `200`, `/api/docs` & `/uploads/` `404`, HSTS/CSP/XFO security headers, anonymous tracking without GPS leak, anonymous report submission, coordinator manual triage override → Mamdani fuzzy priority score, DBSCAN hotspots map, Copilot live SQL + Ollama RAG + unsupported question refusal, Repair Team job view + RBAC guard, Admin governance + cleanup deletion). *Note:* Free `*.trycloudflare.com` subdomains change on restart and experienced transient Cloudflare DNS propagation delay during partial edge outage before resolving.

## 6. First-time setup (new machine)

1. `powershell -ExecutionPolicy Bypass -File scripts\demo\New-DemoSecrets.ps1` (creates `%USERPROFILE%\.paventra\demo.env` outside the repo).
2. `powershell -ExecutionPolicy Bypass -File scripts\demo\Start-Paventra.ps1 -Rebuild`
3. `docker compose -f docker-compose.demo.yml --env-file "$env:USERPROFILE\.paventra\demo.env" exec api python -m app.seed`
4. `docker compose -f docker-compose.demo.yml --env-file "$env:USERPROFILE\.paventra\demo.env" exec api python -m app.services.copilot.cli ingest`
5. Optional free local LLM: `powershell -ExecutionPolicy Bypass -File scripts\demo\Enable-LocalLLM.ps1`
6. Back up PostgreSQL anytime:
   `docker compose -f docker-compose.demo.yml --env-file "$env:USERPROFILE\.paventra\demo.env" exec -T db pg_dump -U paventra paventra > paventra-backup.sql`

## 7. Troubleshooting

- **`ERR_CONNECTION_REFUSED` on `http://127.0.0.1:8001`:** the server is not running. Without Docker run `scripts\host\Start-HostedDemo.ps1`; with Docker start Docker Desktop, then run `Start-Paventra.ps1` and `Status-Paventra.ps1`.
- **Gate reports `BLOCKED`:** Read the table printed by `Invoke-LaunchGate.ps1`. Do not bypass failed checks; resolve them cleanly.
- **Public photos fail after 1 hour:** Signed URLs expire after `MEDIA_URL_TTL_SECONDS` (default 3600 s); refresh the report page to issue fresh links.
- **Copilot says `model server could not be reached`:** Verify `ollama` is running with `Status-Paventra.ps1`; the Copilot gracefully falls back to cited passages only when Ollama is unavailable.
- **First Copilot answer slow:** Ollama loads `qwen2.5:3b-instruct` on demand; `OLLAMA_KEEP_ALIVE=24h` keeps it warm after the first call.
