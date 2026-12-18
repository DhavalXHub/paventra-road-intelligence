"""HMAC-signed, short-lived URLs for private local media assets.

In deployed environments, ``/uploads`` is NOT mounted as public static files.
Instead, authorized endpoints return ``/api/v1/media/{folder}/{filename}?exp=...&sig=...``
URLs valid for ``MEDIA_URL_TTL_SECONDS``. Signatures are domain-separated from JWTs
and checked with constant-time comparison.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time
from pathlib import Path
from typing import Optional

from app.core.config import settings

ALLOWED_MEDIA_FOLDERS = frozenset({"reports", "completions", "inspections"})
_SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,200}$")
_DOMAIN_PREFIX = "paventra-media-v1:"


def is_safe_media_target(folder: str, filename: str) -> bool:
    if folder not in ALLOWED_MEDIA_FOLDERS:
        return False
    if not filename or ".." in filename or "/" in filename or "\\" in filename or "\x00" in filename:
        return False
    return bool(_SAFE_FILENAME_RE.match(filename))


def _signature(folder: str, filename: str, exp: int) -> str:
    msg = f"{_DOMAIN_PREFIX}{folder}/{filename}:{exp}".encode("utf-8")
    return hmac.new(settings.SECRET_KEY.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def sign_media_path(folder: str, filename: str, ttl_seconds: Optional[int] = None) -> str:
    """Build a short-lived signed API path for a local media asset."""
    if not is_safe_media_target(folder, filename):
        raise ValueError("Invalid media folder or filename")
    ttl = int(ttl_seconds if ttl_seconds is not None else settings.MEDIA_URL_TTL_SECONDS)
    exp = int(time.time()) + max(60, ttl)
    sig = _signature(folder, filename, exp)
    return f"/api/v1/media/{folder}/{filename}?exp={exp}&sig={sig}"


def verify_media_signature(folder: str, filename: str, exp: Optional[int], sig: Optional[str]) -> bool:
    """Return True iff the folder/filename are valid, unexpired, and the HMAC matches."""
    if not is_safe_media_target(folder, filename) or exp is None or not sig:
        return False
    if int(exp) < int(time.time()):
        return False
    expected = _signature(folder, filename, int(exp))
    return secrets.compare_digest(expected, sig.strip().lower())


def resolve_safe_media_file(folder: str, filename: str) -> Optional[Path]:
    """Resolve ``folder/filename`` strictly inside ``settings.upload_path / folder``."""
    if not is_safe_media_target(folder, filename):
        return None
    base = (settings.upload_path / folder).resolve()
    target = (base / filename).resolve()
    if base not in target.parents:
        return None
    return target
