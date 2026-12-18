"""Object-level authorisation helpers (who may act on *this* report).

Role checks in ``deps.py`` answer "may this kind of user call the endpoint?".
The helpers here answer the second question: "may this user act on this
particular report?". They are shared by every repair-team action so the rule
lives in exactly one place.
"""
from typing import Optional, Sequence

from fastapi import HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.report import RepairAssignment, Report
from app.models.team import RepairTeam
from app.models.user import User, UserRole

NOT_YOUR_JOB = "This job is not assigned to your team"


async def resolve_report(
    db: AsyncSession, identifier: str, load: Sequence = ()
) -> Optional[Report]:
    """Find a report by UUID **or** public reference (``PAV-XXXXXXXX``, any case).

    Callers must use ``report.id`` (never the raw path value) for foreign keys,
    audit rows and responses, because the identifier may have been a public ref.
    """
    ident = (identifier or "").strip()
    if not ident:
        return None
    query = (
        select(Report)
        .options(*load)
        .where(or_(Report.id == ident, Report.public_ref == ident.upper()))
    )
    return (await db.execute(query)).scalar_one_or_none()


async def require_job_access(
    db: AsyncSession, user: User, report: Report
) -> Optional[RepairAssignment]:
    """Authorise ``user`` to act on the repair job of ``report``.

    * coordinators and admins may act on any report;
    * a repair-team member needs a team, that team must be active, and the
      report must currently be assigned to that same team;
    * everybody else is refused.

    Raises ``HTTPException(403)``; returns the assignment (``None`` for
    privileged users acting on an unassigned report).
    """
    assignment = (
        await db.execute(
            select(RepairAssignment).where(RepairAssignment.report_id == report.id)
        )
    ).scalar_one_or_none()

    if user.role in (UserRole.COORDINATOR, UserRole.ADMIN):
        return assignment

    if user.role != UserRole.REPAIR_TEAM or not user.team_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=NOT_YOUR_JOB)
    if assignment is None or assignment.team_id != user.team_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=NOT_YOUR_JOB)

    team = await db.get(RepairTeam, user.team_id)
    if team is None or not team.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=NOT_YOUR_JOB)
    return assignment
