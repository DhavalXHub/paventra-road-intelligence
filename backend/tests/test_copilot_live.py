"""The Copilot answers questions about live data from the database, never from road-maintenance documents,
and says so when the data does not exist. No language model is involved in live answers."""
import re
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.core import rate_limiter
from app.core.config import settings
from app.db.database import AsyncSessionLocal
from app.models.report import DamageType, Report, ReportSource, ReportStatus, SeverityLevel
from app.models.user import UserRole
from app.services.copilot import llm as llm_module
from app.services.copilot.live_data import KNOWLEDGE, LIVE, route_question
from copilot_support import FakeLLM, SEALING
from support import assign_report, client, make_report, make_team, make_user

LIVE_QUESTIONS = [
    "How many reports have been registered?",
    "how many reports are there",
    "What is the total number of reports submitted so far?",
    "How many reports are resolved?",
    "How many reports are pending?",
    "How many critical severity reports do we have?",
    "How many potholes were reported in the last 7 days?",
    "Show the breakdown of reports by status",
    "Which reports have the highest priority?",
    "What is the average time to resolve a report?",
    "How many reports are overdue?",
    "How many hotspots are there?",
    "How many reports are assigned to Team Alpha?",
    "How many users are registered?",
    "How many reports were submitted today?",
    "What is the status of report PAV-ABCD1234?",
    "How many repair teams do we have?",
    "How much did repairs cost this month?",          # live-data question about something Paventra does not hold
    "How many reports were filed in Mumbai?",         # ... or cannot group by
]
KNOWLEDGE_QUESTIONS = [
    "What is the purpose of a backer rod in crack sealing?",
    "Which steps of a crack treatment operation are optional?",
    "Why are asphalt cutbacks rarely used today?",
    "How should a pothole be repaired?",
    "How many passes of compaction does a pothole patch need?",
    "When should crack sealing be avoided?",
    "What temperature should hot pour sealant be applied at?",
    "Explain how to prepare the edges of a pothole",
    "What is the capital of France?",
]


@pytest.mark.parametrize("question", LIVE_QUESTIONS)
def test_live_questions_are_routed_to_the_database(question):
    assert route_question(question) == LIVE, question


@pytest.mark.parametrize("question", KNOWLEDGE_QUESTIONS)
def test_knowledge_questions_stay_with_the_documents(question):
    assert route_question(question) == KNOWLEDGE, question


@pytest.fixture()
def copilot_on(monkeypatch):
    monkeypatch.setattr(settings, "AI_COPILOT_ENABLED", True)
    monkeypatch.setattr(settings, "LLM_PROVIDER", "none")
    rate_limiter._memory_limiter.clear()


@pytest.fixture()
async def coord():
    return await make_user(UserRole.COORDINATOR)


async def ask(coord, question):
    async with client() as c:
        r = await c.post("/api/v1/copilot/ask", headers=coord.headers, json={"question": question})
    assert r.status_code == 200, r.text
    return r.json()


async def db_count(*conditions):
    async with AsyncSessionLocal() as db:
        return (await db.execute(select(func.count(Report.id)).where(*conditions))).scalar() or 0


async def add_report(status=ReportStatus.SUBMITTED, severity=None, damage=DamageType.POTHOLE, created=None, resolved=None, score=None):
    async with AsyncSessionLocal() as db:
        r = Report(public_ref=f"PAV-{uuid.uuid4().hex[:8].upper()}", source=ReportSource.CITIZEN, status=status,
                   damage_type=damage, severity=severity, priority_score=score,
                   created_at=created or datetime.now(timezone.utc), resolved_at=resolved)
        db.add(r)
        await db.commit()
        return r.id, r.public_ref


def total_in(rows):
    return sum(r[1] for r in rows)


def first_int(text, pattern):
    return int(re.search(pattern, text).group(1))


async def test_total_report_count_comes_from_the_database_not_from_documents(copilot_on, coord):
    expected = await db_count()
    out = await ask(coord, "How many reports have been registered?")
    assert out["status"] == "live_data" and out["mode"] == "live_data"
    assert out["citations"] == [] and out["meta"]["route"] == "live"
    assert f"There {'is' if expected == 1 else 'are'} {expected} report" in out["answer"]
    assert total_in(out["data"]["rows"]) == expected
    assert "Counted from the live Paventra database" in out["answer"]


async def test_counts_follow_the_data_exactly(copilot_on, coord):
    before = await ask(coord, "How many reports are resolved?")
    n0 = first_int(before["answer"], r"(\d+) report")
    for _ in range(2):
        await add_report(ReportStatus.RESOLVED)
    await add_report(ReportStatus.REJECTED)
    after = await ask(coord, "How many reports are resolved?")
    n1 = first_int(after["answer"], r"(\d+) report")
    assert n1 == n0 + 2
    assert n1 == await db_count(Report.status == ReportStatus.RESOLVED)


async def test_severity_damage_time_and_team_filters(copilot_on, coord):
    old = datetime.now(timezone.utc) - timedelta(days=40)
    await add_report(severity=SeverityLevel.CRITICAL, damage=DamageType.CRACK)
    await add_report(severity=SeverityLevel.CRITICAL, damage=DamageType.CRACK, created=old)
    out = await ask(coord, "How many critical severity reports do we have?")
    assert first_int(out["answer"], r"(\d+) report") == await db_count(Report.severity == SeverityLevel.CRITICAL)
    cracks = await ask(coord, "How many cracks were reported in the last 7 days?")
    since = datetime.now(timezone.utc) - timedelta(days=7)
    assert first_int(cracks["answer"], r"(\d+) crack report") == await db_count(
        Report.damage_type == DamageType.CRACK, Report.created_at >= since)

    team = f"Team Zed {uuid.uuid4().hex[:4]}"
    team_id = await make_team(team)
    admin = await make_user(UserRole.ADMIN)
    rid, _ = await make_report()
    await assign_report(rid, team_id, admin.id)
    by_team = await ask(coord, f"How many reports are assigned to {team}?")
    assert re.search(r"There is 1 report", by_team["answer"]), by_team["answer"]


async def test_breakdown_returns_a_table_that_sums_to_the_total(copilot_on, coord):
    out = await ask(coord, "Show the breakdown of reports by status")
    assert out["status"] == "live_data" and out["data"]["columns"] == ["Status", "Reports"]
    assert total_in(out["data"]["rows"]) == await db_count()


async def test_highest_priority_lists_only_open_scored_reports(copilot_on, coord):
    from sqlalchemy import delete
    from app.db.database import AsyncSessionLocal
    from app.models.report import Report
    id_hi, ref_hi = await add_report(ReportStatus.VERIFIED, score=99.5)
    id_res, _ = await add_report(ReportStatus.RESOLVED, score=100.0)          # resolved: must never be listed
    try:
        out = await ask(coord, "Which reports have the highest priority?")
        refs = [r[0] for r in out["data"]["rows"]]
        assert ref_hi in refs
        assert all(r[1] not in ("resolved", "rejected") for r in out["data"]["rows"])
        scores = [r[4] for r in out["data"]["rows"]]
        assert scores == sorted(scores, reverse=True)
    finally:
        # The query ranks ties oldest-first and returns only a few rows, so reports left over from earlier runs
        # would push this test's own report out of the answer. Leave the shared test database as it was found.
        async with AsyncSessionLocal() as db:
            await db.execute(delete(Report).where(Report.id.in_([id_hi, id_res])))
            await db.commit()


async def test_a_specific_report_by_reference_and_an_unknown_one(copilot_on, coord):
    _, ref = await add_report(ReportStatus.IN_PROGRESS, severity=SeverityLevel.HIGH)
    out = await ask(coord, f"What is the status of report {ref}?")
    assert out["status"] == "live_data" and ref in out["answer"] and "in progress" in out["answer"]
    missing = await ask(coord, "What is the status of report PAV-ZZZZZZZZ?")
    assert missing["status"] == "unavailable" and "No report with the reference" in missing["answer"]


async def test_average_resolution_time_is_computed_from_timestamps(copilot_on, coord):
    now = datetime.now(timezone.utc)
    await add_report(ReportStatus.RESOLVED, created=now - timedelta(days=10), resolved=now - timedelta(days=6))
    out = await ask(coord, "What is the average time to resolve a report?")
    assert out["status"] == "live_data" and "days" in out["answer"] and out["data"]["columns"] == ["Measure", "Days"]
    assert dict(out["data"]["rows"])["Average"] > 0


@pytest.mark.parametrize("question,fragment", [
    ("How much did repairs cost this month?", "does not record"),
    ("How many reports were filed in Mumbai?", "not grouped by city"),
])
async def test_questions_about_data_paventra_does_not_hold_say_so(copilot_on, coord, question, fragment):
    out = await ask(coord, question)
    assert out["status"] == "unavailable" and out["mode"] == "unavailable"
    assert fragment in out["answer"] and "I will not guess" in out["answer"]
    assert out["citations"] == [] and out["data"] is None


async def test_live_answers_never_call_the_language_model_or_the_documents(copilot_on, coord):
    fake = FakeLLM("This must never be shown [S1]")
    llm_module.set_provider(fake)
    try:
        out = await ask(coord, "How many reports are pending?")
    finally:
        llm_module.set_provider(None)
    assert fake.calls == [] and out["status"] == "live_data" and "This must never be shown" not in out["answer"]


async def test_hotspots_are_reported_honestly_when_the_feature_is_off(copilot_on, coord, monkeypatch):
    monkeypatch.setattr(settings, "HOTSPOT_ANALYSIS_ENABLED", False)
    out = await ask(coord, "How many hotspots are there?")
    assert out["status"] == "unavailable" and "switched off" in out["answer"]
    monkeypatch.setattr(settings, "HOTSPOT_ANALYSIS_ENABLED", True)
    on = await ask(coord, "How many hotspots are there?")
    assert on["status"] == "live_data" and "hotspot" in on["answer"]


async def test_knowledge_questions_still_use_the_documents_and_state_their_mode(copilot_on, coord):
    from app.services.copilot import store
    async with AsyncSessionLocal() as db:
        for d in await store.list_documents(db):
            await store.delete_document(db, d.id)
        await store.ingest_document(db, "sealing.txt", SEALING.encode(), title="Sealing guide")
    try:
        out = await ask(coord, "When should overbanding of crack sealant be avoided?")
        assert out["status"] == "retrieval_only" and out["mode"] == "passages_only" and out["citations"]
        fake = FakeLLM("Overbanding is rough under traffic [S1].")
        llm_module.set_provider(fake)
        try:
            gen = await ask(coord, "When should overbanding of crack sealant be avoided?")
        finally:
            llm_module.set_provider(None)
        assert gen["status"] == "answered" and gen["mode"] == "generated" and gen["used_citation_ids"] == ["S1"]
    finally:
        async with AsyncSessionLocal() as db:
            for d in await store.list_documents(db):
                await store.delete_document(db, d.id)
        store.invalidate_cache()


def test_docker_service_names_count_as_local_model_servers():
    local = llm_module._is_local
    assert local("http://ollama:11434/v1") and local("http://localhost:11434/v1") and local("http://host.docker.internal:11434/v1")
    assert not local("https://api.groq.com/openai/v1") and not local("https://api.openai.com/v1")
