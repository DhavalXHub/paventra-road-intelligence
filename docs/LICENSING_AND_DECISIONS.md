# Licensing review, IP protection options, and decisions for the project owner

This is a technical licensing review, **not legal advice**.

> **Decision recorded 2026-12-18:** the owner chose to release Paventra's source under **AGPL-3.0** (Option 4 below) so
> that the YOLO detector can run on the public demo. As a result: a `LICENSE` file (GNU AGPL-3.0) was added; the
> `react-leaflet`/`@react-leaflet/core` dependency (Hippocratic-2.1, incompatible with AGPL) was **removed** and replaced by
> Paventra's own bindings over `leaflet` (BSD-2-Clause); every page links to the public source; the YOLO weights, the
> `sample-test/` photos, the logo and the FHWA PDF are **not** included in the public repository because their
> redistribution rights are unverified; the weights are fetched by `ml/weights/download_weights.py`. For the detail on
> the datasets and weights see [`LICENSING_AUDIT.md`](LICENSING_AUDIT.md). Rows below that still mention `react-leaflet`
> describe the position before this decision.

---

## 1. Complete Third-Party Dependency & Asset Audit (Verified Directly)

| Component | Licence / status | Evidence checked | Implications for public GitHub & live public demo |
|---|---|---|---|
| **Paventra original code** | **No `LICENSE` file** (default: All Rights Reserved) | Repo root inspection | Nobody outside GitHub ToS view/fork rights can copy, reuse, or deploy your original work — **but** cannot coexist with shipped/hosted AGPL-3.0 code without resolving AGPL first |
| **`ultralytics` (`8.4.118`), `ultralytics-thop` (`2.2.5`)** | **AGPL-3.0** (or paid Enterprise) | Container `importlib.metadata` scan (108 packages) | Remote network users interacting with YOLOv8 trigger AGPL-3.0 §13 whole-app source release. Ultralytics also states **ONNX/weight exports remain derived AGPL works** |
| **`ml/weights/rdd2022_yolov8n.pt`** | **AGPL-3.0** | Hugging Face `dronefreak/rdd2022-yolov8n` model card; SHA-256 verified | Committed in git (`6.25 MB`) & baked into image. Redistributing it in a public repo or hosting it publicly triggers AGPL-3.0 |
| **All other Python dependencies (`106` of `108`)** | **Permissive** (`MIT`, `BSD`, `Apache-2.0`, `PSF`, `FTL`), plus dynamic `libquadmath*.so` (`LGPL-2.1-or-later`) in `scipy` wheel | Container metadata + `LICENSE*` header inspection across all `108` packages (including previously `UNSPECIFIED` metadata packages like `scikit-fuzzy`, `tokenizers`, `safetensors`, `polars`, `matplotlib`, `scipy`, `aiosqlite`, `Jinja2`) | Compatible with both proprietary/source-available and open-source licensing (SciPy dynamically links LGPL `libquadmath`; `matplotlib` uses FreeType `FTL` option with attribution) |
| **`react-leaflet` (`5.0.0`) & `@react-leaflet/core` (`3.0.0`)** | **Hippocratic-2.1** (non-OSI ethical licence) | `frontend/node_modules` walk | Restricts fields of use; **incompatible with strict AGPL-3.0** if ever merged. Only used in 2 files (`Map.tsx`, `RideHailingLocationPicker.tsx`) — easy to swap to plain `leaflet` (`BSD-2-Clause`) |
| **All other npm packages** | MIT / ISC / BSD / Apache-2.0 | `frontend/node_modules` walk (`npm audit --omit=dev`: 0 vulnerabilities) | Compatible with proprietary/source-available or open-source builds (keep lockfile notices) |
| **RDD2022 dataset (Figshare `21431547` v1)** | **CC BY 4.0** (rendered page; REST API returned `null`; mirrors vary) | Verified rendered Figshare page DOI `10.6084/m9.figshare.21431547.v1` | **Permits proprietary or commercial trained models & analytics snapshots (`bda/outputs/`)**, provided attribution to Arya et al. (2022) is kept (`AnalyticsPage.tsx`) |
| **`sekilab/RoadDamageDetector` (reference)** | **MIT** | `api.github.com/repos/sekilab/RoadDamageDetector` | Permissive reference attribution |
| **`qwen2.5:3b-instruct` (Ollama runtime LLM)** | **Qwen Research (`qwen-research`)** | Hugging Face `Qwen/Qwen2.5-3B-Instruct` | **Research / non-commercial evaluation only** (allowed for student viva / non-commercial portfolio demo, **NOT commercial SaaS**). Switching to **`qwen2.5:1.5b-instruct`** or **`qwen2.5:7b-instruct`** gives **Apache-2.0** |
| **`sentence-transformers/all-MiniLM-L6-v2`** | **Apache-2.0** | Hugging Face runtime cache (`hfcache`) | Commercial & proprietary compatible |
| **`knowledge/corpus/fhwa_rd_99_147_crack_sealing_filling.pdf`** | US federal publication (public domain in US) | `knowledge/corpus/sources.json` | Keep citation (`FHWA-RD-99-147`) |
| **`ml/dataset/synthetic_samples/` (10 images)** | Project-generated synthetic images | `ml/dataset/prepare_rdd2022.py` | Safe for public synthetic demo; zero external photo copyright |
| **`sample-test/` (7 photos)** | **Origin unconfirmed** (no author/copyright EXIF) | Local inspection + EXIF check | Excluded from Docker image; **must be removed/replaced before publishing the git repo publicly** |
| **OpenStreetMap tiles & Nominatim** | **ODbL** + public server fair-use policy | Used by Leaflet map & geocoding helper | Fine for light portfolio/viva demos; switch to a commercial/self-hosted provider before high traffic |

---

## 2. Public GitHub + Protecting Your Original Work (Comparison)

You stated you want to **publish Paventra on public GitHub** while **protecting your original work from unrestricted copying/reuse**, **without automatically adopting AGPL-3.0**.

### Why standard "microservices" or "ONNX export" do NOT avoid Ultralytics AGPL-3.0
- **ONNX export trap:** Ultralytics explicitly states weights trained or exported via Ultralytics remain derived works governed by AGPL-3.0.
- **Microservice trap:** Moving `ultralytics` into a separate container or URL does **not** reliably bypass AGPL-3.0 §13 if remote web users interact with it as part of one combined Paventra web system.
- **Therefore:** As long as `ultralytics` or `ml/weights/rdd2022_yolov8n.pt` are shipped in your public repo or queried by a public demo, AGPL-3.0 obligations apply (requiring AGPL-3.0 source release unless paying for Ultralytics Enterprise, which violates ₹0).

### Your Best Realistic Options (Ranked)

| Option | Public on GitHub | Kept Private | Can Users Copy/Sell Complete App? | Live Public Demo Status | Engineering Effort Needed |
|---|---|---|---|---|---|
| **Option 1 (Strongest IP + Full Public Repo): Replace Ultralytics YOLO with Apache-2.0/BSD detector + `All Rights Reserved` or `PolyForm Noncommercial 1.0.0`** | Full repo (UI, backend, BDA, ML wrapper) with `sample-test/` removed | Optionally keep trained weights or enterprise extensions private | **NO** (`All Rights Reserved` forbids reuse; `PolyForm Noncommercial 1.0.0` allows non-commercial evaluation/viva only and forbids commercial reuse) | **YES — full live AI demo at ₹0** (no AGPL; optionally switch Ollama to `qwen2.5:1.5b` Apache-2.0 + `leaflet` BSD-2-Clause) | **Medium-High:** Train & evaluate an `Apache-2.0` (`YOLOX` / `RT-DETR` via HuggingFace `transformers`) or `BSD-3-Clause` (`torchvision`) detector on `CC BY 4.0` RDD2022 |
| **Option 2 (Best IP + Zero Retraining Today): Split Architecture — Public Showcase Repo + Private Core Repo** | **Public Repo (`All Rights Reserved` / `PolyForm Noncommercial`):** `README`, `docs/` architecture & diagrams, `PROJECT_EXPLANATION_GUIDE.md`, `bda/` summaries, React frontend showcase/UI screenshots & API schema contracts | **Private Repo:** Your core IP (`fuzzy_engine.py`, `duplicate_detection/`, `hotspots.py`, `copilot/`, full FastAPI server, inspection logic) + Ultralytics adapter (`ml/` stays private/local-only) | **NO** — nobody sees or can clone your core backend & AI orchestration algorithms | **Partial / Manual Mode OR Deferred:** Public tunnel can demo everything cleanly with `MODEL_ENABLED=false` (omitting Ultralytics from public container), while full YOLOv8 runs locally on `127.0.0.1:8001` for interviews/viva | **Low:** Organize showcase branch/repo; keep core backend private |
| **Option 3 (Public Source-Visible Academic Repo without Public AI Hosting): Full Repo Public WITHOUT `ultralytics`/weights + Optional BYO-Detector** | Backend, frontend, fuzzy engine, hotspots, Copilot, tests (`All Rights Reserved` or `PolyForm Noncommercial 1.0.0`) with `sample-test/` & `ml/weights/rdd2022_yolov8n.pt` removed | `ml/weights/rdd2022_yolov8n.pt` + Ultralytics local adapter kept private | **NO** (source visible for recruiters; copying/commercial reuse legally blocked; note GitHub public forks still show code on GitHub) | **Public demo runs without AGPL detector** (manual review + fuzzy priority + hotspots + RAG Copilot), or waits until Option 1 detector replacement | **Low-Medium:** Remove `ultralytics` from default `requirements.txt`/Dockerfile and run public demo with `MODEL_ENABLED=false` until permissive detector is trained |
| **Option 4 (Previous AGPL Route — Excluded by Owner):** Release under `AGPL-3.0` | Full code | Nothing | **YES** (anyone can fork/run/host it under AGPL-3.0) | Full YOLO live demo | Swap `react-leaflet` + delete `sample-test/` |

### Recommended Module Split (Which Parts Can Be Public vs Protected/Private)
- **Safe to make public on GitHub (Showcase / Portfolio Value):**
  - Documentation & architecture (`README.md`, `docs/PROJECT_EXPLANATION_GUIDE.md`, workflow diagrams, database schema diagrams, OpenAPI docs, `bda/outputs/` aggregate charts with RDD2022 `CC BY 4.0` attribution).
  - UI showcase (`frontend/src/` screenshots/recordings, or source under `All Rights Reserved` / `PolyForm Noncommercial 1.0.0` if public repo).
- **Highest-value original IP to protect (under `PolyForm Noncommercial 1.0.0` / `PolyForm Shield` / `All Rights Reserved` or a Private Repo):**
  - `backend/app/services/prioritization/fuzzy_engine.py` (23-rule domain FIS + narrative explainer)
  - `backend/app/services/duplicate_detection/detector.py` (4-signal Geo + dHash classifier)
  - `backend/app/services/analytics/hotspots.py` (chord-metric cKDTree DBSCAN corridor ranking)
  - `backend/app/services/copilot/` (`live_data.py` 3-way router, PII stripping, hybrid retrieval + citation verification)
  - `backend/app/services/vision/video_inspection.py` & domain workflows (`reports.py`, `admin.py`, `media_signing.py`).
- **Must NOT be committed as-is into a proprietary/non-AGPL public repo:**
  - `ml/weights/rdd2022_yolov8n.pt` (`AGPL-3.0`)
  - `ultralytics` / `ultralytics-thop` runtime dependency if distributing a combined proprietary application
  - `sample-test/` (7 photos with unconfirmed copyright provenance).

> **Licence choice note for IP protection:**
> - **Strongest legal protection while public on GitHub:** Keep **no open-source license ("All Rights Reserved")** or adopt **`PolyForm Noncommercial 1.0.0`** (explicitly permits non-commercial academic/portfolio evaluation while prohibiting commercial copying/reselling) — **ONLY** after removing/replacing `ultralytics` + `rdd2022_yolov8n.pt` and removing `sample-test/`.
> - If you want people not even able to read backend source on GitHub, use **Option 2 (Public Showcase Repo + Private Core Repo)**.

---

## 3. Data Isolation & Retention Decisions Implemented (2026-12-17)

- **Existing real data preserved & backed up:**
  - Real volumes (`paventra_final_demo_pgdata`, `paventra_final_demo_uploads`) remain untouched (`PAV-WVRGJX87`, `gmail.com` citizen record, photo `cc67b5ac...jpg`).
  - Verified full binary backup created outside the repository at `%USERPROFILE%\.paventra\backups\real-data-2026-12-17\` (`paventra-real-db.dump`, `paventra-real-db.sql`, `paventra-real-uploads.tar.gz`, SHA-256 verified, owner-only ACLs).
- **Separate synthetic public demo configured (`-Mode public`):**
  - `docker-compose.public.yml` isolates public demo containers (`paventra_public-*`) on separate volumes (`paventra_public_demo_pgdata`, `paventra_public_demo_uploads`) while reusing cached Hugging Face and Ollama model volumes.
  - `backend/app/seed_public_demo.py` creates only `@paventra.local` accounts, fictional sector coordinates/text (`PAV-DEMO0001`–`PAV-DEMO0005`), and locally generated images from `ml/dataset/synthetic_samples/` plus a synthetic PIL repaired-road image — and aborts if any non-`.local` email exists.
  - `scripts/demo/Invoke-LaunchGate.ps1` enforces **Check 9c (`Synthetic public data isolation`)** so public tunnels cannot target real local volumes.
- **Retention policy approved by owner:**
  - Closed-report retention set to **`365` days** (`DATA_RETENTION_DAYS=365`, `RETENTION_POLICY_APPROVED=true`).
  - **Automatic deletion remains disabled** (`auto_deletion_enabled: false`; `/api/v1/admin/retention/preview` is strictly read-only).
  - Public privacy contact email approved by owner: configured via `PRIVACY_CONTACT` outside git (`GET /api/v1/privacy/policy`).

---

## 4. Option A1 Implemented Architecture & Remaining Legal Notes

- **Public runtime stripped of AGPL YOLO (`paventra-api:public`, `INSTALL_YOLO=false`, `MODEL_ENABLED=false`):**
  - Container inspection verified **`total_pkgs=93`, `ultralytics_pkgs=[]`, `pt_files=[]`, `agpl_pkgs=[]`**.
  - Launch Gate **Check `9d`** checks inside `paventra_public-api-1` at every run that zero `ultralytics` modules and zero `.pt` weights are present.
  - UI surfaces clear notices on Home, Report Submit, Report Detail, and Privacy pages that automated YOLOv8 detection is disabled in the public deployment and available in the private/local edition.
- **Public Showcase Repo staged (`public-showcase/`, not yet pushed):**
  - Created reproducibly by `scripts/repo/Export-PublicShowcase.ps1` (`106` approved frontend/docs/aggregate-BDA/notice files; `542` private backend/ML/secrets/uploads excluded in `EXCLUDED_FILES.txt`).
  - Includes `COPYRIGHT_AND_NOTICE.md` ("All Rights Reserved" pending your licence choice) and `/THIRD_PARTY_NOTICES.txt` (verbatim `react-leaflet` `Hippocratic-2.1` licence & copyright, `RDD2022` `CC BY 4.0`, `FHWA-RD-99-147`, `Qwen2.5-3B-Instruct` `Qwen Research` `"Built with Qwen"`, OpenStreetMap `ODbL`).
- **Remaining non-blocking / unresolved legal uncertainties to be aware of before commercial or permanent public open-source release:**
  1. **No guarantee of idea exclusivity:** Copyright/licensing protects specific source files and distribution terms; software ideas, UI patterns, and domain concepts (e.g., reporting potholes + fuzzy triage) are not patented or exclusively owned.
  2. **`Qwen2.5-3B-Instruct` (`Qwen Research`):** Strictly permits non-commercial research/evaluation. While this ₹0 academic portfolio showcase aligns with non-commercial evaluation, any strict legal interpretation regarding external web visitors is mitigated by running `scripts\demo\Enable-LocalLLM.ps1 -Mode public -Disable` (100% `Apache-2.0` retrieval-only Copilot + live SQL) or switching (after model download approval) to an `Apache-2.0` Qwen weight such as `qwen2.5:1.5b`.
  3. **`react-leaflet` (`Hippocratic-2.1`):** Non-OSI ethical licence carrying Hague arbitration and indemnification terms; notice delivery is satisfied via `THIRD_PARTY_NOTICES.txt`. Can be eliminated entirely later by replacing `react-leaflet` in `Map.tsx` and `RideHailingLocationPicker.tsx` with plain `leaflet` (`BSD-2-Clause`).
  4. **Public showcase repository licence (`public-showcase/`):** Remains at default copyright ("All Rights Reserved") until you approve pushing and confirm whether to keep `COPYRIGHT_AND_NOTICE.md` or adopt `PolyForm Noncommercial 1.0.0` / `PolyForm Shield 1.0.0`.
