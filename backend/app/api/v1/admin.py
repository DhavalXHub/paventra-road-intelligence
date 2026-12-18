"""Admin-only management endpoints: users, non-secret system config, audit log, retention preview."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.deps import require_admin
from app.core.security import hash_password_async
from app.db.database import get_db
from app.models.audit import AuditEvent
from app.models.report import Report, ReportStatus
from app.models.team import RepairTeam
from app.models.user import User, UserRole
from app.schemas.schemas import UserOut

router = APIRouter(prefix="/admin", tags=["admin"])

MIN_ADMIN_CREATED_PASSWORD_LEN = 12


class AdminUserCreate(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    full_name: str = Field(min_length=2, max_length=255)
    password: str = Field(min_length=MIN_ADMIN_CREATED_PASSWORD_LEN, max_length=128)
    role: UserRole = UserRole.CITIZEN
    team_id: Optional[str] = None


class AdminUserUpdate(BaseModel):
    role: Optional[UserRole] = None
    team_id: Optional[str] = None
    is_active: Optional[bool] = None
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=255)


def _audit(db: AsyncSession, actor: User, action: str, resource_type: str, resource_id: str | None, details: dict) -> None:
    db.add(AuditEvent(
        actor_id=actor.id,
        actor_email=actor.email,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        details=details,
    ))


@router.get("/users", response_model=list[UserOut])
async def list_users(
    role: Optional[UserRole] = Query(default=None),
    include_inactive: bool = Query(default=True),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
):
    q = select(User).order_by(User.created_at.desc())
    if role is not None:
        q = q.where(User.role == role)
    if not include_inactive:
        q = q.where(User.is_active.is_(True))
    return list((await db.execute(q)).scalars().all())


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def create_user(
    body: AdminUserCreate,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    email = body.email.strip().lower()
    if "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(status_code=400, detail="Invalid email address")
    exists = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if exists:
        raise HTTPException(status_code=409, detail="Email already registered")
    if body.role == UserRole.REPAIR_TEAM:
        if not body.team_id:
            raise HTTPException(status_code=400, detail="Repair-team users must be assigned to a team")
        team = await db.get(RepairTeam, body.team_id)
        if not team:
            raise HTTPException(status_code=404, detail="Repair team not found")
    elif body.team_id:
        team = await db.get(RepairTeam, body.team_id)
        if not team:
            raise HTTPException(status_code=404, detail="Repair team not found")

    user = User(
        email=email,
        full_name=body.full_name.strip(),
        hashed_password=await hash_password_async(body.password),
        role=body.role,
        team_id=body.team_id,
        is_active=True,
    )
    db.add(user)
    await db.flush()
    _audit(db, admin, "admin_user_created", "user", user.id, {
        "role": user.role.value,
        "has_team": bool(user.team_id),
    })
    await db.commit()
    await db.refresh(user)
    return user


@router.patch("/users/{user_id}", response_model=UserOut)
async def update_user(
    user_id: str,
    body: AdminUserUpdate,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    if user.id == admin.id:
        if body.is_active is False:
            raise HTTPException(status_code=400, detail="You cannot deactivate your own admin account")
        if body.role is not None and body.role != UserRole.ADMIN:
            raise HTTPException(status_code=400, detail="You cannot remove your own admin role")

    # Never leave the system without an active administrator.
    removing_admin = (
        user.role == UserRole.ADMIN
        and user.is_active
        and (body.is_active is False or (body.role is not None and body.role != UserRole.ADMIN))
    )
    if removing_admin:
        active_admins = (await db.execute(
            select(func.count(User.id)).where(User.role == UserRole.ADMIN, User.is_active.is_(True))
        )).scalar() or 0
        if active_admins <= 1:
            raise HTTPException(status_code=400, detail="Cannot deactivate or demote the last active admin")

    changes: dict = {}
    if body.full_name is not None:
        user.full_name = body.full_name.strip()
        changes["full_name_updated"] = True
    if body.role is not None and body.role != user.role:
        changes["role_from"] = user.role.value
        changes["role_to"] = body.role.value
        user.role = body.role
    if body.team_id is not None:
        if body.team_id == "":
            user.team_id = None
            changes["team_cleared"] = True
        else:
            team = await db.get(RepairTeam, body.team_id)
            if not team:
                raise HTTPException(status_code=404, detail="Repair team not found")
            user.team_id = team.id
            changes["team_id"] = team.id
    if body.is_active is not None and body.is_active != user.is_active:
        user.is_active = body.is_active
        changes["is_active"] = body.is_active

    if user.role == UserRole.REPAIR_TEAM and user.is_active and not user.team_id:
        raise HTTPException(status_code=400, detail="Active repair-team users must be assigned to a team")

    if changes:
        _audit(db, admin, "admin_user_updated", "user", user.id, changes)
        await db.commit()
        await db.refresh(user)
    return user


@router.get("/config")
async def get_system_config(_: User = Depends(require_admin)):
    """Safe, non-secret runtime configuration snapshot for administrators."""
    model_available = False
    if settings.MODEL_ENABLED:
        from app.services.vision.inference import detector
        model_available = detector.is_available()
    return {
        "app_version": settings.APP_VERSION,
        "environment": settings.ENVIRONMENT,
        "database_driver": "postgresql" if "postgresql" in settings.DATABASE_URL else "sqlite",
        "storage_backend": settings.STORAGE_BACKEND,
        "public_uploads_enabled": settings.effective_public_uploads_enabled,
        "api_docs_enabled": settings.effective_api_docs_enabled,
        "media_url_ttl_seconds": settings.MEDIA_URL_TTL_SECONDS,
        "max_upload_size_mb": settings.MAX_UPLOAD_SIZE_MB,
        "max_video_upload_size_mb": settings.MAX_VIDEO_UPLOAD_SIZE_MB,
        "max_image_pixels": settings.MAX_IMAGE_PIXELS,
        "behind_trusted_proxy": settings.BEHIND_TRUSTED_PROXY,
        "trusted_proxy_hops": settings.TRUSTED_PROXY_HOPS,
        "model_enabled": settings.MODEL_ENABLED,
        "model_available": model_available,
        "model_confidence_threshold": settings.MODEL_CONFIDENCE_THRESHOLD,
        "hotspot_analysis_enabled": settings.HOTSPOT_ANALYSIS_ENABLED,
        "ai_copilot_enabled": settings.AI_COPILOT_ENABLED,
        "llm_provider": settings.LLM_PROVIDER,
        "llm_model": settings.LLM_MODEL if settings.LLM_PROVIDER != "none" else None,
        "data_retention_days": settings.DATA_RETENTION_DAYS,
        "retention_policy_approved": settings.RETENTION_POLICY_APPROVED,
        "privacy_contact_configured": bool(settings.PRIVACY_CONTACT.strip()),
        "demo_hosted_notice": settings.DEMO_HOSTED_NOTICE,
        "rate_limits": {
            "enabled": settings.RATE_LIMIT_ENABLED,
            "reports_per_hour": settings.RATE_LIMIT_REPORTS_PER_HOUR,
            "login_failures": settings.RATE_LIMIT_LOGIN_FAILURES,
            "login_ip_failures": settings.RATE_LIMIT_LOGIN_IP_FAILURES,
            "login_window_seconds": settings.RATE_LIMIT_LOGIN_WINDOW_SECONDS,
            "register_per_hour": settings.RATE_LIMIT_REGISTER_PER_HOUR,
            "track_per_minute": settings.RATE_LIMIT_TRACK_PER_MINUTE,
            "copilot_ask_per_minute": settings.COPILOT_ASK_PER_MINUTE,
        },
    }


@router.get("/audit")
async def list_system_audit(
    limit: int = Query(50, ge=1, le=200),
    action: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
):
    q = select(AuditEvent).order_by(AuditEvent.created_at.desc()).limit(limit)
    if action:
        q = q.where(AuditEvent.action == action)
    rows = (await db.execute(q)).scalars().all()
    return [
        {
            "id": e.id,
            "action": e.action,
            "resource_type": e.resource_type,
            "resource_id": e.resource_id,
            "actor_email": e.actor_email,
            "details": e.details,
            "created_at": e.created_at.isoformat(),
        }
        for e in rows
    ]


@router.get("/retention/preview")
async def retention_preview(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Read-only preview of closed reports older than the configured retention period."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=settings.DATA_RETENTION_DAYS)
    eligible = (await db.execute(
        select(func.count(Report.id)).where(
            Report.status.in_([ReportStatus.RESOLVED, ReportStatus.REJECTED]),
            Report.updated_at < cutoff,
        )
    )).scalar() or 0
    return {
        "retention_days": settings.DATA_RETENTION_DAYS,
        "retention_policy_approved": settings.RETENTION_POLICY_APPROVED,
        "cutoff_iso": cutoff.isoformat(),
        "eligible_closed_reports": eligible,
        "auto_delete_enabled": False,
        "note": "Read-only preview. No report is automatically deleted until a retention policy is approved and triggered.",
    }
