# Paventra

**AI-assisted road-damage reporting and repair management.**

A citizen photographs a pothole or crack. A YOLOv8 model detects it, a fuzzy-logic engine scores how urgent it is
and explains why, a coordinator reviews and assigns a repair team, and the team uploads proof of the fix. The
citizen can follow the report by reference number the whole way. A person always makes the final decision: the
model proposes, a coordinator decides, and every override is audited.

**Licence:** free software under the [GNU AGPL-3.0](LICENSE). Anyone may use, modify and host it, provided that
users of a hosted copy are offered its source (the app links to this repository). Third-party licences, datasets and
model weights are listed in [`frontend/public/THIRD_PARTY_NOTICES.txt`](frontend/public/THIRD_PARTY_NOTICES.txt) and
[`docs/LICENSING_AUDIT.md`](docs/LICENSING_AUDIT.md). The trained YOLO weights, sample photographs and the FHWA PDF are
deliberately **not** in this repository: run `python ml/weights/download_weights.py` to fetch the weights, and supply your
own road photographs (for example through `E2E_IMAGE`) and Copilot documents.

| | |
|---|---|
| **Frontend** | React 19, Vite, TypeScript, Tailwind CSS 4, react-router 7, TanStack Query, Leaflet maps |
| **Backend** | FastAPI, async SQLAlchemy, Alembic migrations, Pydantic v2 |
| **Database** | SQLite for development, PostgreSQL for production |
| **AI / ML** | YOLOv8n object detection (Ultralytics, trained on RDD2022), scikit-fuzzy Mamdani inference, perceptual-hash duplicate detection, DBSCAN hotspots, RAG Copilot |
| **Auth** | JWT access and refresh tokens, bcrypt, email and password plus optional Google sign-in |
| **Tests** | pytest, Node test runner (frontend units), Playwright browser tests, axe accessibility scans |

---

**For a complete, beginner-friendly walkthrough + 25 interview Q&As, see [`docs/PROJECT_EXPLANATION_GUIDE.md`](docs/PROJECT_EXPLANATION_GUIDE.md).**

## Contents

1. [What is in this repository](#1-what-is-in-this-repository)
2. [How a report moves through the system](#2-how-a-report-moves-through-the-system)
3. [Roles and pages](#3-roles-and-pages)
4. [Run it](#4-run-it)
5. [Configuration](#5-configuration)
6. [The AI and ML components](#6-the-ai-and-ml-components)
7. [Optional features (off by default)](#7-optional-features-off-by-default)
8. [Architecture](#8-architecture)
9. [API overview](#9-api-overview)
10. [Security model](#10-security-model)
11. [Tests and continuous integration](#11-tests-and-continuous-integration)
12. [Deployment](#12-deployment)
13. [Known limits](#13-known-limits)
14. [Adding features without breaking the site](#14-adding-features-without-breaking-the-site)
15. [Branches and merging](#15-branches-and-merging)
16. [Troubleshooting](#16-troubleshooting)

---

## 1. What is in this repository

| Area | What it is | Status |
|---|---|---|
| Reporting | Guest or citizen photo and GPS report, public tracking by reference, single-use claim token | Complete, tested |
| Detection | YOLOv8n finds damage in the photo (classes D00, D10, D20, D40) | Complete, tested. **No accuracy figure has been measured** (see [limits](#13-known-limits)) |
| Prioritisation | Fuzzy engine gives a 0-100 priority and a readable explanation | Complete, tested against a golden file |
| Coordinator console | Dashboard, report queue, verify / override / reject / assign, map, inspections, teams (create, edit, deactivate), notifications, analytics | Complete, tested |
| Admin governance | `/coordinator/admin` account management (create, change role, activate/deactivate), non-secret config snapshot, retention preview, audit log, admin-only report deletion with media cleanup | Complete, tested |
| Privacy controls | `/privacy` live policy notice, private HMAC-signed photo links in production, exact GPS omitted from `/track/{ref}`, configurable retention policy pending owner approval | Complete, tested |
| Repair workflow | Team sees its own jobs, starts, uploads proof, marks complete; coordinator verifies and resolves | Complete, tested end to end in a real browser |
| Live notifications | A bell with an unread count in every signed-in header, pop-ups that arrive without a reload, and the count in the tab title. Coordinators hear about new reports, finished repairs and started work; crews hear about new work orders, reassignment, send-backs and verification; citizens hear about status changes | Complete, tested in two real browser windows |
| Video inspections | Upload a survey video, extract frames, detect damage, drop repeated sightings of one defect | Present in the code and covered by backend tests |
| Duplicate detection | Distance, time, damage type and image similarity decide whether two reports are the same defect | Complete, tested |
| BDA pages | A stored snapshot of an offline Spark analysis of the RDD2022 India dataset | Static snapshot, nothing recomputed |
| Hotspot analysis | DBSCAN groups nearby open reports into ranked hotspots on the map | Optional, off by default |
| AI Copilot | Retrieval-augmented assistant that answers from documents you provide, with citations, and drafts work orders for review | Optional, off by default |

---

## 2. How a report moves through the system

```
Citizen reports (photo + GPS, no account needed)
  -> YOLOv8n detects the damage (four RDD2022 classes: D00, D10, D20, D40)
  -> severity estimated from the detection geometry (provisional: a photo cannot measure depth)
  -> duplicate check against nearby reports (distance, time, type, image hash)
  -> fuzzy priority score 0-100 with a readable explanation (23 Mamdani rules)
  -> Coordinator reviews: verify, override with a reason, reject, or assign to a repair team
  -> Repair team starts the job and uploads completion proof
  -> Coordinator verifies and resolves; the citizen follows progress by reference number
```

Report statuses: `submitted`, `under_review`, `verified`, `assigned`, `in_progress`, `pending_verification`,
`resolved`, `rejected`. Every status change is written to a history table, and overrides record who changed what
and why.

If the model is disabled or finds nothing, the report takes the **manual field review path**: it is still saved and
tracked, and a coordinator assesses it by hand.

---

## 3. Roles and pages

| Role | Signs in | Can |
|---|---|---|
| Guest | no | submit a report, track one by reference, claim it later with a single-use token |
| Citizen | `/login` | everything a guest can, plus **My reports** |
| Coordinator | `/login` | dashboard, review and prioritise reports, map, inspections, repair teams, analytics, BDA pages |
| Repair team | `/login` | their own assigned work orders: start, upload proof, mark complete |
| Admin | `/login` | everything a coordinator can, plus admin-only actions |

Everyone signs in at `/login`. The account's role decides where it lands: coordinators and admins go to
`/coordinator`, repair teams to `/team/jobs`, citizens to `/my-reports`. Self-registration only ever creates
citizens; staff accounts come from seeding or from an admin. The API enforces authorisation on every request, not
the page the user happens to see.

**Pages worth showing**

- Public: `/` home, `/report` guest reporting, `/track` tracking by reference, `/privacy` live privacy & data notice,
  `/how-it-works`, `/road-intelligence`, `/lifecycle`
- `/coordinator` dashboard, with `reports` (queue with the **fuzzy explanation** and admin-only delete), `map`,
  `inspections`, `teams` (create/edit/deactivate), `notifications`, `analytics` (including **BDA** pages),
  `copilot` (when enabled), and `admin` (admin-only governance)
- `/team/jobs` repair work orders: newest assignment first, summary counts, filters (open / awaiting check / completed),
  search, sort (newest, priority, target date, severity), overdue and "new" markers, directions, and the coordinator's
  reason when a repair is sent back. `/my-reports` citizen history

**Live notifications.** The server pushes each notification to the open browser over a Server-Sent Events stream
(`GET /api/v1/notifications/stream`, authenticated with the normal bearer token) and also stores it, so nothing is lost
when a page is closed. An event is sent only after the database commit, so a rolled-back change is never announced.
The browser reconnects with a growing delay, restarts a connection that has gone silent (for example after the laptop
sleeps), and polls every 30 seconds while the stream is down. `GET /api/v1/notifications` lists the stored ones.
Desktop alerts are optional and ask permission first.
- `/api/docs` interactive API documentation (enabled in local/dev; disabled by default in production)

---

## 4. Run it

Requires Python 3.12 and Node 20 or newer.

```powershell
# Backend
cd backend
python -m venv .venv ; .\.venv\Scripts\Activate.ps1
pip install torch torchvision --extra-index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt -c constraints.txt   # constraints.txt pins versions pip can resolve
Copy-Item .env.example .env        # then edit it: see "Configuration"
python -m app.seed                 # creates a coordinator, three teams and a repair-team user
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

# Frontend (second terminal)
cd frontend
npm install
npm run dev                        # http://localhost:5173, proxies /api and /uploads to :8000
```

- Open <http://localhost:5173>. Use **port 5173** if you use Google sign-in, because that is the origin registered
  with Google.
- `python -m app.seed` never uses a built-in password. In a local environment it generates one and prints it
  **once**; otherwise set `SEED_COORDINATOR_PASSWORD` and `SEED_TEAM_PASSWORD`. Set `SEED_ADMIN_PASSWORD` to also
  create an admin. Seeding is idempotent: existing accounts and passwords are never changed.
- API docs: <http://127.0.0.1:8000/api/docs>. Health: `/api/health`. Readiness: `/api/ready`.
- The trained weights are in `ml/weights/rdd2022_yolov8n.pt`. `ml/weights/download_weights.py` can fetch them again
  if the file is lost.
- The first time the backend starts, the model takes a few seconds to load. `/api/ready` reports whether the
  database is connected and the model is available.

---

## 5. Configuration

Local settings live in two gitignored files. Nothing secret is committed. The complete list, with comments, is in
`backend/.env.example`.

| File | Setting | Notes |
|---|---|---|
| `backend/.env` | `SECRET_KEY` | strong random value; a weak or placeholder key is refused. With `ENVIRONMENT=development` a missing key falls back to a random per-process key, so sessions end when the API restarts |
| | `ENVIRONMENT` | `development` locally; anything else requires a strong `SECRET_KEY` |
| | `DATABASE_URL` | defaults to SQLite `backend/paventra.db`; set a PostgreSQL URL for production |
| | `GOOGLE_OAUTH_ENABLED`, `GOOGLE_CLIENT_ID` | Google sign-in. Only the **client ID** is needed (the ID token is verified with Google); no client secret |
| | `CORS_ORIGINS` | JSON list of browser origins allowed to call the API |
| | `MODEL_ENABLED`, `MODEL_WEIGHTS_PATH` | turn detection on or off, and where the weights are |
| | `HOTSPOT_ANALYSIS_ENABLED` | hotspot feature switch |
| | `AI_COPILOT_ENABLED`, `LLM_*`, `COPILOT_*` | Copilot switch and model settings |
| `frontend/.env` | `VITE_GOOGLE_CLIENT_ID` | fallback only, used if `/auth/config` cannot be reached |

**Google sign-in:** the origin you open (for example `http://localhost:5173`) must be listed under **Authorized
JavaScript origins** for that client in Google Cloud Console, otherwise Google answers `origin_mismatch`. The server
decides whether Google is on. If it reports it disabled, the page shows "Google OAuth is not configured on this
deployment" and email sign-in still works.

**Keys and passwords** go only in `backend/.env` and the environment, never in the code or in chat, and are never
logged.

---

## 6. The AI and ML components

### 6.1 Damage detection (deep learning)

`ml/inference/detector.py` wraps a YOLOv8n checkpoint trained on RDD2022 with four classes: D00 longitudinal crack,
D10 transverse crack, D20 alligator crack, D40 pothole. The backend runs it on every uploaded photo
(`app/services/vision/`). `ml/inference/severity.py` turns the detection geometry into a provisional severity.

- A photo cannot measure depth, so severity is a **provisional estimate** and a human verifies it.
- RDD2022 also defines D43, D44 and D50; the checkpoint cannot report them.
- `ml/evaluation/evaluate.py` computes per-class precision and recall on a labelled split, but the split is not
  bundled, so it has not been run here. **No accuracy number exists yet.**

### 6.2 Fuzzy priority engine (soft computing)

`backend/app/services/prioritization/fuzzy_engine.py` is a Mamdani fuzzy inference system built with scikit-fuzzy.

- **Inputs:** severity (0-10), traffic (0-10), time open in days (0-365), safety hazard (0-10).
- **Output:** a priority score 0-100 in five tiers: low (under 25), medium (25-50), medium-high (50-70),
  high (70-85), critical (85 and above).
- **23 rules.** The memberships and rules are a single source of truth: the rule activations, the explanation shown
  to coordinators and the public `/analytics/fuzzy-metadata` endpoint are all derived from them, so documentation
  cannot drift from behaviour.
- A golden regression file guards the scoring. A change to how reports are scored is a product decision, not a
  refactor.

### 6.3 Duplicate detection

`app/services/duplicate_detection/detector.py` combines great-circle distance, time difference, damage type, report
status and a 64-bit perceptual image hash (dHash, Hamming distance). It separates four situations: repeated video
frames of one defect, repeated survey sightings, several citizens reporting the same defect, and different nearby
defects that must stay separate. Coordinators can confirm or reject a suggested link.

### 6.4 Video inspections

`app/services/vision/video_inspection.py` extracts frames from an uploaded survey video, runs the detector on each,
attaches GPS from a synchronised track when one is given, and removes repeated sightings so one defect becomes one
repair case.

### 6.5 Big-data analytics (BDA) pages

`bda/outputs/` holds precomputed results of an offline Apache Spark analysis of the RDD2022 India dataset (dataset
summary, class distribution, bounding-box statistics, preprocessing, benchmark, records). The BDA pages serve this
stored snapshot. The raw dataset and the Spark pipeline are **not** part of this repository, and nothing is
recomputed at run time.

---

## 7. Optional features (off by default)

Both features follow the same rules: **off by default**, additive only (new endpoints, new services, additive
migrations), and with the switch off the site behaves exactly as before. Each has its own tests.

### 7.1 Hotspot analysis

Groups nearby open reports into **hotspots** on the coordinator map, so a coordinator can see where damage
concentrates instead of reading a flat list. Classical unsupervised ML: no model download and no network.

- **Method:** DBSCAN on great-circle distance in metres, in `backend/app/services/analytics/hotspots.py`, built on
  scipy's k-d tree. DBSCAN fits because the number of hotspots is unknown, isolated reports should stay unclustered
  instead of being forced into a group, and clusters can follow a road. The tests compare it with scikit-learn's
  DBSCAN (identical noise set and identical clusters on core points).
- **What it shows:** per hotspot, the report count, open count, the **sum of the official priority scores of its
  open reports** (the ranking), the worst score, the oldest open report and the severity mix.
- **What it does not do:** it never computes or changes a priority. Confirmed duplicates, reports without
  coordinates and (by default) resolved or rejected reports are left out.
- **Switch:** `HOTSPOT_ANALYSIS_ENABLED=true` in `backend/.env`. Tunables: `HOTSPOT_EPS_METERS` (150),
  `HOTSPOT_MIN_REPORTS` (3).
- **API:** `GET /api/v1/analytics/hotspots?eps_m=&min_reports=&include_closed=` (coordinator and admin only). Off, it
  returns `{"enabled": false, "hotspots": []}`.
- **Measured:** `python backend/hotspot_eval/run_eval.py` plants known clusters in synthetic maps. It recovered all 8
  planted clusters in every setting (adjusted Rand index 0.996 to 1.0) and clustered 50,000 points in 1.2 s. **This
  is synthetic data**: real reports follow roads and are not Gaussian blobs, and there is no labelled real hotspot
  data. It shows the implementation is correct and fast, not that it finds the hotspots a road engineer would.

### 7.2 AI Copilot

A coordinator-facing assistant that answers road-maintenance questions **only from documents you provide**, shows
its sources, and drafts work orders for human review. It is a retrieval-augmented generation (RAG) pipeline, not a
general chatbot. The detector and the fuzzy engine stay the only authority for severity and priority; the Copilot
never sets them, never assigns a team and never approves anything.

```
documents (PDF/txt/md) -> extract text -> chunk (900 chars, page-aware) -> local embeddings (MiniLM, 384-d)
  -> store (SQLite/PostgreSQL tables) -> hybrid retrieval (dense + BM25, reciprocal rank fusion)
  -> relevance cut-off (cosine >= 0.30) -> optional LLM -> citation validation -> cited answer
```

**Guarantees enforced in code and tested:**

- Nothing relevant retrieved: a fixed "not found" answer, and the model is not called.
- No model configured: the cited passages only.
- The model must cite retrieved sources. Invalid citations are removed, and an answer with no valid citation is
  withheld. The model may answer `INSUFFICIENT`.
- Provider failures degrade to passages. Unsupported advice is labelled "Suggestion (not stated in the sources)".
- Personal data (submitter identity, emails, phone numbers) never reaches the model.
- A work-order draft is returned, never saved, and its priority is copied from the database.

**Settings** (`backend/.env`):

| Setting | Default | Meaning |
|---|---|---|
| `AI_COPILOT_ENABLED` | `false` | master switch. Off: every `/copilot` route except `/copilot/status` answers 404 and the UI hides it |
| `COPILOT_EMBEDDING_MODEL` | `sentence-transformers/all-MiniLM-L6-v2` | runs locally on CPU, no API cost (about 90 MB, downloaded on first use) |
| `COPILOT_MIN_SCORE`, `COPILOT_TOP_K`, `COPILOT_HYBRID_SEARCH` | `0.30`, `5`, `true` | retrieval behaviour |
| `LLM_PROVIDER` | `none` | `none` = passages only; `openai_compatible` = Groq, Ollama, OpenAI, Gemini and similar |
| `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` | Groq URL, `llama-3.3-70b-versatile`, empty | your own key goes in `backend/.env` only. A local Ollama (`http://localhost:11434/v1`) needs no key |

```powershell
cd backend
pip install -r requirements.txt -c constraints.txt    # includes sentence-transformers and pypdf
python -m app.services.copilot.cli ingest             # reads knowledge/corpus (metadata from sources.json)
# set AI_COPILOT_ENABLED=true in backend/.env, restart the API, sign in as a coordinator, open "Copilot"
python copilot_eval/run_eval.py                       # reproducible retrieval evaluation
```

**API** (coordinators and admins; 20 questions per minute per user): `GET /copilot/status`,
`GET|POST /copilot/documents`, `DELETE /copilot/documents/{id}` (admin), `POST /copilot/search`,
`POST /copilot/ask`, `POST /copilot/reports/{id}/ask`, `POST /copilot/reports/{id}/work-order-draft`. Uploads: PDF,
`.txt`, `.md`, up to 15 MB. Two additive tables, `knowledge_documents` and `knowledge_chunks` (migration `0004`).

**Measured:** one public-domain FHWA manual (49 pages, 73 passages) and 18 questions written from it, so this is a
smoke test, not a benchmark. Hybrid retrieval: recall@1 0.50, recall@3 0.67, recall@5 0.89, MRR 0.63 (dense only:
0.28, 0.67, 0.72, 0.47), about 7 ms per query on CPU. All 6 off-topic questions were refused at the 0.30 cut-off.
Hybrid search was added after looking at the dense-only misses, so the gain is probably optimistic. **Generation
quality (faithfulness, citation correctness, tokens, cost) has not been measured**: it needs a real model.

**Not built:** an LLM tool-calling agent, multilingual report analysis, saving and approving drafts as work orders,
MLflow and cost tracking. Only one manual is bundled; further public documents are listed in
`knowledge/corpus/sources.json`.

---

## 8. Architecture

```
backend/app/
  main.py                FastAPI app, middleware, startup
  api/v1/                auth, reports, inspections, teams, notifications, analytics, audit, bda,
                         media (signed/authorized), admin, privacy (+ hotspots, copilot)
  core/                  config (validated settings), security (JWT, bcrypt), deps (role guards),
                         media_signing (HMAC URLs), rate limiter
  models/ schemas/       SQLAlchemy models and Pydantic schemas
  services/              vision, prioritization (fuzzy), duplicate_detection, geospatial, media, notifications,
                         storage, analytics (+ copilot)
  seed.py                idempotent demo accounts
backend/migrations/      Alembic (0001 initial, 0002 google_id and claim_token, 0003 assessment columns, 0004 Copilot knowledge base)
ml/                      inference wrapper, evaluation script, weights, dataset preparation
frontend/src/            pages, components, features/auth (AuthContext and role routing), lib (API client)
analytics/               batch-analytics fixtures and a synthetic fuzzy benchmark
bda/outputs/             precomputed Spark results served by the BDA pages
e2e/                     Playwright browser tests
docs/                    AI_ROADMAP.md (ranked plan for next AI features), screenshots
.github/workflows/       CI
```

**Data model:** `User`, `RepairTeam`, `Report`, `MediaAsset`, `ReportStatusHistory`, `RepairAssignment`,
`FuzzyPriorityAssessment`, `DuplicateLink`, `InspectionJob`, `InspectionFrame`, `Notification`, `AuditEvent`.

**Database:** SQLite file `backend/paventra.db` by default (gitignored). Set `DATABASE_URL` for PostgreSQL. Tables
are created on startup; Alembic migrations in `backend/migrations` handle production upgrades. Uploaded files are
stored on local disk unless Supabase storage is configured.

---

## 9. API overview

All routes are under `/api/v1`. Interactive documentation: `/api/docs`.

| Group | Examples | Who |
|---|---|---|
| Auth | `GET /auth/config`, `POST /auth/register`, `POST /auth/login`, `POST /auth/google`, `GET /auth/me` | public / signed in |
| Reports | `POST /reports` (guest or citizen), `GET /reports/track/{ref}` (no exact GPS/email), `POST /reports/claim`, `GET /reports/my` | public / citizen |
| Triage | `GET /reports`, `GET /reports/{id}`, `PATCH /reports/{id}/status`, `POST /reports/{id}/override`, `POST /reports/{id}/assign`, `GET /reports/map/markers`, duplicate review | coordinator, admin |
| Media | `GET /media/{folder}/{filename}` (HMAC-signed link or authorized role; `/uploads` disabled in production) | signed / authorized |
| Admin & Deletion | `GET/POST/PATCH /admin/users`, `GET /admin/config`, `GET /admin/audit`, `GET /admin/retention/preview`, `DELETE /reports/{id}` | admin only |
| Privacy | `GET /privacy/policy` (live non-secret privacy & retention disclosure) | public |
| Repair | `GET /teams/my-jobs`, `POST /reports/{id}/completion` | repair team |
| Inspections | `POST /inspections`, `GET /inspections/{id}`, `GET /inspections/{id}/frames` | coordinator, admin |
| Analytics | `GET /analytics/summary`, `/analytics/trends`, `/analytics/fuzzy-metadata`, advanced analytics | coordinator, admin (fuzzy-metadata is public) |
| BDA | `GET /bda/dataset-summary`, `/bda/class-distribution`, `/bda/benchmark`, `/bda/records`, and others | coordinator, admin |

Role checks use `require_coordinator` (coordinator and admin) and `require_admin` in `app/core/deps.py`.

---

## 10. Security model

- bcrypt password hashing. Short-lived access tokens plus refresh tokens with their own type claim, so a refresh
  token cannot call the API.
- Roles are read from the database on every request, so a role change or deactivation takes effect immediately.
- A rejected or expired token ends the UI session and returns the user to sign in.
- Per-IP and per-account rate limits. Upload type and size checks. Free-text length limits at the API boundary.
- Single-use hashed claim tokens for guest reports. Explicit CORS origins, methods, and headers.
- Security response headers middleware (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`,
  `Permissions-Policy`, `Cross-Origin-Opener-Policy`, `Content-Security-Policy`, and `HSTS` over HTTPS).
- In production (`PUBLIC_UPLOADS_ENABLED=false`, `ENABLE_API_DOCS=false`), `/uploads/` and `/api/docs` return `404`;
  photos require authorized access or short-lived HMAC-signed `/api/v1/media/...` links.
- Bounded upload reads (`max_bytes + 1`), decompression-bomb pixel caps, video container signature checks, and
  JSON validation for GPS tracks prevent memory DoS and invalid file uploads.
- Public `/api/v1/reports/track/{ref}` omits exact GPS coordinates and submitter contact details.
- Admin-only `DELETE /api/v1/reports/{id}` cleans dependent records transactionally, deletes stored media files,
  and logs only reference/count/reason without retaining PII.
- Google sign-in verifies the ID token with Google and needs only the client ID, never a client secret.
- Audit events record who did what to which report. The Copilot logs the action and question length, never the
  question text.
- A weak, missing or placeholder `SECRET_KEY` is refused outside development. A secret scan runs in CI.

---

## 11. Tests and continuous integration

```powershell
cd backend ; python -m pytest tests -q                  # backend
cd frontend ; npm test ; npx tsc -b ; npm run lint ; npm run build
# browser tests (need the stack running; see e2e/helpers.py for the environment variables)
python -m pytest e2e -q
```

**Latest verified results, no-Docker route (2026-12-22, branch `integration/hotspots-copilot`, Windows, SQLite, real YOLOv8 CPU):**

| Check | Result |
|---|---|
| Backend full suite (`pytest`) | **472 passed, 6 skipped, 2 `xfail`, 0 failed**; `pip check` clean |
| Browser E2E (Playwright + real Chrome, axe-core on every public and coordinator page, Copilot and Hotspots on, `fake_llm_server`) | **76 passed, 2 skipped** (expected feature-off checks), **0 failed** |
| Frontend | TypeScript clean, **18/18 unit tests**, production build OK, lint has warnings only (no errors) |
| Lighthouse (home, report, login, track) | accessibility **100**, best practices **100**, SEO **100**, performance **95 to 99** (home 98 on repeat runs) |
| Load test (`autocannon`, 50 connections, 10 s) | `/api/health` ~1350 req/s, `/` ~530 req/s, static JS ~410 req/s; **0 errors, 0 non-2xx**; p99 under 230 ms |
| Full lifecycle smoke test (real YOLO, submit, verify, assign, complete, track, audit, hotspots, role guards) | **20/20**, on `localhost` and through the public tunnel |
| Secrets | `check_secrets.py` passed; `gitleaks` over all 17 commits and the working tree: no leaks (config in `.gitleaks.toml`) |
| Backup | `scripts/host/Backup-Hosted.ps1`: SQLite online backup, `integrity_check` ok, uploads zipped |

Not verified: Google sign-in end to end (needs the tunnel address registered in Google Cloud Console), and the public
address changes whenever the tunnel restarts.

Earlier results with Docker (kept for reference):

**Latest verified results (2026-12-17, branch `integration/hotspots-copilot`, Windows + Docker Desktop Linux container + disposable PostgreSQL 16):**

| Check | Result |
|---|---|
| Backend full suite (`pytest` on real PostgreSQL 16) | **395 passed, 2 `xfail`, 0 failed** inside `paventra-api:public` (no `ultralytics`/weights) + **45 passed, 0 failed** for local-only `ml/` & `Dockerfile` checks inside `paventra-api:local` (**440 passed, 2 `xfail`, 0 failed** total) |
| Browser E2E (`pytest e2e` against `paventra-api:public` + PostgreSQL 16 + Hotspots + Copilot + `fake_llm_server`) | **76 passed, 2 skipped** (expected feature-off checks), **0 failed** — covers auth roles, citizen/coordinator manual severity + fuzzy priority, crew completion, admin governance/deletion, signed media, `/privacy` + `/THIRD_PARTY_NOTICES.txt`, BDA tabs, CSV export, and accessibility |
| Frontend (`npm run typecheck`, `lint`, `test`, `build`, `audit`) | TypeScript clean, `oxlint` 0 errors (warnings only), **14/14 unit tests passed**, Vite production build succeeded, `npm audit --omit=dev`: **0 vulnerabilities** |
| Hardened Docker demo stack (`http://127.0.0.1:8001`) | Rebuilt & healthy; PostgreSQL (`0004_add_knowledge_base`, `up_to_date: true`), YOLO inference verified live (`D40`, `model_available=true`, ~1.5 s), signed media `200` / unsigned `403`, `/uploads/` & `/api/docs` `404`, security headers live; stop & restart recovery verified (`Stop-Paventra.ps1 -IncludeContainers` → `Start-Paventra.ps1`) with DB rows & photo preserved |
| Live Copilot + local Ollama (`qwen2.5:3b-instruct`, GPU) | Verified read-only inside container: live-data queries (`reports`, `status`, `inspections`, `team workload`, `resolution time`, `overdue`, `hotspots`), `unavailable` cost refusal, real `all-MiniLM-L6-v2` RAG + Ollama answer (`mode=generated`, `grounding=1.0`, `[S1]`, `618 ms`), unsupported refusal (`no_context`). Memory together: `api` ~450 MiB, `ollama` ~925 MiB (+2.2 GB VRAM), `db` ~29 MiB. |
| Secret scan & licence audit | `scripts/ci/check_secrets.py` passed; container Python scan (`108` pkgs): only `ultralytics` & `ultralytics-thop` are `AGPL-3.0`; npm walk: `react-leaflet` & `@react-leaflet/core` are `Hippocratic-2.1`; RDD2022 Figshare page verified `CC BY 4.0`; `sample-test/` EXIF/provenance unconfirmed (excluded from Docker image). See [`docs/LICENSING_AND_DECISIONS.md`](docs/LICENSING_AND_DECISIONS.md). |
| Launch gate & public HTTPS deployment (`-Mode public`) | `Start-Paventra.ps1`, `Status-Paventra.ps1`, `Stop-Paventra.ps1`, `Invoke-LaunchGate.ps1` verified across `-Mode local` & `-Mode public` (isolated `paventra_public_demo_*` volumes + real data backed up to `%USERPROFILE%\.paventra\backups\real-data-2026-12-17\`); `Invoke-LaunchGate.ps1 -Mode public` passed 13/13 checks (synthetic isolation + zero `ultralytics`/`.pt` weights); live Cloudflare Quick Tunnel HTTPS end-to-end verification (`https://*.trycloudflare.com`, 11 Chromium + API checks + `db`/`api` container restart persistence + signed/tampered media checks) passed with 0 console errors and 0 server 5xx responses. |
| **Not executed on external paid hosts** | Paid Render/Vercel/Supabase/Google OAuth deployment, GitHub Actions runner execution, `pip-audit`, and independent held-out YOLO accuracy benchmark. |

The browser journeys need the **model enabled**: the fuzzy priority panel only exists when the detector produced an
assessment, and with `MODEL_ENABLED=false` every report goes to manual review (three journeys fail by design). CI
therefore starts the backend with the model on; the weights are tracked in git.

The browser tests sign every role in through the real form and cover public navigation, guest reporting and
tracking, the full coordinator, repair-team, resolved workflow, route protection, session persistence, logout,
expired sessions, accessibility (axe, WCAG 2 A and AA) and every BDA tab. One intermittent failure was seen (see
[Troubleshooting](#16-troubleshooting)); its cause is unknown.

**CI** (`.github/workflows/ci.yml`) runs a secret scan, the backend tests, the frontend checks and the browser tests.
**The workflow has not been run on GitHub yet**, so treat it as untested until it has.

---

## 12. Deployment

**No Docker needed (current route).** The server runs directly on Windows in production mode, with a persistent SQLite
database and the built frontend, and is published on a free HTTPS address with a Cloudflare Quick Tunnel:

```powershell
cd frontend ; npm ci ; npm run build ; cd ..                     # once, builds frontend/dist
powershell -ExecutionPolicy Bypass -File scripts\host\Start-HostedDemo.ps1 -Python <path-to>\python.exe   # http://127.0.0.1:8001
powershell -ExecutionPolicy Bypass -File scripts\host\Start-Tunnel.ps1     -Python <path-to>\python.exe   # public https://*.trycloudflare.com address
powershell -ExecutionPolicy Bypass -File scripts\host\Stop-Tunnel.ps1                                      # take it offline again
powershell -ExecutionPolicy Bypass -File scripts\host\Stop-HostedDemo.ps1
```

Data and secrets stay outside the repository in `%USERPROFILE%\.paventra\hosted\`. The address changes on every tunnel
start, and Google sign-in needs that exact address listed under *Authorized JavaScript origins*
([`docs/GOOGLE_SIGNIN_SETUP.md`](docs/GOOGLE_SIGNIN_SETUP.md)). The scripts under `scripts/demo/` and the
`docker-compose*.yml` files are the optional Docker route below; nothing in the app depends on them.

**For the ₹0 laptop-hosted Docker deployment with isolated `-Mode local` vs `-Mode public` synthetic data, safe start/stop/status/launch-gate scripts, see [`docs/FREE_DEPLOYMENT.md`](docs/FREE_DEPLOYMENT.md).**
**For the paid-host architecture (Render/Vercel/Supabase), see [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md).**
**For licensing findings (AGPL-3.0, Hippocratic-2.1, Qwen Research vs Apache-2.0, RDD2022 CC BY 4.0) and public-GitHub IP-protection options, see [`docs/LICENSING_AND_DECISIONS.md`](docs/LICENSING_AND_DECISIONS.md).**

The route is a Docker image (`backend/Dockerfile`, built from the repository root) for the API, a managed PostgreSQL,
Supabase Storage for uploads and a static frontend on Vercel (`frontend/vercel.json`). `render.paid.yaml` describes the API
service (full AI stack, 2 GB or more). `render.yaml` is the free-plan demo edition (512 MB, synthetic data, no YOLO model or
Copilot), set up step by step in `docs/RENDER_FREE_DEPLOY.md`. The entrypoint runs `alembic upgrade head` before it starts the server. Deployed environments refuse to
start with a weak `SECRET_KEY`, a wildcard or local-only `CORS_ORIGINS`, or `STORAGE_BACKEND=supabase` without
credentials, and `/api/ready` is only healthy when the database answers and its schema is at the newest migration. The
root `.dockerignore` keeps `.env` files, databases and uploads out of the image, `pip` installs with
`constraints.txt` (the unconstrained requirements do not resolve), and the YOLO weights are checked against a pinned
SHA-256 at build time and before they are loaded. `docker-compose.yml` only starts a local PostgreSQL for development.

**Hosting status.** Not on a paid or permanent host. It is served from a laptop through a free tunnel (route above), so it is online only while that computer is on. The Docker image is only needed for a cloud host such as Render. Two limits to know before hosting:
video inspections are stored on local disk only, and rate limits are per process, so run a single instance.

---

## 13. Known limits

- **No detection accuracy has been measured.** The checkpoint is a small pre-trained model for four damage classes.
  A trustworthy number needs a labelled validation split that was not used for training.
- **Detection confidence does not reach the priority score.** A weak detection of a large box can outrank a
  confident detection of a small one. Changing this alters how reports are scored, so it needs a decision.
- Severity comes from 2-D box geometry. Depth cannot be known from a photo, so a human verifies.
- Duplicate detection uses a 64-bit perceptual hash and loads up to 500 candidates into memory.
- The fuzzy benchmark data is synthetic. The BDA pages show a stored snapshot; nothing is recomputed.
- Hotspot and Copilot results were measured on small or synthetic data (see section 7), and the Copilot's
  generation quality has not been measured.
- Uploaded files go to local disk unless Supabase storage is configured. Deployment and CI are untested.

`docs/AI_ROADMAP.md` ranks the next AI features with the evidence behind each.

---

## 14. Adding features without breaking the site

1. **Measure before changing.** Run `ml/evaluation/evaluate.py` on a labelled split first, so every later change
   has a baseline.
2. **Add, do not rewrite.** New capability goes in a new router under `backend/app/api/v1/` and a new service under
   `backend/app/services/`, registered in `main.py`. Existing endpoints and response shapes stay unchanged.
3. **Behind a flag.** Gate each feature with a setting such as `FEATURE_X_ENABLED=false`, so the site behaves exactly
   as before when it is off.
4. **Never silently change scoring.** Extend the golden file, never edit it.
5. **Schema changes through Alembic only**, additive (new nullable columns or tables), never destructive.
6. **Tests first.** Backend tests for the endpoint, a browser test for the visible change, then the full suites.

---

## 15. Branches and merging

| Branch | Contains |
|---|---|
| `main` | the working site (as of the baseline tag `baseline/main-2026-12-17`): reporting, detection, fuzzy priority, workflows, BDA snapshot pages |
| `feature/paventra-hotspots`, `feature/paventra-ai-copilot` | the two features on their own, kept for history (tags `baseline/feature-*`) |
| `integration/hotspots-copilot` | both features merged, plus the deployment hardening in section 12. Verified as in section 11. **Not yet merged into `main`** |

Nothing has been pushed. Both features are off by default, so the merged site behaves like `main` until a switch is turned on.


---

## 16. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| Login page says "Google OAuth is not configured" | `GOOGLE_OAUTH_ENABLED` or `GOOGLE_CLIENT_ID` is missing in `backend/.env`. Email sign-in still works |
| Google answers `origin_mismatch` | open the app on an origin listed under Authorized JavaScript origins (use port 5173) |
| No coordinator or repair-team accounts | run `python -m app.seed` and note the printed password, or set `SEED_*_PASSWORD` |
| Signed out every time the API restarts | `SECRET_KEY` is unset, so a random one is generated per process. Set a fixed value in `backend/.env` |
| Reports go to "manual field review" | the model is off or the weights are missing. Check `MODEL_ENABLED`, `MODEL_WEIGHTS_PATH` and `/api/ready` |
| Frontend cannot reach the API | the backend must be on port 8000, or set `PAVENTRA_API_URL` for the Vite proxy |
| Map tiles are blank | the map loads OpenStreetMap tiles and needs internet access |
| Browser test: "Review & Submit" stays disabled | seen in several consecutive full runs, then gone with no code change; cause unknown. Rerun, and report it if it recurs |
