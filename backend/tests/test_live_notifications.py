"""Live notifications and the repair team's job list: who is told what, in which order, and only after a commit."""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import update

from app.db.database import AsyncSessionLocal
from app.models.report import RepairAssignment, ReportStatus
from app.models.user import UserRole
from app.services.notifications import service as notes
from support import assign_report, client, jpeg_bytes, make_report, make_team, make_user

pytestmark = pytest.mark.asyncio


def _drain(queue: asyncio.Queue) -> list[dict]:
    frames = []
    while not queue.empty():
        frames.append(queue.get_nowait())
    return frames


async def _titles(c, user) -> list[str]:
    res = await c.get("/api/v1/notifications", headers=user.headers)
    assert res.status_code == 200
    return [n["title"] for n in res.json()]


async def test_my_jobs_lists_the_newest_assignment_first():
    team = await make_team()
    crew = await make_user(UserRole.REPAIR_TEAM, team)
    boss = await make_user(UserRole.COORDINATOR)
    refs = {}
    for name, age_days in (("old", 5), ("middle", 2), ("new", 0)):
        rid, ref = await make_report(ReportStatus.VERIFIED)
        await assign_report(rid, team, boss.id)
        async with AsyncSessionLocal() as db:
            await db.execute(
                update(RepairAssignment)
                .where(RepairAssignment.report_id == rid)
                .values(assigned_at=datetime.now(timezone.utc) - timedelta(days=age_days))
            )
            await db.commit()
        refs[name] = ref
    async with client() as c:
        jobs = (await c.get("/api/v1/teams/my-jobs", headers=crew.headers)).json()
    assert [j["public_ref"] for j in jobs] == [refs["new"], refs["middle"], refs["old"]]
    for key in ("priority_score", "reported_at", "resolved_at", "sent_back_reason"):
        assert key in jobs[0]


async def test_assigning_a_report_tells_the_crew_live_and_stores_it():
    team, other_team = await make_team(), await make_team()
    crew = await make_user(UserRole.REPAIR_TEAM, team)
    outsider = await make_user(UserRole.REPAIR_TEAM, other_team)
    boss = await make_user(UserRole.COORDINATOR)
    rid, ref = await make_report(ReportStatus.VERIFIED)

    live = notes.subscribe_sse(crew.id)
    other_live = notes.subscribe_sse(outsider.id)
    try:
        async with client() as c:
            res = await c.post(
                f"/api/v1/reports/{rid}/assign", headers=boss.headers,
                json={"team_id": team, "notes": "Bring cold-mix patch"},
            )
            assert res.status_code == 200, res.text
            frames = _drain(live)
            assert len(frames) == 1
            assert frames[0]["title"] == f"New work order {ref}"
            assert "Bring cold-mix patch" in frames[0]["body"]
            assert frames[0]["action_url"] == f"/team/jobs?job={rid}"
            assert frames[0]["is_read"] is False
            assert _drain(other_live) == []                      # another team is not told
            assert f"New work order {ref}" in await _titles(c, crew)   # and it is stored for later
            assert f"New work order {ref}" not in await _titles(c, outsider)
    finally:
        notes.unsubscribe_sse(crew.id, live)
        notes.unsubscribe_sse(outsider.id, other_live)


async def test_the_list_links_each_role_to_its_own_page():
    team = await make_team()
    crew = await make_user(UserRole.REPAIR_TEAM, team)
    boss = await make_user(UserRole.COORDINATOR)
    rid, _ = await make_report(ReportStatus.VERIFIED)
    async with client() as c:
        await c.post(f"/api/v1/reports/{rid}/assign", headers=boss.headers, json={"team_id": team})
        crew_items = (await c.get("/api/v1/notifications", headers=crew.headers)).json()
        assert crew_items[0]["action_url"] == f"/team/jobs?job={rid}"
        # the coordinator who assigned it is not notified about their own action; a new report would link to its page
        async with AsyncSessionLocal() as db:
            await notes.notify_coordinators(db, title="x", body="y", notification_type="new_report", report_id=rid)
            await db.commit()
        boss_items = (await c.get("/api/v1/notifications", headers=boss.headers)).json()
        assert boss_items[0]["action_url"] == f"/coordinator/reports/{rid}"


async def test_reassigning_withdraws_the_job_from_the_first_team():
    first, second = await make_team(), await make_team()
    crew_a = await make_user(UserRole.REPAIR_TEAM, first)
    crew_b = await make_user(UserRole.REPAIR_TEAM, second)
    boss = await make_user(UserRole.COORDINATOR)
    rid, ref = await make_report(ReportStatus.VERIFIED)
    async with client() as c:
        await c.post(f"/api/v1/reports/{rid}/assign", headers=boss.headers, json={"team_id": first})
        await c.post(f"/api/v1/reports/{rid}/assign", headers=boss.headers, json={"team_id": second})
        assert f"Work order {ref} reassigned" in await _titles(c, crew_a)
        assert f"New work order {ref}" in await _titles(c, crew_b)


async def test_event_is_held_until_commit_and_dropped_on_rollback():
    user = await make_user(UserRole.COORDINATOR)
    queue = notes.subscribe_sse(user.id)
    try:
        async with AsyncSessionLocal() as db:
            await notes.create_notification(db, user_id=user.id, title="held", body="b", notification_type="t")
            assert queue.empty()                       # flushed, not yet committed: nothing is sent
            await db.commit()
            assert [f["title"] for f in _drain(queue)] == ["held"]

        async with AsyncSessionLocal() as db:
            await notes.create_notification(db, user_id=user.id, title="undone", body="b", notification_type="t")
            await db.rollback()
            await db.commit()
            assert queue.empty()                       # a rolled-back notification is never announced
    finally:
        notes.unsubscribe_sse(user.id, queue)


async def test_full_repair_loop_notifies_each_side():
    team = await make_team()
    crew = await make_user(UserRole.REPAIR_TEAM, team)
    boss = await make_user(UserRole.COORDINATOR)
    citizen = await make_user(UserRole.CITIZEN)
    rid, ref = await make_report(ReportStatus.VERIFIED, submitter_id=citizen.id)
    async with client() as c:
        assert (await c.post(f"/api/v1/reports/{rid}/assign", headers=boss.headers, json={"team_id": team})).status_code == 200
        assert "Report " + ref + " updated" in await _titles(c, citizen)

        assert (await c.patch(f"/api/v1/teams/jobs/{rid}/start", headers=crew.headers)).status_code == 200
        assert f"Work started: {ref}" in await _titles(c, boss)

        done = await c.post(
            f"/api/v1/reports/{rid}/completion", headers=crew.headers,
            data={"notes": "patched"}, files={"photo": ("after.jpg", jpeg_bytes(), "image/jpeg")},
        )
        assert done.status_code == 200, done.text
        assert f"Repair completed: {ref}" in await _titles(c, boss)

        back = await c.patch(
            f"/api/v1/reports/{rid}/status", headers=boss.headers,
            json={"status": "in_progress", "reason": "Edges are still loose"},
        )
        assert back.status_code == 200, back.text
        assert f"Repair sent back: {ref}" in await _titles(c, crew)
        job = (await c.get("/api/v1/teams/my-jobs", headers=crew.headers)).json()[0]
        assert job["sent_back_reason"] == "Edges are still loose"

        await c.post(
            f"/api/v1/reports/{rid}/completion", headers=crew.headers,
            files={"photo": ("again.jpg", jpeg_bytes(shade=120), "image/jpeg")},
        )
        ok = await c.patch(f"/api/v1/reports/{rid}/status", headers=boss.headers, json={"status": "resolved"})
        assert ok.status_code == 200, ok.text
        assert f"Repair verified: {ref}" in await _titles(c, crew)
        job = (await c.get("/api/v1/teams/my-jobs", headers=crew.headers)).json()[0]
        assert job["status"] == "resolved" and job["sent_back_reason"] is None


async def test_the_stream_requires_a_valid_session():
    async with client() as c:
        assert (await c.get("/api/v1/notifications/stream")).status_code == 401
        bad = await c.get("/api/v1/notifications/stream", headers={"Authorization": "Bearer nope"})
        assert bad.status_code == 401


async def test_every_time_sent_to_the_browser_names_its_time_zone():
    """A bare "2026-12-22T06:54:59" is read as local time by browsers and shows hours off (5.5 h in India)."""
    team = await make_team()
    crew = await make_user(UserRole.REPAIR_TEAM, team)
    boss = await make_user(UserRole.COORDINATOR)
    rid, _ = await make_report(ReportStatus.VERIFIED)
    zone = ("Z", "+00:00")
    async with client() as c:
        await c.post(f"/api/v1/reports/{rid}/assign", headers=boss.headers, json={"team_id": team})
        job = (await c.get("/api/v1/teams/my-jobs", headers=crew.headers)).json()[0]
        note = (await c.get("/api/v1/notifications", headers=crew.headers)).json()[0]
        report = (await c.get(f"/api/v1/reports/{rid}", headers=boss.headers)).json()
    for label, value in (("assigned_at", job["assigned_at"]), ("reported_at", job["reported_at"]),
                         ("notification.created_at", note["created_at"]), ("report.created_at", report["created_at"])):
        assert value.endswith(zone), f"{label} has no time zone: {value}"
