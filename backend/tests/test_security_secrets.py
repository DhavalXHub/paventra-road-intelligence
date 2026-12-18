"""Signing-key policy and credential-free seeding."""
import re
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.core.config import INSECURE_SECRET_KEYS, MIN_SECRET_KEY_LENGTH, Settings
from app.core.security import verify_password
from app.db.database import AsyncSessionLocal
from app.models.user import User, UserRole
from app.seed import SeedConfigError, resolve_seed_credentials, seed

STRONG = "k" * MIN_SECRET_KEY_LENGTH
PLACEHOLDERS = sorted(INSECURE_SECRET_KEYS)


def make(**kw) -> Settings:
    # _env_file=None: never read a developer's real backend/.env in these tests.
    return Settings(_env_file=None, **kw)


# ── signing key policy ────────────────────────────────────────────────────────

@pytest.mark.parametrize("environment", ["development", "dev", "local", "test", "testing", "DEVELOPMENT"])
def test_local_environments_get_an_ephemeral_random_key_instead_of_a_known_one(environment):
    a, b = make(ENVIRONMENT=environment, SECRET_KEY=""), make(ENVIRONMENT=environment, SECRET_KEY="")
    for s in (a, b):
        assert len(s.SECRET_KEY) >= MIN_SECRET_KEY_LENGTH
        assert s.SECRET_KEY not in INSECURE_SECRET_KEYS
    assert a.SECRET_KEY != b.SECRET_KEY                      # random per process, not a constant


@pytest.mark.parametrize("placeholder", PLACEHOLDERS)
def test_published_placeholders_are_replaced_locally(placeholder):
    s = make(ENVIRONMENT="development", SECRET_KEY=placeholder)
    assert s.SECRET_KEY != placeholder and len(s.SECRET_KEY) >= MIN_SECRET_KEY_LENGTH


@pytest.mark.parametrize("environment", ["production", "PRODUCTION", " Production ", "staging", "prod", "stage", "qa", "typo", ""])
@pytest.mark.parametrize("weak", ["", "short", "x" * (MIN_SECRET_KEY_LENGTH - 1), *PLACEHOLDERS])
def test_non_local_environments_refuse_a_missing_or_weak_key(environment, weak):
    with pytest.raises(ValidationError) as exc:
        make(ENVIRONMENT=environment, SECRET_KEY=weak)
    assert "SECRET_KEY" in str(exc.value)


def test_error_message_never_contains_the_rejected_key():
    secret_like = "Z9y8" * 7                                   # 28 chars: too short, looks like a secret
    with pytest.raises(ValidationError) as exc:
        make(ENVIRONMENT="production", SECRET_KEY=secret_like)
    assert secret_like not in str(exc.value)


def test_strong_key_is_accepted_everywhere_and_kept_verbatim():
    origin = {"CORS_ORIGINS": "https://app.example.com"}      # deployed environments also need a real origin
    for environment in ("production", "staging", "development"):
        assert make(ENVIRONMENT=environment, SECRET_KEY=STRONG, **origin).SECRET_KEY == STRONG
    assert make(ENVIRONMENT="production", SECRET_KEY=f"  {STRONG}  ", **origin).SECRET_KEY == STRONG   # trimmed


def test_default_settings_do_not_contain_any_published_placeholder():
    assert Settings.model_fields["SECRET_KEY"].default == ""
    assert make().SECRET_KEY not in INSECURE_SECRET_KEYS


# ── seed credentials ──────────────────────────────────────────────────────────

def test_local_seed_generates_distinct_random_passwords_when_none_supplied():
    c = resolve_seed_credentials({}, "development")
    assert c.coordinator_generated and c.team_generated
    assert len(c.coordinator_password) >= 12 and len(c.team_password) >= 12
    assert c.coordinator_password != c.team_password
    assert resolve_seed_credentials({}, "development").coordinator_password != c.coordinator_password


def test_supplied_passwords_are_used_verbatim_and_not_flagged_as_generated():
    env = {"SEED_COORDINATOR_PASSWORD": "a-long-enough-pass-1", "SEED_TEAM_PASSWORD": "another-long-pass-2",
           "SEED_COORDINATOR_EMAIL": "Boss@Example.test"}
    c = resolve_seed_credentials(env, "production")
    assert (c.coordinator_password, c.team_password) == ("a-long-enough-pass-1", "another-long-pass-2")
    assert not c.coordinator_generated and not c.team_generated
    assert c.coordinator_email == "boss@example.test"


def test_short_supplied_password_is_rejected_even_locally():
    with pytest.raises(SeedConfigError):
        resolve_seed_credentials({"SEED_COORDINATOR_PASSWORD": "short"}, "development")


@pytest.mark.parametrize("environment", ["production", "staging", "typo"])
def test_non_local_seed_never_invents_a_password(environment):
    with pytest.raises(SeedConfigError):
        resolve_seed_credentials({}, environment)
    with pytest.raises(SeedConfigError):                          # team password missing
        resolve_seed_credentials({"SEED_COORDINATOR_PASSWORD": "a-long-enough-pass-1"}, environment)


async def test_seed_creates_accounts_once_prints_only_generated_passwords_and_is_idempotent(capsys):
    suffix = re.sub(r"\W", "", str(id(capsys)))[:8]
    env = {
        "SEED_COORDINATOR_EMAIL": f"coord_{suffix}@example.test",
        "SEED_TEAM_EMAIL": f"crew_{suffix}@example.test",
        "SEED_COORDINATOR_PASSWORD": "env-supplied-coordinator-pw",
        # team password intentionally generated
    }
    creds = resolve_seed_credentials(env, "development")
    await seed(creds)
    out = capsys.readouterr().out
    assert "env-supplied-coordinator-pw" not in out                  # supplied secrets are never echoed
    assert creds.team_password in out                                # generated one is shown once

    async with AsyncSessionLocal() as db:
        coord = (await db.execute(select(User).where(User.email == creds.coordinator_email))).scalar_one()
        crew = (await db.execute(select(User).where(User.email == creds.team_email))).scalar_one()
    assert coord.role == UserRole.COORDINATOR and verify_password("env-supplied-coordinator-pw", coord.hashed_password)
    assert crew.role == UserRole.REPAIR_TEAM and crew.team_id and verify_password(creds.team_password, crew.hashed_password)

    await seed(resolve_seed_credentials(env, "development"))           # second run: nothing is reset
    out2 = capsys.readouterr().out
    assert "already exists" in out2 and "Generated password" not in out2
    async with AsyncSessionLocal() as db:
        again = (await db.execute(select(User).where(User.email == creds.coordinator_email))).scalar_one()
    assert again.hashed_password == coord.hashed_password


def test_seed_source_contains_no_fixed_password_literals():
    source = (Path(__file__).resolve().parents[1] / "app" / "seed.py").read_text(encoding="utf-8")
    assert not re.search(r"hash_password\(\s*[\"']", source)           # never hash a string literal
    assert not re.search(r"(?i)password\s*=\s*[\"'][^\"']{6,}[\"']", source)
