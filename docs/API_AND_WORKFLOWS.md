# Paventra — API Reference & Role Workflows (Showcase Guide)

This document summarizes the HTTP API contract and user workflows implemented by Paventra's FastAPI backend and React frontend. Under **Option A1 (Public Showcase + Private Core)**, the React UI in `frontend/` connects to these endpoints cleanly while the core backend services and ML engines remain in the Private Core Repository.

---

## 1. User Roles & Access Model

| Role | Entry Route | Permissions |
|---|---|---|
| **Guest** | `/`, `/report`, `/track`, `/privacy` | Submit road damage report with photo & GPS pin, receive single-use `claim_token`, view non-PII status tracking (`/track/PAV-...`) |
| **Citizen** | `/login`, `/my-reports` | Everything a Guest can do, claim anonymous reports with `claim_token`, inspect own submitted history |
| **Coordinator** | `/coordinator/*` | Review queue sorted by fuzzy priority, override/assess severity with mandatory reason, inspect duplicates & hotspots, verify/reject reports, manage/assign repair teams, manage video inspections, view BDA & analytics, ask AI Copilot |
| **Repair Team** | `/team/jobs` | View and update only work orders assigned to their active team (`require_job_access`), upload completion photos |
| **Admin** | `/coordinator/admin` | All Coordinator permissions plus user account lifecycle (`create`, `role`, `team`, `activate/deactivate`), non-secret system config snapshot, read-only retention preview, audit log viewer, and transactional permanent report deletion |

---

## 2. Report Status Lifecycle (8-State Machine)

```
  [citizen upload / manual]
            │
            ▼
       (submitted) ──(reject + reason)──► (rejected)
            │
            ▼
      (under_review) ──(reject + reason)──► (rejected)
            │
            ▼
        (verified)
            │
            ▼
        (assigned)  [assigned to active repair team]
            │
            ▼
      (in_progress) [crew clicks Start On-Site Work]
            │
            ▼
 (pending_verification) [crew uploads after-repair photo]
            │
            ├──(send back)──► (in_progress)
            ▼
        (resolved)  [resolved_at timestamp recorded]
```

> **Public Demo vs Private/Local Edition:**
> - **Private/Local Edition (`MODEL_ENABLED=true`):** Uploads run local YOLOv8n (`D00`, `D10`, `D20`, `D40`) + 2D geometric severity estimation + 23-rule Mamdani fuzzy prioritization automatically.
> - **Public Demo Edition (`MODEL_ENABLED=false`):** AGPL-3.0 Ultralytics packages and `.pt` weights are completely omitted from the container runtime. New citizen uploads enter **Manual Field Review (`PENDING_MODEL`)**, and once a coordinator assigns severity via **Assess / Override Severity**, the 23-rule Mamdani fuzzy engine computes and stores the priority breakdown cleanly.

> **Three separate facts per report** (derived on read, no extra columns; `ReportOut`):
> - `ai_assessment_state`: `ai_assessed` only if the model really analysed the photo (`assessment_status` is `COMPLETED`, `REVIEW_REQUIRED` or `NO_DETECTIONS`); `not_available` if it cannot run (model off, no photo, failed, or a human set the values); otherwise `pending`.
> - `severity_source`: `none`, `ai_estimate`, or `manual` (verified by a coordinator). A manual severity is never labelled an AI prediction.
> - `repair_label`: where the repair is. A report becomes `resolved` only when completion evidence (an after-repair photo) exists; this does **not** depend on any AI assessment.
>
> `POST /reports/{id}/assess` (re-run the model) answers 409 when the model is off, the report is resolved/rejected, or its severity was verified manually, and every successful call writes an `ai_reassessment` audit event. The model name and assessment time are stamped only when inference actually ran.

---

## 3. REST API Surface (`/api/v1`)

### Health, Readiness & Public Policy
- `GET /api/health` — Liveness probe (`status`, `version`, `environment`).
- `GET /api/ready` — Readiness probe (`database`, Alembic `schema.current` / `up_to_date`, `model_enabled`, `model_available`).
- `GET /api/v1/privacy/policy` — Live server disclosure (`photos_publicly_accessible`, `signed_media_ttl_seconds`, `public_tracking_exposes_exact_gps`, `model_enabled`, `llm_provider`, `retention_days`, `retention_policy_approved`, `auto_deletion_enabled`, `privacy_contact`, `demo_hosted_notice`).

### Authentication & Accounts
- `GET /api/v1/auth/config` — Whether Google Sign-In is configured on the server.
- `POST /api/v1/auth/register` — Creates a `citizen` account only (`bcrypt` hashed password).
- `POST /api/v1/auth/login` — Issues short-lived `access` + `refresh` JWTs with per-IP and per-account rate limiting.
- `POST /api/v1/auth/google` — Verifies Google ID tokens server-side.
- `GET /api/v1/auth/me` — Returns authenticated user profile from PostgreSQL.

### Reporting, Tracking & Triage
- `POST /api/v1/reports` — Multipart upload (`JPEG`/`PNG`/`WebP`, bounded read + Pillow verification), optional coordinates/description/category, generates `PAV-XXXXXXXX` + SHA-256 hashed single-use `claim_token`.
- `GET /api/v1/reports/track/{public_ref}` — Public tracker (**omits** exact `latitude`, `longitude`, `submitter_email`, and photos).
- `POST /api/v1/reports/claim` — Authenticated citizen links a guest report using the one-time `claim_token`.
- `GET /api/v1/reports/my` — Citizen's own reports.
- `GET /api/v1/reports` & `GET /api/v1/reports/{id}` — Coordinator priority-ordered queue & full report detail.
- `PATCH /api/v1/reports/{id}/status` — State transitions with audit & status history.
- `POST /api/v1/reports/{id}/override` — Coordinator sets/overrides severity & damage type with mandatory reason, computing/updating `FuzzyPriorityAssessment`.
- `POST /api/v1/reports/{id}/assign` — Assigns verified report to an active repair team.
- `GET /api/v1/reports/map/markers` — Coordinator map pins (`Coordinator`/`Admin` only).
- `GET /api/v1/reports/{id}/duplicates` & `POST /api/v1/reports/{id}/duplicates/link` — Duplicate candidate inspection and linking.
- `DELETE /api/v1/reports/{id}` — **Admin-only** transactional deletion + storage media removal + PII-free deletion audit.

### Protected Media
- `GET /api/v1/media/{folder}/{filename}` — Serves private photos only with a valid short-lived HMAC-SHA256 `?exp=...&sig=...` signature or authorized session (reporter, assigned active crew, coordinator, or admin). Static `/uploads/` returns `404` in production.

### Repair Teams, Inspections, Notifications & Analytics
- `GET/POST/PATCH /api/v1/teams*` — Repair crew management (Create, partial edit, activate/deactivate).
- `GET /api/v1/teams/my-jobs`, `PATCH /api/v1/teams/jobs/{id}/start`, `POST /api/v1/reports/{id}/completion` — Team-scoped work execution and after-repair photo upload.
- `GET/POST /api/v1/inspections*` — Coordinator survey inspection upload & frame listing.
- `GET/PATCH /api/v1/notifications*` & `GET /api/v1/notifications/stream` (SSE) — Real-time updates.
- `GET /api/v1/analytics/summary`, `/trends`, `/fuzzy-metadata`, `/hotspots`, `/bda/*` — Dashboards, DBSCAN hotspot clusters, and RDD2022 (`CC BY 4.0`) precomputed Spark statistics.

### AI Copilot (Feature-Flagged)
- `GET /api/v1/copilot/status` — Copilot readiness (`enabled`, retrieval/LLM status).
- `GET/POST/DELETE /api/v1/copilot/documents*` — Knowledge base PDF/Markdown management (`FHWA-RD-99-147` bundled).
- `POST /api/v1/copilot/ask` — Routes deterministically between read-only PostgreSQL live SQL analytics, Hybrid RAG (BM25 + `all-MiniLM-L6-v2` + local Ollama), and honest refusal of unavailable metrics.
- `POST /api/v1/copilot/reports/{id}/ask` & `/work-order-draft` — PII-scrubbed draft generation requiring explicit human approval.

### Admin Governance
- `GET/POST/PATCH /api/v1/admin/users` — Staff/user management with self-demotion and last-admin safeguards.
- `GET /api/v1/admin/config` — Non-secret live runtime configuration snapshot.
- `GET /api/v1/admin/audit` — Recent system audit events.
- `GET /api/v1/admin/retention/preview` — Read-only count of closed reports past `DATA_RETENTION_DAYS` (auto-deletion disabled).
