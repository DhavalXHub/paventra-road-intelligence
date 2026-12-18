"""Live operational questions ("How many reports have been registered?") answered from the application database.

Why this exists: the document search can only quote road-maintenance guidance. Asked for a count it returns
unrelated passages, which looks like an answer and is not one. So every question is routed first:

  knowledge  -> the existing retrieval-augmented pipeline (documents, citations);
  live       -> a fixed, whitelisted set of read-only queries below, answered with fixed wording;
  unavailable-> the question is about live data Paventra does not hold (costs, places, individuals ...), and the
                answer says so instead of guessing.

Rules that make fabrication impossible here:
  * no language model is involved: numbers come from SQL and sentences from templates;
  * no user text ever reaches SQL (the question only selects which whitelisted query runs, and the values it
    may carry are enum members, integers or team names read from the database);
  * only aggregates and report references are returned, never names, e-mails, phone numbers or free text.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.inspection import InspectionJob
from app.models.report import DamageType, RepairAssignment, Report, ReportStatus, SeverityLevel
from app.models.team import RepairTeam
from app.models.user import User, UserRole

KNOWLEDGE, LIVE, UNAVAILABLE = "knowledge", "live", "unavailable"

# ---- routing ------------------------------------------------------------------------------------------------

_STAT = re.compile(
    r"\b(how many|how much|number of|no\. of|count of|total|average|mean|median|most common|most frequent|"
    r"least common|breakdown|break down|distribution|statistics|stats|summary|overview|so far|to date|"
    r"right now|currently|at the moment|today|yesterday|this week|this month|last \d+|past \d+|past (?:week|month)|"
    r"last (?:week|month|day|24 hours)|overdue|backlog|highest|top \d+|top priority|most urgent|most reports|"
    r"most jobs|busiest|workload|oldest|newest|latest|"
    r"status of|list (?:all|the))\b")
_ENTITY = re.compile(
    r"\b(reports?|reported|registered|registrations?|submissions?|submitted|complaints?|tickets?|"
    r"repair jobs?|jobs?|assignments?|assigned|teams?|hotspots?|users?|citizens?|accounts?|coordinators?|"
    r"inspections?|resolution time|resolve time|turnaround|in the system|in the database|on the platform|in paventra|dashboard)\b")
_DAMAGE_NOUN = re.compile(r"\b(potholes?|cracks?|ruts?|rutting|edge breaks?|surface deterioration|damage types?)\b")
_LIVE_STATE = re.compile(
    r"\b(reported|registered|submitted|filed|logged|received|pending|resolved|unresolved|open|closed|rejected|"
    r"verified|assigned|in progress|ongoing|overdue|outstanding|in the system|in the database|do we have|have we)\b")
# wording of a "how do I ..." question about road maintenance itself
_KNOWLEDGE = re.compile(
    r"\b(how (?:to|do|does|should|can|is|are)|what (?:is|are|does) the (?:purpose|difference|role|reason)|why|"
    r"when should|which steps|explain|procedure|method|technique|material|temperature|compact|sealant|sealing|"
    r"backer rod|asphalt|bitumen|cutback|binder|aggregate|standard|guideline|recommended|best practice|"
    r"specification|spec\b|safety|equipment|apply|avoid|prevent|cause of|causes)\b")
_UNHELD = re.compile(
    r"\b(cost|costs|budget|spend|spent|expense|salary|salaries|revenue|profit|fine|fines|weather|traffic|population|"
    r"accidents?|injur\w+|lawsuit|contractor|vendor|invoice|payment)\b")
_PLACE = re.compile(r"\b(city|cities|ward|wards|district|districts|village|state|region|neighbou?rhood|zone|"
                    r"street|road name|area|areas|pincode|postcode)\b")
_REF = re.compile(r"\bPAV-[A-Z0-9]{6,12}\b", re.IGNORECASE)
# "how much did repairs cost this month?" is about the organisation's own figures, not about repair practice
_OWN_FIGURES = re.compile(r"\b(?:this|last|past) (?:week|month|quarter|year)\b|\bso far\b|\bin total\b|\bhave we\b|\bdid we\b|\bour\b")
# a place named in the question ("in Mumbai", "from Pune"): months, weekdays and Paventra itself are not places
_PLACE_NAME = re.compile(
    r"\b(?:in|from|near|around|within|at)\s+(?!(?:Paventra|January|February|March|April|May|June|July|August|September|October|"
    r"November|December|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|Team|The)\b)[A-Z][a-zA-Z]{2,}")


def route_question(question: str) -> str:
    """Decide which of the three paths a question takes. Pure text analysis, no I/O."""
    q = question.lower()
    has_stat = bool(_STAT.search(q))
    has_entity = bool(_ENTITY.search(q))
    has_damage = bool(_DAMAGE_NOUN.search(q))
    has_state = bool(_LIVE_STATE.search(q))
    has_knowledge = bool(_KNOWLEDGE.search(q))
    has_ref = bool(_REF.search(question))

    if has_ref:
        return LIVE
    if _UNHELD.search(q) and _OWN_FIGURES.search(q):
        return LIVE            # answered with "Paventra does not record that", not with a guess from documents
    # a count/statistic about things Paventra stores: reports, teams, users, hotspots ...
    about_data = has_entity or (has_damage and has_state)
    if has_stat and about_data:
        # "how many passes are needed to compact a pothole patch" is about repair practice, not about the data
        if has_knowledge and not (has_entity or has_state):
            return KNOWLEDGE
        return LIVE
    if about_data and has_state and not has_knowledge:
        return LIVE
    return KNOWLEDGE


# ---- result type --------------------------------------------------------------------------------------------

@dataclass
class LiveResult:
    status: str                     # live_data | unavailable
    answer: str
    columns: list[str] = field(default_factory=list)
    rows: list[list] = field(default_factory=list)
    query: str = ""                 # plain-language description of what was counted
    definitions: list[str] = field(default_factory=list)
    as_of: str = ""


SUPPORTED_EXAMPLES = [
    "How many reports have been registered?",
    "How many reports are resolved / pending / in progress?",
    "How many critical or high severity reports are there?",
    "How many potholes were reported in the last 7 days?",
    "What is the breakdown of reports by status / severity / damage type?",
    "How many reports are assigned to Team Alpha?",
    "Which reports have the highest priority?",
    "What is the average time to resolve a report?",
    "How many reports are overdue?",
    "How many hotspots are there?",
]


def _unavailable(reason: str) -> LiveResult:
    return LiveResult(
        "unavailable",
        f"{reason} I will not guess. Questions I can answer from the live data include: "
        + "; ".join(SUPPORTED_EXAMPLES[:6]) + ".",
    )


# ---- parsing of the whitelisted filters ---------------------------------------------------------------------

_OPEN = [s for s in ReportStatus if s not in (ReportStatus.RESOLVED, ReportStatus.REJECTED)]
_STATUS_PHRASES: list[tuple[str, list[ReportStatus], str]] = [
    # checked in this order, so the longer phrases win
    (r"pending verification|awaiting verification", [ReportStatus.PENDING_VERIFICATION], "status pending verification"),
    (r"pending review|awaiting review|unreviewed|not yet reviewed|awaiting (?:a )?decision",
     [ReportStatus.SUBMITTED, ReportStatus.UNDER_REVIEW], "status submitted or under review"),
    (r"under review|being reviewed", [ReportStatus.UNDER_REVIEW], "status under review"),
    (r"in progress|ongoing|being repaired|under repair|being fixed", [ReportStatus.IN_PROGRESS], "status in progress"),
    (r"unresolved|outstanding|still open|\bopen\b|\bactive\b", _OPEN, "not yet resolved or rejected"),
    (r"resolved|completed|\bfixed\b|repaired|\bdone\b", [ReportStatus.RESOLVED], "status resolved"),
    (r"\bclosed\b", [ReportStatus.RESOLVED, ReportStatus.REJECTED], "status resolved or rejected"),
    (r"rejected|declined", [ReportStatus.REJECTED], "status rejected"),
    (r"verified|approved", [ReportStatus.VERIFIED], "status verified"),
    (r"\bassigned\b|\ballocated\b", [ReportStatus.ASSIGNED], "status assigned"),
    (r"status (?:is |of )?submitted|\bnew reports?\b", [ReportStatus.SUBMITTED], "status submitted"),
    (r"\bpending\b|\bwaiting\b", [ReportStatus.SUBMITTED, ReportStatus.UNDER_REVIEW], "status submitted or under review"),
]
_SEVERITY_PHRASES: list[tuple[str, list[SeverityLevel], str]] = [
    (r"critical or high|high or critical|critical and high|high and critical|severe", [SeverityLevel.HIGH, SeverityLevel.CRITICAL], "high or critical severity"),
    (r"\bcritical\b", [SeverityLevel.CRITICAL], "critical severity"),
    (r"\bhigh\b", [SeverityLevel.HIGH], "high severity"),
    (r"\bmoderate\b|\bmedium\b", [SeverityLevel.MODERATE], "moderate severity"),
    (r"\blow\b", [SeverityLevel.LOW], "low severity"),
]
_DAMAGE_PHRASES: list[tuple[str, DamageType, str]] = [
    (r"potholes?", DamageType.POTHOLE, "pothole"),
    (r"cracks?|cracking", DamageType.CRACK, "crack"),
    (r"ruts?\b|rutting", DamageType.RUTTING, "rutting"),
    (r"edge breaks?|edge damage", DamageType.EDGE_BREAK, "edge break"),
    (r"surface deterioration|raveling|ravelling", DamageType.SURFACE_DETERIORATION, "surface deterioration"),
]


def _first(table, q: str):
    for pattern, *rest in table:
        if re.search(pattern, q):
            return rest
    return None


def _time_window(q: str, now: datetime) -> tuple[datetime | None, str]:
    start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if re.search(r"\byesterday\b", q):
        return start_of_day - timedelta(days=1), "since the start of yesterday"
    if re.search(r"\btoday\b", q):
        return start_of_day, "since the start of today (UTC)"
    m = re.search(r"(?:last|past|previous)\s+(\d{1,3})\s+(hour|day|week|month)s?", q)
    if m:
        n, unit = int(m.group(1)), m.group(2)
        days = {"hour": n / 24, "day": n, "week": n * 7, "month": n * 30}[unit]
        return now - timedelta(days=days), f"in the last {n} {unit}{'s' if n != 1 else ''}"
    if re.search(r"this week|last week|past week", q):
        return now - timedelta(days=7), "in the last 7 days"
    if re.search(r"this month|last month|past month", q):
        return now - timedelta(days=30), "in the last 30 days"
    if re.search(r"last 24 hours|past 24 hours", q):
        return now - timedelta(days=1), "in the last 24 hours"
    return None, ""


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


# ---- the whitelisted queries --------------------------------------------------------------------------------

async def _count_by(db: AsyncSession, column, base_filters: list, join_assignment: bool = False):
    stmt = select(column, func.count(Report.id)).group_by(column)
    if join_assignment:
        stmt = stmt.join(RepairAssignment, RepairAssignment.report_id == Report.id)
    for f in base_filters:
        stmt = stmt.where(f)
    return (await db.execute(stmt)).all()


def _label(v) -> str:
    if v is None:
        return "not set"
    return v.value if hasattr(v, "value") else str(v)


async def answer_live(db: AsyncSession, question: str) -> LiveResult:
    """Answer a live-data question, or say plainly that Paventra does not hold that information."""
    q = question.lower()
    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y-%m-%d %H:%M UTC")
    note = f"Counted from the live Paventra database at {stamp}."

    # --- one specific report ---------------------------------------------------------------------------
    ref = _REF.search(question)
    if ref:
        report = (await db.execute(select(Report).where(Report.public_ref == ref.group(0).upper()))).scalar_one_or_none()
        if report is None:
            return LiveResult("unavailable", f"No report with the reference {ref.group(0).upper()} exists in the database.", as_of=stamp)
        a = (await db.execute(select(RepairAssignment, RepairTeam.name).join(RepairTeam, RepairTeam.id == RepairAssignment.team_id)
                              .where(RepairAssignment.report_id == report.id))).first()
        expl = report.priority_explanation if isinstance(report.priority_explanation, dict) else {}
        rows = [["Status", _label(report.status)], ["Damage type", _label(report.damage_type)],
                ["Severity", _label(report.severity)],
                ["Priority", (f"{report.priority_score:.1f} ({expl.get('label')})" if report.priority_score is not None and expl.get("label")
                              else (f"{report.priority_score:.1f}" if report.priority_score is not None else "not set"))],
                ["Assigned team", a[1] if a else "not assigned"], ["Registered", report.created_at.strftime("%Y-%m-%d %H:%M UTC")]]
        return LiveResult("live_data", f"Report {report.public_ref} is {_label(report.status).replace('_', ' ')}. " + note,
                          ["Field", "Value"], rows, f"report {report.public_ref}", as_of=stamp)

    # --- things Paventra does not store ---------------------------------------------------------------
    if _UNHELD.search(q):
        return _unavailable("Paventra does not record that information (repair costs, budgets, weather, traffic or contractors).")
    if (_PLACE.search(q) or _PLACE_NAME.search(question)) and not re.search(r"\bteam\b", q):
        return _unavailable("Reports are stored with coordinates and an optional address note, not grouped by city, ward or district, "
                            "so I cannot count them by place.")

    # --- users / teams ---------------------------------------------------------------------------------
    if re.search(r"\b(users?|citizens?|accounts?|coordinators?|admins?|administrators?)\b", q) and not re.search(r"\breports?\b", q):
        rows_ = (await db.execute(select(User.role, func.count(User.id)).where(User.is_active.is_(True)).group_by(User.role))).all()
        by_role = {r.value: n for r, n in rows_}
        total = sum(by_role.values())
        return LiveResult("live_data", f"There are {_plural(total, 'active account')} registered. " + note,
                          ["Role", "Accounts"], [[k, v] for k, v in sorted(by_role.items())], "active accounts by role", as_of=stamp)
    if re.search(r"\bhow many (?:repair )?teams\b|\bnumber of (?:repair )?teams\b|\blist (?:the |all )?teams\b", q):
        n_active = (await db.execute(select(func.count(RepairTeam.id)).where(RepairTeam.is_active.is_(True)))).scalar() or 0
        n_all = (await db.execute(select(func.count(RepairTeam.id)))).scalar() or 0
        return LiveResult("live_data", f"There are {_plural(n_active, 'active repair team')} ({n_all} in total). " + note,
                          as_of=stamp, query="repair teams")

    # --- inspections -----------------------------------------------------------------------------------
    if re.search(r"\binspections?\b|\binspection jobs?\b", q) and not re.search(r"\breports?\b", q):
        res = (await db.execute(select(InspectionJob.status, func.count(InspectionJob.id)).group_by(InspectionJob.status))).all()
        rows = [[_label(st), c] for st, c in res]
        total = sum(r[1] for r in rows)
        return LiveResult("live_data", f"There {'is' if total == 1 else 'are'} {_plural(total, 'inspection job')} in the database. " + note,
                          ["Status", "Jobs"], rows, "inspection jobs by status", as_of=stamp)

    # --- hotspots --------------------------------------------------------------------------------------
    if re.search(r"hotspots?", q):
        if not settings.HOTSPOT_ANALYSIS_ENABLED:
            return LiveResult("unavailable", "Hotspot analysis is switched off on this server, so there are no hotspots to count. "
                              "An administrator can enable it with HOTSPOT_ANALYSIS_ENABLED=true.", as_of=stamp)
        from app.api.v1.hotspots import hotspots as hotspot_endpoint     # the same computation the Hotspots page uses
        data = await hotspot_endpoint(eps_m=None, min_reports=None, include_closed=False, _=None, db=db)
        found = data["hotspots"]
        p = data["params"]
        text = (f"There {'is' if len(found) == 1 else 'are'} {_plural(len(found), 'open hotspot')}: places where at least "
                f"{p['min_reports']} unresolved reports lie within {p['eps_m']:.0f} m of each other "
                f"({data['reports_considered']} unresolved reports considered).")
        rows = [[f"#{h['rank']}", h["open_count"], round(h["total_open_priority"], 1), f"{h['centre_lat']:.4f}, {h['centre_lon']:.4f}"]
                for h in found[:5]]
        return LiveResult("live_data", text + " " + note, ["Hotspot", "Open reports", "Priority sum", "Centre (lat, lon)"], rows,
                          "open hotspots", as_of=stamp)

    # --- average time to resolve ----------------------------------------------------------------------
    if re.search(r"average|mean|median|how long", q) and re.search(r"resol|fix|repair|clos|complet|turnaround|take", q):
        done = (await db.execute(select(Report.created_at, Report.resolved_at).where(
            Report.resolved_at.isnot(None), Report.status == ReportStatus.RESOLVED))).all()
        if not done:
            return LiveResult("live_data", "No report has been resolved yet, so there is no average resolution time to report. " + note, as_of=stamp)
        def _aware(d):
            return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
        days = sorted((_aware(r) - _aware(c)).total_seconds() / 86400 for c, r in done)
        mean = sum(days) / len(days)
        median = days[len(days) // 2] if len(days) % 2 else (days[len(days) // 2 - 1] + days[len(days) // 2]) / 2
        return LiveResult("live_data",
                          f"Across {_plural(len(days), 'resolved report')}, the average time from registration to resolution is "
                          f"{mean:.1f} days (median {median:.1f}, fastest {days[0]:.1f}, slowest {days[-1]:.1f}). " + note,
                          ["Measure", "Days"], [["Average", round(mean, 2)], ["Median", round(median, 2)], ["Fastest", round(days[0], 2)],
                                                ["Slowest", round(days[-1], 2)]], "registration to resolution", as_of=stamp)

    # --- highest priority -----------------------------------------------------------------------------
    if re.search(r"highest priority|top priority|most urgent|most critical|needs? (?:the most )?attention|top \d+", q):
        m = re.search(r"top (\d+)", q)
        limit = min(int(m.group(1)), 10) if m else 5
        res = (await db.execute(select(Report.public_ref, Report.status, Report.severity, Report.damage_type, Report.priority_score)
                                .where(Report.status.in_(_OPEN), Report.priority_score.isnot(None))
                                .order_by(Report.priority_score.desc(), Report.created_at).limit(limit))).all()
        if not res:
            return LiveResult("live_data", "There are no unresolved reports with a priority score yet. " + note, as_of=stamp)
        rows = [[r.public_ref, _label(r.status), _label(r.severity), _label(r.damage_type), round(r.priority_score, 1)] for r in res]
        return LiveResult("live_data", f"The {_plural(len(rows), 'unresolved report')} with the highest priority score "
                          f"(official score from the fuzzy engine) {'is' if len(rows) == 1 else 'are'} listed below. " + note,
                          ["Reference", "Status", "Severity", "Damage", "Priority score"], rows, "unresolved reports by priority score", as_of=stamp)

    # --- overdue ----------------------------------------------------------------------------------------
    if re.search(r"overdue|delayed|backlog|stuck", q):
        cutoff = now - timedelta(days=30)
        n = (await db.execute(select(func.count(Report.id)).where(
            Report.status.in_([ReportStatus.ASSIGNED, ReportStatus.IN_PROGRESS]), Report.created_at < cutoff))).scalar() or 0
        return LiveResult("live_data", f"{_plural(n, 'report')} {'is' if n == 1 else 'are'} overdue. " + note,
                          query="assigned or in progress and registered more than 30 days ago",
                          definitions=["Overdue means: assigned or in progress, and registered more than 30 days ago (the same rule as the Analytics page)."],
                          as_of=stamp)

    # --- counts and breakdowns of reports --------------------------------------------------------------
    if not re.search(r"\breports?\b|reported|registered|submitted|filed|complaints?|tickets?|potholes?|cracks?|ruts?|rutting|edge|damage|"
                     r"deterioration|assigned|assignments?|jobs?|pending|resolved|rejected|verified|overdue|open|inspections?", q):
        return _unavailable("I could not tell which live data you are asking about.")

    filters, parts, defs = [], [], []
    status_hit = _first(_STATUS_PHRASES, re.sub(r"\b(?:reports?|issues?) (?:have|has|that have|which have) been (?:submitted|registered|reported|filed|logged)\b", " ", q))
    if status_hit:
        statuses, desc = status_hit
        filters.append(Report.status.in_(statuses))
        parts.append(desc)
        if "submitted or under review" in desc:
            defs.append("Pending means submitted or under review: no coordinator decision yet.")
        if desc.startswith("not yet resolved"):
            defs.append("Open means any status except resolved or rejected.")
    # Avoid treating "high priority" / "low priority" as a severity filter unless severity is stated.
    q_for_sev = re.sub(r"\b(high|low|medium|critical)\s+priority\b", "priority", q)
    sev_hit = _first(_SEVERITY_PHRASES, q_for_sev) if re.search(r"severity|severe|critical|\bhigh\b|moderate|medium|\blow\b", q_for_sev) else None
    if sev_hit:
        filters.append(Report.severity.in_(sev_hit[0]))
        parts.append(sev_hit[1])
    dmg_hit = _first(_DAMAGE_PHRASES, q)
    if dmg_hit:
        filters.append(Report.damage_type == dmg_hit[0])
        parts.append(f"damage type {dmg_hit[1]}")
    since, since_text = _time_window(q, now)
    if since:
        filters.append(Report.created_at >= since)
        parts.append(f"registered {since_text}")
    team_name = None
    join_assignment = False
    for (name,) in (await db.execute(select(RepairTeam.name))).all():
        if name.lower() in q:
            team_name = name
            break
    if team_name:
        filters.append(RepairTeam.name == team_name)
        parts.append(f"assigned to {team_name}")
        join_assignment = True
    elif re.search(r"\bteam\b", q) and re.search(r"by team|per team|each team|workload|most reports|most jobs|busiest", q):
        pass  # handled below as a breakdown
    elif re.search(r"\bteam\b", q):
        return _unavailable("I could not find a repair team with that name.")

    def _stmt(*cols):
        s = select(*cols)
        if join_assignment:
            s = s.join(RepairAssignment, RepairAssignment.report_id == Report.id).join(RepairTeam, RepairTeam.id == RepairAssignment.team_id)
        for f in filters:
            s = s.where(f)
        return s

    wants_breakdown = bool(re.search(r"breakdown|break down|distribution|by (?:status|severity|damage|type|source|team)|per (?:status|severity|damage|type|team)|each (?:status|severity)|statistics|stats|summary|overview|most common|most frequent|least common|most reports", q))
    scope = ("matching " + ", ".join(parts)) if parts else "in total"

    if wants_breakdown:
        dim = ("team" if re.search(r"team|workload", q) else "severity" if re.search(r"severity|severe", q)
               else "damage_type" if re.search(r"damage|type|pothole|crack|common|frequent", q)
               else "source" if re.search(r"\bsource\b|citizen|inspection", q) else "status")
        if dim == "team":
            res = (await db.execute(select(RepairTeam.name, func.count(Report.id)).join(RepairAssignment, RepairAssignment.team_id == RepairTeam.id)
                                    .join(Report, Report.id == RepairAssignment.report_id).where(*filters).group_by(RepairTeam.name)
                                    .order_by(func.count(Report.id).desc()))).all()
            rows = [[n, c] for n, c in res]
            title = "Team"
        else:
            column = {"status": Report.status, "severity": Report.severity, "damage_type": Report.damage_type, "source": Report.source}[dim]
            res = (await db.execute(_stmt(column, func.count(Report.id)).group_by(column).order_by(func.count(Report.id).desc()))).all()
            rows = [[_label(k), c] for k, c in res]
            title = dim.replace("_", " ").capitalize()
        total = sum(r[1] for r in rows)
        if not rows:
            return LiveResult("live_data", f"There are no reports {scope} to break down. " + note, as_of=stamp)
        lead = f"Of {_plural(total, 'report')} {scope if parts else 'in the database'}, the largest group by {title.lower()} is " \
               f"{rows[0][0].replace('_', ' ')} with {rows[0][1]}."
        return LiveResult("live_data", lead + " " + note, [title, "Reports"], rows, f"reports by {title.lower()}", defs, stamp)

    n = (await db.execute(_stmt(func.count(Report.id)))).scalar() or 0
    noun = "report" if not dmg_hit else f"{dmg_hit[1]} report"
    if not parts:
        # the plain total comes with its status split, which is what people usually want next
        res = (await db.execute(select(Report.status, func.count(Report.id)).group_by(Report.status).order_by(func.count(Report.id).desc()))).all()
        src = (await db.execute(select(Report.source, func.count(Report.id)).group_by(Report.source))).all()
        src_text = ", ".join(f"{c} from {_label(s)} submissions" for s, c in src)
        text = f"There {'is' if n == 1 else 'are'} {_plural(n, 'report')} registered in the system" + (f" ({src_text})." if src_text else ".")
        return LiveResult("live_data", text + " " + note, ["Status", "Reports"], [[_label(s), c] for s, c in res], "all reports", defs, stamp)
    shown = [p for p in parts if not p.startswith("damage type")]
    where = (" " + ", ".join(shown)) if shown else " registered in the system"
    text = f"There {'is' if n == 1 else 'are'} {_plural(n, noun)} with{where}." if shown else f"There {'is' if n == 1 else 'are'} {_plural(n, noun)}{where}."
    return LiveResult("live_data", text + " " + note, query=scope, definitions=defs, as_of=stamp)
