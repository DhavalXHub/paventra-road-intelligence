"""Shared helpers for the security / reliability test modules.

Kept separate from ``test_api.py`` so the older suite stays untouched.
Nothing here embeds a literal credential: passwords are generated per call.
"""
import io
import secrets
import uuid
from dataclasses import dataclass
from typing import Optional

from httpx import ASGITransport, AsyncClient
from PIL import Image

from app.core.security import create_access_token, hash_password
from app.db.database import AsyncSessionLocal
from app.main import app
from app.models.report import (
    DamageType,
    RepairAssignment,
    Report,
    ReportSource,
    ReportStatus,
)
from app.models.team import RepairTeam
from app.models.user import User, UserRole


def client() -> AsyncClient:
    """In-process ASGI client (no network, no server)."""
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def jpeg_bytes(size: int = 64, shade: int = 90) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (size, size), (shade, shade, shade)).save(buf, format="JPEG")
    return buf.getvalue()


def image_files(name: str = "photo.jpg", shade: int = 90) -> dict:
    return {"image": (name, jpeg_bytes(shade=shade), "image/jpeg")}


@dataclass
class TestUser:
    __test__ = False  # not a pytest class
    id: str
    email: str
    password: str
    role: UserRole
    team_id: Optional[str]

    @property
    def token(self) -> str:
        return create_access_token(self.id)

    @property
    def headers(self) -> dict:
        return bearer(self.token)


async def make_team(name: Optional[str] = None, active: bool = True) -> str:
    async with AsyncSessionLocal() as db:
        team = RepairTeam(name=name or f"team-{uuid.uuid4().hex[:8]}", is_active=active)
        db.add(team)
        await db.commit()
        return team.id


async def make_user(
    role: UserRole = UserRole.CITIZEN,
    team_id: Optional[str] = None,
    active: bool = True,
    email: Optional[str] = None,
) -> TestUser:
    password = secrets.token_urlsafe(18)
    email = email or f"u_{uuid.uuid4().hex[:10]}@example.test"
    async with AsyncSessionLocal() as db:
        user = User(
            email=email.lower(),
            full_name="Test User",
            hashed_password=hash_password(password),
            role=role,
            team_id=team_id,
            is_active=active,
        )
        db.add(user)
        await db.commit()
        return TestUser(user.id, user.email, password, role, team_id)


async def make_report(
    status: ReportStatus = ReportStatus.VERIFIED,
    submitter_id: Optional[str] = None,
    submitter_email: Optional[str] = None,
    claim_token: Optional[str] = None,
) -> tuple[str, str]:
    """Insert a report row directly. Returns ``(id, public_ref)``."""
    async with AsyncSessionLocal() as db:
        report = Report(
            public_ref=f"PAV-{uuid.uuid4().hex[:8].upper()}",
            source=ReportSource.CITIZEN,
            status=status,
            damage_type=DamageType.POTHOLE,
            submitter_id=submitter_id,
            submitter_email=submitter_email,
            claim_token=claim_token,
        )
        db.add(report)
        await db.commit()
        return report.id, report.public_ref


async def assign_report(report_id: str, team_id: str, assigned_by_id: str, status: ReportStatus = ReportStatus.ASSIGNED) -> None:
    async with AsyncSessionLocal() as db:
        db.add(RepairAssignment(report_id=report_id, team_id=team_id, assigned_by_id=assigned_by_id))
        report = await db.get(Report, report_id)
        report.status = status
        await db.commit()


async def load_report(report_id: str) -> Report:
    async with AsyncSessionLocal() as db:
        return await db.get(Report, report_id)
