# Paventra — Complete Project Explanation & Interview Guide

Welcome! This guide explains **everything in Paventra** in clear, plain English so you can walk into any
B.Tech project viva or technical interview and confidently explain **what it does, why each technology was chosen,
how data flows end to end, and how to answer tough follow-up questions**.

Every detail below comes directly from the actual code in `D:\Paventra_Final` — nothing is exaggerated or made up.

---

## 1. Overall Architecture in Simple Language

Think of Paventra as **one web application backed by a database, two local AI modules, and optional local LLM chat**:

```
   [Citizen / Coordinator / Crew / Admin Browser]
                       │
            HTTPS (Cloudflare Tunnel in public demo)
                       │
                       ▼
     [FastAPI Backend + Built React Frontend]  (Container: api, localhost:8001)
        ├── Serves the React website (HTML/JS/CSS from frontend_dist)
        ├── Handles REST API (/api/v1/...) & JWT login
        ├── Runs YOLOv8n road-damage detection + OpenCV
        ├── Runs Mamdani Fuzzy Priority Engine (scikit-fuzzy)
        ├── Runs Perceptual-Hash duplicate detection + DBSCAN hotspots
        ├── Runs RAG Copilot search (BM25 + MiniLM vectors)
        │
        ├──► [PostgreSQL 16 Database]          (Container: db, private)
        │       Stores users, teams, reports, history, audit logs,
        │       knowledge chunks & vectors
        │
        ├──► [Local Upload Storage Volume]     (Docker volume: demo_uploads)
        │       Stores report photos, completion photos, inspection videos
        │       (served via short-lived HMAC-signed URLs in production)
        │
        └──► [Optional Ollama Local LLM]       (Container: ollama, private, GPU)
                Runs qwen2.5:3b-instruct locally (₹0) to write cited
                sentences from retrieved guideline passages
```

**Why this architecture is simple and smart:**
- **Single-origin deployment in Docker:** The FastAPI backend serves the compiled React frontend (`backend/app/spa.py`). That means one container serves both the website and the `/api/v1/...` API from the same address (`http://127.0.0.1:8001`). There is no extra Nginx server to configure and no cross-origin (CORS) headache.
- **No microservices bloat:** Everything stays in one clean modular FastAPI app (`api/`, `services/`, `models/`, `core/`), while heavy offline tasks (PySpark batch analysis of 47,000+ dataset images) were run offline once and saved into `bda/outputs/` so web requests stay fast.
- **Zero-cost (₹0) stack:** PostgreSQL, file uploads, YOLOv8n, embeddings (`all-MiniLM-L6-v2`), and `qwen2.5:3b-instruct` (via Ollama) all run inside Docker on your laptop without paid cloud subscriptions or API keys.

---

## 2. Technology Stack & Why Each Technology Was Chosen

| Layer | Technology | Why it is used (and why not something else) |
|---|---|---|
| **Frontend UI** | **React 19 + TypeScript + Vite + Tailwind CSS 4** | React builds interactive multi-step forms and dashboards cleanly; TypeScript catches API shape bugs at compile time; Vite builds tiny lazy-loaded bundles per page (`React.lazy`); Tailwind speeds up responsive styling. |
| **Client Routing & State** | **React Router 7 + TanStack Query + Axios** | React Router handles public vs protected role routes (`/coordinator/*`, `/team/jobs`, `/my-reports`). TanStack Query caches API responses, handles loading/error states, and auto-refreshes stale lists when you mutate a report. |
| **Maps** | **Leaflet + React-Leaflet + OpenStreetMap + Nominatim** | Free, open-source interactive maps with no Google Maps billing key required. Used for the drag-pin location picker and coordinator hotspot map. |
| **Charts** | **Recharts** | Clean React charting library for analytics trends and BDA distributions. |
| **Backend API** | **Python 3.12 + FastAPI + Pydantic v2** | FastAPI is fast, asynchronous, validates every request/response automatically with Pydantic v2 schemas, and plays natively with Python AI/ML libraries (PyTorch, OpenCV, scikit-fuzzy). |
| **Database & ORM** | **PostgreSQL 16 + SQLAlchemy 2 (async) + Alembic** | PostgreSQL handles concurrent reads/writes and strict constraints safely in production; SQLite (`aiosqlite`) keeps local dev/testing zero-setup; Alembic manages versioned schema migrations (`0001` to `0004`). |
| **Computer Vision** | **Ultralytics YOLOv8n + OpenCV + Pillow** | YOLOv8n ("nano") is fast enough to run on CPU in ~1.5 seconds per image inside Docker while detecting 4 road damage classes. OpenCV reads image geometry and video frames; Pillow validates uploaded image headers/sizes safely. |
| **Severity & Priority** | **2D Geometry Heuristic + Mamdani Fuzzy Logic (`scikit-fuzzy`)** | A pure neural network only draws boxes — it cannot measure pothole depth from one photo, and municipal triage needs explainable rules combining severity, traffic, delay, and safety. Mamdani fuzzy rules produce an auditable `0–100` score + human-readable explanation. |
| **Duplicates & Hotspots** | **64-bit dHash + Haversine + DBSCAN (`scipy.spatial.cKDTree`)** | Haversine measures real curved-earth distance in meters; dHash checks visual similarity of photos quickly; DBSCAN finds arbitrarily shaped road-damage clusters along corridors without forcing a preset `k` like k-means. |
| **AI Copilot (RAG + Live Router)** | **PyPDF + `sentence-transformers/all-MiniLM-L6-v2` + BM25 + Ollama (`qwen2.5:3b-instruct`)** | Hybrid search (keyword BM25 + semantic embeddings) finds exact road-maintenance rules; a deterministic regex/SQL router answers live database counts without hallucinating; Ollama runs a 3B LLM locally for ₹0. |
| **Auth & Security** | **JWT (`python-jose`), bcrypt, HMAC-SHA256 media signing, in-memory rate limiter** | Stateless JWTs for API auth, slow salted `bcrypt` password hashing (offloaded to threads so the event loop never blocks), role checks read fresh from the DB every request, and HMAC signed URLs protect uploaded photos. |
| **Offline Big Data** | **Apache Spark (PySpark) snapshot + Pandas** | Demonstrates distributed aggregation on the RDD2022 dataset offline (`bda/`) and serves precomputed JSON/Parquet outputs fast without spinning up a heavy JVM inside the web server. |

---

## 3. Complete End-to-End Workflow (Photo Upload → Verified Repair)

Here is exactly what happens step by step when a citizen reports a pothole:

1. **Citizen submits a report (`POST /api/v1/reports`):**
   - On `/report`, the citizen uploads/takes a photo (JPEG/PNG/WebP, max 10 MB), pins the exact spot on the Leaflet map (using device GPS + drag-to-adjust + Nominatim reverse geocoding), optionally adds description/category/email, and reads the privacy notice (`/privacy`).
   - Backend validates text lengths, enforces per-IP & per-user rate limits, reads bounded bytes (`max_bytes + 1`), verifies real image bytes via Pillow (preventing fake extensions or decompression bombs), and saves the image with a random UUID filename via `StorageService`.
   - A unique public reference like `PAV-8F2A91BC` is generated. If the user isn't logged in, a random **single-use claim token** is created: the citizen sees it once, while only its **SHA-256 hash** is stored in the database.

2. **Automatic AI Pre-Screening (`assessment_pipeline.py`):**
   - **YOLOv8n** inspects the saved image and returns bounding boxes, classes (`D00`, `D10`, `D20`, `D40`), and confidences.
   - **2D Severity Estimator** converts those bounding boxes into a provisional `low`/`moderate`/`high`/`critical` estimate (`1–10` score) and flags ambiguous/high-impact cases as `REVIEW_REQUIRED`.
   - **Mamdani Fuzzy Engine** combines severity, road traffic exposure (inferred from `address_hint`, defaulting neutrally to `5.0`), days unresolved, and safety urgency (e.g., near a school/hospital) into a `0–100` priority score and saves a `FuzzyPriorityAssessment` row.
   - If the model is off or detects nothing, the report safely enters the **manual field review** path (`NO_DETECTIONS` / `PENDING_MODEL`) without crashing or faking detections.

3. **Public Tracking (`/track/PAV-XXXXXXXX`):**
   - Anyone with the `PAV-...` code can check status, provisional severity, and timeline on `GET /api/v1/reports/track/{ref}`.
   - For privacy, exact GPS coordinates, submitter email, descriptions, and photos are **omitted** from this public endpoint.

4. **Coordinator Triage (`/coordinator/reports/:id`):**
   - Coordinators see reports sorted by priority (`actionable scored` → `actionable unscored` → `closed`).
   - They view the original photo (loaded via a signed `/api/v1/media/...` URL) with YOLO bounding boxes overlaid, inspect duplicate candidates (`GET /reports/{id}/duplicates`), optionally override AI severity/damage type with a mandatory reason (`POST /reports/{id}/override`), or reject with a mandatory reason, or advance status (`submitted` → `under_review` → `verified`).
   - Every change writes rows to `report_status_history`, `audit_events`, and (if the submitter has an account) `notifications`.

5. **Repair Team Dispatch & Execution (`/team/jobs`):**
   - Coordinator assigns a verified report to an active repair team (`POST /reports/{id}/assign` → status `assigned`).
   - A member of **that specific team** logs in (checked by `require_job_access` in `core/access.py` — other teams get `403 Forbidden`), clicks **Start On-Site Work** (`in_progress`), repairs the road, and uploads a mandatory **after-repair photograph** (`POST /reports/{id}/completion` → status `pending_verification`).

6. **Final Verification & Optional Deletion:**
   - Coordinator compares before/after photos and marks the report **Resolved** (recording `resolved_at`), or sends it back to `in_progress`.
   - Only an **Admin** can permanently delete a report (`DELETE /api/v1/reports/{id}`), which removes dependent records transactionally, deletes stored photos from disk/bucket, and writes a PII-free audit event.

---

## 4. How YOLO Detects Road Damage

- **Model:** `YOLOv8n` (You Only Look Once version 8, nano size), fine-tuned checkpoint `dronefreak/rdd2022-yolov8n` (`ml/weights/rdd2022_yolov8n.pt`). Because `.pt` files use Python pickle format, `download_weights.py` and `detector.py` verify the file's **SHA-256 hash** before loading it so a corrupted or tampered file is refused.
- **Input & Single-Shot Detection:** YOLO divides the resized road image into a grid and predicts bounding boxes `[x1, y1, x2, y2]`, objectness/class probabilities in one forward pass, then applies Non-Maximum Suppression (NMS) to remove overlapping duplicate boxes.
- **Four RDD2022 Classes (`RDD_CLASS_MAP`):**
  - `0 → D00`: Longitudinal crack (mapped to `crack`)
  - `1 → D10`: Transverse crack (mapped to `crack`)
  - `2 → D20`: Alligator crack (mapped to `crack`)
  - `3 → D40`: Pothole (mapped to `pothole`)
- **Two-Pass Adaptive Threshold:**
  - Pass 1 runs at `MODEL_CONFIDENCE_THRESHOLD` (`0.35` in Docker demo).
  - Real smartphone road photos often have awkward angles or shadows, so if Pass 1 finds zero boxes, Pass 2 checks down to `0.02` (`SENSITIVE_PASS_CONF`). Any detection found only in Pass 2 is explicitly marked `sensitive_pass=True`, keeps its `raw_confidence`, rescales confidence into `[0.35, 0.65]` as a presentation heuristic, and forces `review_required=True` so a coordinator always checks it.
- **Thread Safety:** `RoadDamageDetector` guards loading and inference with a Python `threading.RLock()` and runs inference off the async event loop via `asyncio.to_thread`.
- **Honest Limitation:** No independent accuracy benchmark (mAP/F1 on a held-out ground-truth split) has been claimed here; YOLO provides bounding boxes and confidences, not ground-truth engineering measurements.

---

## 5. How Severity Estimation & Mamdani Fuzzy Prioritization Work

Paventra deliberately **separates** two questions: *"How bad is the damage physically?"* vs *"How urgently should a crew fix it?"*

### Part A: 2D Geometric Severity Estimation (`ml/inference/severity.py`)
- Computes **total visible damaged area ratio** (sum of normalized bbox areas, clamped to `1.0`), **aspect ratio** (elongation of cracks), and **number of defects** in the photo.
- Applies category-specific thresholds (potholes score higher than cracks for the same footprint because potholes pose sudden impact hazards to two-wheelers and suspension), adds up to `+1.2` for multiple defects, and produces a score `1–10` (`low`, `moderate`, `high`, `critical`).
- **Crucial safeguard:** Always marks `provisional=True` and includes a disclaimer because **a flat 2D RGB photo cannot measure pothole depth or sub-base failure**.

### Part B: Mamdani Fuzzy Inference System (`backend/app/services/prioritization/fuzzy_engine.py`)
Instead of a rigid formula like `0.35*sev + 0.20*traffic + ...` (which dilutes emergencies — e.g., a small severe pothole outside a school can score medium in a simple weighted average), Paventra uses a **23-rule Mamdani Fuzzy Inference System** built with `scikit-fuzzy`:
1. **Fuzzification:** Four crisp inputs (`severity [0–10]`, `traffic [0–10]`, `time_days [0–365]`, `safety [0–10]`) are mapped to overlapping triangular membership functions (`low`, `moderate`, `high`, `critical`, etc.).
2. **Rule Evaluation & Implication:** All 23 `IF ... AND ... THEN priority IS ...` rules evaluate using `min` for `AND` / implication. Example: `R04: IF severity IS high AND safety IS high THEN priority IS critical`. (If inputs land in the rare ~0.1% uncovered gap, an explicit `DEFAULT` rule sets `medium` instead of crashing or silently falling back.)
3. **Aggregation & Defuzzification:** Output membership sets (`low`, `medium`, `medium_high`, `high`, `critical`) are combined via `max` and converted to a crisp `0–100` score using **Centroid (Center of Gravity)**.
4. **Explainability:** Every report stores the exact membership degrees, the rules that fired (`fired_rules`), a comparison against the linear weighted baseline (`baseline_score`), and a readable narrative.

---

## 6. How Duplicate Detection & Hotspot Clustering Work

### Duplicate Detection (`backend/app/services/duplicate_detection/detector.py`)
When a coordinator checks duplicates (`GET /api/v1/reports/{id}/duplicates`), Paventra compares open reports using up to 4 signals:
1. **Geographic distance:** Great-circle **Haversine distance** (in meters). Anything beyond `3 × 50 m = 150 m` is skipped.
2. **Damage type match:** Whether both reports share the same damage type (excluding `unknown`).
3. **Time gap:** Difference in days (`30`-day window).
4. **Perceptual image hash (`dHash`):** Resizes each photo to `9×8` grayscale, compares adjacent pixel brightness (`left > right`) to build a 64-bit fingerprint, and computes normalized Hamming similarity (`0.0–1.0`). Unlike SHA-256 (where changing 1 pixel completely changes the hash), similar photos produce nearly identical dHashes!
- **Weights:** `50% geo + 25% type + 25% time` (or `40% geo + 20% type + 15% time + 25% image` when image hashes are passed).
- **4 operational classifications:** `repeated_video_frame` (same survey within 30s/8m → `auto_link`), `multi_pass_inspection`, `crowdsourced_duplicate`, and `nearby_distinct_defect` (different defect types close together → `keep_separate`).

### Hotspot Clustering (`backend/app/services/analytics/hotspots.py`)
- Uses **DBSCAN** implemented directly with SciPy's `cKDTree` over 3D unit-sphere coordinates (`chord = 2 * sin(eps / 2R)`), which gives exact great-circle distance queries in $O(N \log N)$ time.
- **Why DBSCAN?** Unlike k-means, you don't have to guess how many hotspots exist in a city, isolated potholes stay marked as noise (`-1`) instead of distorting clusters, and clusters can stretch linearly along a damaged road.
- Defaults: `eps_m = 150` meters, `min_reports = 3`, excluding confirmed duplicates and closed reports by default. Hotspots are ranked by the sum of their members' official fuzzy priority scores (descriptive only — it never changes individual report scores).

---

## 7. How the AI Copilot Works (3-Way Router + Hybrid RAG + Local LLM)

A common mistake in AI projects is letting an LLM answer `"How many potholes are open?"` from text documents — it will either fail or hallucinate fake numbers. Paventra avoids that completely with a **3-path router** (`backend/app/services/copilot/live_data.py` + `rag.py`):

1. **Path 1 — Live Operational Data (`LIVE`):**
   - Rule-based pattern matcher detects database questions (*report totals, status breakdowns, severity counts, damage types, team workload, overdue >30d, average resolution time, hotspots, inspections, or specific `PAV-XXXXXXXX` references*).
   - Executes **whitelisted, read-only SQLAlchemy queries** and fills fixed templates. **Zero LLM involvement** — numbers cannot be hallucinated, and user text never touches raw SQL.
   - If asked about live metrics Paventra doesn't track (e.g., repair budgets, costs, cities/wards, weather), it replies `unavailable` and explicitly says *"I will not guess."*

2. **Path 2 — Road-Maintenance Knowledge (`KNOWLEDGE` — Hybrid RAG):**
   - **Ingestion (`extract.py`, `chunking.py`, `embeddings.py`):** PDFs/text (like `FHWA-RD-99-147`) are extracted page by page, split into overlapping ~900-character chunks (150-char overlap), and embedded locally using `sentence-transformers/all-MiniLM-L6-v2` (384-dim vectors stored in `knowledge_chunks`).
   - **Hybrid Retrieval (`store.py`, `lexical.py`):** Queries run both **cosine similarity** (dense vector search) and **BM25** (exact keyword search, great for technical terms like `D40` or `overbanding`) and fuse the scores (`COPILOT_HYBRID_SEARCH=true`). Anything below `COPILOT_MIN_SCORE=0.30` is filtered out.
   - **Grounded Generation (`llm.py`, `rag.py`):** If nothing relevant is retrieved, the LLM is **never called** (`no_context`). Otherwise, the top passages are sent to local **Ollama (`qwen2.5:3b-instruct`)** with strict rules to cite `[S1]`, `[S2]`, or say `INSUFFICIENT`.
   - **Post-generation verification:** Python regex strips fake/out-of-range `[S99]` citations (`validate_citations`), withholds answers with zero valid citations (`ungrounded`), and computes a lexical overlap `grounding_score`. If Ollama is stopped/unreachable, it gracefully returns the cited passages (`retrieval_only` / `llm_unavailable`).

3. **Path 3 — Report-Specific Drafts (`workorder.py`):**
   - Summarizes one report's facts (rounding GPS coordinates and stripping submitter emails/PII before sending anything to the LLM!) and drafts a repair work order marked `requires_approval=True, approved=False`.

---

## 8. Database Structure & API Communication

### Core Database Tables (14 domain tables + `alembic_version`)
- **`users`**: UUID id, unique email, `hashed_password` (bcrypt), `role` (`citizen`, `coordinator`, `repair_team`, `admin`), optional `team_id`, `google_id`, `is_active`.
- **`repair_teams`**: Repair crew definitions (`name`, `description`, contact info, `is_active`).
- **`reports`**: Central table with `public_ref` (`PAV-...`), `source`, `status` (8-state machine), `submitter_id`, `claim_token` (SHA-256 hash), coordinates (`latitude`, `longitude`, `location_source`), AI fields (`ai_damage_type`, `ai_confidence`, `ai_bounding_boxes` JSON), priority fields (`priority_score`, `priority_explanation` JSON), human override fields (`original_severity`, `override_reason`, `override_by_id`), and timestamps.
- **`media_assets`**: Photos linked to a report (`report_photo`, `additional_evidence`, `completion_photo`).
- **`report_status_history`**: Immutable timeline of status transitions (`from_status`, `to_status`, actor, reason, notes).
- **`repair_assignments`**: 1-to-1 active assignment linking a report to a `repair_teams` row, target date, and completion notes.
- **`fuzzy_priority_assessments`**: Saved Mamdani inputs, score, label, top factors, and baseline comparison.
- **`duplicate_links`**: Coordinator-confirmed or detected links between primary and duplicate reports.
- **`inspection_jobs` & `inspection_frames`**: Method B video survey jobs and sampled frames with optional GPS interpolation and `report_id` links.
- **`notifications`**: In-app alerts for citizens/staff (plus live Server-Sent Events stream at `/api/v1/notifications/stream`).
- **`audit_events`**: Security and governance audit log (status changes, overrides, admin user edits, report deletions without PII, Copilot query metadata without raw question text).
- **`knowledge_documents` & `knowledge_chunks`**: Uploaded PDFs/guides, page counts, chunk text, and JSON embedding arrays for the Copilot.

### How Frontend & Backend Communicate
- Axios (`frontend/src/lib/api.ts`) sends JSON (or `multipart/form-data` for file uploads) to `/api/v1/...`.
- A request interceptor attaches `Authorization: Bearer <access_token>` from `localStorage`.
- A response interceptor listens for `401` on authenticated calls: if a token expires or an account is deactivated, it clears storage and dispatches `paventra:session-expired` so `AuthContext` logs the user out cleanly.
- On the backend, FastAPI `Depends(...)` (`require_coordinator`, `require_team_or_above`, `require_admin`, plus object-level `require_job_access`) validates the JWT signature (`type="access"`), queries the **live database** for the user's current `role` and `is_active` status (so demotions/deactivations take effect immediately!), and returns Pydantic-validated JSON.

---

## 9. How to Run and Deploy Safely (₹0)

- **Local Development:** Run PostgreSQL (`docker compose up -d`) or SQLite, `uvicorn app.main:app --reload` in `backend/`, and `npm run dev` in `frontend/`.
- **Production Demo Stack (Docker on Windows):**
  1. Generate external secrets once: `powershell -ExecutionPolicy Bypass -File scripts\demo\New-DemoSecrets.ps1` (creates `%USERPROFILE%\.paventra\demo.env` for local mode, or pass `-Mode public` for isolated `public-demo.env`, never inside git).
  2. Start local private stack OR isolated synthetic public demo stack: `powershell -ExecutionPolicy Bypass -File scripts\demo\Start-Paventra.ps1 -Mode local` or `-Mode public` (plus `docker exec paventra_public-api-1 python -m app.seed_public_demo`).
  3. Check status & volumes: `powershell -ExecutionPolicy Bypass -File scripts\demo\Status-Paventra.ps1`
  4. Verify all pre-launch checks (including synthetic-data isolation Check `9c`) before any public exposure: `powershell -ExecutionPolicy Bypass -File scripts\demo\Invoke-LaunchGate.ps1 -Mode public`
  5. After approving licensing in `public-demo.env`, launch public HTTPS tunnel: `Invoke-LaunchGate.ps1 -Mode public -Tunnel cloudflare_quick -ConfirmPublicLaunch`
  6. Stop public tunnel (keeping DB/photos intact): `powershell -ExecutionPolicy Bypass -File scripts\demo\Stop-Paventra.ps1` (add `-IncludeContainers` to stop Docker too — never uses `-v`).

---

## 10. 25 Likely Interview Questions & Understandable Answers

**Q1. What problem does Paventra solve, and who are its users?**
> Municipal road maintenance suffers from unprioritized citizen complaints, duplicate tickets for the same pothole, and no proof that repairs actually happened. Paventra connects 4 roles: **Citizens/Guests** (upload geotagged damage photos and track fixes), **Coordinators** (triage AI-screened reports, merge duplicates, assign crews), **Repair Teams** (execute assigned jobs and upload mandatory after-repair photos), and **Admins** (manage staff accounts, governance config, and PII-safe report deletion).

**Q2. Walk me through what happens technically when a citizen hits "Submit report".**
> First, `POST /api/v1/reports` validates text lengths, rate-limits the client IP and account, reads a bounded upload (`<= 10 MB`), and verifies the actual image header via Pillow. Next, `StorageService` saves it under a random UUID filename and writes a `Report` row with a `PAV-...` code and hashed guest claim token. Then `run_automatic_assessment` runs YOLOv8n (`ml/inference/detector.py`) to detect damage boxes, computes 2D severity (`severity.py`), feeds 4 variables into the 23-rule Mamdani fuzzy engine (`fuzzy_engine.py`) to generate a `0–100` priority score, and commits everything to PostgreSQL.

**Q3. Why did you use YOLOv8n instead of training a custom CNN classifier from scratch?**
> An image classifier only outputs one label for the whole photo and misses multiple defects or their bounding boxes. YOLOv8n predicts bounding boxes and classes (`D00` longitudinal, `D10` transverse, `D20` alligator, `D40` pothole) in a single pass, is lightweight enough to run on CPU inside a container (~1.5 s per image), and lets our severity module compute the visible damage footprint area from the predicted boxes.

**Q4. Why do you verify the YOLO `.pt` checkpoint with SHA-256 before loading it?**
> PyTorch `.pt` files use Python's `pickle` format under the hood, which can execute arbitrary code when unpickling a tampered file. Pinning and checking `EXPECTED_SHA256` in `download_weights.py` and `detector.py` guarantees we only load the exact verified weights file.

**Q5. Why is severity labelled "provisional", and how is it calculated?**
> A single 2D RGB photograph has no depth sensor or LiDAR, so you cannot measure true pothole depth or sub-base collapse from pixels alone. Our module computes measurable 2D features — total damaged bounding-box area percentage, crack elongation aspect ratio, damage category hazard weight, and multi-defect count — and flags marginal or severe detections with `review_required=True` so a human coordinator always verifies before repair dispatch.

**Q6. Why use Mamdani fuzzy logic on top of YOLO instead of a simple weighted formula?**
> A linear weighted sum averages out emergencies: for example, a severe pothole (`severity=9`) on a residential street reported today (`time=0`) can get pulled down to medium priority. Mamdani fuzzy rules (`IF severity IS high AND safety IS high THEN priority IS critical`) let domain experts express non-linear escalation rules in plain English, handle borderline values smoothly via overlapping triangular sets and centroid defuzzification, and explain *which rules fired* alongside the linear baseline comparison.

**Q7. Explain the 2-pass adaptive detection threshold in `detector.py`.**
> Mobile photos taken at oblique angles or low light sometimes yield low confidence logits. Pass 1 runs at threshold `0.35`. Only if zero boxes are found does Pass 2 check down to `0.02`. Detections found only in Pass 2 are tagged `sensitive_pass=True`, preserve their `raw_confidence`, and force `review_required=True` so coordinators know it was a low-confidence candidate.

**Q8. How does duplicate detection handle both photos and coordinates?**
> It filters candidates within `3 × 50 m` using Haversine great-circle distance, checks time proximity and damage type match, and optionally compares 64-bit `dHash` (difference hash) fingerprints via Hamming distance. Using `dHash` is far better than SHA-256 for photos because resizing or slight lighting changes preserve adjacent pixel gradients. It also separates adjacent different defects (`keep_separate`) from repeated video frames (`auto_link`).

**Q9. Why did you choose DBSCAN for hotspot analysis instead of K-Means?**
> K-Means forces you to choose `K` clusters up front, assumes circular clusters, and drags isolated rural potholes into city clusters. DBSCAN discovers clusters automatically based on density (`eps=150 m`, `min_samples=3` via SciPy `cKDTree` chord distance), handles linear clusters along highways naturally, and leaves isolated defects as unclustered noise.

**Q10. How does your AI Copilot avoid hallucinating numbers like "42 open potholes"?**
> We put a deterministic query router (`live_data.py`) *before* the RAG pipeline. Questions about counts, statuses, team workloads, overdue reports, hotspots, or `PAV-` references route strictly to `LIVE`, where whitelisted SQLAlchemy queries count directly from PostgreSQL and fill fixed templates — the LLM is never called. Unheld metrics like repair budgets return an explicit `unavailable` refusal.

**Q11. Why does the Copilot use hybrid search (BM25 + dense embeddings)?**
> Dense embeddings (`all-MiniLM-L6-v2`) understand semantic phrasing (e.g., *"flexible filler"* ≈ *"sealant"*), while BM25 excels at exact technical codes and terms (like `FHWA-RD-99-147` or `overbanding`). Combining both ranks exact manual passages much higher than either alone.

**Q12. How do you enforce grounded LLM answers in code, not just prompts?**
> Prompts alone can be ignored by small 3B models. In `rag.py`, if retrieval returns zero hits above `COPILOT_MIN_SCORE`, the LLM isn't called at all. After Ollama responds, `validate_citations` strips non-existent citations (like `[S9]`), withholds any answer that has zero valid citations (`status="ungrounded"`), and computes a word-overlap `grounding_score` warning if the text drifts from cited passages.

**Q13. How does Paventra stay responsive if Ollama is off or takes too long to respond?**
> Ollama runs behind an HTTP timeout (`LLM_TIMEOUT_SECONDS=120`) and a cached `/models` probe. If Ollama is unreachable, disabled (`LLM_PROVIDER=none`), or times out, `answer_question` catches `LLMError` and gracefully falls back to `llm_unavailable` / `retrieval_only`, returning the top cited passages from PostgreSQL instead of crashing with a 500 error.

**Q14. Why does the BDA section read static JSON/Parquet files instead of running PySpark on every API request?**
> Starting a JVM and Spark session takes several seconds and hundreds of megabytes of RAM — completely unsuitable for a fast web endpoint. Running the Spark job offline on RDD2022 (`bda/`) and serving materialized `bda/outputs/` snapshots keeps web latency in milliseconds while letting students inspect Spark vs Pandas parity and results.

**Q15. How is Role-Based Access Control (RBAC) implemented, and what stops someone from forging a role?**
> Self-registration (`/auth/register`) hardcodes `role=UserRole.CITIZEN` regardless of what JSON fields a client sends. JWT access tokens contain only `sub` (user ID), `exp`, and `type="access"` — **no role claim**. On every protected request, `get_current_user` loads the user row from PostgreSQL, verifies `is_active`, and checks `user.role`, so demoting or deactivating an account takes effect immediately.

**Q16. Why do you distinguish `access` tokens from `refresh` tokens, and how is object-level authorization enforced?**
> `decode_token` checks `payload.get("type") == "access"` by default, so a long-lived refresh token cannot be used on API endpoints (`test_security_jwt.py`). Beyond route-level roles, `core/access.py` (`require_job_access`) checks that a `REPAIR_TEAM` user's `team_id` belongs to an active team matching `RepairAssignment.team_id` for that specific report — otherwise it returns `403`.

**Q17. How do you protect guest submissions without forcing everyone to create an account?**
> Anonymous submissions return a single-use random `claim_token` once in the HTTP response and store only its **SHA-256 hash** in `reports.claim_token`. Later, if the citizen creates an account, they must present that exact token to link the report (`POST /reports/claim`); unverified email strings are explicitly rejected so attackers cannot hijack guest reports by guessing an email.

**Q18. How are uploaded photos protected in production so strangers cannot browse `/uploads/`?**
> When `PUBLIC_UPLOADS_ENABLED=false` (the Docker demo default), the static `/uploads` mount is completely disabled (`404`). Instead, authorized endpoints return short-lived **HMAC-SHA256 signed URLs** (`/api/v1/media/{folder}/{filename}?exp=...&sig=...`) checked with `secrets.compare_digest`, or verify the user's Bearer token directly against report ownership/assignment.

**Q19. What happens when an Admin deletes a report, and why delete from the DB before deleting the image file?**
> `DELETE /api/v1/reports/{id}` (admin-only) deletes or unlinks all dependent rows (`duplicate_links`, `notifications`, `inspection_frames.report_id`, `fuzzy_priority_assessments`, `repair_assignments`, `report_status_history`, `media_assets`, and `reports`), records a PII-free `AuditEvent`, and commits the transaction first. Physical files are deleted afterward because a rolled-back DB error must never leave a valid database report pointing to a missing file; any disk deletion error is reported explicitly in `media_files_failed`.

**Q20. How did you prevent SQL injection, XSS, decompression bombs, and login brute-forcing?**
> - **SQL injection:** All queries (including Copilot live analytics) use parameterized SQLAlchemy ORM/expressions — user text is never interpolated into SQL.
> - **XSS / clickjacking:** React escapes JSX by default, plus FastAPI middleware adds `Content-Security-Policy`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, and `Referrer-Policy`.
> - **Decompression bombs / huge uploads:** Bounded reads (`read(max_bytes + 1)`), Pillow `MAX_IMAGE_PIXELS`, `img.verify()`, and MP4/AVI header magic-byte checks reject oversized or fake files early.
> - **Brute force:** `SlidingWindowMemoryLimiter` locks repeated failures per `(IP, email)` and per `IP` with `Retry-After` headers, uses `TRUSTED_PROXY_HOPS` safely behind Cloudflare, and runs a dummy `bcrypt` check on unknown emails so response timing doesn't leak valid accounts.

**Q21. How does the backend ensure the container never starts misconfigured in production?**
> `Settings` (`backend/app/core/config.py`) fails closed on startup outside local/test environments if `SECRET_KEY` is missing, short (`< 32` chars), or matches known placeholders, or if `CORS_ORIGINS` uses `*` or localhost-only origins. The container entrypoint runs `alembic upgrade head` before starting `uvicorn`, and `/api/ready` returns `503` unless PostgreSQL is reachable and Alembic is at `head`.

**Q22. How does single-container deployment work, and why didn't you deploy to a free cloud host like Render Free?**
> `backend/Dockerfile` uses a multi-stage build: Stage 1 compiles React with Node 22; Stage 2 installs CPU PyTorch + FastAPI + YOLOv8n (`python:3.12-slim`), verifies weights via SHA-256, copies the compiled `frontend_dist`, and runs as an unprivileged `paventra` user. Render Free only provides 512 MB RAM and 0.1 CPU (and sleeps/wipes local disk), whereas running YOLO + PyTorch + local embeddings peaks around 450–638 MiB (tested at 510/512 MiB without Copilot). Hosting via Docker Desktop + Cloudflare Quick Tunnel gives full features, persistent volumes, and GPU Ollama for **₹0**.

**Q23. What happens behind a Cloudflare Quick Tunnel, why does it create a random URL, and what is the tradeoff?**
> `cloudflared` opens an outbound encrypted connection from your laptop to Cloudflare's edge network so visitors reach `http://127.0.0.1:8001` over HTTPS without opening router ports or exposing PostgreSQL (`5432`) or Ollama (`11434`). Why the random `https://<random-words>.trycloudflare.com` URL? A Quick Tunnel uses **zero account and zero purchased domain**, so Cloudflare generates a temporary subdomain on its shared `trycloudflare.com` domain per session instead of binding to a fixed custom domain you own. When the tunnel stops, that temporary URL disappears, and starting it again creates a fresh random subdomain. Tradeoff: changing URL across restarts, and the site goes offline whenever your laptop or internet turns off (disclosed on `/privacy`).

**Q24. What licensing issues did you check, and why didn't you add a random `MIT` LICENSE file?**
> `ultralytics` (`8.4.118`) and `dronefreak/rdd2022-yolov8n` weights are **AGPL-3.0**, which requires offering the entire server's corresponding source code if hosted publicly over a network (unless using Ultralytics' paid Enterprise license or replacing the detector). `react-leaflet` uses **Hippocratic-2.1** (non-OSI), and the RDD2022 dataset's Figshare page specifies **CC BY 4.0** attribution. Because choosing AGPL-3.0 or publishing source is an irreversible legal decision, we documented every option in `docs/LICENSING_AND_DECISIONS.md` and gated public launch on explicit owner approval.

**Q25. If you had more time to scale Paventra for a real city, what are the top known limitations you would address next?**
> 1. Replace `SlidingWindowMemoryLimiter` with Redis so multiple API workers can share rate limits and SSE notification pub/sub.
> 2. Evaluate YOLOv8n on a held-out local labelled city validation set (computing precision/recall/mAP) and decide whether to include detection confidence in priority scoring.
> 3. Replace OpenStreetMap's light-use public tile/Nominatim servers with a dedicated tile provider/self-hosted Nominatim, and move video inspections (`UPLOAD_DIR/inspections`) onto shared object storage.
> 4. If closed-source hosting or strict OSI licensing is needed, replace `react-leaflet` with direct `leaflet` hooks and retrain a permissively licensed road-damage detector.
