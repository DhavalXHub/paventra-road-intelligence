"""The citizen-to-repair workflow with REAL computer vision, plus report ordering and failure handling.

The CV tests run the actual RDD2022 YOLOv8n weights on a sample road photograph that ships with the repository
(sample-test/). Nothing is mocked in them. They skip only when the weights or ultralytics are not installed
(for example in the YOLO-free public image). The ML engine is imported at start-up only when MODEL_ENABLED is true,
so they also need the switch below; the default suite keeps YOLO off for speed:

    PAVENTRA_TEST_REAL_CV=1 python -m pytest tests/test_real_cv_workflow.py
"""
import os
import importlib.util
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.models.report import DamageType, MediaAsset, Report, ReportSource, ReportStatus
from app.models.user import UserRole
from app.services.vision.inference import DAMAGE_CLASS_MAP, detector
from support import bearer, client, jpeg_bytes, make_team, make_user
from app.db.database import AsyncSessionLocal

ROOT = Path(__file__).resolve().parents[2]
SAMPLE = ROOT / "sample-test" / "Road_damage_1_fixed.png"
WEIGHTS = ROOT / "ml" / "weights" / "rdd2022_yolov8n.pt"
HAVE_CV = os.environ.get("PAVENTRA_TEST_REAL_CV") == "1" and WEIGHTS.exists() and importlib.util.find_spec("ultralytics") is not None and SAMPLE.exists()
needs_real_cv = pytest.mark.skipif(not HAVE_CV, reason="set PAVENTRA_TEST_REAL_CV=1 (needs the real YOLO weights and ultralytics: private build)")


@pytest.fixture()
def model_on(monkeypatch):
    monkeypatch.setattr(settings, "MODEL_ENABLED", True)


def _photo():
    # The sample photograph is not redistributed with the public source; tests that do not need a real detection
    # (missing model, inference error, ordering, crash guard) use a generated picture instead.
    if SAMPLE.exists():
        return {"image": ("road.png", SAMPLE.read_bytes(), "image/png")}
    return {"image": ("road.jpg", jpeg_bytes(), "image/jpeg")}


async def _submit(c, **extra):
    data = {"latitude": "19.0760", "longitude": "72.8777", "damage_type": "pothole",
            "address_hint": "Main Road near market", **extra}
    res = await c.post("/api/v1/reports", data=data, files=_photo())
    assert res.status_code == 201, res.text
    return res.json()


# ── real model: loading, class mapping, inference ────────────────────────────────────────────────────────────────

def test_rdd2022_class_mapping_is_the_documented_one():
    assert {k: v[0] for k, v in DAMAGE_CLASS_MAP.items()} == {0: "D00", 1: "D10", 2: "D20", 3: "D40"}
    assert DAMAGE_CLASS_MAP[3][1] == "pothole" and DAMAGE_CLASS_MAP[0][2] == "crack"


@needs_real_cv
def test_real_weights_load_and_real_inference_finds_a_pothole(model_on):
    assert detector.is_available() is True, getattr(detector._engine, "_load_error", None)
    res = detector.infer(str(SAMPLE), save_annotated=False)
    assert res.error is None and res.model_available and res.detections
    assert {d.class_code for d in res.detections} <= {"D00", "D10", "D20", "D40"}
    assert any(d.class_code == "D40" for d in res.detections)           # this sample is a pothole
    assert all(0.0 < d.confidence <= 1.0 for d in res.detections) and res.inference_ms > 0


# ── real submission → real CV → severity → priority → persisted → serialised ───────────────────────────────────

@needs_real_cv
async def test_real_photo_submission_is_assessed_persisted_and_served(model_on):
    coord = await make_user(UserRole.COORDINATOR)
    async with client() as c:
        sub = await _submit(c)
        ai = sub["ai_assessment"]
        assert ai["model_available"] is True and ai["status"] in ("COMPLETED", "REVIEW_REQUIRED")
        d = (await c.get(f"/api/v1/reports/{sub['report_id']}", headers=coord.headers)).json()
    assert d["ai_assessment_state"] == "ai_assessed" and d["severity_source"] == "ai_estimate"
    assert d["assessment_label"] == "AI assessed" and d["severity"] in ("low", "moderate", "high", "critical")
    assert d["ai_model_name"] and d["ai_assessed_at"] and d["ai_inference_ms"] > 0
    dets = d["ai_bounding_boxes"]["detections"]
    assert dets and all(x["class_code"] in ("D00", "D10", "D20", "D40") and len(x["bbox"]) == 4 for x in dets)
    assert d["severity_is_estimated"] is True and d["original_severity"] == d["severity"]
    assert 0 < d["priority_score"] <= 100 and d["priority_label"]        # priority is derived from that severity
    assert ai["priority_score"] == d["priority_score"]                    # submit response and detail agree


@needs_real_cv
async def test_full_citizen_to_repair_workflow_with_real_cv(model_on):
    coord = await make_user(UserRole.COORDINATOR)
    team_id = await make_team()
    crew = await make_user(UserRole.REPAIR_TEAM, team_id=team_id)
    async with client() as c:
        sub = await _submit(c)
        rid, ref = sub["report_id"], sub["public_ref"]
        assert (await c.get(f"/api/v1/reports/track/{ref}")).json()["status"] == "submitted"

        # coordinator reviews and verifies: no severity supplied, so the AI estimate stays and stays labelled as AI
        for step in ("under_review", "verified"):
            r = await c.patch(f"/api/v1/reports/{rid}/status", headers=coord.headers, json={"status": step})
            assert r.status_code == 200, r.text
        d = (await c.get(f"/api/v1/reports/{rid}", headers=coord.headers)).json()
        assert d["severity_source"] == "ai_estimate" and d["ai_assessment_state"] == "ai_assessed"
        ai_severity, ai_priority = d["severity"], d["priority_score"]

        a = await c.post(f"/api/v1/reports/{rid}/assign", headers=coord.headers, json={"team_id": team_id})
        assert a.status_code == 200, a.text
        jobs = (await c.get("/api/v1/teams/my-jobs", headers=crew.headers)).json()
        assert any(j["report_id"] == rid for j in jobs)
        assert (await c.patch(f"/api/v1/teams/jobs/{rid}/start", headers=crew.headers)).status_code == 200
        done = await c.post(f"/api/v1/reports/{rid}/completion", headers=crew.headers, data={"notes": "Patched"},
                            files={"photo": ("after.jpg", jpeg_bytes(80), "image/jpeg")})
        assert done.status_code == 200 and done.json()["status"] == "pending_verification"
        res = await c.patch(f"/api/v1/reports/{rid}/status", headers=coord.headers, json={"status": "resolved"})
        assert res.status_code == 200, res.text
        track = (await c.get(f"/api/v1/reports/track/{ref}")).json()
        d = (await c.get(f"/api/v1/reports/{rid}", headers=coord.headers)).json()
    assert track["status"] == "resolved" and track["latitude"] is None            # anonymous tracking hides the point
    assert d["repair_label"] == "Resolved (repair verified)"
    assert d["severity"] == ai_severity and d["priority_score"] == ai_priority   # resolving does not touch the assessment


@needs_real_cv
async def test_a_coordinators_verified_severity_survives_an_ai_rerun(model_on):
    coord = await make_user(UserRole.COORDINATOR)
    async with client() as c:
        rid = (await _submit(c))["report_id"]
        ok = await c.patch(f"/api/v1/reports/{rid}/status", headers=coord.headers,
                           json={"status": "under_review", "severity": "low", "notes": "Looks minor to me"})
        assert ok.status_code == 200, ok.text
        again = await c.post(f"/api/v1/reports/{rid}/assess", headers=coord.headers)
        d = (await c.get(f"/api/v1/reports/{rid}", headers=coord.headers)).json()
    assert again.status_code == 409
    assert d["severity"] == "low" and d["severity_source"] == "manual" and d["severity_is_estimated"] is False


# ── failure handling: nothing is fabricated, the report is never lost ─────────────────────────────────────────

async def _assert_unassessed_but_stored(c, coord, sub, expect_status):
    assert sub["ai_assessment"]["status"] == expect_status
    d = (await c.get(f"/api/v1/reports/{sub['report_id']}", headers=coord.headers)).json()
    assert d["assessment_status"] == expect_status and d["status"] == "submitted"
    assert d["severity"] is None and d["priority_score"] is None and d["ai_confidence"] is None
    assert d["ai_model_name"] is None and d["ai_assessed_at"] is None and d["ai_bounding_boxes"] is None
    assert d["assessment_label"] == "Awaiting assessment" and d["severity_source"] == "none"
    assert d["media_assets"]                                              # the photo is kept


async def test_missing_model_stores_the_report_without_a_fabricated_assessment(monkeypatch):
    monkeypatch.setattr(settings, "MODEL_ENABLED", False)
    coord = await make_user(UserRole.COORDINATOR)
    async with client() as c:
        sub = await _submit(c)
        await _assert_unassessed_but_stored(c, coord, sub, "PENDING_MODEL")


async def test_inference_error_marks_failed_and_keeps_the_report(monkeypatch):
    from app.services.vision.inference import InferenceResult
    monkeypatch.setattr(settings, "MODEL_ENABLED", True)
    monkeypatch.setattr(detector, "is_available", lambda: True)
    async def boom(path, save_annotated=True):
        return InferenceResult(model_available=True, error="simulated inference failure")
    monkeypatch.setattr(detector, "infer_async", boom)
    coord = await make_user(UserRole.COORDINATOR)
    async with client() as c:
        sub = await _submit(c)
        d = (await c.get(f"/api/v1/reports/{sub['report_id']}", headers=coord.headers)).json()
    assert d["assessment_status"] == "FAILED" and d["severity"] is None and d["priority_score"] is None
    assert "simulated inference failure" in d["priority_explanation"]["message"]
    assert d["ai_assessment_state"] == "not_available"


async def test_a_crash_inside_assessment_never_loses_the_report_or_leaves_a_half_result(monkeypatch):
    from app.api.v1 import reports as reports_api
    from app.models.report import SeverityLevel
    async def crash_midway(report, path, db):
        report.severity = SeverityLevel.HIGH            # half-written assessment ...
        report.ai_confidence = 0.9
        report.damage_type = DamageType.OTHER
        raise RuntimeError("priority engine exploded")  # ... then a crash
    monkeypatch.setattr(reports_api, "run_automatic_assessment", crash_midway)
    coord = await make_user(UserRole.COORDINATOR)
    async with client() as c:
        sub = await _submit(c)
        d = (await c.get(f"/api/v1/reports/{sub['report_id']}", headers=coord.headers)).json()
    assert sub["status"] == "submitted"
    assert d["assessment_status"] == "FAILED" and d["severity"] is None and d["ai_confidence"] is None
    assert d["damage_type"] == "pothole"                # the citizen's own value, not the half-written one


# ── ordering ───────────────────────────────────────────────────────────────────────────────────────────────

@pytest.fixture()
async def ordering_seed():
    """Seeds the ordering scenario and always removes it, so the shared test database is left as it was found."""
    prefix = uuid.uuid4().hex[:6].upper()
    await _seed_ordering(prefix)
    yield prefix
    async with AsyncSessionLocal() as db:
        for r in (await db.execute(select(Report).where(Report.public_ref.like(f"PAV-{prefix}%")))).scalars():
            await db.delete(r)
        await db.commit()


async def _seed_ordering(prefix):
    """Reports with deliberately conflicting created_at / updated_at / priority."""
    now = datetime.now(timezone.utc)
    spec = [  # suffix, age_days, status, priority, updated_minutes_ago
        ("OLD", 9, ReportStatus.SUBMITTED, 40.0, 1),     # oldest, but touched most recently
        ("MID", 5, ReportStatus.VERIFIED, 90.0, 500),    # highest priority
        ("NEW", 1, ReportStatus.SUBMITTED, None, 900),   # newest, unscored
        ("TIE", 1, ReportStatus.VERIFIED, 70.0, 800),    # same created_at as NEW
        ("RES", 2, ReportStatus.RESOLVED, 99.0, 5),      # resolved: never in the queue's top
    ]
    async with AsyncSessionLocal() as db:
        for suffix, age, status, prio, upd in spec:
            created = now + timedelta(days=30) - timedelta(days=age)   # newer than anything else in the test DB
            db.add(Report(public_ref=f"PAV-{prefix}{suffix}", source=ReportSource.CITIZEN, status=status,
                          damage_type=DamageType.POTHOLE, priority_score=prio, created_at=created,
                          updated_at=now - timedelta(minutes=upd)))
        # NEW and TIE share a creation instant
        await db.flush()
        same = (await db.execute(select(Report).where(Report.public_ref == f"PAV-{prefix}NEW"))).scalar_one().created_at
        tie = (await db.execute(select(Report).where(Report.public_ref == f"PAV-{prefix}TIE"))).scalar_one()
        tie.created_at = same
        await db.commit()


async def test_main_list_is_newest_first_by_creation_time_not_updated_at_and_pages_stably(ordering_seed):
    prefix = ordering_seed
    coord = await make_user(UserRole.COORDINATOR)
    async with client() as c:
        full = (await c.get(f"/api/v1/reports?search={prefix}&page_size=100", headers=coord.headers)).json()["items"]
        refs = [i["public_ref"].removeprefix(f"PAV-{prefix}") for i in full]
        # equal created_at (NEW/TIE) is broken by public_ref ascending; OLD was updated last but is still oldest
        assert refs == ["NEW", "TIE", "RES", "MID", "OLD"]
        paged = []
        for p in (1, 2, 3):
            r = (await c.get(f"/api/v1/reports?search={prefix}&page_size=2&page={p}", headers=coord.headers)).json()
            paged += [i["public_ref"].removeprefix(f"PAV-{prefix}") for i in r["items"]]
        assert paged == refs                                                   # pagination preserves the order
        filtered = (await c.get(f"/api/v1/reports?search={prefix}&status=verified", headers=coord.headers)).json()["items"]
        assert [i["public_ref"].removeprefix(f"PAV-{prefix}") for i in filtered] == ["TIE", "MID"]


async def test_priority_queue_is_ranked_by_score_with_unscored_then_closed_after(ordering_seed):
    prefix = ordering_seed
    coord = await make_user(UserRole.COORDINATOR)
    async with client() as c:
        q = (await c.get(f"/api/v1/reports?search={prefix}&sort=priority&page_size=100", headers=coord.headers)).json()["items"]
        bad = await c.get("/api/v1/reports?sort=updated", headers=coord.headers)
    assert [i["public_ref"].removeprefix(f"PAV-{prefix}") for i in q] == ["MID", "TIE", "OLD", "NEW", "RES"]
    assert bad.status_code == 422


async def test_recent_submissions_are_strictly_newest_first(ordering_seed):
    prefix = ordering_seed
    coord = await make_user(UserRole.COORDINATOR)
    async with client() as c:
        recent = (await c.get("/api/v1/reports/recent?limit=20", headers=coord.headers)).json()
    times = [i["created_at"] for i in recent]
    assert times == sorted(times, reverse=True)
    mine = [i["public_ref"].removeprefix(f"PAV-{prefix}") for i in recent if i["public_ref"].startswith(f"PAV-{prefix}")]
    assert mine == ["NEW", "TIE", "RES", "MID", "OLD"]


async def test_a_just_submitted_report_is_first_in_recent_and_in_the_main_list(monkeypatch):
    monkeypatch.setattr(settings, "MODEL_ENABLED", False)
    coord = await make_user(UserRole.COORDINATOR)
    async with client() as c:
        sub = await _submit(c)
        recent = (await c.get("/api/v1/reports/recent?limit=1", headers=coord.headers)).json()
        main = (await c.get("/api/v1/reports?page_size=1", headers=coord.headers)).json()["items"]
    assert recent[0]["public_ref"] == sub["public_ref"] and main[0]["public_ref"] == sub["public_ref"]


# ── priority scenarios through the real status/verification endpoint ───────────────────────────────────────

async def test_priority_follows_the_verified_severity_and_unassessed_reports_have_none(monkeypatch):
    monkeypatch.setattr(settings, "MODEL_ENABLED", False)
    coord = await make_user(UserRole.COORDINATOR)
    scores = {}
    async with client() as c:
        for severity in ("critical", "high", "moderate", "low"):
            sub = await _submit(c, address_hint="National Highway junction near school")
            rid = sub["report_id"]
            assert (await c.get(f"/api/v1/reports/{rid}", headers=coord.headers)).json()["priority_score"] is None
            r = await c.patch(f"/api/v1/reports/{rid}/status", headers=coord.headers,
                              json={"status": "under_review", "severity": severity, "notes": "field check"})
            assert r.status_code == 200, r.text
            d = (await c.get(f"/api/v1/reports/{rid}", headers=coord.headers)).json()
            assert d["severity_source"] == "manual" and d["ai_assessment_state"] == "not_available"
            assert 0 <= d["priority_score"] <= 100
            scores[severity] = d["priority_score"]
            listed = [i for i in (await c.get(f"/api/v1/reports?search={sub['public_ref']}", headers=coord.headers)).json()["items"]]
            assert listed[0]["priority_score"] == d["priority_score"]          # list and detail show the same score
    assert scores["critical"] > scores["high"] > scores["moderate"] > scores["low"], scores
