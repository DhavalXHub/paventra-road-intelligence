"""Authenticated and signed-URL media serving endpoint.

Replaces unauthenticated static ``/uploads`` serving in deployed environments so uploaded
road-damage photos, completion evidence, and inspection frames require either:
  * a valid, unexpired HMAC signature issued by an authorized API response, or
  * a bearer token belonging to a coordinator/admin, the assigned repair team, or the submitter.
"""
from __future__ import annotations

import mimetypes
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_optional_user
from app.core.media_signing import (
    ALLOWED_MEDIA_FOLDERS,
    resolve_safe_media_file,
    verify_media_signature,
)
from app.db.database import get_db
from app.models.report import MediaAsset, RepairAssignment, Report
from app.models.user import User, UserRole

router = APIRouter(prefix="/media", tags=["media"])


async def _user_may_read(db: AsyncSession, user: User, folder: str, filename: str) -> bool:
    if user.role in (UserRole.COORDINATOR, UserRole.ADMIN):
        return True
    if folder == "inspections":
        return False
    asset = (
        await db.execute(select(MediaAsset).where(MediaAsset.file_name == filename))
    ).scalars().first()
    if asset is None:
        return False
    report = await db.get(Report, asset.report_id)
    if report is None:
        return False
    if user.role == UserRole.CITIZEN:
        return report.submitter_id == user.id
    if user.role == UserRole.REPAIR_TEAM and user.team_id:
        assignment = (
            await db.execute(select(RepairAssignment).where(RepairAssignment.report_id == report.id))
        ).scalar_one_or_none()
        return assignment is not None and assignment.team_id == user.team_id
    return False


@router.get("/{folder}/{filename}")
async def serve_private_media(
    folder: str,
    filename: str,
    exp: Optional[int] = Query(default=None),
    sig: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
    current_user: Optional[User] = Depends(get_optional_user),
):
    if folder not in ALLOWED_MEDIA_FOLDERS:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")

    authorized = verify_media_signature(folder, filename, exp, sig)
    if not authorized and current_user is not None:
        authorized = await _user_may_read(db, current_user, folder, filename)
    if not authorized:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Media access requires authorization or a valid signed link")

    path = resolve_safe_media_file(folder, filename)
    if path is None or not path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media file not found")

    media_type, _ = mimetypes.guess_type(str(path))
    return FileResponse(
        str(path),
        media_type=media_type or "application/octet-stream",
        headers={
            "Cache-Control": "private, max-age=300",
            "X-Content-Type-Options": "nosniff",
        },
    )
