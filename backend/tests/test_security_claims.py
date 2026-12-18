"""Guest-report claiming: only the single-use token proves ownership."""
import re
import uuid

import pytest
from sqlalchemy import func, select

from app.core.claim_tokens import claim_token_matches, new_claim_token
from app.core.config import settings
from app.db.database import AsyncSessionLocal
from app.models.audit import AuditEvent
from app.models.user import UserRole
from support import client, image_files, load_report, make_report, make_user

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def _no_rate_limit(monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_REPORTS_PER_HOUR", 0)


async def _guest_submit(c, email: str | None = None) -> dict:
    data = {"latitude": "12.97", "longitude": "77.59", "damage_type": "pothole"}
    if email:
        data["submitter_email"] = email
    r = await c.post("/api/v1/reports", data=data, files=image_files())
    assert r.status_code == 201, r.text
    return r.json()


async def _claim(c, user, ref, **body):
    return await c.post("/api/v1/reports/claim", json={"public_ref": ref, **body}, headers=user.headers)


# ── token helper unit behaviour ───────────────────────────────────────────────

async def test_token_helper_stores_a_digest_and_never_matches_missing_values():
    plain, stored = new_claim_token()
    assert plain != stored and re.fullmatch(r"[0-9a-f]{64}", stored)
    assert claim_token_matches(plain, stored)
    assert claim_token_matches(f"  {plain}  ", stored)               # whitespace tolerated
    assert not claim_token_matches("wrong", stored)
    for provided, held in [(None, None), ("", ""), (None, stored), (plain, None), (plain, "")]:
        assert not claim_token_matches(provided, held)               # no None == None bypass


async def test_legacy_plaintext_rows_are_still_claimable_by_token_only():
    assert claim_token_matches("legacy-token-value", "legacy-token-value")
    assert not claim_token_matches("other", "legacy-token-value")


# ── HTTP behaviour ────────────────────────────────────────────────────────────

async def test_guest_gets_token_once_and_database_stores_only_a_digest():
    async with client() as c:
        sub = await _guest_submit(c)
    assert sub["claim_token"]
    stored = (await load_report(sub["report_id"])).claim_token
    assert stored != sub["claim_token"] and re.fullmatch(r"[0-9a-f]{64}", stored)


async def test_valid_token_claims_once_and_is_then_invalid():
    owner, other = await make_user(), await make_user()
    async with client() as c:
        sub = await _guest_submit(c)
        ok = await _claim(c, owner, sub["public_ref"], claim_token=sub["claim_token"])
        replay = await _claim(c, other, sub["public_ref"], claim_token=sub["claim_token"])
        again = await _claim(c, owner, sub["public_ref"], claim_token=sub["claim_token"])
    assert ok.status_code == 200
    assert replay.status_code == 400                                  # already linked to someone else
    assert again.status_code == 200                                   # idempotent for the owner
    report = await load_report(sub["report_id"])
    assert report.submitter_id == owner.id and report.claim_token is None
    async with AsyncSessionLocal() as db:
        n = (await db.execute(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.resource_id == sub["report_id"], AuditEvent.action == "REPORT_CLAIMED"))).scalar()
    assert n == 1


async def test_wrong_or_missing_token_is_rejected():
    user = await make_user()
    async with client() as c:
        sub = await _guest_submit(c)
        wrong = await _claim(c, user, sub["public_ref"], claim_token="not-the-token")
        none = await _claim(c, user, sub["public_ref"])
    assert wrong.status_code == 400 and none.status_code == 400
    assert (await load_report(sub["report_id"])).submitter_id is None


async def test_matching_email_alone_cannot_claim_a_report():
    """The previously exploitable path: the e-mail typed on the public form is not proof."""
    victim_email = f"victim_{uuid.uuid4().hex[:10]}@example.test"
    attacker = await make_user()
    registered_with_victim_email = await make_user(email=victim_email)
    async with client() as c:
        sub = await _guest_submit(c, email=victim_email)
        typed = await _claim(c, attacker, sub["public_ref"], verification_email=victim_email)
        same_account_email = await _claim(c, registered_with_victim_email, sub["public_ref"])
    assert typed.status_code == 400
    assert same_account_email.status_code == 400
    assert (await load_report(sub["report_id"])).submitter_id is None


async def test_report_without_a_token_cannot_be_claimed_with_an_empty_one():
    user = await make_user()
    _, ref = await make_report(submitter_id=None, claim_token=None)
    async with client() as c:
        for body in ({}, {"claim_token": ""}, {"claim_token": "   "}):
            assert (await _claim(c, user, ref, **body)).status_code == 400


async def test_claim_requires_authentication_and_unknown_ref_is_404():
    user = await make_user()
    async with client() as c:
        anon = await c.post("/api/v1/reports/claim", json={"public_ref": "PAV-AAAAAAAA", "claim_token": "x"})
        unknown = await _claim(c, user, "PAV-ZZZZZZZZ", claim_token="x")
    assert anon.status_code == 401 and unknown.status_code == 404


async def test_legacy_plaintext_token_row_can_still_be_claimed():
    user = await make_user()
    _, ref = await make_report(claim_token="legacy-plain-token")
    async with client() as c:
        bad = await _claim(c, user, ref, claim_token="nope")
        good = await _claim(c, user, ref, claim_token="legacy-plain-token")
    assert bad.status_code == 400 and good.status_code == 200


async def test_claim_token_is_never_exposed_by_other_endpoints():
    owner = await make_user()
    async with client() as c:
        sub = await _guest_submit(c)
        track = (await c.get(f"/api/v1/reports/track/{sub['public_ref']}")).json()
        await _claim(c, owner, sub["public_ref"], claim_token=sub["claim_token"])
        mine = (await c.get("/api/v1/reports/mine", headers=owner.headers)).json()
        coord = await make_user(UserRole.COORDINATOR)
        detail = (await c.get(f"/api/v1/reports/{sub['report_id']}", headers=coord.headers)).json()
    for payload in (track, mine, detail):
        assert "claim_token" not in str(payload)
