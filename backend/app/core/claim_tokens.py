"""Single-use claim tokens for guest reports.

A guest receives the plaintext token exactly once (in the submission response).
Only its SHA-256 digest is stored, so a leaked database does not let anyone
take over guest reports. Rows created before this change hold the plaintext
token; they are still honoured until they are claimed.
"""
import hashlib
import re
import secrets

_HEX64 = re.compile(r"^[0-9a-f]{64}$")


def _digest(token: str) -> str:
    return hashlib.sha256(token.strip().encode("utf-8")).hexdigest()


def new_claim_token() -> tuple[str, str]:
    """Return ``(plaintext_for_the_guest, value_to_store)``."""
    plain = secrets.token_urlsafe(32)
    return plain, _digest(plain)


def claim_token_matches(provided: str | None, stored: str | None) -> bool:
    """Constant-time check. Missing values never match (no ``None == None`` bypass)."""
    if not provided or not provided.strip() or not stored:
        return False
    if _HEX64.match(stored):
        return secrets.compare_digest(_digest(provided), stored)
    # Legacy row that stored the plaintext token.
    return secrets.compare_digest(provided.strip(), stored)
