# Paventra: AI/ML roadmap

Status: **recommendations, not implemented.** Evidence comes from a test audit of the previous version of this project. Nothing here changes scoring or replaces a model. Items that need GPU training, new labels or a schema change are marked **needs approval**.

## 1. What the audit measured (the evidence behind the ranking)

- Seven photographs in `sample-test/` were submitted through the live API with the shipped checkpoint: six produced a detection (confidences 0.30–0.65), one (a wet-road image) produced none, and **all six were routed to human review**. This is accurate behaviour for a 6 MB nano model, but it means review is currently the rule rather than a filter.
- **Confidence does not reach the priority score.** A crack detected at 0.30 confidence became severity *high* with priority 75.7; a pothole at 0.65 became *moderate* with 49.6. Severity comes from box geometry only, so a weak detection of a large box outranks a confident detection of a small one. A close-up photograph of one pothole filling the frame (85 % footprint) scores *critical*, because the footprint is a fraction of the image, not of the road.
- The checkpoint has four classes (D00, D10, D20, D40). RDD2022 also defines D43 (crosswalk blur), D44 (white-line blur) and D50 (manhole cover); none can be reported.
- **No accuracy figure exists**: `ml/evaluation/evaluate.py` is ready but the labelled RDD2022 split is not bundled in this folder, so it was not run. Every model-change decision below is blocked on this first measurement.
- Reviewer actions (overrides with reasons) are already stored in audit events and `reports`. That is a free source of labelled corrections.
- Duplicate detection uses a 64-bit dHash and loads up to 500 candidate reports into memory; `docker-compose.yml` already uses a PostGIS image but the application uses no spatial feature.

## 2. Ranked opportunities

Impact = effect on report triage quality; complexity = engineering effort; feasibility = can it be done and *verified* with data and hardware that exist now.

| # | Opportunity | Impact | Complexity | Feasibility | Needs approval |
|---|---|---|---|---|---|
| 1 | **Measure first:** run `evaluate.py` on the RDD2022 India val/test split; per-class AP, PR curve, confidence calibration (ECE), threshold sweep; error analysis in FiftyOne | High (unblocks all) | Low | High once the split is mounted | No |
| 2 | **Uncertainty into priority:** discount or widen the fuzzy `severity` input by detection confidence (e.g. a confidence antecedent or a derived "evidence strength"); report a score range, not a point | High | Low–Medium | High; golden fixture must be extended, not edited, and the behaviour change needs a domain decision | **Yes** (changes scoring) |
| 3 | **Human-review loop:** replace "always review" by confidence bands (auto-accept, review, reject) set from #1; log reviewer corrections as labelled data; periodic active-learning export of hard cases | High | Medium | High (data already captured) | Thresholds need sign-off |
| 4 | **Experiment tracking and model registry (MLflow, file store)**: log evaluation runs, weights hash, thresholds, dataset hash; the active model version recorded on each report | Medium | Low | High | No |
| 5 | **Duplicate detection v2:** PostGIS `ST_DWithin` for candidates (no 500-row scan) plus an embedding similarity (backbone features or a small CLIP/DINOv2 model) instead of dHash; evaluate on labelled duplicate pairs | Medium–High | Medium | High on PostgreSQL; embeddings must beat dHash on a measured pair set | Schema change: **yes** |
| 6 | **Drift monitoring (Evidently):** reference = evaluation split statistics (brightness, size, blur, class mix, confidence histogram); weekly report on new submissions | Medium | Low–Medium | High | No |
| 7 | **More detector evidence:** fine-tune on RDD2022 with all 8 classes; compare YOLOv8n/s and a newer Ultralytics release with the current checkpoint on the *same* split; consider RDD-YOLO ideas (SimAM attention, GhostConv in the neck, bilinear upsampling; the paper reports mAP50 62.5 %, +2.5 over its baseline) as an ablation | Medium | High | Medium (GPU needed; gains are the paper's claim, not verified here) | **Yes** (expensive training) |
| 8 | **Instance segmentation and area:** YOLOv8-seg or SAM-assisted masks for real damaged-pixel area and perimeter; scale from a reference (camera height, lane width) so area is in m² rather than image fraction | Medium–High | High | Low–Medium: RDD2022 has boxes only, so masks need annotation; depth stays unknowable from RGB | **Yes** |
| 9 | **Hotspots:** PostGIS or Spark (H3/grid aggregation, `ST_ClusterDBSCAN`) over reports: descriptive hotspots now | Medium | Medium | High descriptively | Schema change: yes |
| 10 | **Progression and risk prediction:** needs repeat observations of the same road segment over months; there is no such series today. Collect first (re-inspection linkage), model later | Medium | High | Low now | No (data first) |

Suggested order: **1 → 4 → 2 and 3 together → 6 → 5 → 9**, then 7 and 8 once #1 shows where the model fails. 10 waits for data.

## 3. Tools

| Tool | Verdict |
|---|---|
| **Ultralytics YOLO** | Already used. Keep; note the AGPL-3.0 licence if the platform is ever offered as a service. Newer releases and the `-seg` heads are the route for #7 and #8; compare, do not swap blindly. |
| **FiftyOne** | Recommended as a *developer* tool for #1 (browse false positives and misses, curate hard examples). Not a runtime dependency. |
| **MLflow** | Recommended for #4, local file store first; no tracking server needed. |
| **Evidently** | Recommended for #6 as a scheduled report job, not in the request path. |
| **PostGIS** | Recommended for #5 and #9. Supabase offers the extension and `docker-compose.yml` already runs a PostGIS image; the SQLite development database cannot, so keep a portable fallback or require PostgreSQL for those features. |
| **Spark** | Not part of this folder (only the precomputed BDA snapshot is bundled). Worth reviving only for batch jobs over dataset-scale data; unnecessary for per-request logic and report volumes in the thousands. |

## 4. Reference repositories and papers

- **RDD-YOLO** (Applied Sciences, 2024) is a paper; no public code was found, so only the published ideas (above) are candidates, to be tested as ablations against the current checkpoint on the same split.
- **"road-hazard"** matches several Roboflow Universe datasets rather than one canonical repository; none was imported. Public repositories found in the same search worth reading for pipeline ideas: `oracl4/RoadDamageDetection` (YOLOv8 on RDD2022 with a demo app) and `sekilab/RoadDamageDetector` (the dataset and challenge material; cite it when reusing the data). No code was copied.

## 5. LLM

**Not recommended now.** Nothing in the current workflow needs free-text generation: assessment is detection plus an auditable rule base, which is exactly why the fuzzy engine can explain its score. A language model would only be justified by a measured problem, such as multilingual citizen descriptions that need translation or structuring for triage. That should be demonstrated on real submissions before adding a dependency, a cost line and a new failure mode.

## 6. Decisions requested

1. Approve running the baseline evaluation (#1) once the RDD2022 split is available on a machine that can run it.
2. Decide whether detection confidence should influence priority (#2), since it changes the scoring of existing reports.
3. Approve fine-tuning or GPU time (#7, #8) only after the baseline shows which classes or conditions fail.

---
