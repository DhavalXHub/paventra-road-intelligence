"""Hotspot analysis endpoint (coordinators and admins). Read-only; reports enabled=false unless switched on."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.deps import require_coordinator
from app.db.database import get_db
from app.models.report import DuplicateLink, Report
from app.models.user import User
from app.services.analytics.hotspots import CLOSED_STATUSES, find_hotspots

router = APIRouter(prefix="/analytics", tags=["Hotspots"])


def _enum(value):
    return value.value if hasattr(value, "value") else (str(value) if value is not None else None)


@router.get("/hotspots")
async def hotspots(
    eps_m: float | None = Query(default=None, ge=25, le=2000, description="neighbour radius in metres"),
    min_reports: int | None = Query(default=None, ge=2, le=50),
    include_closed: bool = Query(default=False, description="also cluster resolved and rejected reports"),
    _: User = Depends(require_coordinator),
    db: AsyncSession = Depends(get_db),
):
    if not settings.HOTSPOT_ANALYSIS_ENABLED:
        return {"enabled": False, "hotspots": []}
    eps = eps_m or settings.HOTSPOT_EPS_METERS
    min_samples = min_reports or settings.HOTSPOT_MIN_REPORTS

    duplicates = select(DuplicateLink.duplicate_report_id).where(DuplicateLink.confirmed.is_(True))
    query = (
        select(Report.id, Report.public_ref, Report.status, Report.severity, Report.damage_type,
               Report.latitude, Report.longitude, Report.priority_score, Report.created_at)
        .where(Report.latitude.isnot(None), Report.longitude.isnot(None), Report.id.not_in(duplicates))
        .order_by(Report.created_at.desc())
        .limit(settings.HOTSPOT_MAX_POINTS)
    )
    rows = [
        {"id": r.id, "public_ref": r.public_ref, "status": _enum(r.status), "severity": _enum(r.severity),
         "damage_type": _enum(r.damage_type), "lat": r.latitude, "lon": r.longitude,
         "priority_score": r.priority_score,
         "created_at": r.created_at if r.created_at.tzinfo else r.created_at.replace(tzinfo=timezone.utc)}
        for r in (await db.execute(query)).all()
    ]
    if not include_closed:
        rows = [r for r in rows if r["status"] not in CLOSED_STATUSES]
    found, noise = find_hotspots(rows, eps_m=eps, min_samples=min_samples, now=datetime.now(timezone.utc))
    return {
        "enabled": True,
        "params": {"eps_m": eps, "min_reports": min_samples, "include_closed": include_closed},
        "reports_considered": len(rows), "unclustered_reports": noise,
        "hotspots": [h.__dict__ for h in found],
        "method": "DBSCAN on great-circle distance. Ranked by the sum of the official priority scores of open reports; "
                  "it is descriptive and does not change any report's priority.",
    }
