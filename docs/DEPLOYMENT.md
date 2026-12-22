# Deploying Paventra

**Status: prepared and tested as far as this machine allows; never deployed. The free (₹0) route is in [`FREE_DEPLOYMENT.md`](FREE_DEPLOYMENT.md); this file describes the paid-host route.** Section 8 lists exactly what was and was
not verified. Do not call it production-ready until the "first deploy" checks in section 6 pass on the real host.

## 1. Architecture

```
Browser ──► Vercel (static React build, frontend/vercel.json)
   │  VITE_API_URL=https://<api>        (the browser calls the API directly, so CORS applies)
   ▼
Render web service  ── Docker image built from backend/Dockerfile, build context = repository root
   │  entrypoint: alembic upgrade head  →  uvicorn          health: /api/health   readiness: /api/ready
   ├──► PostgreSQL (managed; DATABASE_URL)
   ├──► Supabase Storage bucket (report photos, completion photos)         STORAGE_BACKEND=supabase
   └──► optional: Groq/OpenAI-compatible LLM (only if the Copilot is on and LLM_PROVIDER is set)
```

Why Docker: the API reads three folders next to `backend/` (`ml/` weights, `bda/outputs/` snapshot, `knowledge/`
corpus). A service rooted at `backend/` cannot see them; the image copies all of them. `render.paid.yaml` (the full edition; `render.yaml` is the free demo edition, see RENDER_FREE_DEPLOY.md) uses the Docker
runtime for that reason.

What the image contains (verified by replicating the build, section 8): the code, the pinned dependencies
(`backend/constraints.txt`), the YOLO checkpoint (SHA-256 checked at build time), the BDA snapshot and the Copilot
corpus. It does **not** contain `.env` files, databases, uploads, tests, the frontend or the BDA dataset
(`.dockerignore`; Docker does not read `.gitignore`).

## 2. Accounts and decisions you need

| Need | Why | Notes |
|---|---|---|
| Render account | runs the API container | Plan with **>= 2 GB RAM** (PyTorch + YOLO; more if the Copilot is on). The free plan is not enough. |
| PostgreSQL | `DATABASE_URL` | Any managed PostgreSQL 14+. Render PostgreSQL, Supabase or Neon. With Supabase use the **direct** or **session-pooler** string, not the transaction pooler (port 6543). |
| Supabase project (Storage) | uploads survive restarts | Public bucket named `paventra-uploads`; `SUPABASE_KEY` = the **service_role** key, server side only. |
| Vercel account | frontend | Set `VITE_API_URL` to the API's public URL (no trailing slash). |
| Domain (optional but advised) | stable CORS origin | `CORS_ORIGINS` must name the real frontend origin. |
| Google Cloud OAuth client (optional) | Google sign-in | Add the production origin as an authorised JavaScript origin; set `GOOGLE_OAUTH_ENABLED=true`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`. |
| LLM API key (optional) | Copilot answers | Only for `LLM_PROVIDER=openai_compatible`. Retrieval-only mode needs no key. |
| **Licence decision** | see `docs/LICENSING_AND_DECISIONS.md` | Must be settled before the service is public. |

## 3. Environment variables (API)

Required in production (the app refuses to start without them): `ENVIRONMENT=production`, `SECRET_KEY` (>= 32 random
characters; `render.paid.yaml` generates one), `DATABASE_URL`, `CORS_ORIGINS` (comma-separated or JSON list; `*` and
local-only lists are refused), and, because `STORAGE_BACKEND=supabase`, `SUPABASE_URL` and `SUPABASE_KEY`.

A provider's `postgres://` or `postgresql://` URL is accepted as given: the app adds the asyncpg driver and turns
`sslmode=` into `ssl=`.

Defaults that matter: `MODEL_ENABLED=true` (set in `render.paid.yaml`), `HOTSPOT_ANALYSIS_ENABLED=false`,
`AI_COPILOT_ENABLED=false`, `RUN_MIGRATIONS=1`, `BEHIND_TRUSTED_PROXY=true` with `TRUSTED_PROXY_HOPS=1`. Everything
else is documented in `backend/.env.example`. Put secrets in the host's secret store, never in the repository or image.

## 4. Deploy steps (when you decide to)

1. Create the database and the Supabase bucket (public, name `paventra-uploads`).
2. Render: New > Blueprint, point at the repository; fill in the `sync: false` variables. First start runs the
   migrations, so the database must be reachable and empty or already migrated.
3. Create the first accounts **with your own passwords**: run the seed once with
   `SEED_ADMIN_PASSWORD`, `SEED_COORDINATOR_PASSWORD`, `SEED_TEAM_PASSWORD` set to strong values (a one-off job or
   shell: `python -m app.seed`). Do not leave demo passwords in a public deployment.
4. Vercel: import `frontend/`, set `VITE_API_URL`, deploy. Add the Vercel URL to `CORS_ORIGINS` on Render.
5. Optional later: `HOTSPOT_ANALYSIS_ENABLED=true`; then the Copilot (`AI_COPILOT_ENABLED=true`, run
   `python -m app.services.copilot.cli ingest` once; the first use downloads the ~90 MB embedding model into
   `HF_HOME`, which is lost on restart unless that path is on a persistent volume).

Rollback: redeploy the previous image. Migrations are additive; `0004` has a deliberately empty downgrade (it never
drops the knowledge base).

## 5. Production security review

| Area | State |
|---|---|
| Secrets | The app refuses to start without a strong `SECRET_KEY`; `.env`, databases and uploads cannot enter git history (checked) or the image (`.dockerignore`). CI runs `scripts/ci/check_secrets.py`. |
| CORS | Explicit origins only; wildcard and local-only lists refused when `ENVIRONMENT` is not local. Credentials are allowed for the listed origins. |
| Auth | JWT with enforced token type and required claims, bcrypt off the event loop, per-IP and per-account login lockout, single-use hashed claim tokens. Role guards are covered by the per-role API and browser suites. |
| Rate limits | **In memory, per process.** With one container they work; with several they are per instance. There is no Redis-backed limiter (`REDIS_URL` is reserved). Run **one** instance. |
| Client IP | `BEHIND_TRUSTED_PROXY=true`, `TRUSTED_PROXY_HOPS=1`. **Unverified on the real host** (see section 6). |
| Container | Runs as an unprivileged user; liveness `/api/health` (no dependencies), readiness `/api/ready` (database reachable **and** schema at the newest migration, else 503). |
| Schema | Deployed environments never `create_all`; Alembic owns the schema. A failed migration stops the container, so a broken release does not become healthy. |
| Security headers | Sets `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, `COOP`, `Content-Security-Policy`, and `HSTS` over HTTPS. |
| Uploads & media privacy | With `STORAGE_BACKEND=local`, `PUBLIC_UPLOADS_ENABLED=false` (default in production) disables static `/uploads/` and serves photos via short-lived HMAC-signed `/api/v1/media/{folder}/{filename}` links (`MEDIA_URL_TTL_SECONDS=3600`) or authorized roles. With `STORAGE_BACKEND=supabase`, a failed upload returns 503 (never silent local fallback); Supabase bucket remains public with UUID filenames. |
| API docs | `/api/docs`, `/api/redoc`, and `/openapi.json` are disabled by default outside local/dev (`ENABLE_API_DOCS=false`). |
| Admin & deletion | Admin-only `/api/v1/admin/*` and `DELETE /api/v1/reports/{id}` (transactional cascade + media removal + PII-free audit). Auto-deletion is disabled (`DATA_RETENTION_DAYS=365`, `RETENTION_POLICY_APPROVED=false`). |
| Static `/uploads` | Disabled (`404`) when `PUBLIC_UPLOADS_ENABLED=false` (production default). |
| Model file | `.pt` files are pickles. The checkpoint is verified against a pinned SHA-256 at build time and before load. |
| Dependencies | `npm audit --omit=dev`: 0 vulnerabilities. Python: pinned in `constraints.txt`; no vulnerability scan was run (no `pip-audit` here). |
| Not covered | No WAF, no CAPTCHA on public report/track endpoints, no email verification flow, no backup job for the database (use the provider's). |

## 6. First-deploy checks (do these on the real host)

1. `GET /api/ready` returns 200 with `schema.up_to_date: true`, `model_available: true`.
2. Submit a report with a photo: the response shows an `https://<project>.supabase.co/storage/...` URL and the file
   is in the bucket. Restart the service: the photo still loads.
3. **Client IP / rate limits:** fail a login for one account from two different networks (laptop and phone). If the
   second network is locked out by the first's failures, the proxy settings are wrong (all users share one address):
   adjust `TRUSTED_PROXY_HOPS` (or set `BEHIND_TRUSTED_PROXY=false` only if requests really arrive directly).
4. Sign in with each role; open the BDA pages; open the map.
5. CORS: the browser console shows no CORS errors from the Vercel origin.

## 7. Known limits that affect hosting

- **Video inspections** write videos and extracted frames to local disk only (`UPLOAD_DIR/inspections`), not to
  Supabase. On a container without a persistent volume they are lost on restart, and jobs running at that moment are
  marked interrupted. Either mount a persistent disk at `UPLOAD_DIR` or treat video inspections as unavailable.
- One instance only (in-memory rate limiter, in-process model).
- The first Copilot request after a restart re-downloads the embedding model unless `HF_HOME` is persistent.
- Maps load OpenStreetMap's public tile servers; their usage policy is not meant for heavy production traffic. See
  `docs/LICENSING_AND_DECISIONS.md`.

## 8. What was verified, and what was not

All runs: Windows, Python 3.12, a clean clone of the branch with no `.env`, a fresh virtual environment installed with
plain `pip` from `requirements.txt` and `constraints.txt`.

**Verified**

| What | Result |
|---|---|
| Backend suite on SQLite | 376 passed, 2 skipped (PostgreSQL-only tests), 2 expected failures (`xfail`), 0 failed |
| Backend suite on a real PostgreSQL (embedded `pgserver`, asyncpg) | 376 passed, 2 skipped, 2 `xfail`, 0 failed |
| Migrations on PostgreSQL | `0001` to `0004`, one step back and forward, no drift. Found and fixed: revision id longer than Alembic's default 32-character column (PostgreSQL only) |
| Docker build context | Replicated from `.dockerignore` and the Dockerfile `COPY` lines: 161 files, no `.env`, database or upload (same result from a clean clone and from the working folder that has them), every required path present, no tests; the weights step verified the pinned SHA-256 |
| Entrypoint on PostgreSQL | migrations ran `0001` to `0004`; `/api/ready` 200 with `schema.up_to_date: true`, `model_available: true`; seed and Copilot ingest worked from the `/app` layout (`../knowledge`, `../bda`, `../ml`) |
| Unmigrated database | an empty database makes the app refuse to start ("relation does not exist"); a database at an older revision makes `/api/ready` answer 503 (test) |
| Browser suite, production mode on PostgreSQL, hotspots and Copilot on | 69 passed in the full run; the Copilot suite passes (5) with the stub LLM server (the first run lacked the stub: a setup error, not an app failure) |
| Browser suite, default mode (SQLite, model on, features off) | 65 passed, 8 skipped (feature-on tests), 0 failed |
| Frontend | 14 unit tests, type-check, lint (0 errors), build, `npm audit --omit=dev`: 0 vulnerabilities |
| Cloud storage logic | against a stub of the Supabase Storage HTTP API: success, 500/403/connection errors become 503 with no local fallback, local mode never calls out |
| Production configuration | 26 tests: a plain comma-separated `CORS_ORIGINS` (it crashed the app before), wildcard and local-only origins refused, `postgres://` and `sslmode` normalised |
| Secrets | `check_secrets.py` passes; no `.env`/database/key in any branch's history |

**Not verified (you or a later session must do these)**

- **Updated 2026-12-17 (Docker Desktop Linux container + disposable PostgreSQL 16 + Playwright):**
  - Full backend suite against disposable PostgreSQL 16: **395 passed, 2 `xfail`, 0 failed** inside `paventra-api:public` (AGPL-free image) + **45 passed, 0 failed** for local `ml/`/`Dockerfile` tests inside `paventra-api:local` (**440 passed total**).
  - Playwright E2E against `paventra-api:public` + PostgreSQL 16 + Hotspots + Copilot: **76 passed, 2 skipped, 0 failed**.
  - Live hardening/privacy/signed-media/admin/deletion/Ollama-Copilot/YOLO checks verified on `http://127.0.0.1:8001`.
- **Still not verified:** a real Render, Vercel or Supabase deployment; a real Supabase Storage bucket; PostgreSQL over TLS with a managed provider; the GitHub Actions workflow on GitHub; Google OAuth in production; `pip-audit`; public HTTPS tunnel exposure (pending owner approvals).
