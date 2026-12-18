"""
Seed script - creates a first coordinator, sample repair teams and one repair-team user.
Run from backend/:  python -m app.seed

No password is stored in this file.

* In a local environment (ENVIRONMENT=development/dev/local/test) any password that is not
  supplied is generated randomly and printed ONCE for the accounts that were just created.
* In any other environment the passwords must be supplied explicitly and are never printed.

Environment variables (all optional in a local environment):
    SEED_COORDINATOR_EMAIL, SEED_COORDINATOR_PASSWORD
    SEED_TEAM_EMAIL,        SEED_TEAM_PASSWORD
    SEED_ADMIN_EMAIL,       SEED_ADMIN_PASSWORD   (opt-in: an admin is created only when a password is supplied)
Supplied passwords must be at least 12 characters.
"""
import asyncio
import os
import secrets
import sys
from dataclasses import dataclass
from typing import Mapping

from sqlalchemy import select

from app.core.config import LOCAL_ENVIRONMENTS, settings
from app.core.security import hash_password
from app.db.database import AsyncSessionLocal, init_db
from app.models.team import RepairTeam
from app.models.user import User, UserRole

DEFAULT_COORDINATOR_EMAIL = "coordinator@paventra.local"
DEFAULT_TEAM_EMAIL = "team.alpha@paventra.local"
DEFAULT_ADMIN_EMAIL = "admin@paventra.local"
COORDINATOR_NAME = "City Coordinator"
MIN_PASSWORD_LENGTH = 12


class SeedConfigError(Exception):
    """Raised when the seed credentials are missing or too weak."""


@dataclass(frozen=True)
class SeedCredentials:
    coordinator_email: str
    coordinator_password: str
    coordinator_generated: bool
    team_email: str
    team_password: str
    team_generated: bool
    admin_email: str = DEFAULT_ADMIN_EMAIL
    admin_password: str = ""          # empty = do not create an admin


def resolve_seed_credentials(env: Mapping[str, str], environment: str) -> SeedCredentials:
    """Work out the seed credentials without ever falling back to a fixed password."""
    local = (environment or "").strip().lower() in LOCAL_ENVIRONMENTS

    def password(name: str) -> tuple[str, bool]:
        supplied = (env.get(name) or "").strip()
        if supplied:
            if len(supplied) < MIN_PASSWORD_LENGTH:
                raise SeedConfigError(f"{name} must be at least {MIN_PASSWORD_LENGTH} characters.")
            return supplied, False
        if not local:
            raise SeedConfigError(
                f"{name} must be set when ENVIRONMENT='{environment}'. "
                "Passwords are only generated automatically in a local environment."
            )
        return secrets.token_urlsafe(18), True

    coordinator_password, coordinator_generated = password("SEED_COORDINATOR_PASSWORD")
    team_password, team_generated = password("SEED_TEAM_PASSWORD")
    admin_password = (env.get("SEED_ADMIN_PASSWORD") or "").strip()
    if admin_password and len(admin_password) < MIN_PASSWORD_LENGTH:
        raise SeedConfigError(f"SEED_ADMIN_PASSWORD must be at least {MIN_PASSWORD_LENGTH} characters.")
    return SeedCredentials(
        coordinator_email=(env.get("SEED_COORDINATOR_EMAIL") or DEFAULT_COORDINATOR_EMAIL).strip().lower(),
        coordinator_password=coordinator_password,
        coordinator_generated=coordinator_generated,
        team_email=(env.get("SEED_TEAM_EMAIL") or DEFAULT_TEAM_EMAIL).strip().lower(),
        team_password=team_password,
        team_generated=team_generated,
        admin_email=(env.get("SEED_ADMIN_EMAIL") or DEFAULT_ADMIN_EMAIL).strip().lower(),
        admin_password=admin_password,
    )


def _report_account(kind: str, email: str, password: str, generated: bool) -> None:
    if generated:
        print(f"Created {kind}: {email}")
        print(f"  Generated password (shown once, store it safely): {password}")
    else:
        print(f"Created {kind}: {email}  (password taken from the environment)")


async def seed(creds: SeedCredentials) -> None:
    await init_db()
    async with AsyncSessionLocal() as db:
        existing = await db.execute(select(User).where(User.email == creds.coordinator_email))
        if existing.scalar_one_or_none():
            print(f"Coordinator already exists: {creds.coordinator_email} (password unchanged)")
        else:
            db.add(User(
                email=creds.coordinator_email,
                full_name=COORDINATOR_NAME,
                hashed_password=hash_password(creds.coordinator_password),
                role=UserRole.COORDINATOR,
            ))
            _report_account("coordinator", creds.coordinator_email, creds.coordinator_password, creds.coordinator_generated)

        teams = [
            {"name": "Team Alpha", "description": "North district road repair crew", "contact_email": "alpha@paventra.local"},
            {"name": "Team Beta",  "description": "South district road repair crew", "contact_email": "beta@paventra.local"},
            {"name": "Team Gamma", "description": "Emergency pothole repair unit",   "contact_email": "gamma@paventra.local"},
        ]
        for t in teams:
            existing_team = await db.execute(select(RepairTeam).where(RepairTeam.name == t["name"]))
            if not existing_team.scalar_one_or_none():
                db.add(RepairTeam(**t))
                print(f"Created team: {t['name']}")
            else:
                print(f"Team already exists: {t['name']}")

        await db.commit()

        alpha_team = (await db.execute(select(RepairTeam).where(RepairTeam.name == "Team Alpha"))).scalar_one_or_none()
        if alpha_team:
            member = await db.execute(select(User).where(User.email == creds.team_email))
            if member.scalar_one_or_none():
                print(f"Repair team user already exists: {creds.team_email} (password unchanged)")
            else:
                db.add(User(
                    email=creds.team_email,
                    full_name="Team Alpha Lead",
                    hashed_password=hash_password(creds.team_password),
                    role=UserRole.REPAIR_TEAM,
                    team_id=alpha_team.id,
                ))
                await db.commit()
                _report_account("repair team user", creds.team_email, creds.team_password, creds.team_generated)

        if creds.admin_password:
            if (await db.execute(select(User).where(User.email == creds.admin_email))).scalar_one_or_none():
                print(f"Admin already exists: {creds.admin_email} (password unchanged)")
            else:
                db.add(User(
                    email=creds.admin_email,
                    full_name="Platform Admin",
                    hashed_password=hash_password(creds.admin_password),
                    role=UserRole.ADMIN,
                ))
                _report_account("admin", creds.admin_email, creds.admin_password, False)

        await db.commit()
        print("\nSeed complete.")


def main() -> int:
    try:
        creds = resolve_seed_credentials(os.environ, settings.ENVIRONMENT)
    except SeedConfigError as exc:
        print(f"Seed aborted: {exc}", file=sys.stderr)
        return 2
    asyncio.run(seed(creds))
    return 0


if __name__ == "__main__":
    sys.exit(main())
