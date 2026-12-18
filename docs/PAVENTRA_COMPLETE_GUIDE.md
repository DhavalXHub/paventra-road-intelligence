# Paventra: the complete project guide

One document that explains the whole project from scratch: what it is, how it works, how it is built, how it is
deployed, how it was tested and what its limits are. Written on 2026-12-17 from the repository at
`D:\Paventra_Final` (branch `dev/engineering-upgrade`, last committed work `f1cb2bd`).

> **How to read the claims.** Statements marked **(tested)** were run and observed during the engineering work.
> Statements marked **(not tested)** are designed or documented but were not exercised. Items marked
> **(uncommitted)** exist in the working tree but are not yet committed to git.

---

## Contents

1. [What Paventra is](#1-what-paventra-is)
2. [The people and their roles](#2-the-people-and-their-roles)
3. [How a report travels through the system](#3-how-a-report-travels-through-the-system)
4. [Architecture](#4-architecture)
5. [Technology stack](#5-technology-stack)
6. [Repository layout](#6-repository-layout)
7. [Data model](#7-data-model)
8. [Backend in detail](#8-backend-in-detail)
9. [The AI and ML components](#9-the-ai-and-ml-components)
10. [The AI Copilot](#10-the-ai-copilot)
11. [Frontend in detail](#11-frontend-in-detail)
12. [Security, privacy and data protection](#12-security-privacy-and-data-protection)
13. [Configuration reference](#13-configuration-reference)
14. [Running it: development](#14-running-it-development)
15. [Running it: Docker (private and public editions)](#15-running-it-docker-private-and-public-editions)
16. [Public hosting at zero cost](#16-public-hosting-at-zero-cost)
17. [Testing and continuous integration](#17-testing-and-continuous-integration)
18. [Storage and maintenance](#18-storage-and-maintenance)
19. [Licensing and decisions that belong to the owner](#19-licensing-and-decisions-that-belong-to-the-owner)
20. [Known limits](#20-known-limits)
21. [How the project got here](#21-how-the-project-got-here)
22. [Troubleshooting](#22-troubleshooting)
23. [Glossary](#23-glossary)

---

## 1. What Paventra is

**Paventra is an AI-assisted road-damage reporting and repair-management platform.**

A citizen photographs a pothole or crack and submits it with a location. A computer-vision model (YOLOv8)
detects the damage. A fuzzy-logic engine turns the detection into a repair **priority score** and explains why.
A coordinator reviews the report, assigns a repair team and checks the finished work. The repair team uploads
photographic proof. The citizen can follow the report by a reference code (`PAV-…`) from submission to
resolution. Everything is audited.

The central design rule: **the AI proposes, a person decides.** The model never closes, assigns or rejects a
report on its own, and any human override of its output is recorded.

What the platform contains:

| Area | What it does |
|---|---|
| Public site | Home page, how-it-works pages, guest reporting, public tracking by reference code |
| Citizen area | Register and sign in, report damage, see "my reports", claim guest reports |
| Coordinator console | Dashboard, report list and detail, review and approve, override severity, assign teams, duplicates, map, hotspots, analytics, video inspections, notifications, Copilot |
| Repair-team area | Assigned jobs and uploading completion evidence |
| Admin area | User management, audit log, configuration view, data-retention preview |
| AI / analytics | YOLO detection, fuzzy priority, duplicate detection, DBSCAN hotspots, RAG Copilot, big-data analytics (BDA) on the RDD2022 dataset |

---

## 2. The people and their roles

Four roles exist (`UserRole` in `backend/app/models/user.py`):

| Role | Can do | Cannot do |
|---|---|---|
| **Guest** (not signed in) | Submit a report, track one by its reference code | See anyone else's reports, use the console |
| **Citizen** | Everything a guest can, plus keep an account, list own reports, claim earlier guest reports | Reach coordinator or team pages (redirected home) |
| **Coordinator** | Review, verify, reject, override severity, assign teams, link duplicates, verify completion, use maps/analytics/Copilot/inspections | Manage users (admin only) |
| **Repair team** | See assigned jobs, mark progress, upload completion evidence | See the coordinator console |
| **Admin** | Coordinator abilities plus user management, audit log, config and retention preview | n/a |

Authorisation is enforced in the API, not only in the interface; per-role API suites test that a token for one
role is refused on another role's endpoints **(tested)**.

---

## 3. How a report travels through the system

```
 citizen / guest
      │  photo + GPS (or typed location) + description
      ▼
 ┌──────────────┐   validate file (type, size, pixel limit, real image)
 │  SUBMITTED   │──►store photo ──► run YOLOv8 ──► severity + damage type
 └──────┬───────┘                   run fuzzy engine ──► priority score + explanation
        │                           perceptual hash ──► possible duplicates
        ▼
 ┌──────────────┐   coordinator opens the report, sees detection, boxes,
 │ UNDER_REVIEW │   priority, rule-level explanation, duplicates, map
 └──────┬───────┘
        ├──► REJECTED  (coordinator rejects, with reason; audited)
        ▼
 ┌──────────────┐   coordinator may override severity (audited)
 │   VERIFIED   │
 └──────┬───────┘
        ▼  coordinator assigns a repair team
 ┌──────────────┐
 │   ASSIGNED   │──► team receives a notification
 └──────┬───────┘
        ▼  team starts the work
 ┌──────────────┐
 │ IN_PROGRESS  │
 └──────┬───────┘
        ▼  team uploads completion photos / notes
 ┌──────────────────────┐
 │ PENDING_VERIFICATION │
 └──────┬───────────────┘
        ▼  coordinator checks the evidence
 ┌──────────────┐
 │   RESOLVED   │──► citizen sees "resolved" when tracking
 └──────────────┘
```

The eight statuses are exactly those of `ReportStatus`: `submitted`, `under_review`, `verified`, `assigned`,
`in_progress`, `pending_verification`, `resolved`, `rejected`. Every change is written to
`report_status_history`. Notifications are created for the relevant people at each step.

Other things a report carries:
- **Source:** `citizen` or `inspection` (reports created from analysed video).
- **Location source:** `gps`, `manual`, `video_sync`, `metadata` or `unknown`.
- **Damage type:** `pothole`, `crack`, `surface_deterioration`, `rutting`, `edge_break`, `other`, `unknown`.
- **Severity:** `low`, `moderate`, `high`, `critical`.
- **Tracking code:** a public reference `PAV-XXXXXXXX` that lets anyone follow status without an account.

---

## 4. Architecture

### 4.1 Logical architecture

```
┌────────────────────────────── Browser ──────────────────────────────┐
│  React 19 single-page app (Vite build)                                │
│  public pages · citizen · coordinator console · team jobs · admin     │
│  Leaflet + OpenStreetMap tiles · TanStack Query · Recharts            │
└───────────────┬──────────────────────────────────────────────────────┘
                │ HTTPS  (same origin: the API also serves the built SPA)
┌───────────────▼──────────────────────────────────────────────────────┐
│  FastAPI application  (backend/app/main.py)                           │
│  middleware: security headers · rate limits · CORS · error handlers   │
│                                                                        │
│  /api/v1/auth  reports  inspections  hotspots  copilot  bda  admin     │
│  /uploads (media)   /api/health   /api/ready   SPA catch-all (last)    │
│                                                                        │
│  services/                                                             │
│   vision (YOLOv8) ─ prioritization (fuzzy) ─ duplicate_detection       │
│   geospatial ─ analytics (summary, BDA, hotspots/DBSCAN)               │
│   notifications ─ storage ─ media validation                           │
│   copilot (router · live_data · rag · retrieval · llm · work order)    │
└───────┬───────────────────────────┬───────────────────────┬───────────┘
        │ async SQLAlchemy          │ files                 │ HTTP (OpenAI-compatible)
┌───────▼────────┐        ┌─────────▼────────┐     ┌────────▼─────────────┐
│ PostgreSQL     │        │ uploads/ (local  │     │ Ollama (optional)    │
│ (SQLite in dev)│        │ disk or Supabase)│     │ qwen2.5:3b-instruct  │
└────────────────┘        └──────────────────┘     └──────────────────────┘
```

Key design decisions:
- **One deployable unit.** The Docker image builds the frontend and the API serves it, so there is one origin,
  no CORS problems and one thing to host (`backend/app/spa.py`, mounted last so API routes always win).
- **Async everywhere.** FastAPI plus async SQLAlchemy and `asyncpg`/`aiosqlite`.
- **Schema by migration.** Alembic migrations `0001`–`0004`; `/api/ready` reports whether the live schema equals
  the code's head revision.
- **Features behind flags.** Hotspots, the Copilot, the YOLO model and public uploads are switchable by
  environment variables; with a feature off its endpoints return 404 and the interface hides it.
- **Honest failure.** If the model cannot load or the language model is unreachable, the system degrades to a
  clearly labelled fallback instead of inventing output.

### 4.2 Deployment architecture (current)

```
 Visitors ──HTTPS──► Cloudflare Quick Tunnel (cloudflared.exe on the laptop)
                          │  http://127.0.0.1:8001
                          ▼
              ┌─ Docker Desktop (WSL 2, disk on D:\DockerData) ─────────────┐
              │  PUBLIC stack  (project name paventra_public)                │
              │   api  (paventra-api:public, no YOLO)                        │
              │   db   (postgres:16-alpine, synthetic data only)             │
              │   ollama (shared model volume)                               │
              │                                                              │
              │  PRIVATE stack (project name paventra_final), normally off   │
              │   api  (paventra-api:local, YOLO enabled)                    │
              │   db   (real/demo data)   ollama (optional, GPU)             │
              └──────────────────────────────────────────────────────────────┘
```

The two stacks never share a database or an uploads volume. They share only read-mostly model caches (Hugging
Face embedding cache and the Ollama model volume) so multi-gigabyte files are not duplicated.

---

## 5. Technology stack

### Backend
| Component | Technology |
|---|---|
| Web framework | FastAPI 0.162, Uvicorn (ASGI) |
| Language | Python 3.12 |
| ORM and migrations | SQLAlchemy 2.1 (async), Alembic 1.20 |
| Databases | PostgreSQL 16 (production/demo, driver `asyncpg`), SQLite (development, `aiosqlite`) |
| Validation and settings | Pydantic v2, pydantic-settings |
| Authentication | JWT via python-jose, password hashing with bcrypt (passlib), optional Google sign-in |
| Images and video | Pillow, OpenCV |
| Detection | Ultralytics YOLOv8n with RDD2022-trained weights |
| Fuzzy logic | scikit-fuzzy (Mamdani inference), NumPy, SciPy |
| Clustering | DBSCAN implemented on a SciPy k-d tree (checked against scikit-learn in tests) |
| Analytics | pandas, pyarrow |
| Copilot | sentence-transformers (MiniLM embeddings), BM25 lexical search, pypdf, an OpenAI-compatible HTTP client |
| Storage | Local disk, or Supabase Storage (optional backend) |
| Rate limiting | In-process, optional Redis |

### Frontend
React 19, TypeScript, Vite, Tailwind CSS 4, react-router 7, TanStack Query, react-hook-form with zod,
axios, Leaflet and react-leaflet, Recharts, lucide-react. Lint: oxlint. Unit tests: Node's built-in test runner.

### Infrastructure and tooling
Docker (multi-stage build, non-root user), Docker Compose (demo, GPU and public overlays), PostgreSQL 16 Alpine,
Ollama (local LLM server), Cloudflare Quick Tunnel (`cloudflared`), PowerShell operation scripts, GitHub Actions
CI, Playwright (browser tests) with axe accessibility scans, pytest.

### Models and data
| Item | Detail |
|---|---|
| Detector | YOLOv8n, RDD2022-trained weights; classes D00 longitudinal crack, D10 transverse crack, D20 alligator crack, D40 pothole; weights SHA-256 `d1c3536d…618a3e` (checked in the image) |
| Embeddings | `sentence-transformers/all-MiniLM-L6-v2` (about 90 MB, runs locally) |
| Language model | `qwen2.5:3b-instruct` through Ollama (about 1.9 GB), optional |
| Knowledge base | FHWA crack-sealing guideline PDF (`knowledge/corpus/`), 73 chunks |
| Dataset | RDD2022 road-damage dataset (used for model training and the BDA analytics) |

---

## 6. Repository layout

```
D:\Paventra_Final
├─ backend/
│  ├─ app/
│  │  ├─ main.py            app factory, middleware, health/ready, SPA mount
│  │  ├─ spa.py             serves the built frontend; unknown /api paths stay 404
│  │  ├─ seed.py            creates the demo staff accounts and teams
│  │  ├─ seed_public_demo.py  synthetic data for the public edition   (uncommitted)
│  │  ├─ api/v1/            auth, reports, inspections, hotspots, copilot, bda, admin, media, misc
│  │  ├─ core/              config (settings), security, rate limiting, media signing
│  │  ├─ db/  models/  schemas/
│  │  └─ services/          vision, prioritization, duplicate_detection, geospatial,
│  │                        analytics, notifications, storage, media, copilot
│  ├─ migrations/versions/  0001 initial · 0002 google id + claim token ·
│  │                        0003 assessment columns · 0004 knowledge base
│  ├─ tests/                backend test suite
│  ├─ copilot_eval/  hotspot_eval/   evaluation scripts and results
│  ├─ Dockerfile  docker-entrypoint.sh  requirements.txt  constraints.txt
├─ frontend/                React app (src/pages, src/components, src/lib, tests/)
├─ e2e/                     Playwright browser journeys (Python)
├─ ml/                      dataset tooling, evaluation, inference, weights
├─ bda/  analytics/         big-data analytics outputs and report jobs
├─ knowledge/corpus/        documents the Copilot is allowed to quote
├─ sample-test/             sample road photos for manual testing
├─ public-showcase/         source-free showcase export for public GitHub        (uncommitted)
├─ scripts/
│  ├─ ci/check_secrets.py   fails the build if a credential-shaped value is committed
│  ├─ demo/                 Start/Stop/Status-Paventra, New-DemoSecrets, Enable-LocalLLM, Invoke-LaunchGate
│  └─ repo/Export-PublicShowcase.ps1
├─ docker-compose.yml  docker-compose.demo.yml  docker-compose.gpu.yml  docker-compose.public.yml
├─ .github/workflows/ci.yml
└─ docs/                    DEPLOYMENT, FREE_DEPLOYMENT, LICENSING_AND_DECISIONS, API_AND_WORKFLOWS,
                            AI_ROADMAP, PROJECT_EXPLANATION_GUIDE, this guide
```

Related folders outside the project (never modified by the engineering work): `D:\Paventra` (original project,
about 14.6 GB, mostly the `bda` data), `D:\Paventra_dev` (a git worktree), `D:\Paventra_Backups`,
`D:\paventra-bda-export`, `D:\paventra-docker-backup` (Docker disk backup) and `%USERPROFILE%\.paventra`
(secrets, tunnel and tool files, kept outside the repository on purpose).

---

## 7. Data model

Fourteen tables (SQLAlchemy models in `backend/app/models/`):

| Table | Purpose |
|---|---|
| `users` | Accounts: email, name, role, password hash, active flag, optional Google id |
| `repair_teams` | Repair teams and their member user |
| `reports` | The core record: location, description, status, source, damage type, severity, public reference, claim token |
| `media_assets` | Uploaded photos and videos, linked to reports (original, annotated, evidence) |
| `report_status_history` | Every status change with who and when |
| `repair_assignments` | Which team was assigned, when, with completion notes |
| `fuzzy_priority_assessments` | The fuzzy engine's inputs, score, tier, membership degrees and rule explanation |
| `duplicate_links` | Reports linked as duplicates, with the evidence used |
| `inspection_jobs` / `inspection_frames` | Video inspections and the frames analysed |
| `notifications` | Per-user messages (read/unread) |
| `audit_events` | Security-relevant actions (overrides, logins, admin actions); question text from the Copilot is never stored |
| `knowledge_documents` / `knowledge_chunks` | Copilot documents split into searchable chunks with embeddings |

---

## 8. Backend in detail

### 8.1 API groups (`/api/v1/...`)

| Group | Endpoints (selection) |
|---|---|
| `auth` | `POST /login`, `POST /register`, `GET /me`, `POST /google`, `GET /config` (server decides whether Google login is offered) |
| `reports` | `POST ""` submit; `GET /track/{ref}` and `POST /track/{ref}/evidence` (public); `GET /my`, `GET /mine`, `POST /claim`; `GET ""` list; `GET /{id}`; `PATCH /{id}/status`; `POST /{id}/override`, `/assess`, `/assign`, `/completion`; `GET /map/markers`; `GET/POST /{id}/duplicates…`; `DELETE /{id}` |
| `inspections` | Create, list, retry, read a video inspection job and its frames |
| `hotspots` | `GET /hotspots` with radius and minimum-size parameters |
| `copilot` | `GET /status`, documents (list/add/delete), `POST /search`, `POST /ask`, `POST /reports/{id}/ask`, `POST /reports/{id}/work-order-draft` |
| `bda` | Dataset summary, class distribution, top images, bounding-box summary, benchmark, records, export, advanced analytics |
| `admin` | Users (list/create/update), config, audit log, retention preview |
| other | `/api/health` (liveness), `/api/ready` (database, schema revision, model state), media delivery under `/uploads` |

### 8.2 Cross-cutting behaviour

- **Rate limiting** for report submission, login failures (per account and per IP), registration, public
  tracking, evidence upload, claims and the Copilot. Defaults are in section 13.
- **Security headers:** `X-Frame-Options: DENY`, a Content-Security-Policy tailored to the SPA, Leaflet tiles
  and geocoding, and related headers.
- **Fail-closed storage:** if configured storage is unavailable, the API refuses uploads rather than silently
  writing to the wrong place.
- **Proxy awareness:** `BEHIND_TRUSTED_PROXY` / `TRUSTED_PROXY_HOPS` decide whether the client IP is read from
  forwarded headers (needed behind the tunnel for correct rate limiting).
- **Health and readiness:** `/api/ready` returns database state, the schema revision versus code head, and
  whether the YOLO model is enabled and loaded.
- **Seeding:** `python -m app.seed` creates demo coordinator, repair-team and admin accounts and teams. Passwords
  come from environment variables, never from the code.

---

## 9. The AI and ML components

### 9.1 YOLOv8 detection (`services/vision`)
- Input: the citizen's photo. Output: bounding boxes with class and confidence for D00, D10, D20 and D40,
  mapped to Paventra damage types (cracks and potholes) and a severity estimate.
- Weights are RDD2022-trained YOLOv8n; confidence threshold default **0.20**; device selectable (CPU or CUDA).
- If the model is disabled or missing, reports enter **manual triage**; the system never fabricates a detection.
- Video inspections sample frames, detect, de-duplicate repeated observations and create reports.
- The public edition runs with detection **off** and without the Ultralytics and OpenCV packages.

### 9.2 Fuzzy priority engine (`services/prioritization/fuzzy_engine.py`)
- A **Mamdani fuzzy inference system**: triangular membership functions, min for AND/implication, max for
  aggregation, centroid defuzzification (scikit-fuzzy).
- Inputs: **severity** (0–10), **traffic** exposure (0–10), **time waiting** (0–365 days) and **safety** hazard
  (0–10). Output: **priority** 0–100.
- Tiers: LOW below 25, MEDIUM 25–50, MEDIUM-HIGH 50–70, HIGH 70–85, CRITICAL 85 and above.
- The universes, membership functions and rules live in one place (`UNIVERSES`, `MEMBERSHIPS`, `RULES`), and the
  explanation shown to coordinators (which rules fired and how strongly) is derived from the same definitions, so
  documentation cannot drift from behaviour. Score and explanation are stored in `fuzzy_priority_assessments`.
- A coordinator can override severity; the override is audited and the priority is recomputed.

### 9.3 Duplicate detection (`services/duplicate_detection`)
Combines great-circle (Haversine) distance, time difference, damage category, report status and **perceptual
image hashing (dHash with Hamming distance)** to separate repeated video observations, repeat inspections and
multiple citizen complaints about one defect. Coordinators confirm links; nothing is merged automatically.

### 9.4 Hotspots (`services/analytics/hotspots.py`)
**DBSCAN** on great-circle distance finds groups of nearby open reports (defaults: radius **150 m**, minimum
**3** reports, at most 20,000 recent points). Hotspots are ranked by the sum of the official priority scores of
their open reports. It is descriptive only: it never changes a report's priority. Off by default
(`HOTSPOT_ANALYSIS_ENABLED`).

### 9.5 Big-data analytics (`bda/`, `services/analytics/bda.py`)
Dataset-level analytics over RDD2022 (class distribution, bounding-box statistics, benchmark figures, record
browser, export) exposed on the Analytics page for coordinators. This is separate from live operational data.

---

## 10. The AI Copilot

An assistant for coordinators that answers road-maintenance questions **with sources** and live-operations
questions **from the database**, and never guesses.

### 10.1 Three paths, one router (`services/copilot/live_data.py::route_question`)

| Question type | Example | Path | Label shown |
|---|---|---|---|
| Knowledge | "Why are asphalt cutbacks rarely used today?" | Retrieve passages (BM25 + embeddings), then the language model writes a cited answer | **Answered from sources** (generated) or **Passages only** |
| Live data | "How many reports have been registered?" | Fixed, whitelisted, read-only database queries with fixed wording; **no model, no free text into SQL** | **Live data** (plus a table of the numbers and the time counted) |
| Not held | "How much did repairs cost this month?", questions about places | Honest refusal | **Not available** / **Nothing relevant found** |

Live questions understood: totals, status split, severity, damage type, time windows (this/last week, month…),
team workload, highest-priority open reports, average and median resolution time, overdue work (assigned or in
progress more than 30 days, same rule as Analytics), hotspots, and a single report by its `PAV-` reference.

### 10.2 Retrieval and generation
1. **Ingest:** documents are extracted (pypdf), chunked with overlap, embedded with MiniLM and stored in
   `knowledge_chunks`. Adding the same document twice is detected.
2. **Retrieve:** hybrid search combining BM25 keyword scoring and vector similarity; the top 5 passages pass a
   minimum-score gate.
3. **Generate:** the passages and the question go to the configured language model with an instruction to answer
   only from them and cite `[S1]`, `[S2]`…. The reply is checked: it must cite real sources, and a grounding score
   is computed. If the model says the sources are insufficient, or cites nothing, the answer is withheld or
   flagged.
4. **Fallbacks:** no model configured → show the retrieved passages (**Passages only**); model configured but not
   answering → passages with a note that says so.

Every response carries a `mode`: `live_data`, `generated`, `passages_only` or `unavailable`.

### 10.3 Language-model options (never required)
- **Local (default choice):** Ollama in Docker serving `qwen2.5:3b-instruct` through an OpenAI-compatible API.
  `scripts\demo\Enable-LocalLLM.ps1` starts it (using the NVIDIA GPU when present), downloads the model once and
  points the API at it; `-Disable` reverses it. No account, key or cost. The first answer after a restart takes
  about 30–60 s while the model loads; later answers take a few seconds.
- **Hosted free APIs** (for example Groq) work through `LLM_BASE_URL` and `LLM_API_KEY`, but free tiers change, so
  they are not the default. Keys are read from the environment only.
- **None:** the Copilot still works: live-data answers are unaffected and knowledge questions return passages.

### 10.4 Other Copilot features
Work-order drafts for a report (a draft for a person to review; it never changes the official priority),
per-report questions, document upload for admins/coordinators, `/copilot/status` showing whether the model is
configured and reachable, and a rate limit per user. The Copilot cannot set severity or priority and cannot
assign work.

Measured on the local setup **(tested)**: live questions answered in under a second; knowledge answers generated
with citations and grounding scores of roughly 0.68–0.83; an out-of-scope question ("capital of France") returned
"nothing relevant found". A 3B model is small, so answers still need checking against the cited passages.

---

## 11. Frontend in detail

Pages (`frontend/src/pages`): Home, HowItWorks, RoadIntelligence, Lifecycle, Report, Track, Login, Register,
Privacy, MyReports, TeamJobs, Dashboard, ReportsList, ReportDetail, Inspections, Map, Teams, Analytics, Copilot,
Notifications, Admin, NotFound.

Routing (`App.tsx`): public routes at `/`, `/report`, `/track/:ref`, `/login`, `/register`; protected routes
`/my-reports` (any signed-in user) and `/team/jobs` (repair team); everything under `/coordinator/*` for staff.
After sign-in each role lands on its own home. A rejected or expired token ends the session and returns the user
to sign in.

Notable behaviour:
- **Report form:** photo required; client and server both check type and size; optional GPS with manual
  fallback and a map picker.
- **Map:** Leaflet with OpenStreetMap tiles; status-coloured markers; hotspot overlay and a ranked hotspot table.
- **Report detail:** photo with detection boxes, fuzzy priority panel with the rule-level explanation, status
  history, duplicates, assignment, completion verification.
- **Copilot page:** a badge states the answer kind, live answers show a table of the counted numbers, and the
  header states whether the language model is configured and reachable.
- **Accessibility:** axe scans run in the browser tests for public, coordinator and detail pages **(tested)**.

---

## 12. Security, privacy and data protection

| Topic | What exists |
|---|---|
| Passwords | bcrypt hashes; minimum length 8 |
| Sessions | JWT access tokens (8 h default) and refresh tokens; the UI discards a rejected token |
| Authorisation | Role checks in the API; per-role matrix tested |
| Abuse limits | Rate limits on login (account and IP), registration, reports, tracking, evidence, claims, Copilot |
| Upload safety | Allowed types only, size limit (10 MB default), pixel limit, decoded as a real image |
| Headers | Frame denial, CSP, and related headers |
| Secrets | Read from the environment; the demo secrets file lives outside the repo (`%USERPROFILE%\.paventra`); a CI scan fails on committed credentials |
| Container | Non-root user, no secrets baked into the image |
| Audit | Overrides, assignments and admin actions are recorded; Copilot question text is not stored |
| Photo access | Media delivered under `/uploads`; signed, expiring media URLs (`MEDIA_URL_TTL_SECONDS`, default 3600 s) and `PUBLIC_UPLOADS_ENABLED` are present in the working tree **(uncommitted)** |
| Retention | `DATA_RETENTION_DAYS` (default 365), `RETENTION_POLICY_APPROVED`, and an admin preview of what would be removed **(uncommitted)** |
| Notices | A privacy page and a hosted-demo notice (`DEMO_HOSTED_NOTICE`) **(uncommitted)** |

Personal data in the system: account emails and names, report GPS coordinates and photographs (which can show
people or number plates). There is no self-service "delete my data" workflow yet; see section 20.

---

## 13. Configuration reference

All settings are environment variables read by `backend/app/core/config.py` (Pydantic). Secrets are never given
defaults that work in production. Main groups and notable defaults:

| Group | Variables |
|---|---|
| Core | `ENVIRONMENT`, `DEBUG`, `SECRET_KEY`, `DATABASE_URL`, `CORS_ORIGINS`, `ENABLE_API_DOCS` |
| Auth | `ACCESS_TOKEN_EXPIRE_MINUTES` (480), `REFRESH_TOKEN_EXPIRE_DAYS`, `GOOGLE_OAUTH_ENABLED`, `GOOGLE_CLIENT_ID/SECRET/REDIRECT_URI` |
| Uploads/storage | `UPLOAD_DIR`, `MAX_UPLOAD_SIZE_MB` (10), `MAX_VIDEO_UPLOAD_SIZE_MB`, `MAX_IMAGE_PIXELS`, `STORAGE_BACKEND`, `SUPABASE_URL/KEY/BUCKET_NAME` |
| Frontend serving | `FRONTEND_DIST_DIR` |
| Detection | `MODEL_ENABLED`, `MODEL_WEIGHTS_PATH`, `MODEL_CONFIDENCE_THRESHOLD` (0.20), `MODEL_DEVICE` |
| Rate limits | `RATE_LIMIT_ENABLED`, `RATE_LIMIT_REPORTS_PER_HOUR` (10), login/register/track/evidence/claim/simulate limits, `BEHIND_TRUSTED_PROXY`, `TRUSTED_PROXY_HOPS`, `REDIS_URL` |
| Hotspots | `HOTSPOT_ANALYSIS_ENABLED`, `HOTSPOT_EPS_METERS` (150), `HOTSPOT_MIN_REPORTS` (3), `HOTSPOT_MAX_POINTS` (20000) |
| Copilot | `AI_COPILOT_ENABLED`, `COPILOT_EMBEDDING_MODEL`, `COPILOT_TOP_K` (5), `COPILOT_HYBRID_SEARCH`, `COPILOT_MIN_SCORE`, chunk and upload limits, `COPILOT_ASK_PER_MINUTE` |
| Language model | `LLM_PROVIDER` (`none` or `openai_compatible`), `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`, `LLM_TIMEOUT_SECONDS`, `LLM_MAX_TOKENS` (600) |
| Privacy | `PUBLIC_UPLOADS_ENABLED`, `MEDIA_URL_TTL_SECONDS`, `DATA_RETENTION_DAYS`, `RETENTION_POLICY_APPROVED`, `PRIVACY_CONTACT`, `DEMO_HOSTED_NOTICE` |
| Seed (demo only) | `SEED_*_PASSWORD` variables used by `app.seed` |

---

## 14. Running it: development

Prerequisites: Python 3.12, Node 22.

```powershell
# backend (SQLite by default)
cd D:\Paventra_Final\backend
python -m venv .venv ; .\.venv\Scripts\activate
pip install -r requirements.txt -c constraints.txt
alembic upgrade head
python -m app.seed
uvicorn app.main:app --reload --port 8000

# frontend
cd D:\Paventra_Final\frontend
npm install
npm run dev          # http://localhost:5173
```

Checks: `pytest` in `backend`; `npm run typecheck`, `npm run lint`, `npm test` in `frontend`;
`python scripts\ci\check_secrets.py` at the repo root.

---

## 15. Running it: Docker (private and public editions)

### 15.1 What the image is (`backend/Dockerfile`)
Stage 1 (`node:22-slim`) builds the frontend. Stage 2 (`python:3.12-slim`) installs the Python dependencies,
the system libraries OpenCV needs (`libxcb1`, `libgl1`), copies the app, the built frontend and the verified
weights, drops to a non-root user and starts through `docker-entrypoint.sh` (which runs migrations).

### 15.2 Compose files
| File | Role |
|---|---|
| `docker-compose.yml` | Base/development composition |
| `docker-compose.demo.yml` | One-container demo: `db` (PostgreSQL 16), `api`, optional `ollama` (profile `llm`); volumes `demo_pgdata`, `demo_uploads`, `demo_hfcache`, `demo_ollama`; port `127.0.0.1:${PAVENTRA_PORT:-8001}` |
| `docker-compose.gpu.yml` | Adds the NVIDIA GPU to Ollama |
| `docker-compose.public.yml` | Overlay for the public edition: separate containers and volumes `paventra_public_demo_*`, sharing only the model caches **(uncommitted)** |

### 15.3 Operation scripts (`scripts\demo`)
| Script | Purpose |
|---|---|
| `New-DemoSecrets.ps1` | Generates random secrets and passwords into `%USERPROFILE%\.paventra\*.env`; never prints values; refuses to overwrite |
| `Start-Paventra.ps1 -Mode local|public` | Starts one mode and stops the other so port 8001 and GPU memory never clash; never starts a tunnel |
| `Stop-Paventra.ps1`, `Status-Paventra.ps1` | Stop and inspect without removing volumes |
| `Enable-LocalLLM.ps1` | Local Copilot model on/off |
| `Invoke-LaunchGate.ps1` | Pre-launch safety gate for a public tunnel: refuses anything but the isolated synthetic stack and runs health, migration, security, privacy and data-isolation checks; only `-ConfirmPublicLaunch` exposes anything |

First start of a fresh install: create secrets, `docker compose … up -d --build`, then
`exec api python -m app.seed` and `exec api python -m app.services.copilot.cli ingest`.

### 15.4 Volumes and what they hold
| Volume | Contents | Keep? |
|---|---|---|
| `paventra_final_demo_pgdata` / `_uploads` | Private edition database and photos | Yes: never delete |
| `paventra_public_demo_pgdata` / `_uploads` | Synthetic public data and photos | Yes while the public demo is used |
| `paventra_final_demo_ollama` | The Qwen model (1.9 GB), shared by both stacks | Yes |
| `paventra_final_demo_hfcache` | The MiniLM embedding model, shared by both stacks | Yes |

Destructive Docker commands must be avoided: `docker compose down -v`, `docker volume prune`,
`docker system prune -a`. Stop with `docker compose stop` or the Stop script.

---

## 16. Public hosting at zero cost

Conclusion of the free-hosting research (details in `docs/FREE_DEPLOYMENT.md`): no free cloud tier runs the
whole stack with PostgreSQL, a Python image of this size, persistent photos and no card, so the demo runs **on the
owner's laptop and is exposed through a free tunnel**.

- **Cloudflare Quick Tunnel** (current): no account, a random `*.trycloudflare.com` HTTPS address that changes
  every time the tunnel restarts; no server-sent events (the UI does not need them).
- **Alternatives:** Tailscale Funnel (stable `*.ts.net` address, beta), ngrok free (one static domain, limited
  traffic; account needed).
- **Limits:** the site is online only while the laptop, Docker and the tunnel are running; the address changes;
  traffic limits and terms of free services can change.
- **Isolation rule:** a public tunnel may point only at the synthetic public stack, never at the private stack.
- Hosted frontend-only options (Cloudflare Pages) and free databases (Neon, Supabase) were evaluated as
  later, optional steps; Hugging Face Docker Spaces, Fly.io and Cloud Run were ruled out (paid plan or card).

---

## 17. Testing and continuous integration

Results recorded on this project **(tested)**:

| Suite | Result |
|---|---|
| Backend (pytest, SQLite) | 425 passed, 2 skipped, 2 expected failures (at commit `f1cb2bd`) |
| Copilot live-data and routing tests | 41 tests, counts cross-checked against independent SQL |
| Frontend (Node tests) | 14 passed; typecheck clean; oxlint has only existing warnings |
| Browser end-to-end (Playwright) | 71 passed, 2 skipped (the "feature is off" checks) against the final container with PostgreSQL and all features on |
| Page crawl | 46 role-and-page combinations: no server errors, console errors or placeholder text such as "undefined" |
| Memory | The container ran 63 browser journeys under a hard 512 MiB limit with the Copilot off |
| Persistence | Data and photos survived stopping and starting the stack |

The browser suite covers public pages, registration and login, reporting with and without a photo, AI detection,
tracking, role isolation, coordinator triage and assignment, repair-team completion with evidence, coordinator
verification, citizen-visible resolution, analytics tabs, CSV export, hotspots, the Copilot and accessibility.

**CI (`.github/workflows/ci.yml`)** runs: secret scan; backend tests on SQLite, PostgreSQL migrations and the
whole suite on PostgreSQL; frontend lint, types, tests and build; and the Playwright journeys.

**Not covered by automated tests or not hand-tested:** the reject/approve edge cases by hand, severity override
by hand, team creation and editing by hand, video inspection with real footage, notification content, behaviour
under real public traffic, and the signed-media/retention changes in the working tree beyond their own unit tests.

---

## 18. Storage and maintenance

- Docker's disk image lives at `D:\DockerData\DockerDesktopWSL\disk\docker_data.vhdx` (about 23.5 GB). Docker
  Desktop's disk image grows but does not shrink by itself; reclaiming Windows space needs a compaction with
  Docker shut down.
- Large items: Docker images (`ollama/ollama` 8.7 GB, the two API images 3.4–3.8 GB, PostgreSQL 0.4 GB), the
  Ollama model volume (1.9 GB), the Docker disk backup (`D:\paventra-docker-backup`, 11.6 GB) and a host
  Hugging Face cache (about 3 GB, including an unreferenced Qwen2.5-1.5B copy).
- A cleanup removed 15 unattached test-database volumes, unused build cache and a test image, recovering about
  7.1 GB inside Docker.
- Keep running only what is needed (one stack at a time), do not rebuild images without code changes, keep one
  backup rather than repeated copies, and rely on Docker Desktop's default bounded log rotation.

---

## 19. Licensing and decisions that belong to the owner

Engineering work prepared these but did not decide them (`docs/LICENSING_AND_DECISIONS.md`):

1. **Ultralytics YOLOv8 is AGPL-3.0.** Offering it to users over a network triggers source-offer obligations.
   Choices: publish the whole project under AGPL, buy an Ultralytics enterprise licence, keep detection private,
   or replace the detector. The public edition avoids the runtime entirely (detection off, packages omitted).
2. **RDD2022 dataset licence** was not confirmed; the owner should read the dataset record before commercial or
   public use of the trained weights.
3. **Project licence:** the repository has no `LICENSE` file yet.
4. **Privacy policy choices:** retention period, photo visibility, whether to show a notice and what contact to
   publish.
5. **OpenStreetMap tiles** are free for light use under their usage policy; heavy public use needs another
   provider or self-hosting.
6. Third-party notices are listed in `frontend/public/THIRD_PARTY_NOTICES.txt` **(uncommitted)**.

---

## 20. Known limits

- The public demo depends on the laptop being on; the quick-tunnel address changes at every restart.
- A 3B local language model is small; its answers can be wrong even when cited and must be checked.
- First Copilot answer after a model restart is slow (30–60 s).
- No self-service data-deletion or account-deletion workflow yet.
- Live-data questions cover a fixed, whitelisted set; anything else is answered "not available" by design.
- Quick tunnels do not support server-sent events (`/notifications/stream` is unused by the UI).
- Hot reload of the model weights, multi-region hosting and high availability are out of scope.
- The public image still carries CPU PyTorch (about 1.7 GB) for the Copilot's embedding model; a BM25-only
  public build would be smaller.

---

## 21. How the project got here

1. **Original project** (`D:\Paventra`): the application plus the RDD2022 big-data analysis work.
2. **Integration and hardening:** hotspots and the Copilot merged; security hardening, rate limits, fail-closed
   storage, schema-aware readiness; PostgreSQL support and Alembic migrations; a licensing review.
3. **Docker route:** a one-container demo stack with PostgreSQL, the frontend served by the API, OpenCV libraries
   fixed in the image, secrets kept outside the repository.
4. **Free deployment research:** the zero-cost architecture decision (laptop plus free tunnel).
5. **Copilot overhaul:** the live-data router, honest answer modes and the free local language model.
6. **Docker recovery:** a full C: drive broke Docker's virtual disk; space was freed, Docker's disk moved to D:,
   data verified intact and a verified backup kept.
7. **Public edition and storage optimisation:** an isolated synthetic public stack with a Cloudflare quick
   tunnel, and the storage cleanup described above.

---

## 22. Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| Browser says connection refused on `127.0.0.1:8001` | The stack is not running or a different stack holds the port; use `Status-Paventra.ps1`, start the wanted mode |
| `/api/ready` shows `model_available: false` | Expected in the public edition; in the private edition check the weights file and `MODEL_ENABLED` |
| Copilot shows "Passages only" | No language model configured or the Ollama container is down; run `Enable-LocalLLM.ps1` |
| First Copilot answer is very slow | The model is loading into GPU memory; wait up to a minute |
| Docker says `daemon.json is invalid … bus error` | The C: drive is full; free space, restart Docker Desktop (this happened once; configuration was not corrupt) |
| "No space left on device" | Free C:, keep Docker's disk on D:, and avoid downloading large models to C: |
| Public URL changed | Quick-tunnel addresses are random per start; read the new one from the tunnel log |
| Two Ollama containers use all GPU memory | Run one stack at a time |

---

## 23. Glossary

- **BM25:** keyword ranking used with embeddings in hybrid search.
- **BDA:** big-data analytics on the RDD2022 dataset.
- **DBSCAN:** density-based clustering used for hotspots.
- **dHash:** a perceptual image fingerprint used to spot duplicate photos.
- **Embedding:** a vector representing a text's meaning, used for similarity search.
- **Fuzzy inference (Mamdani):** rule-based reasoning with degrees of truth, used for the priority score.
- **Grounding score:** how strongly a generated answer is supported by the cited passages.
- **Hotspot:** a cluster of nearby open reports.
- **Mode (Copilot):** `live_data`, `generated`, `passages_only` or `unavailable`.
- **Ollama:** a local server that runs language models.
- **RAG:** retrieval-augmented generation: look up sources first, then answer only from them.
- **RDD2022:** the multi-country Road Damage Dataset used to train the detector.
- **Quick Tunnel:** a free, account-less Cloudflare HTTPS tunnel to a local port.
- **VHDX:** the virtual disk file in which Docker Desktop stores images, containers and volumes.
- **YOLOv8:** a real-time object-detection model.
