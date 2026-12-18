"""Repair-team object-level authorisation and job-list isolation."""
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.core.config import settings
from app.db.database import AsyncSessionLocal
from app.models.audit import AuditEvent
from app.models.report import MediaAsset, RepairAssignment, Report, ReportStatus, ReportStatusHistory
from app.models.user import UserRole
from support import assign_report, client, jpeg_bytes, load_report, make_report, make_team, make_user

pytestmark = pytest.mark.asyncio


def _photo():
    return {"photo": ("done.jpg", jpeg_bytes(), "image/jpeg")}


async def _count(model, **where) -> int:
    async with AsyncSessionLocal() as db:
        q = select(func.count()).select_from(model)
        for key, value in where.items():
            q = q.where(getattr(model, key) == value)
        return (await db.execute(q)).scalar() or 0


def _completion_files() -> int:
    folder = Path(settings.UPLOAD_DIR) / "completions"
    return len(list(folder.glob("*"))) if folder.exists() else 0


async def _scenario(status=ReportStatus.ASSIGNED):
    """Two teams, a crew member for each, a coordinator and one job for team A."""
    team_a, team_b = await make_team(), await make_team()
    crew_a = await make_user(UserRole.REPAIR_TEAM, team_id=team_a)
    crew_b = await make_user(UserRole.REPAIR_TEAM, team_id=team_b)
    coordinator = await make_user(UserRole.COORDINATOR)
    report_id, ref = await make_report(ReportStatus.VERIFIED)
    await assign_report(report_id, team_a, coordinator.id, status=status)
    return crew_a, crew_b, coordinator, report_id, ref


# ── start work ────────────────────────────────────────────────────────────────

async def test_other_team_cannot_start_job_by_uuid_or_ref():
    crew_a, crew_b, _, report_id, ref = await _scenario()
    async with client() as c:
        by_id = await c.patch(f"/api/v1/teams/jobs/{report_id}/start", headers=crew_b.headers)
        by_ref = await c.patch(f"/api/v1/teams/jobs/{ref}/start", headers=crew_b.headers)
    assert by_id.status_code == 403 and by_ref.status_code == 403
    assert (await load_report(report_id)).status == ReportStatus.ASSIGNED
    assert await _count(ReportStatusHistory, report_id=report_id) == 0
    assert await _count(AuditEvent, resource_id=report_id) == 0


async def test_assigned_team_can_start_by_uuid_and_by_public_ref():
    crew_a, _, _, report_id, ref = await _scenario()
    async with client() as c:
        r = await c.patch(f"/api/v1/teams/jobs/{ref}/start", headers=crew_a.headers)
    assert r.status_code == 200
    assert r.json()["report_id"] == report_id           # canonical id, not the ref
    assert (await load_report(report_id)).status == ReportStatus.IN_PROGRESS
    assert await _count(AuditEvent, resource_id=report_id) == 1


async def test_crew_without_team_or_with_inactive_team_is_refused():
    _, _, coordinator, report_id, ref = await _scenario()
    teamless = await make_user(UserRole.REPAIR_TEAM, team_id=None)
    dead_team = await make_team(active=False)
    dead_crew = await make_user(UserRole.REPAIR_TEAM, team_id=dead_team)
    async with client() as c:
        for crew in (teamless, dead_crew):
            assert (await c.patch(f"/api/v1/teams/jobs/{report_id}/start", headers=crew.headers)).status_code == 403
            assert (await c.post(f"/api/v1/reports/{ref}/completion", files=_photo(), headers=crew.headers)).status_code == 403


async def test_inactive_team_assignment_is_refused_even_for_its_own_crew():
    team = await make_team(active=False)
    crew = await make_user(UserRole.REPAIR_TEAM, team_id=team)
    coordinator = await make_user(UserRole.COORDINATOR)
    report_id, _ = await make_report(ReportStatus.VERIFIED)
    await assign_report(report_id, team, coordinator.id)
    async with client() as c:
        r = await c.patch(f"/api/v1/teams/jobs/{report_id}/start", headers=crew.headers)
    assert r.status_code == 403


async def test_crew_cannot_start_an_unassigned_report():
    team = await make_team()
    crew = await make_user(UserRole.REPAIR_TEAM, team_id=team)
    report_id, _ = await make_report(ReportStatus.VERIFIED)           # never assigned
    async with client() as c:
        r = await c.patch(f"/api/v1/teams/jobs/{report_id}/start", headers=crew.headers)
    assert r.status_code == 403


async def test_unknown_report_is_404_and_citizen_is_403():
    team = await make_team()
    crew = await make_user(UserRole.REPAIR_TEAM, team_id=team)
    citizen = await make_user(UserRole.CITIZEN)
    async with client() as c:
        assert (await c.patch("/api/v1/teams/jobs/does-not-exist/start", headers=crew.headers)).status_code == 404
        assert (await c.patch("/api/v1/teams/jobs/x/start", headers=citizen.headers)).status_code == 403


# ── completion evidence ───────────────────────────────────────────────────────

async def test_other_team_cannot_submit_completion_and_nothing_is_stored():
    _, crew_b, _, report_id, ref = await _scenario(status=ReportStatus.IN_PROGRESS)
    files_before = _completion_files()
    async with client() as c:
        by_id = await c.post(f"/api/v1/reports/{report_id}/completion", files=_photo(), headers=crew_b.headers)
        by_ref = await c.post(f"/api/v1/reports/{ref}/completion", files=_photo(), headers=crew_b.headers)
    assert by_id.status_code == 403 and by_ref.status_code == 403
    assert (await load_report(report_id)).status == ReportStatus.IN_PROGRESS
    assert await _count(MediaAsset, report_id=report_id) == 0
    assert await _count(ReportStatusHistory, report_id=report_id) == 0
    assert _completion_files() == files_before               # ownership is checked before the upload is stored


async def test_assigned_team_completion_by_public_ref_uses_canonical_report_id():
    crew_a, _, _, report_id, ref = await _scenario(status=ReportStatus.IN_PROGRESS)
    async with client() as c:
        r = await c.post(
            f"/api/v1/reports/{ref}/completion",
            data={"notes": "filled and levelled"},
            files=_photo(),
            headers=crew_a.headers,
        )
    assert r.status_code == 200 and r.json()["status"] == "pending_verification"
    assert await _count(MediaAsset, report_id=report_id) == 1       # FK is the UUID, not the ref
    assert await _count(MediaAsset, report_id=ref) == 0
    assert await _count(AuditEvent, resource_id=report_id, action="completion_submitted") == 1


async def test_coordinator_can_still_act_on_any_job():
    _, _, coordinator, report_id, ref = await _scenario()
    async with client() as c:
        start = await c.patch(f"/api/v1/teams/jobs/{report_id}/start", headers=coordinator.headers)
        done = await c.post(f"/api/v1/reports/{ref}/completion", files=_photo(), headers=coordinator.headers)
    assert start.status_code == 200 and done.status_code == 200


# ── my-jobs isolation ─────────────────────────────────────────────────────────

async def test_my_jobs_only_lists_the_callers_team_and_fails_closed_without_a_team():
    crew_a, crew_b, coordinator, report_id, _ = await _scenario()
    teamless = await make_user(UserRole.REPAIR_TEAM, team_id=None)
    async with client() as c:
        a = (await c.get("/api/v1/teams/my-jobs", headers=crew_a.headers)).json()
        b = (await c.get("/api/v1/teams/my-jobs", headers=crew_b.headers)).json()
        none = (await c.get("/api/v1/teams/my-jobs", headers=teamless.headers))
        coord = (await c.get("/api/v1/teams/my-jobs", headers=coordinator.headers)).json()
    assert [j["report_id"] for j in a] == [report_id]
    assert all(j["report_id"] != report_id for j in b)
    assert none.status_code == 200 and none.json() == []
    assert any(j["report_id"] == report_id for j in coord)       # coordinators keep the global view


# ── assignment by public reference ────────────────────────────────────────────

async def test_assign_by_public_ref_stores_uuid_and_reassignment_replaces():
    coordinator = await make_user(UserRole.COORDINATOR)
    team_1, team_2 = await make_team(), await make_team()
    report_id, ref = await make_report(ReportStatus.VERIFIED)
    async with client() as c:
        first = await c.post(f"/api/v1/reports/{ref}/assign", json={"team_id": team_1}, headers=coordinator.headers)
        second = await c.post(f"/api/v1/reports/{ref}/assign", json={"team_id": team_2}, headers=coordinator.headers)
    assert first.status_code == 200 and second.status_code == 200
    assert second.json()["report_id"] == report_id
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(select(RepairAssignment).where(RepairAssignment.report_id == report_id))).scalars().all()
        orphan = (await db.execute(select(RepairAssignment).where(RepairAssignment.report_id == ref))).scalars().all()
    assert [r.team_id for r in rows] == [team_2]                    # exactly one, the latest
    assert orphan == []
