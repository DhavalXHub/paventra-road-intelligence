"""JWT validation: token purpose, claims, signature, expiry and account state."""
import base64
import json
from datetime import datetime, timedelta, timezone

import pytest
from jose import JWTError, jwt

from app.core.config import settings
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
)
from app.models.user import UserRole
from support import bearer, client, image_files, load_report, make_user

pytestmark = pytest.mark.asyncio


def _forge(payload: dict, algorithm: str = "HS256", key: str | None = None) -> str:
    return jwt.encode(payload, key or settings.SECRET_KEY, algorithm=algorithm)


def _exp(minutes: int = 10) -> datetime:
    return datetime.now(timezone.utc) + timedelta(minutes=minutes)


# ── decode_token unit behaviour ───────────────────────────────────────────────

async def test_decode_accepts_access_and_rejects_refresh_by_default():
    assert decode_token(create_access_token("u1"))["sub"] == "u1"
    with pytest.raises(JWTError):
        decode_token(create_refresh_token("u1"))


async def test_decode_can_inspect_other_token_types_only_when_asked():
    assert decode_token(create_refresh_token("u1"), expected_type=None)["type"] == "refresh"
    assert decode_token(create_refresh_token("u1"), expected_type="refresh")["sub"] == "u1"


@pytest.mark.parametrize(
    "payload",
    [
        {"sub": "u1", "exp": _exp()},                              # no type
        {"sub": "u1", "exp": _exp(), "type": "password-reset"},    # unknown type
        {"exp": _exp(), "type": "access"},                         # no subject
        {"sub": "", "exp": _exp(), "type": "access"},              # empty subject
        {"sub": "u1", "type": "access"},                           # no expiry
        {"sub": "u1", "exp": _exp(-5), "type": "access"},          # expired
    ],
)
async def test_decode_rejects_malformed_claims(payload):
    with pytest.raises(JWTError):
        decode_token(_forge(payload))


async def test_decode_rejects_other_algorithms_and_unsigned_tokens():
    payload = {"sub": "u1", "exp": _exp(), "type": "access"}
    with pytest.raises(JWTError):
        decode_token(_forge(payload, algorithm="HS384"))          # algorithm is pinned
    header = base64.urlsafe_b64encode(json.dumps({"alg": "none", "typ": "JWT"}).encode()).rstrip(b"=")
    body = base64.urlsafe_b64encode(json.dumps({"sub": "u1", "type": "access", "exp": 4102444800}).encode()).rstrip(b"=")
    with pytest.raises(JWTError):
        decode_token(f"{header.decode()}.{body.decode()}.")       # alg=none, no signature


async def test_decode_rejects_token_signed_with_another_key():
    payload = {"sub": "u1", "exp": _exp(), "type": "access"}
    with pytest.raises(JWTError):
        decode_token(_forge(payload, key="some-other-signing-key-0123456789abcdef"))


# ── HTTP behaviour ────────────────────────────────────────────────────────────

async def test_access_token_authenticates():
    user = await make_user()
    async with client() as c:
        r = await c.get("/api/v1/auth/me", headers=user.headers)
    assert r.status_code == 200
    assert r.json()["id"] == user.id


async def test_refresh_token_cannot_authenticate_any_endpoint():
    coordinator = await make_user(UserRole.COORDINATOR)
    refresh = create_refresh_token(coordinator.id)
    async with client() as c:
        me = await c.get("/api/v1/auth/me", headers=bearer(refresh))
        coordinator_route = await c.get("/api/v1/reports", headers=bearer(refresh))
        notifications = await c.get("/api/v1/notifications", headers=bearer(refresh))
    assert me.status_code == 401
    assert coordinator_route.status_code == 401
    assert notifications.status_code == 401


async def test_login_response_still_contains_both_tokens_with_correct_types():
    user = await make_user()
    async with client() as c:
        r = await c.post("/api/v1/auth/login", json={"email": user.email, "password": user.password})
    assert r.status_code == 200
    body = r.json()
    assert decode_token(body["access_token"])["type"] == "access"
    assert decode_token(body["refresh_token"], expected_type="refresh")["type"] == "refresh"
    assert body["role"] == "citizen"


@pytest.mark.parametrize("tamper", ["signature", "garbage", "empty-bearer"])
async def test_tampered_or_garbage_tokens_are_rejected(tamper):
    user = await make_user()
    token = user.token
    if tamper == "signature":
        token = token[:-3] + ("AAA" if not token.endswith("AAA") else "BBB")
    elif tamper == "garbage":
        token = "not.a.jwt"
    else:
        token = " "
    async with client() as c:
        r = await c.get("/api/v1/auth/me", headers=bearer(token))
    assert r.status_code == 401


async def test_missing_authorization_header_is_401():
    async with client() as c:
        r = await c.get("/api/v1/auth/me")
    assert r.status_code == 401


async def test_deactivated_user_token_is_rejected():
    user = await make_user(active=False)
    async with client() as c:
        r = await c.get("/api/v1/auth/me", headers=user.headers)
    assert r.status_code == 401


async def test_token_for_unknown_user_is_rejected():
    async with client() as c:
        r = await c.get("/api/v1/auth/me", headers=bearer(create_access_token("no-such-user")))
    assert r.status_code == 401


# ── optional authentication on public submission ──────────────────────────────

async def _submit(c, headers=None):
    return await c.post(
        "/api/v1/reports",
        data={"latitude": "12.97", "longitude": "77.59", "damage_type": "pothole"},
        files=image_files(),
        headers=headers or {},
    )


async def test_submission_attributes_valid_access_token_but_not_refresh_or_inactive(monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_REPORTS_PER_HOUR", 0)
    active = await make_user()
    inactive = await make_user(active=False)

    async with client() as c:
        ok = await _submit(c, active.headers)
        as_refresh = await _submit(c, bearer(create_refresh_token(active.id)))
        as_inactive = await _submit(c, inactive.headers)

    assert ok.status_code == 201 and ok.json()["claim_token"] is None            # signed-in submission
    assert (await load_report(ok.json()["report_id"])).submitter_id == active.id

    for resp in (as_refresh, as_inactive):                                       # treated as anonymous guests
        assert resp.status_code == 201
        assert resp.json()["claim_token"]                                        # guests receive a claim token
        assert (await load_report(resp.json()["report_id"])).submitter_id is None
