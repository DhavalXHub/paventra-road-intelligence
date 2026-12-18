"""Rate limiting on credential-bearing and public endpoints."""
import asyncio
import threading

import pytest
from starlette.requests import Request

from app.core import rate_limiter, security
from app.core.config import settings
from app.core.rate_limiter import SlidingWindowMemoryLimiter, get_trusted_client_ip
from support import client, image_files, make_report, make_user

pytestmark = pytest.mark.asyncio


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def advance(self, seconds: float):
        self.t += seconds


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(rate_limiter, "_now", lambda: c.t)
    return c


def _request(xff: str | None = None, peer: str = "10.0.0.5") -> Request:
    headers = [(b"x-forwarded-for", xff.encode())] if xff is not None else []
    return Request({"type": "http", "method": "GET", "path": "/", "query_string": b"", "headers": headers, "client": (peer, 1234)})


async def _login(c, email, password, headers=None):
    return await c.post("/api/v1/auth/login", json={"email": email, "password": password}, headers=headers or {})


# ── login lockout ─────────────────────────────────────────────────────────────

async def test_repeated_failures_lock_the_pair_even_for_the_correct_password(clock):
    user = await make_user()
    async with client() as c:
        for _ in range(settings.RATE_LIMIT_LOGIN_FAILURES):
            assert (await _login(c, user.email, "wrong-password")).status_code == 401
        locked = await _login(c, user.email, user.password)               # correct, but locked out
        assert locked.status_code == 429
        assert int(locked.headers["Retry-After"]) > 0
        assert "Rate limit exceeded" in locked.json()["detail"]
        clock.advance(settings.RATE_LIMIT_LOGIN_WINDOW_SECONDS + 1)        # window passes
        assert (await _login(c, user.email, user.password)).status_code == 200


async def test_success_clears_the_pair_counter(clock):
    user = await make_user()
    async with client() as c:
        for _ in range(settings.RATE_LIMIT_LOGIN_FAILURES - 1):
            await _login(c, user.email, "wrong-password")
        assert (await _login(c, user.email, user.password)).status_code == 200
        for _ in range(settings.RATE_LIMIT_LOGIN_FAILURES - 1):             # budget is fresh again
            assert (await _login(c, user.email, "wrong-password")).status_code == 401


async def test_locking_one_account_does_not_lock_another_account_from_the_same_ip(clock):
    victim, other = await make_user(), await make_user()
    async with client() as c:
        for _ in range(settings.RATE_LIMIT_LOGIN_FAILURES):
            await _login(c, victim.email, "wrong-password")
        assert (await _login(c, victim.email, victim.password)).status_code == 429
        assert (await _login(c, other.email, other.password)).status_code == 200


async def test_password_spraying_across_accounts_is_stopped_by_the_ip_ceiling(clock, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_LOGIN_IP_FAILURES", 4)
    users = [await make_user() for _ in range(5)]
    async with client() as c:
        for u in users[:4]:
            assert (await _login(c, u.email, "wrong-password")).status_code == 401   # 1 failure each
        assert (await _login(c, users[4].email, users[4].password)).status_code == 429


async def test_unknown_emails_are_throttled_too(clock):
    async with client() as c:
        for _ in range(settings.RATE_LIMIT_LOGIN_FAILURES):
            assert (await _login(c, "nobody@example.test", "x")).status_code == 401
        assert (await _login(c, "nobody@example.test", "x")).status_code == 429


async def test_login_limits_do_not_consume_other_scopes(clock):
    user = await make_user()
    async with client() as c:
        for _ in range(settings.RATE_LIMIT_LOGIN_FAILURES):
            await _login(c, user.email, "wrong-password")
        assert (await _login(c, user.email, user.password)).status_code == 429
        assert (await c.get("/api/health")).status_code == 200
        assert (await c.post("/api/v1/auth/register",
                             json={"email": "fresh_user@example.test", "full_name": "F", "password": "long-enough-password"})
                ).status_code in (201, 400)          # 400 only if the address exists from an earlier run


async def test_limits_can_be_switched_off(clock, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", False)
    user = await make_user()
    async with client() as c:
        for _ in range(settings.RATE_LIMIT_LOGIN_FAILURES + 3):
            assert (await _login(c, user.email, "wrong-password")).status_code == 401


# ── other endpoints ───────────────────────────────────────────────────────────

async def test_registration_is_limited_per_ip(clock, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_REGISTER_PER_HOUR", 2)
    async with client() as c:
        codes = []
        for i in range(3):
            r = await c.post("/api/v1/auth/register",
                             json={"email": f"reg_{i}_{id(clock)}@example.test", "full_name": "R", "password": "long-enough-password"})
            codes.append(r.status_code)
        assert codes[:2] == [201, 201] and codes[2] == 429
        clock.advance(3601)
        again = await c.post("/api/v1/auth/register",
                             json={"email": f"reg_x_{id(clock)}@example.test", "full_name": "R", "password": "long-enough-password"})
        assert again.status_code == 201


async def test_google_sign_in_attempts_are_limited_before_any_outbound_call(clock, monkeypatch):
    calls = {"n": 0}

    class _Resp:
        status_code = 401

        def json(self):
            return {}

    class _FakeClient:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, *a, **k):
            calls["n"] += 1
            return _Resp()

    monkeypatch.setattr("app.api.v1.auth.httpx.AsyncClient", _FakeClient)
    monkeypatch.setattr(settings, "GOOGLE_OAUTH_ENABLED", True)
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "test-client-id")
    monkeypatch.setattr(settings, "RATE_LIMIT_GOOGLE_PER_10MIN", 2)
    async with client() as c:
        codes = [(await c.post("/api/v1/auth/google", json={"credential": "x"})).status_code for _ in range(3)]
    assert codes == [401, 401, 429]
    assert calls["n"] == 2                                   # the third attempt never reached Google


async def test_public_tracking_is_limited(clock, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_TRACK_PER_MINUTE", 3)
    _, ref = await make_report()
    async with client() as c:
        codes = [(await c.get(f"/api/v1/reports/track/{ref}")).status_code for _ in range(4)]
        assert codes == [200, 200, 200, 429]
        clock.advance(61)
        assert (await c.get(f"/api/v1/reports/track/{ref}")).status_code == 200


async def test_public_evidence_upload_is_limited_and_notes_are_capped(clock, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_EVIDENCE_PER_HOUR", 2)
    _, ref = await make_report()
    async with client() as c:
        too_long = await c.post(f"/api/v1/reports/track/{ref}/evidence", data={"notes": "x" * 2001})
        assert too_long.status_code == 422
        clock.advance(3601)                                    # forget the request above
        statuses = [(await c.post(f"/api/v1/reports/track/{ref}/evidence", data={"notes": "ok"})).status_code for _ in range(3)]
    assert statuses == [200, 200, 429]


async def test_fuzzy_simulator_is_limited_but_still_public(clock, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_SIMULATE_PER_MINUTE", 2)
    async with client() as c:
        codes = [(await c.post("/api/v1/analytics/fuzzy-simulate", json={"severity": 5})).status_code for _ in range(3)]
    assert codes == [200, 200, 429]


async def test_claim_attempts_have_their_own_budget(clock, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_REPORTS_PER_HOUR", 1)
    monkeypatch.setattr(settings, "RATE_LIMIT_CLAIM_PER_HOUR", 2)
    user = await make_user()
    _, ref = await make_report()
    async with client() as c:
        sub = await c.post("/api/v1/reports", data={"latitude": "12.9", "longitude": "77.5"}, files=image_files(), headers=user.headers)
        assert sub.status_code == 201                          # uses the whole submission budget
        statuses = [(await c.post("/api/v1/reports/claim", json={"public_ref": ref, "claim_token": "x"}, headers=user.headers)).status_code
                    for _ in range(3)]
    assert statuses == [400, 400, 429]                         # claims were not starved by submissions


# ── client-IP resolution ──────────────────────────────────────────────────────

async def test_forwarded_header_is_ignored_unless_a_trusted_proxy_is_configured(monkeypatch):
    monkeypatch.setattr(settings, "BEHIND_TRUSTED_PROXY", False)
    assert get_trusted_client_ip(_request("1.2.3.4, 5.6.7.8", peer="10.0.0.5")) == "10.0.0.5"


async def test_trusted_proxy_uses_the_entry_appended_by_the_proxy_not_the_forgeable_one(monkeypatch):
    monkeypatch.setattr(settings, "BEHIND_TRUSTED_PROXY", True)
    monkeypatch.setattr(settings, "TRUSTED_PROXY_HOPS", 1)
    assert get_trusted_client_ip(_request("6.6.6.6, 203.0.113.9")) == "203.0.113.9"       # leftmost is client-forged
    monkeypatch.setattr(settings, "TRUSTED_PROXY_HOPS", 2)
    assert get_trusted_client_ip(_request("6.6.6.6, 203.0.113.9, 10.1.1.1")) == "203.0.113.9"
    assert get_trusted_client_ip(_request("203.0.113.9")) == "10.0.0.5"                   # fewer entries than hops: socket peer
    assert get_trusted_client_ip(_request(None)) == "10.0.0.5"


async def test_forging_the_header_cannot_reset_a_login_lockout(clock, monkeypatch):
    user = await make_user()
    for flag in (False, True):                                 # without a proxy the header is ignored; with one the forged part is
        rate_limiter._memory_limiter.clear()
        monkeypatch.setattr(settings, "BEHIND_TRUSTED_PROXY", flag)
        monkeypatch.setattr(settings, "TRUSTED_PROXY_HOPS", 1)
        async with client() as c:
            for i in range(settings.RATE_LIMIT_LOGIN_FAILURES):
                await _login(c, user.email, "wrong-password", headers={"X-Forwarded-For": f"9.9.9.{i}, 203.0.113.7"})
            blocked = await _login(c, user.email, user.password, headers={"X-Forwarded-For": "1.1.1.1, 203.0.113.7"})
        assert blocked.status_code == 429, f"BEHIND_TRUSTED_PROXY={flag}"


# ── limiter unit behaviour ────────────────────────────────────────────────────

async def test_sliding_window_blocks_reports_retry_after_and_expires(clock):
    lim = SlidingWindowMemoryLimiter()
    assert all(lim.check_and_record("k", 3, 60) for _ in range(3))
    assert not lim.check_and_record("k", 3, 60)
    assert 1 <= lim.retry_after("k", 3, 60) <= 60
    clock.advance(30)
    assert lim.retry_after("k", 3, 60) <= 30 and not lim.check_and_record("k", 3, 60)
    clock.advance(31)
    assert lim.retry_after("k", 3, 60) == 0 and lim.check_and_record("k", 3, 60)


async def test_memory_stays_bounded(clock):
    lim = SlidingWindowMemoryLimiter(max_tracked_keys=50)
    for i in range(500):
        lim.check_and_record(f"key-{i}", 1, 10)
        clock.advance(11)                                      # every earlier key is stale
    assert len(lim._records) <= 150


# ── password hashing ──────────────────────────────────────────────────────────

async def test_bcrypt_runs_off_the_event_loop_and_unknown_accounts_cost_a_hash(monkeypatch):
    seen = []
    real = security.verify_password

    def spy(plain, hashed):
        seen.append(threading.current_thread() is threading.main_thread())
        return real(plain, hashed)

    monkeypatch.setattr(security, "verify_password", spy)
    user = await make_user()
    assert await security.verify_password_async(user.password, security.hash_password(user.password)) is True
    assert await security.verify_password_async("anything", None) is False              # unknown account
    assert seen == [False, False]                                                       # both ran in worker threads
    assert await asyncio.sleep(0, result="loop still responsive") == "loop still responsive"
