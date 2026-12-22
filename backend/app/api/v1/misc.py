"""Teams, notifications, analytics, and audit API routes."""
import logging
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
import asyncio
import json

from app.core.access import require_job_access, resolve_report
from app.core.config import settings
from app.core.deps import get_db, get_current_user, get_stream_user_id, require_coordinator, require_team_or_above
from app.core.rate_limiter import enforce_rate_limit
from app.models.user import User, UserRole
from app.models.team import RepairTeam
from app.models.report import Report, RepairAssignment, ReportStatus, ReportStatusHistory
from app.models.audit import AuditEvent
from sqlalchemy.orm import selectinload
from app.schemas.schemas import TeamCreate, TeamUpdate, TeamOut, NotificationOut, AnalyticsSummary, TrendPoint
from app.services.notifications.service import (
    SSE_CLOSED, create_notification, describe_report, get_notifications, mark_read, notify_coordinators,
    notify_user, subscribe_sse, unsubscribe_sse,
)
from app.services.analytics.summary import get_summary_stats, get_trends

logger = logging.getLogger(__name__)

from pydantic import BaseModel, Field
from app.services.prioritization.fuzzy_engine import compute_priority, describe_model

class FuzzySimulateRequest(BaseModel):
    severity: float = Field(5.0, ge=0.0, le=10.0, description="Estimated damage severity (0-10)")
    traffic_exposure: float = Field(5.0, ge=0.0, le=10.0, description="Traffic volume / road hierarchy (0-10)")
    time_unresolved_days: float = Field(0.0, ge=0.0, le=365.0, description="Days pending (0-365)")
    safety_urgency: float = Field(5.0, ge=0.0, le=10.0, description="Pedestrian/rider safety urgency (0-10)")


# ─── Teams ────────────────────────────────────────────────────────────────────
teams_router = APIRouter(prefix="/teams", tags=["teams"])


@teams_router.get("", response_model=list[TeamOut])
async def list_teams(
    include_inactive: bool = Query(False),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_coordinator),
):
    q = select(RepairTeam)
    if not include_inactive:
        q = q.where(RepairTeam.is_active == True)  # noqa: E712
    result = await db.execute(q.order_by(RepairTeam.name))
    return list(result.scalars().all())


@teams_router.post("", response_model=TeamOut, status_code=201)
async def create_team(
    body: TeamCreate,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_coordinator),
):
    existing = await db.execute(select(RepairTeam).where(RepairTeam.name == body.name))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Team name already exists")
    team = RepairTeam(**body.model_dump())
    db.add(team)
    await db.commit()
    await db.refresh(team)
    return team


@teams_router.patch("/{team_id}", response_model=TeamOut)
async def update_team(
    team_id: str,
    body: TeamUpdate,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_coordinator),
):
    result = await db.execute(select(RepairTeam).where(RepairTeam.id == team_id))
    team = result.scalar_one_or_none()
    if not team:
        raise HTTPException(status_code=404, detail="Team not found")
    updates = body.model_dump(exclude_unset=True)
    if "name" in updates and updates["name"] is not None:
        new_name = updates["name"].strip()
        if new_name != team.name:
            dup = (await db.execute(select(RepairTeam).where(RepairTeam.name == new_name))).scalar_one_or_none()
            if dup:
                raise HTTPException(status_code=400, detail="Team name already exists")
        updates["name"] = new_name
    for k, v in updates.items():
        setattr(team, k, v)
    await db.commit()
    await db.refresh(team)
    return team


@teams_router.get("/my-jobs", response_model=list[dict])
async def list_my_repair_jobs(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_team_or_above),
):
    """View assigned repair jobs for the team or coordinator."""
    q = (
        select(RepairAssignment)
        .options(
            selectinload(RepairAssignment.report).selectinload(Report.media_assets),
            selectinload(RepairAssignment.team),
        )
        # The newest job from the coordinator comes first; the id keeps the order stable for equal timestamps.
        .order_by(RepairAssignment.assigned_at.desc(), RepairAssignment.id.desc())
        .limit(300)
    )
    if current_user.role == UserRole.REPAIR_TEAM:
        # Fail closed: a crew account without a team must never see other teams' jobs.
        if not current_user.team_id:
            return []
        q = q.where(RepairAssignment.team_id == current_user.team_id)

    rows = (await db.execute(q)).scalars().all()

    # When a coordinator sends a finished repair back, the crew should see why. Newest such decision per report.
    sent_back: dict[str, ReportStatusHistory] = {}
    report_ids = [a.report_id for a in rows]
    if report_ids:
        history = await db.execute(
            select(ReportStatusHistory)
            .where(
                ReportStatusHistory.report_id.in_(report_ids),
                ReportStatusHistory.from_status == ReportStatus.PENDING_VERIFICATION.value,
                ReportStatusHistory.to_status == ReportStatus.IN_PROGRESS.value,
            )
            .order_by(ReportStatusHistory.changed_at.asc())
        )
        for h in history.scalars():
            sent_back[h.report_id] = h

    out = []
    for a in rows:
        r = a.report
        if not r:
            continue
        back = sent_back.get(r.id) if r.status in (ReportStatus.IN_PROGRESS, ReportStatus.ASSIGNED) else None
        out.append({
            "assignment_id": a.id,
            "report_id": r.id,
            "public_ref": r.public_ref,
            "status": r.status.value,
            "damage_type": r.damage_type.value,
            "severity": r.severity.value if r.severity else None,
            "latitude": r.latitude,
            "longitude": r.longitude,
            "address_hint": r.address_hint,
            "description": r.description,
            "team_id": a.team_id,
            "team_name": a.team.name if a.team else None,
            "target_date": a.target_date.isoformat() if a.target_date else None,
            "assignment_notes": a.notes,
            "completion_notes": a.completion_notes,
            "assigned_at": a.assigned_at.isoformat(),
            "priority_score": r.priority_score,
            "priority_label": (r.priority_explanation or {}).get("label"),
            "reported_at": r.created_at.isoformat() if r.created_at else None,
            "resolved_at": r.resolved_at.isoformat() if r.resolved_at else None,
            "sent_back_reason": (back.reason or back.notes) if back else None,
            "sent_back_at": back.changed_at.isoformat() if back else None,
            "media_assets": [
                {
                    "id": m.id,
                    "file_name": m.file_name,
                    "asset_type": m.asset_type,
                    "url": _asset_url(m),
                    "uploaded_at": m.uploaded_at.isoformat(),
                }
                for m in r.media_assets
            ],
        })
    return out


@teams_router.patch("/jobs/{report_id}/start", response_model=dict)
async def start_repair_job(
    report_id: str,
    notes: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_team_or_above),
):
    """Mark repair work as in_progress (assigned team, coordinator or admin only)."""
    report = await resolve_report(db, report_id)
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    await require_job_access(db, current_user, report)
    if report.status != ReportStatus.ASSIGNED:
        raise HTTPException(status_code=400, detail=f"Cannot start work on report in status {report.status.value}")

    old_status = report.status
    report.status = ReportStatus.IN_PROGRESS
    history = ReportStatusHistory(
        report_id=report.id,
        from_status=old_status.value,
        to_status=ReportStatus.IN_PROGRESS.value,
        changed_by_id=current_user.id,
        changed_by_email=current_user.email,
        notes=notes or "Repair team commenced on-site work",
    )
    db.add(history)
    audit = AuditEvent(
        actor_id=current_user.id,
        actor_email=current_user.email,
        action="work_commenced",
        resource_type="report",
        resource_id=report.id,
        details={"status": "in_progress"},
    )
    db.add(audit)
    try:
        team = await db.get(RepairTeam, current_user.team_id) if current_user.team_id else None
        await notify_coordinators(
            db, title=f"Work started: {report.public_ref}",
            body=f"{team.name if team else 'The repair crew'} began on-site work. {describe_report(report)}",
            notification_type="work_started", report_id=report.id, exclude_user_id=current_user.id,
        )
        if report.submitter_id:
            await notify_user(
                db, user_id=report.submitter_id, report_id=report.id,
                title=f"Report {report.public_ref} updated",
                body="Repair work has started at the location you reported.",
                notification_type="status_change",
            )
    except Exception:
        logger.warning("Could not create work-started notifications for %s", report.public_ref, exc_info=True)
    await db.commit()
    return {"status": "in_progress", "report_id": report.id}


# ─── Notifications ────────────────────────────────────────────────────────────
notifications_router = APIRouter(prefix="/notifications", tags=["notifications"])


@notifications_router.get("", response_model=list[NotificationOut])
async def list_notifications(
    unread_only: bool = Query(False),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await get_notifications(db, current_user.id, user_role=current_user.role, unread_only=unread_only)


@notifications_router.patch("/{notification_id}/read")
async def read_notification(
    notification_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    n = await mark_read(db, notification_id, current_user.id)
    if not n:
        raise HTTPException(status_code=404, detail="Notification not found")
    return {"id": n.id, "is_read": n.is_read}


@notifications_router.patch("/read-all")
async def read_all_notifications(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    from app.models.notification import Notification
    from sqlalchemy import update as sql_update
    from datetime import datetime, timezone
    await db.execute(
        sql_update(Notification)
        .where(Notification.user_id == current_user.id, Notification.is_read == False)  # noqa: E712
        .values(is_read=True, read_at=datetime.now(timezone.utc))
    )
    await db.commit()
    return {"marked_read": True}


@notifications_router.get("/stream")
async def notification_stream(user_id: str = Depends(get_stream_user_id)):
    queue = subscribe_sse(user_id)

    async def event_generator():
        try:
            # First bytes: tells the browser the stream is open and how long to wait before it reconnects.
            yield "retry: 5000\n: connected\n\n"
            while True:
                try:
                    payload = await asyncio.wait_for(queue.get(), timeout=20.0)
                    if payload is SSE_CLOSED:      # evicted by a newer stream of the same user
                        return
                    yield f"id: {payload.get('id', '')}\ndata: {json.dumps(payload)}\n\n"
                except asyncio.TimeoutError:
                    yield ": heartbeat\n\n"   # keeps proxies and the tunnel from closing an idle stream
        except asyncio.CancelledError:
            pass
        finally:
            unsubscribe_sse(user_id, queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
        },
    )


# ─── Analytics ────────────────────────────────────────────────────────────────
analytics_router = APIRouter(prefix="/analytics", tags=["analytics"])


@analytics_router.get("/summary", response_model=AnalyticsSummary)
async def analytics_summary(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_coordinator),
):
    return await get_summary_stats(db)


@analytics_router.get("/trends", response_model=list[TrendPoint])
async def analytics_trends(
    days: int = Query(30, ge=7, le=365),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_coordinator),
):
    return await get_trends(db, days)


@analytics_router.get("/batch")
async def analytics_batch_summary(
    _: User = Depends(require_coordinator),
):
    """Return a previously generated batch analytics file. Does not run Spark inline."""
    from pathlib import Path
    import json
    candidates = [
        Path("uploads/batch_analytics_summary.json"),
        Path("backend/uploads/batch_analytics_summary.json"),
        Path("../analytics/reports/batch_analytics_summary.json"),
        Path("analytics/reports/batch_analytics_summary.json"),
    ]
    for p in candidates:
        if p.exists():
            try:
                with open(p, "r", encoding="utf-8") as f:
                    payload = json.load(f)
                payload.setdefault(
                    "data_origin_note",
                    "Database-export snapshot of submitted Paventra report coordinates; clusters are not independently verified physical hotspots.",
                )
                return payload
            except Exception:
                logger.warning("Could not read batch analytics file %s", p)

    raise HTTPException(
        status_code=404,
        detail="No batch analytics summary has been generated. Run analytics/jobs/road_damage_batch_analytics.py.",
    )


@analytics_router.post("/fuzzy-simulate")
async def simulate_fuzzy_priority(
    payload: FuzzySimulateRequest,
    request: Request,
):
    """
    Simulates the Mamdani fuzzy inference system and explains the result: the rules that fired
    (with strengths), the membership degrees and the comparison with the linear baseline.
    Publicly accessible so evaluators, students, and coordinators can test inference in real time
    (rate-limited per client because it runs the inference engine).
    """
    enforce_rate_limit(request, "simulate", settings.RATE_LIMIT_SIMULATE_PER_MINUTE, 60,
                       what="simulator requests")
    res = compute_priority(
        severity_numeric=payload.severity,
        traffic_exposure=payload.traffic_exposure,
        time_unresolved_days=payload.time_unresolved_days,
        safety_urgency=payload.safety_urgency,
    )
    delta = round(res.priority_score - res.baseline_score, 2)
    return {
        "priority_score": res.priority_score,
        "priority_label": res.priority_label,
        "engine_used": res.engine_used,
        "baseline_score": res.baseline_score,
        "decision_delta": delta,
        "top_contributing_factors": res.top_contributing_factors,
        "membership_activations": res.membership_activations,
        "fired_rules": res.fired_rules,
        "explanation_narrative": res.explanation_narrative,
        "inputs": res.inputs,
    }


@analytics_router.get("/fuzzy-metadata")
async def get_fuzzy_system_metadata():
    """
    Membership-function parameters, linguistic terms and the rule base, for frontend
    visualisation. Generated from the engine's own model definition (never hand-written),
    so it cannot drift from what the engine actually executes.
    """
    return {
        "inference_engine": "Mamdani Fuzzy Inference System",
        "defuzzification": "Centroid (Center of Gravity / COG)",
        "implication_operator": "Mamdani Minimum (min)",
        "aggregation_operator": "Maximum (max)",
        **describe_model(),
    }


@analytics_router.get("/soft-computing-benchmark")
async def get_soft_computing_benchmark():
    """
    Returns tabular benchmark dataset records and summary statistics
    for empirical evaluation of fuzzy priority vs baseline weighted scoring.
    """
    from pathlib import Path
    import json
    candidates = [
        Path("analytics/fixtures/soft_computing_maintenance_benchmark.json"),
        Path("../analytics/fixtures/soft_computing_maintenance_benchmark.json"),
    ]
    for p in candidates:
        if p.exists():
            with open(p, "r", encoding="utf-8") as f:
                records = json.load(f)
            # Calculate aggregate statistics
            total = len(records)
            avg_fuzzy = round(sum(r["fuzzy_priority_score"] for r in records) / max(1, total), 2)
            avg_base = round(sum(r["baseline_weighted_score"] for r in records) / max(1, total), 2)
            critical_count = sum(1 for r in records if r["priority_label"] == "CRITICAL")
            high_count = sum(1 for r in records if r["priority_label"] == "HIGH")
            elevated_by_fuzzy = sum(1 for r in records if r["decision_delta"] >= 5.0)
            subdued_by_fuzzy = sum(1 for r in records if r["decision_delta"] <= -5.0)

            return {
                "total_records": total,
                "summary": {
                    "average_fuzzy_priority": avg_fuzzy,
                    "average_baseline_score": avg_base,
                    "critical_reports": critical_count,
                    "high_reports": high_count,
                    "cases_elevated_by_fuzzy": elevated_by_fuzzy,
                    "cases_subdued_by_fuzzy": subdued_by_fuzzy,
                },
                "records_sample": records[:50],
            }

    raise HTTPException(status_code=404, detail="Benchmark dataset not found. Run generate_benchmark_dataset.py.")


# ─── Audit ────────────────────────────────────────────────────────────────────
audit_router = APIRouter(prefix="/audit", tags=["audit"])


def _asset_url(asset) -> str:
    if asset.file_path and asset.file_path.startswith(("http://", "https://")):
        return asset.file_path
    folder = "completions" if asset.asset_type == "completion_photo" else "reports"
    from app.services.storage import storage_service
    return storage_service.get_asset_url(asset.file_name, folder)


@audit_router.get("/{report_id}", response_model=list[dict])
async def get_audit(
    report_id: str,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_coordinator),
):
    report = await resolve_report(db, report_id)
    target_id = report.id if report else report_id
    result = await db.execute(
        select(AuditEvent)
        .where(AuditEvent.resource_id == target_id)
        .order_by(AuditEvent.created_at.desc())
    )
    events = result.scalars().all()
    return [
        {
            "id": e.id,
            "action": e.action,
            "actor_email": e.actor_email,
            "details": e.details,
            "created_at": e.created_at.isoformat(),
        }
        for e in events
    ]


# ─── Public privacy & retention disclosure ────────────────────────────────────
privacy_router = APIRouter(prefix="/privacy", tags=["privacy"])


@privacy_router.get("/policy")
async def get_privacy_policy():
    """Live, technically accurate privacy configuration shown on the public Privacy page."""
    return {
        "storage_backend": settings.STORAGE_BACKEND,
        "photos_publicly_accessible": (
            True if settings.STORAGE_BACKEND == "supabase" else settings.effective_public_uploads_enabled
        ),
        "signed_media_ttl_seconds": None if settings.effective_public_uploads_enabled else settings.MEDIA_URL_TTL_SECONDS,
        "public_tracking_exposes_exact_gps": False,
        "public_tracking_exposes_email": False,
        "model_enabled": settings.MODEL_ENABLED,
        "llm_provider": settings.LLM_PROVIDER,
        "llm_receives_submitter_pii": False,
        "retention_days": settings.DATA_RETENTION_DAYS,
        "retention_policy_approved": settings.RETENTION_POLICY_APPROVED,
        "auto_deletion_enabled": False,
        "privacy_contact": settings.PRIVACY_CONTACT.strip() or None,
        "demo_hosted_notice": settings.DEMO_HOSTED_NOTICE.strip() or None,
    }
