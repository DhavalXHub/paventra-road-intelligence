"""
Rate limiting for public and credential-bearing endpoints.

Design
- Sliding-window counters, one bucket per *scope* (login, register, track, ...) so a limit
  on one endpoint never consumes another endpoint's budget.
- Keys are SHA-256 digests of the client IP and, where relevant, an account/e-mail/reference,
  so no raw PII is held in memory.
- The client IP is only taken from ``X-Forwarded-For`` when ``BEHIND_TRUSTED_PROXY`` is set,
  and then from the entry the *last trusted proxy* appended (``TRUSTED_PROXY_HOPS`` from the
  right). Entries further left are client-controlled and are ignored, so a forged header cannot
  reset a limit.
- Rejections are HTTP 429 with a ``Retry-After`` header.
- Login uses a failure counter: attempts are only blocked after repeated *failures* for the
  same (IP, e-mail) pair or from the same IP, and a success clears the pair counter.
- State is in memory and per process: it resets on restart and is not shared between workers.
  A shared store (e.g. Redis) is NOT implemented; run a single worker or add one before scaling out.
"""
import hashlib
import logging
import math
import threading
import time
from dataclasses import dataclass
from typing import Dict, List, Optional

from fastapi import HTTPException, Request, status

from app.core.config import settings

logger = logging.getLogger(__name__)

# Injectable clock (tests replace it to move time without sleeping).
_now = time.time


# ── client identity ──────────────────────────────────────────────────────────

def get_trusted_client_ip(request: Request) -> str:
    """Resolve the client IP without trusting client-controlled headers.

    Without ``BEHIND_TRUSTED_PROXY`` the socket peer address is used and
    ``X-Forwarded-For`` is ignored. With it, the address appended by the last
    trusted proxy hop is used (``TRUSTED_PROXY_HOPS`` entries from the right).
    """
    if settings.BEHIND_TRUSTED_PROXY:
        header = request.headers.get("X-Forwarded-For", "")
        hops = [part.strip() for part in header.split(",") if part.strip()]
        n = max(1, int(settings.TRUSTED_PROXY_HOPS))
        if len(hops) >= n:
            return hops[-n]
    if request.client and request.client.host:
        return request.client.host
    return "127.0.0.1"


def hash_identifier(category: str, raw_val: str) -> str:
    """Anonymise identifiers (IPs, e-mails) before using them as keys."""
    digest = hashlib.sha256(raw_val.strip().lower().encode("utf-8")).hexdigest()[:16]
    return f"{category}:{digest}"


# ── limiter ──────────────────────────────────────────────────────────────────

class SlidingWindowMemoryLimiter:
    """In-memory sliding-window limiter: thread-safe, bounded, per process."""

    def __init__(self, max_tracked_keys: int = 5000):
        self._lock = threading.Lock()
        self._records: Dict[str, List[float]] = {}
        self.max_tracked_keys = max_tracked_keys
        self._ops_since_cleanup = 0

    def _prune(self, key: str, cutoff: float) -> List[float]:
        history = self._records.setdefault(key, [])
        history[:] = [t for t in history if t > cutoff]
        return history

    def check_and_record(self, key: str, limit: int, window_seconds: float = 3600.0) -> bool:
        """Record a hit unless the key is already at ``limit``. Returns False when blocked."""
        with self._lock:
            now = _now()
            history = self._prune(key, now - window_seconds)
            if len(history) >= limit:
                return False
            history.append(now)
            self._maybe_evict(now - window_seconds)
            return True

    def retry_after(self, key: str, limit: int, window_seconds: float) -> int:
        """Seconds until ``key`` has a free slot (0 if it is under the limit). Records nothing."""
        with self._lock:
            now = _now()
            history = self._prune(key, now - window_seconds)
            if len(history) < limit:
                return 0
            return max(1, math.ceil(history[len(history) - limit] + window_seconds - now))

    def record(self, key: str, window_seconds: float) -> None:
        """Unconditionally add a hit (used for failure counters)."""
        with self._lock:
            now = _now()
            self._prune(key, now - window_seconds).append(now)
            self._maybe_evict(now - window_seconds)

    def clear_key(self, key: str) -> None:
        with self._lock:
            self._records.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._records.clear()
            self._ops_since_cleanup = 0

    def _maybe_evict(self, cutoff: float) -> None:
        self._ops_since_cleanup += 1
        if self._ops_since_cleanup >= 100 or len(self._records) > self.max_tracked_keys:
            stale = [k for k, ts in self._records.items() if not ts or max(ts) <= cutoff]
            for k in stale:
                del self._records[k]
            self._ops_since_cleanup = 0


# Global in-memory instance (the name is relied on by tests).
_memory_limiter = SlidingWindowMemoryLimiter()


def _too_many(retry_after: int, what: str = "requests") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=f"Rate limit exceeded: too many {what}. Please wait {retry_after} seconds and try again.",
        headers={"Retry-After": str(retry_after)},
    )


def _enabled(limit: int) -> bool:
    return bool(settings.RATE_LIMIT_ENABLED) and limit > 0


def enforce_rate_limit(
    request: Request,
    scope: str,
    limit: int,
    window_seconds: float,
    identity: Optional[str] = None,
    what: str = "requests",
) -> None:
    """Count one hit for ``scope`` against the client IP (and ``identity`` if given).

    Raises HTTP 429 with ``Retry-After`` when either key is over ``limit`` within the window.
    """
    if not _enabled(limit):
        return
    keys = [hash_identifier(f"{scope}:ip", get_trusted_client_ip(request))]
    if identity:
        keys.append(hash_identifier(f"{scope}:id", identity))
    for key in keys:
        if not _memory_limiter.check_and_record(key, limit, window_seconds):
            raise _too_many(_memory_limiter.retry_after(key, limit, window_seconds), what)


# ── login failure counters ───────────────────────────────────────────────────

@dataclass(frozen=True)
class LoginKeys:
    pair: str   # (ip, e-mail): stops guessing against one account
    ip: str     # ip only: stops spraying many accounts from one address


def check_login_allowed(request: Request, email: str) -> LoginKeys:
    """Refuse the attempt when this (IP, e-mail) pair or IP has too many recent failures."""
    ip = get_trusted_client_ip(request)
    keys = LoginKeys(
        pair=hash_identifier("login:pair", f"{ip}|{(email or '').strip().lower()}"),
        ip=hash_identifier("login:ip", ip),
    )
    window = settings.RATE_LIMIT_LOGIN_WINDOW_SECONDS
    if _enabled(settings.RATE_LIMIT_LOGIN_FAILURES):
        wait = _memory_limiter.retry_after(keys.pair, settings.RATE_LIMIT_LOGIN_FAILURES, window)
        if wait:
            raise _too_many(wait, "failed sign-in attempts")
    if _enabled(settings.RATE_LIMIT_LOGIN_IP_FAILURES):
        wait = _memory_limiter.retry_after(keys.ip, settings.RATE_LIMIT_LOGIN_IP_FAILURES, window)
        if wait:
            raise _too_many(wait, "failed sign-in attempts")
    return keys


def record_login_failure(keys: LoginKeys) -> None:
    window = settings.RATE_LIMIT_LOGIN_WINDOW_SECONDS
    if _enabled(settings.RATE_LIMIT_LOGIN_FAILURES):
        _memory_limiter.record(keys.pair, window)
    if _enabled(settings.RATE_LIMIT_LOGIN_IP_FAILURES):
        _memory_limiter.record(keys.ip, window)


def record_login_success(keys: LoginKeys) -> None:
    """A correct password clears the pair counter (the IP counter keeps ageing out)."""
    _memory_limiter.clear_key(keys.pair)


# ── report submission (kept for backward compatibility) ──────────────────────

def enforce_submission_rate_limit(
    request: Request,
    submitter_email: Optional[str] = None,
    current_user_id: Optional[str] = None,
) -> None:
    """Hourly report-submission limit, keyed by client IP and by account/e-mail."""
    limit = settings.RATE_LIMIT_REPORTS_PER_HOUR
    if not _enabled(limit):
        return
    account = current_user_id or (submitter_email.strip().lower() if submitter_email else None)
    enforce_rate_limit(
        request,
        scope="submit",
        limit=limit,
        window_seconds=3600.0,
        identity=account,
        what="report submissions",
    )
