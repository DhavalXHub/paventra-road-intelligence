"""AI assessment, manual severity and repair resolution are three separate things.

A report can be manually assessed and resolved without the AI ever having run (public demo, model off, no photo),
a manual severity is never labelled as an AI prediction, and "resolved" requires the repair team's evidence.
"""
import uuid

import pytest
from httpx import AsyncClient, ASGITransport
from sqlalchemy import select

from app.core.security import create_access_token, hash_password
from app.db.database import AsyncSessionLocal, init_db
from app.main import app
from app.models.report import DamageType, MediaAsset, Report, ReportSource, ReportStatus
from app.models.user import User, UserRole
from app.services import assessment_state as st



@pytest.fixture()
async def coordinator_headers():
    await init_db()
    async with AsyncSessionLocal() as db:
        user = (await db.execute(select(User).where(User.email == "sep_coord@paventra.local"))).scalar_one_or_none()
        if not user:
            user = User(email="sep_coord@paventra.local", full_name="Separation Coordinator",
                        hashed_password=hash_password("CoordPass123!"), role=UserRole.COORDINATOR)
            db.add(user); await db.commit(); await db.refresh(user)
        return {"Authorization": f"Bearer {create_access_token(user.id)}"}


async def _report(status=ReportStatus.UNDER_REVIEW, **fields) -> str:
    async with AsyncSessionLocal() as db:
        r = Report(public_ref=f"PAV-{uuid.uuid4().hex[:8].upper()}", source=ReportSource.CITIZEN, status=status,
                   damage_type=DamageType.POTHOLE, assessment_status="MANUAL_TRIAGE", **fields)
        db.add(r); await db.commit(); await db.refresh(r)
        return r.id


async def _get(client, headers, rid) -> dict:
    res = await client.get(f"/api/v1/reports/{rid}", headers=headers)
    assert res.status_code == 200, res.text
    return res.json()


# ---- the pure rules ---------------------------------------------------------------------------------------------

def test_ai_state_is_ai_assessed_only_if_the_model_really_ran():
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    assert st.ai_assessment_state(now, "COMPLETED") == "ai_assessed"
    assert st.ai_assessment_state(now, "REVIEW_REQUIRED") == "ai_assessed"
    # older rows were stamped before the model was checked: a timestamp alone proves nothing
    assert st.ai_assessment_state(now, "PENDING_MODEL", model_enabled=False) == "not_available"
    assert st.ai_assessment_state(now, "PENDING_MODEL", model_enabled=True) == "pending"
    assert st.ai_assessment_state(None, "MANUAL_TRIAGE") == "not_available"
    assert st.ai_assessment_state(None, "OVERRIDDEN") == "not_available"      # a human set it; the AI never ran
    # a human corrected a real AI result: the AI did run, and its output is kept
    assert st.ai_assessment_state(now, "OVERRIDDEN", has_ai_result=True) == "ai_assessed"
    assert st.ai_assessment_state(now, "OVERRIDDEN", has_ai_result=False) == "not_available"
    assert st.ai_assessment_state(None, "NO_IMAGE") == "not_available"
    assert st.ai_assessment_state(None, "PENDING") == "pending"
    assert st.ai_assessment_state(None, None) == "pending"
    assert st.ai_assessment_state(None, None, model_enabled=False) == "not_available"


async def test_model_off_pipeline_does_not_stamp_a_model_or_assessment_time(tmp_path, monkeypatch):
    from app.services.vision import assessment_pipeline as ap
    img = tmp_path / "p.jpg"; img.write_bytes(b"\xff\xd8\xff\xd9" * 50)
    monkeypatch.setattr(ap.detector, "is_available", lambda: False)
    async with AsyncSessionLocal() as db:
        rid = await _report(); r = await db.get(Report, rid)
        out = await ap.run_automatic_assessment(r, str(img), db)
    assert out["status"] == "PENDING_MODEL" and r.ai_model_name is None and r.ai_assessed_at is None
    no_photo = Report(public_ref="PAV-NOPHOTO1", source=ReportSource.CITIZEN, status=ReportStatus.SUBMITTED,
                      damage_type=DamageType.POTHOLE)
    async with AsyncSessionLocal() as db:
        out = await ap.run_automatic_assessment(no_photo, None, db)
    assert out["status"] == "NO_IMAGE" and no_photo.ai_model_name is None and no_photo.ai_assessed_at is None


def test_severity_source_and_labels_never_call_a_manual_value_an_ai_one():
    assert st.severity_source(None, True) == "none"
    assert st.severity_source("high", True) == "ai_estimate"
    assert st.severity_source("high", False) == "manual"
    assert st.assessment_label("not_available", "manual") == "Manually assessed"
    assert st.assessment_label("ai_assessed", "ai_estimate") == "AI assessed"
    assert st.assessment_label("not_available", "none") == "Awaiting assessment"
    assert st.assessment_label("ai_assessed", "manual") == "Manually assessed"      # a human decision wins the label
    assert st.repair_label("pending_verification") == "Awaiting repair verification"
    assert st.repair_label("resolved").startswith("Resolved")


# ---- through the API ---------------------------------------------------------------------------------------------

async def test_a_new_report_without_ai_is_awaiting_assessment_not_ai_assessed(coordinator_headers):
    rid = await _report()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        d = await _get(c, coordinator_headers, rid)
    assert d["ai_assessment_state"] == "not_available" and d["severity_source"] == "none"
    assert d["assessment_label"] == "Awaiting assessment" and d["severity"] is None and d["priority_score"] is None


async def test_manual_severity_is_marked_manual_and_ai_state_stays_not_available(coordinator_headers):
    rid = await _report()
    async with AsyncSessionLocal() as db:
        r = await db.get(Report, rid); r.status = ReportStatus.UNDER_REVIEW; await db.commit()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        res = await c.patch(f"/api/v1/reports/{rid}/status", headers=coordinator_headers,
                            json={"status": "verified", "severity": "high", "notes": "Checked the photo by hand"})
        assert res.status_code == 200, res.text
        d = await _get(c, coordinator_headers, rid)
    assert d["severity"] == "high" and d["severity_source"] == "manual" and d["severity_is_estimated"] is False
    assert d["assessment_label"] == "Manually assessed"
    assert d["ai_assessment_state"] == "not_available"          # not relabelled as an AI result
    assert d["ai_confidence"] is None and d["ai_model_name"] is None and d["ai_assessed_at"] is None
    assert d["priority_score"] is not None                       # the fuzzy engine now has its verified input


async def test_report_cannot_be_resolved_without_repair_evidence(coordinator_headers):
    rid = await _report(status=ReportStatus.PENDING_VERIFICATION)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        res = await c.patch(f"/api/v1/reports/{rid}/status", headers=coordinator_headers, json={"status": "resolved"})
    assert res.status_code == 400 and "completion evidence" in res.json()["detail"]
    async with AsyncSessionLocal() as db:
        assert (await db.get(Report, rid)).status == ReportStatus.PENDING_VERIFICATION


async def test_report_is_resolved_with_evidence_even_though_ai_never_assessed_it(coordinator_headers):
    rid = await _report(status=ReportStatus.PENDING_VERIFICATION)
    async with AsyncSessionLocal() as db:
        db.add(MediaAsset(report_id=rid, file_path="completions/x.jpg", file_name="x.jpg", mime_type="image/jpeg",
                          file_size_bytes=10, asset_type="completion_photo"))
        await db.commit()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        res = await c.patch(f"/api/v1/reports/{rid}/status", headers=coordinator_headers, json={"status": "resolved"})
        assert res.status_code == 200, res.text
        d = await _get(c, coordinator_headers, rid)
    assert d["status"] == "resolved" and d["repair_label"] == "Resolved (repair verified)"
    assert d["ai_assessment_state"] == "not_available" and d["assessment_label"] == "Awaiting assessment"
    assert d["resolved_at"] is not None


async def test_ai_assessed_report_is_labelled_ai_assessed(coordinator_headers):
    from datetime import datetime, timezone
    from app.models.report import SeverityLevel
    rid = await _report(severity=SeverityLevel.MODERATE, severity_is_estimated=True,
                        ai_assessed_at=datetime.now(timezone.utc), ai_model_name="RDD2022 YOLOv8n", ai_confidence=0.6)
    async with AsyncSessionLocal() as db:
        r = await db.get(Report, rid); r.assessment_status = "COMPLETED"; await db.commit()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        d = await _get(c, coordinator_headers, rid)
    assert d["ai_assessment_state"] == "ai_assessed" and d["severity_source"] == "ai_estimate"
    assert d["assessment_label"] == "AI assessed"


# ---- re-running the AI never overwrites a human decision ----------------------------------------------------------

async def _assess(headers, rid):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        return await c.post(f"/api/v1/reports/{rid}/assess", headers=headers)


async def test_reassess_is_refused_when_the_model_is_off(coordinator_headers, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "MODEL_ENABLED", False)
    res = await _assess(coordinator_headers, await _report())
    assert res.status_code == 409 and "not available" in res.json()["detail"]


async def test_reassess_is_refused_for_closed_and_manually_verified_reports(coordinator_headers, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "MODEL_ENABLED", True)
    closed = await _report(status=ReportStatus.RESOLVED)
    assert (await _assess(coordinator_headers, closed)).status_code == 409
    from app.models.report import SeverityLevel
    manual = await _report(severity=SeverityLevel.HIGH, severity_is_estimated=False)
    res = await _assess(coordinator_headers, manual)
    assert res.status_code == 409 and "verified manually" in res.json()["detail"]
    async with AsyncSessionLocal() as db:
        r = await db.get(Report, manual)
        assert r.severity == SeverityLevel.HIGH and r.severity_is_estimated is False


async def test_allowed_reassess_writes_an_audit_event(coordinator_headers, monkeypatch):
    from app.core.config import settings
    from app.api.v1 import reports as reports_api
    from app.models.audit import AuditEvent
    monkeypatch.setattr(settings, "MODEL_ENABLED", True)
    async def fake(report, path, db):
        report.assessment_status = "NO_IMAGE"; return {"status": "NO_IMAGE"}
    monkeypatch.setattr(reports_api, "run_automatic_assessment", fake)
    rid = await _report(severity_is_estimated=True)
    res = await _assess(coordinator_headers, rid)
    assert res.status_code == 200, res.text
    async with AsyncSessionLocal() as db:
        ev = (await db.execute(select(AuditEvent).where(AuditEvent.resource_id == rid,
                                                         AuditEvent.action == "ai_reassessment"))).scalars().all()
    assert len(ev) == 1 and ev[0].details == {"outcome": "NO_IMAGE"}
