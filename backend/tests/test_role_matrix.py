"""Role mapping and authorisation for every role: anonymous, citizen, coordinator, repair team, admin.

One table drives the checks: for each protected endpoint family the set of roles that may call it. The
matrix is asserted end to end through real sign-in (``/auth/login`` -> token -> ``/auth/me`` -> endpoint).
"""
import uuid

import pytest
from jose import jwt

from app.core.config import settings
from app.models.user import UserRole
from support import bearer, client, make_report, make_team, make_user

C, K, R, A = UserRole.CITIZEN, UserRole.COORDINATOR, UserRole.REPAIR_TEAM, UserRole.ADMIN
ANON = None

# (method, path template, roles allowed to call it). {rid} is replaced by an existing report id.
MATRIX = [
    ("GET", "/api/v1/auth/me", {C, K, R, A}),
    ("GET", "/api/v1/reports", {K, A}),
    ("GET", "/api/v1/reports/recent", {K, A}),
    ("GET", "/api/v1/reports/map/markers", {K, A}),
    ("GET", "/api/v1/reports/{rid}", {K, A}),
    ("GET", "/api/v1/reports/{rid}/duplicates", {K, A}),
    ("GET", "/api/v1/audit/{rid}", {K, A}),
    ("GET", "/api/v1/reports/mine", {C, K, R, A}),
    ("GET", "/api/v1/analytics/summary", {K, A}),
    ("GET", "/api/v1/analytics/batch", {K, A}),
    ("GET", "/api/v1/bda/dataset-summary", {K, A}),
    ("GET", "/api/v1/bda/export", {K, A}),
    ("GET", "/api/v1/teams", {K, A}),
    ("GET", "/api/v1/teams/my-jobs", {R, K, A}),
    ("GET", "/api/v1/inspections", {K, A}),
    ("GET", "/api/v1/notifications", {C, K, R, A}),
    ("POST", "/api/v1/reports/backfill-assessments", {K, A}),
]
ROLES = [C, K, R, A]


@pytest.fixture()
async def world():
    team_id = await make_team()
    users = {
        C: await make_user(C),
        K: await make_user(K),
        R: await make_user(R, team_id=team_id),
        A: await make_user(A),
    }
    rid, ref = await make_report(submitter_id=users[C].id)
    return users, rid


async def _call(c, method, path, headers):
    return await c.request(method, path, headers=headers)


@pytest.mark.parametrize("method,path,allowed", MATRIX, ids=[f"{m} {p}" for m, p, _ in MATRIX])
async def test_each_role_gets_exactly_the_access_it_is_meant_to_have(world, method, path, allowed):
    users, rid = world
    path = path.format(rid=rid)
    async with client() as c:
        anon = await _call(c, method, path, {})
        assert anon.status_code == 401, f"anonymous: {anon.status_code} {anon.text[:120]}"
        for role in ROLES:
            res = await _call(c, method, path, users[role].headers)
            if role in allowed:
                assert res.status_code not in (401, 403), f"{role.value} blocked: {res.status_code} {res.text[:120]}"
            else:
                assert res.status_code == 403, f"{role.value} not refused: {res.status_code}"


@pytest.mark.parametrize("role", ROLES, ids=lambda r: r.value)
async def test_login_me_and_jwt_agree_on_the_role(role):
    user = await make_user(role, team_id=await make_team() if role == R else None)
    async with client() as c:
        res = await c.post("/api/v1/auth/login", json={"email": user.email, "password": user.password})
        assert res.status_code == 200
        body = res.json()
        assert body["role"] == role.value                       # lower-case value the frontend maps on
        me = await c.get("/api/v1/auth/me", headers=bearer(body["access_token"]))
        assert me.status_code == 200 and me.json()["role"] == role.value and me.json()["email"] == user.email
    claims = jwt.decode(body["access_token"], settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    assert claims["sub"] == user.id and claims["type"] == "access" and claims["exp"] > 0
    assert "role" not in claims and "password" not in str(claims)   # authority comes from the database, not the token
    refresh = jwt.decode(body["refresh_token"], settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    assert refresh["type"] == "refresh"


async def test_role_changes_and_deactivation_take_effect_immediately_for_existing_tokens():
    from app.db.database import AsyncSessionLocal
    from app.models.user import User
    user = await make_user(K)
    async with client() as c:
        assert (await c.get("/api/v1/analytics/summary", headers=user.headers)).status_code == 200
        async with AsyncSessionLocal() as db:
            row = await db.get(User, user.id)
            row.role = UserRole.CITIZEN
            await db.commit()
        assert (await c.get("/api/v1/analytics/summary", headers=user.headers)).status_code == 403
        async with AsyncSessionLocal() as db:
            row = await db.get(User, user.id)
            row.is_active = False
            await db.commit()
        assert (await c.get("/api/v1/auth/me", headers=user.headers)).status_code in (401, 403)


async def test_self_registration_can_only_create_citizens():
    email = f"reg_{uuid.uuid4().hex[:8]}@example.test"
    async with client() as c:
        res = await c.post("/api/v1/auth/register", json={
            "email": email, "password": "Register-Pass-123", "full_name": "Sneaky", "role": "admin", "team_id": "x"})
        assert res.status_code == 201
        assert res.json()["role"] == "citizen"
        login = await c.post("/api/v1/auth/login", json={"email": email, "password": "Register-Pass-123"})
        assert login.json()["role"] == "citizen"
        assert (await c.get("/api/v1/analytics/summary", headers=bearer(login.json()["access_token"]))).status_code == 403


async def test_google_sign_in_is_refused_cleanly_when_not_configured(monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_OAUTH_ENABLED", False)
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", None)
    async with client() as c:
        cfg = (await c.get("/api/v1/auth/config")).json()
        assert cfg["google_enabled"] is False and cfg["google_client_id"] is None
        res = await c.post("/api/v1/auth/google", json={"credential": "x" * 40})
        assert res.status_code in (400, 501, 503) and "not configured" in res.json()["detail"].lower()


async def test_google_config_is_exposed_only_when_enabled_and_has_a_client_id(monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_OAUTH_ENABLED", True)
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "123-abc.apps.googleusercontent.com")
    async with client() as c:
        cfg = (await c.get("/api/v1/auth/config")).json()
    assert cfg["google_enabled"] is True and cfg["google_client_id"] == "123-abc.apps.googleusercontent.com"
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", None)
    async with client() as c:
        assert (await c.get("/api/v1/auth/config")).json()["google_enabled"] is False
