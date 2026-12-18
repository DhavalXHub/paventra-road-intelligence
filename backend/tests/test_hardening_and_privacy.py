"""Security hardening, privacy controls, signed media URLs, admin API, and report deletion tests."""
from __future__ import annotations

import io
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from PIL import Image
from sqlalchemy import select

from app.core.config import settings
from app.core.media_signing import sign_media_path, verify_media_signature
from app.db.database import AsyncSessionLocal
from app.models.audit import AuditEvent
from app.models.inspection import InspectionFrame, InspectionJob, InspectionStatus
from app.models.notification import Notification
from app.models.report import (
    DamageType,
    DuplicateLink,
    FuzzyPriorityAssessment,
    MediaAsset,
    RepairAssignment,
    Report,
    ReportSource,
    ReportStatus,
    SeverityLevel,
)
from app.models.team import RepairTeam
from app.models.user import User, UserRole
from app.seed import SeedCredentials, seed
from app.seed_public_demo import check_safe_for_synthetic_seed, seed_public_demo
from app.services.copilot.live_data import LIVE, answer_live, route_question
from app.services.media.validation import validate_gps_track_upload, validate_inspection_media
from fastapi import HTTPException
from support import assign_report, client, image_files, make_report, make_team, make_user

pytestmark = pytest.mark.asyncio


def _jpeg_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), (120, 80, 60)).save(buf, format="JPEG")
    return buf.getvalue()


# ── Security headers & privacy policy endpoint ───────────────────────────────

async def test_security_headers_are_set():
    async with client() as c:
        res = await c.get("/api/health")
    assert res.status_code == 200
    h = res.headers
    assert h.get("x-content-type-options") == "nosniff"
    assert h.get("x-frame-options") == "DENY"
    assert h.get("referrer-policy") == "strict-origin-when-cross-origin"
    assert "camera=(self)" in h.get("permissions-policy", "")
    assert "default-src 'self'" in h.get("content-security-policy", "")


async def test_privacy_policy_reflects_runtime_settings(monkeypatch):
    monkeypatch.setattr(settings, "PUBLIC_UPLOADS_ENABLED", False)
    monkeypatch.setattr(settings, "DATA_RETENTION_DAYS", 180)
    monkeypatch.setattr(settings, "RETENTION_POLICY_APPROVED", False)
    async with client() as c:
        res = await c.get("/api/v1/privacy/policy")
    assert res.status_code == 200
    data = res.json()
    assert data["photos_publicly_accessible"] is False
    assert data["public_tracking_exposes_exact_gps"] is False
    assert data["public_tracking_exposes_email"] is False
    assert data["llm_receives_submitter_pii"] is False
    assert data["retention_days"] == 180
    assert data["retention_policy_approved"] is False
    assert data["auto_deletion_enabled"] is False


# ── Public tracking privacy ──────────────────────────────────────────────────

async def test_public_tracking_omits_exact_gps_and_email(monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_REPORTS_PER_HOUR", 0)
    async with client() as c:
        sub = await c.post(
            "/api/v1/reports",
            data={
                "latitude": "19.076012",
                "longitude": "72.877734",
                "address_hint": "Main Street",
                "submitter_email": "private-citizen@example.test",
                "damage_type": "pothole",
            },
            files=image_files(),
        )
        assert sub.status_code == 201
        ref = sub.json()["public_ref"]
        track = await c.get(f"/api/v1/reports/track/{ref}")
    assert track.status_code == 200
    body = track.json()
    assert body["latitude"] is None
    assert body["longitude"] is None
    assert "submitter_email" not in body
    assert "private-citizen@example.test" not in str(body)


# ── Signed private media access ──────────────────────────────────────────────

async def test_signed_media_urls_and_authorization(monkeypatch):
    monkeypatch.setattr(settings, "PUBLIC_UPLOADS_ENABLED", False)
    folder_dir = Path(settings.upload_path) / "reports"
    folder_dir.mkdir(parents=True, exist_ok=True)
    fname = f"{uuid.uuid4().hex}.jpg"
    fpath = folder_dir / fname
    fpath.write_bytes(_jpeg_bytes())

    owner = await make_user(UserRole.CITIZEN)
    other_citizen = await make_user(UserRole.CITIZEN)
    coord = await make_user(UserRole.COORDINATOR)
    team_a = await make_team()
    team_b = await make_team()
    crew_a = await make_user(UserRole.REPAIR_TEAM, team_id=team_a)
    crew_b = await make_user(UserRole.REPAIR_TEAM, team_id=team_b)
    rid, _ = await make_report(submitter_id=owner.id)
    await assign_report(rid, team_a, coord.id)

    async with AsyncSessionLocal() as db:
        db.add(MediaAsset(
            report_id=rid,
            file_path=str(fpath),
            file_name=fname,
            mime_type="image/jpeg",
            file_size_bytes=fpath.stat().st_size,
            asset_type="report_photo",
        ))
        await db.commit()

    try:
        signed_url = sign_media_path("reports", fname, ttl_seconds=120)
        parsed = urlparse(signed_url)
        qs = parse_qs(parsed.query)
        assert verify_media_signature("reports", fname, int(qs["exp"][0]), qs["sig"][0])
        assert not verify_media_signature("reports", fname, int(time.time()) - 5, qs["sig"][0])

        async with client() as c:
            # Valid signed URL works without Bearer header
            assert (await c.get(signed_url)).status_code == 200
            # Anonymous without signature -> 403
            assert (await c.get(f"/api/v1/media/reports/{fname}")).status_code == 403
            # Tampered signature -> 403
            assert (await c.get(f"{parsed.path}?exp={qs['exp'][0]}&sig={'0'*64}")).status_code == 403
            # Expired signature -> 403
            old_exp = int(time.time()) - 10
            assert (await c.get(f"{parsed.path}?exp={old_exp}&sig={qs['sig'][0]}")).status_code == 403
            # Traversal -> 403/404
            assert (await c.get("/api/v1/media/reports/..%2Fsecret.txt")).status_code in (403, 404)
            # Authorized roles vs unauthorized users
            assert (await c.get(f"/api/v1/media/reports/{fname}", headers=coord.headers)).status_code == 200
            assert (await c.get(f"/api/v1/media/reports/{fname}", headers=owner.headers)).status_code == 200
            assert (await c.get(f"/api/v1/media/reports/{fname}", headers=crew_a.headers)).status_code == 200
            assert (await c.get(f"/api/v1/media/reports/{fname}", headers=other_citizen.headers)).status_code == 403
            assert (await c.get(f"/api/v1/media/reports/{fname}", headers=crew_b.headers)).status_code == 403
    finally:
        if fpath.exists():
            fpath.unlink()


# ── Admin report deletion ────────────────────────────────────────────────────

async def test_delete_report_rbac_and_full_cleanup():
    citizen = await make_user(UserRole.CITIZEN)
    coord = await make_user(UserRole.COORDINATOR)
    team_id = await make_team()
    crew = await make_user(UserRole.REPAIR_TEAM, team_id=team_id)
    admin = await make_user(UserRole.ADMIN)

    rid, ref = await make_report(submitter_id=citizen.id, status=ReportStatus.ASSIGNED)
    other_rid, _ = await make_report(submitter_id=citizen.id)
    await assign_report(rid, team_id, coord.id)

    reports_dir = Path(settings.upload_path) / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    fname = f"{uuid.uuid4().hex}.jpg"
    fpath = reports_dir / fname
    fpath.write_bytes(_jpeg_bytes())

    async with AsyncSessionLocal() as db:
        db.add(MediaAsset(
            report_id=rid, file_path=str(fpath), file_name=fname,
            mime_type="image/jpeg", file_size_bytes=fpath.stat().st_size, asset_type="report_photo",
        ))
        db.add(FuzzyPriorityAssessment(
            report_id=rid, severity_input=5.0, traffic_exposure_input=5.0,
            time_unresolved_days=1.0, safety_urgency_input=5.0,
            priority_score=55.0, priority_label="MEDIUM_HIGH",
            top_contributing_factors=[], baseline_score=50.0,
        ))
        db.add(DuplicateLink(primary_report_id=rid, duplicate_report_id=other_rid, confirmed=True))
        db.add(Notification(
            user_id=citizen.id, report_id=rid, title="Update", body="Sensitive ref note", notification_type="status"
        ))
        job = InspectionJob(
            submitted_by_id=coord.id, status=InspectionStatus.COMPLETED,
            media_type="video", source_path="uploads/inspections/fake.mp4",
        )
        db.add(job)
        await db.flush()
        frame = InspectionFrame(
            job_id=job.id, frame_index=0, frame_path="uploads/inspections/f.jpg",
            detections=[], report_id=rid,
        )
        db.add(frame)
        # Ensure PII exists on report before deletion so we verify it is absent from audit log.
        rep = await db.get(Report, rid)
        rep.submitter_email = "erase-me@example.test"
        rep.description = "Very personal street description"
        await db.commit()
        frame_id = frame.id

    async with client() as c:
        assert (await c.delete(f"/api/v1/reports/{rid}")).status_code == 401
        assert (await c.delete(f"/api/v1/reports/{rid}", headers=citizen.headers)).status_code == 403
        assert (await c.delete(f"/api/v1/reports/{rid}", headers=coord.headers)).status_code == 403
        assert (await c.delete(f"/api/v1/reports/{rid}", headers=crew.headers)).status_code == 403
        deleted = await c.delete(f"/api/v1/reports/{ref}?reason=Privacy%20request", headers=admin.headers)

    assert deleted.status_code == 200, deleted.text
    body = deleted.json()
    assert body["deleted"] is True
    assert body["public_ref"] == ref
    assert body["media_files_deleted"] == 1
    assert body["media_files_failed"] == []
    assert not fpath.exists()

    async with AsyncSessionLocal() as db:
        assert await db.get(Report, rid) is None
        assert (await db.execute(select(MediaAsset).where(MediaAsset.report_id == rid))).all() == []
        assert (await db.execute(select(RepairAssignment).where(RepairAssignment.report_id == rid))).all() == []
        assert (await db.execute(select(FuzzyPriorityAssessment).where(FuzzyPriorityAssessment.report_id == rid))).all() == []
        assert (await db.execute(select(DuplicateLink).where(DuplicateLink.primary_report_id == rid))).all() == []
        assert (await db.execute(select(Notification).where(Notification.report_id == rid))).all() == []
        assert (await db.get(InspectionFrame, frame_id)).report_id is None
        audit = (await db.execute(
            select(AuditEvent).where(AuditEvent.action == "report_deleted", AuditEvent.resource_id == rid)
        )).scalar_one()
        assert audit.details["public_ref"] == ref
        assert "erase-me@example.test" not in str(audit.details)
        assert "Very personal" not in str(audit.details)


# ── Admin API ────────────────────────────────────────────────────────────────

async def test_admin_api_rbac_and_safeguards():
    citizen = await make_user(UserRole.CITIZEN)
    coord = await make_user(UserRole.COORDINATOR)
    admin = await make_user(UserRole.ADMIN)

    async with client() as c:
        for path in ("/api/v1/admin/users", "/api/v1/admin/config", "/api/v1/admin/audit", "/api/v1/admin/retention/preview"):
            assert (await c.get(path)).status_code == 401
            assert (await c.get(path, headers=citizen.headers)).status_code == 403
            assert (await c.get(path, headers=coord.headers)).status_code == 403
            res = await c.get(path, headers=admin.headers)
            assert res.status_code == 200, path

        users = (await c.get("/api/v1/admin/users", headers=admin.headers)).json()
        assert all("hashed_password" not in u for u in users)

        cfg = (await c.get("/api/v1/admin/config", headers=admin.headers)).json()
        assert "SECRET_KEY" not in str(cfg) and "hashed_password" not in str(cfg)

        # Cannot deactivate self
        self_off = await c.patch(f"/api/v1/admin/users/{admin.id}", headers=admin.headers, json={"is_active": False})
        assert self_off.status_code == 400

        # Short password refused
        short_pw = await c.post("/api/v1/admin/users", headers=admin.headers, json={
            "email": f"short_{uuid.uuid4().hex[:6]}@example.test",
            "full_name": "Short PW",
            "password": "short",
            "role": "coordinator",
        })
        assert short_pw.status_code == 422

        # Valid coordinator creation
        new_email = f"newcoord_{uuid.uuid4().hex[:6]}@example.test"
        created = await c.post("/api/v1/admin/users", headers=admin.headers, json={
            "email": new_email,
            "full_name": "New Coord",
            "password": "Strong-Password-123!",
            "role": "coordinator",
        })
        assert created.status_code == 201
        assert created.json()["role"] == "coordinator"

        # Toggle inactive and back active
        uid = created.json()["id"]
        off = await c.patch(f"/api/v1/admin/users/{uid}", headers=admin.headers, json={"is_active": False})
        assert off.status_code == 200 and off.json()["is_active"] is False


# ── Team partial update, duplicate self-exclusion, audit ref lookup ──────────

async def test_team_partial_update_and_inactive_listing():
    coord = await make_user(UserRole.COORDINATOR)
    team_name = f"Team Edit {uuid.uuid4().hex[:6]}"
    async with client() as c:
        created = await c.post("/api/v1/teams", headers=coord.headers, json={"name": team_name, "description": "Initial"})
        assert created.status_code == 201
        tid = created.json()["id"]

        patched = await c.patch(f"/api/v1/teams/{tid}", headers=coord.headers, json={"is_active": False, "description": "Paused"})
        assert patched.status_code == 200
        assert patched.json()["is_active"] is False
        assert patched.json()["name"] == team_name
        assert patched.json()["description"] == "Paused"

        active_ids = {t["id"] for t in (await c.get("/api/v1/teams", headers=coord.headers)).json()}
        all_ids = {t["id"] for t in (await c.get("/api/v1/teams?include_inactive=true", headers=coord.headers)).json()}
        assert tid not in active_ids
        assert tid in all_ids


async def test_duplicate_candidates_by_public_ref_excludes_self():
    coord = await make_user(UserRole.COORDINATOR)
    rid, ref = await make_report(status=ReportStatus.SUBMITTED)
    async with client() as c:
        dupes = await c.get(f"/api/v1/reports/{ref}/duplicates", headers=coord.headers)
    assert dupes.status_code == 200
    assert all(d["id"] != rid and d["public_ref"] != ref for d in dupes.json())


async def test_audit_endpoint_resolves_public_ref():
    coord = await make_user(UserRole.COORDINATOR)
    rid, ref = await make_report(status=ReportStatus.SUBMITTED)
    async with AsyncSessionLocal() as db:
        db.add(AuditEvent(actor_id=coord.id, actor_email=coord.email, action="test_ev", resource_type="report", resource_id=rid, details={}))
        await db.commit()
    async with client() as c:
        res = await c.get(f"/api/v1/audit/{ref}", headers=coord.headers)
    assert res.status_code == 200
    assert any(e["action"] == "test_ev" for e in res.json())


# ── Inspection upload guards & 404 frames ────────────────────────────────────

async def test_inspection_validation_and_unknown_job_frames():
    with pytest.raises(HTTPException) as exc:
        validate_inspection_media("bad.mp4", "video/mp4", b"not a real video file payload")
    assert exc.value.status_code == 400

    with pytest.raises(HTTPException) as exc2:
        validate_gps_track_upload("track.exe", b"[]")
    assert exc2.value.status_code == 400

    coord = await make_user(UserRole.COORDINATOR)
    async with client() as c:
        res = await c.get("/api/v1/inspections/nonexistent-job-id/frames", headers=coord.headers)
    assert res.status_code == 404


# ── Copilot live_data fixes ──────────────────────────────────────────────────

async def test_copilot_live_inspections_and_busiest_team():
    assert route_question("How many inspections are there?") == LIVE
    assert route_question("Which team has the most reports?") == LIVE
    assert route_question("What is the average resolution time?") == LIVE
    async with AsyncSessionLocal() as db:
        insp = await answer_live(db, "How many inspections are there?")
        assert insp.status == "live_data"
        assert "inspection job" in insp.answer
        team_q = await answer_live(db, "Which team has the most reports?")
        assert team_q.status == "live_data"
        assert "could not find a repair team" not in team_q.answer.lower()
        # High priority must not be misread as severity=high
        prio_q = await answer_live(db, "How many high priority reports are there?")
        assert prio_q.status == "live_data"
        assert "high severity" not in prio_q.query


async def test_synthetic_public_demo_seeder_and_guard(tmp_path, monkeypatch):
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    import app.seed as seed_mod
    import app.seed_public_demo as pub_mod
    from app.db.database import Base

    eng = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'seed.db'}")
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    TestSession = async_sessionmaker(eng, expire_on_commit=False)

    async def _noop_init():
        return None

    monkeypatch.setattr(seed_mod, "AsyncSessionLocal", TestSession)
    monkeypatch.setattr(seed_mod, "init_db", _noop_init)
    monkeypatch.setattr(pub_mod, "AsyncSessionLocal", TestSession)
    monkeypatch.setattr(pub_mod, "init_db", _noop_init)
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "uploads"))

    creds = SeedCredentials(
        coordinator_email="coordinator@paventra.local",
        coordinator_password="ValidSeedPassword123!",
        coordinator_generated=False,
        team_email="team.alpha@paventra.local",
        team_password="ValidSeedPassword123!",
        team_generated=False,
        admin_email="admin@paventra.local",
        admin_password="ValidSeedPassword123!",
    )
    try:
        await seed(creds)
        await seed_public_demo("ValidCitizenPass123!", creds.coordinator_email, creds.admin_email)

        async with TestSession() as db:
            safe, _ = await check_safe_for_synthetic_seed(db)
            assert safe is True
            reps = (await db.execute(select(Report))).scalars().all()
            assert len(reps) == 5
            assert all(r.public_ref.startswith("PAV-DEMO") for r in reps)
            assert all((r.submitter_email or "").endswith(".local") for r in reps)
            assets = (await db.execute(select(MediaAsset))).scalars().all()
            assert len(assets) == 6
            assert all(m.file_name == Path(m.file_path).name for m in assets)

            # Adding any non-DEMO report must trip the synthetic safety guard.
            db.add(Report(
                public_ref="PAV-REAL1234",
                source=ReportSource.CITIZEN,
                status=ReportStatus.SUBMITTED,
                damage_type=DamageType.POTHOLE,
            ))
            await db.flush()
            safe2, reason2 = await check_safe_for_synthetic_seed(db)
            assert safe2 is False
            assert "non-synthetic" in reason2
            await db.rollback()

            # Adding any non-.local user must also trip the synthetic safety guard.
            db.add(User(
                email="real.person@gmail.com",
                full_name="Real Person",
                hashed_password="x",
                role=UserRole.CITIZEN,
            ))
            await db.flush()
            safe3, reason3 = await check_safe_for_synthetic_seed(db)
            assert safe3 is False
            assert "non-.local" in reason3
            await db.rollback()
    finally:
        await eng.dispose()


async def test_public_mode_override_creates_fuzzy_priority_and_manual_synthetic_seed(tmp_path, monkeypatch):
    """When MODEL_ENABLED=false, manual override creates FuzzyPriorityAssessment and seed_public_demo avoids fake AI."""
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    import app.seed as seed_mod
    import app.seed_public_demo as pub_mod
    from app.db.database import Base

    coord = await make_user(UserRole.COORDINATOR)
    rid, _ = await make_report(submitter_id=coord.id, status=ReportStatus.SUBMITTED)
    async with AsyncSessionLocal() as db:
        assert (await db.execute(select(FuzzyPriorityAssessment).where(FuzzyPriorityAssessment.report_id == rid))).scalar_one_or_none() is None

    async with client() as c:
        pol = await c.get("/api/v1/privacy/policy")
        assert pol.status_code == 200
        assert "model_enabled" in pol.json()

        ovr = await c.post(
            f"/api/v1/reports/{rid}/override",
            headers=coord.headers,
            json={"severity": "high", "damage_type": "pothole", "reason": "Manual coordinator review in public mode"},
        )
        assert ovr.status_code == 200, ovr.text
        data = ovr.json()
        assert data["assessment_status"] == "OVERRIDDEN"
        assert data["priority_assessment"] is not None
        assert data["priority_assessment"]["priority_score"] > 0

    # Verify seed_public_demo in YOLO-disabled public mode does not emit fake AI detections.
    eng = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'pub_no_yolo.db'}")
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    TestSession = async_sessionmaker(eng, expire_on_commit=False)

    async def _noop_init():
        return None

    monkeypatch.setattr(seed_mod, "AsyncSessionLocal", TestSession)
    monkeypatch.setattr(seed_mod, "init_db", _noop_init)
    monkeypatch.setattr(pub_mod, "AsyncSessionLocal", TestSession)
    monkeypatch.setattr(pub_mod, "init_db", _noop_init)
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setattr(pub_mod.detector, "is_available", lambda: False)

    creds = SeedCredentials(
        coordinator_email="coordinator@paventra.local",
        coordinator_password="ValidSeedPassword123!",
        coordinator_generated=False,
        team_email="team.alpha@paventra.local",
        team_password="ValidSeedPassword123!",
        team_generated=False,
        admin_email="admin@paventra.local",
        admin_password="ValidSeedPassword123!",
    )
    try:
        await seed(creds)
        await seed_public_demo("ValidCitizenPass123!", creds.coordinator_email, creds.admin_email)
        async with TestSession() as db:
            reps = (await db.execute(select(Report))).scalars().all()
            assert len(reps) == 5
            assert all(r.assessment_status == "MANUAL_TRIAGE" for r in reps)
            assert all(r.ai_confidence is None and r.ai_bounding_boxes is None for r in reps)
            fpa = (await db.execute(select(FuzzyPriorityAssessment))).scalars().all()
            assert len(fpa) == 5
    finally:
        await eng.dispose()
