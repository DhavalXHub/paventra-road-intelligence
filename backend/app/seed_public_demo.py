"""
Seed strictly synthetic demo data for a public-safe Paventra demonstration.

Safety invariants:
- Uses ONLY `.local` demo emails, fictional sector descriptions, non-residential synthetic
  map corridor coordinates, and locally generated images from `ml/dataset/synthetic_samples/`.
- Never overwrites or modifies existing real data: aborts immediately if the database already
  contains non-`.local` user emails or reports not prefixed with `PAV-DEMO`.
- Works completely cleanly without Ultralytics/YOLO when `MODEL_ENABLED=false` (Public Demo Mode),
  running real 23-rule Mamdani fuzzy prioritization on synthetic manual assessments.
"""
from __future__ import annotations

import argparse
import asyncio
import io
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PIL import Image, ImageDraw
from sqlalchemy import delete, func, select

from app.core.config import LOCAL_ENVIRONMENTS, settings
from app.core.security import hash_password
from app.db.database import AsyncSessionLocal, init_db
from app.models.audit import AuditEvent
from app.models.notification import Notification
from app.models.report import (
    DamageType,
    DuplicateLink,
    FuzzyPriorityAssessment,
    LocationSource,
    MediaAsset,
    RepairAssignment,
    Report,
    ReportSource,
    ReportStatus,
    ReportStatusHistory,
    SeverityLevel,
)
from app.models.team import RepairTeam
from app.models.user import User, UserRole
from app.seed import MIN_PASSWORD_LENGTH, SeedConfigError, resolve_seed_credentials, seed
from app.services.prioritization.fuzzy_engine import compute_priority
from app.services.storage.storage_service import StorageService
from app.services.vision.assessment_pipeline import (
    derive_safety_urgency,
    derive_traffic_exposure,
    run_automatic_assessment,
)
from app.services.vision.inference import detector

DEMO_CITIZEN_EMAIL = "citizen.demo@paventra.local"
SYNTHETIC_IMAGES_DIR = Path(__file__).resolve().parents[2] / "ml" / "dataset" / "synthetic_samples" / "images" / "train"

# Fictional corridor coordinates forming one 3-point hotspot cluster (~55m apart) plus 2 outliers.
SYNTHETIC_REPORTS = [
    {
        "public_ref": "PAV-DEMO0001",
        "image_name": "India_000001.jpg",
        "lat": 28.6130,
        "lon": 77.2190,
        "address_hint": "[SYNTHETIC DEMO] Model Sector 1 Arterial Road — Corridor A",
        "description": "[SYNTHETIC DEMO] Sample road surface distress used strictly for public demonstration.",
        "manual_damage_type": DamageType.POTHOLE,
        "manual_severity": SeverityLevel.CRITICAL,
        "status": ReportStatus.SUBMITTED,
        "days_ago": 1,
    },
    {
        "public_ref": "PAV-DEMO0002",
        "image_name": "India_000002.jpg",
        "lat": 28.6134,
        "lon": 77.2193,
        "address_hint": "[SYNTHETIC DEMO] Model Sector 1 Near Demo School Crossing",
        "description": "[SYNTHETIC DEMO] Sample junction distress queued in synthetic hotspot cluster A.",
        "manual_damage_type": DamageType.POTHOLE,
        "manual_severity": SeverityLevel.HIGH,
        "status": ReportStatus.VERIFIED,
        "days_ago": 4,
    },
    {
        "public_ref": "PAV-DEMO0003",
        "image_name": "India_000003.jpg",
        "lat": 28.6127,
        "lon": 77.2195,
        "address_hint": "[SYNTHETIC DEMO] Model Sector 1 Ring Road Junction",
        "description": "[SYNTHETIC DEMO] Sample arterial defect assigned to synthetic crew Team Alpha.",
        "manual_damage_type": DamageType.CRACK,
        "manual_severity": SeverityLevel.HIGH,
        "status": ReportStatus.ASSIGNED,
        "team_name": "Team Alpha",
        "days_ago": 7,
    },
    {
        "public_ref": "PAV-DEMO0004",
        "image_name": "India_000004.jpg",
        "lat": 28.6210,
        "lon": 77.2280,
        "address_hint": "[SYNTHETIC DEMO] Model Sector 3 Collector Avenue",
        "description": "[SYNTHETIC DEMO] Sample repair-in-progress job for Team Alpha workflow demonstration.",
        "manual_damage_type": DamageType.POTHOLE,
        "manual_severity": SeverityLevel.CRITICAL,
        "status": ReportStatus.IN_PROGRESS,
        "team_name": "Team Alpha",
        "days_ago": 11,
    },
    {
        "public_ref": "PAV-DEMO0005",
        "image_name": "India_000005.jpg",
        "lat": 28.6045,
        "lon": 77.2095,
        "address_hint": "[SYNTHETIC DEMO] Model Sector 5 Demonstration Lane",
        "description": "[SYNTHETIC DEMO] Completed synthetic repair with computer-generated after-repair patch photo.",
        "manual_damage_type": DamageType.CRACK,
        "manual_severity": SeverityLevel.MODERATE,
        "status": ReportStatus.RESOLVED,
        "team_name": "Team Beta",
        "days_ago": 16,
        "resolved_days_ago": 2,
    },
]


def _build_synthetic_repaired_jpeg() -> bytes:
    """Create a clean computer-generated asphalt-patch JPEG for resolved synthetic demo reports."""
    img = Image.new("RGB", (640, 360), color=(72, 76, 82))
    draw = ImageDraw.Draw(img)
    draw.rectangle([160, 95, 480, 265], fill=(54, 58, 63), outline=(92, 96, 102), width=3)
    draw.line([(0, 180), (640, 180)], fill=(196, 178, 96), width=4)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=88)
    return buf.getvalue()


async def check_safe_for_synthetic_seed(db) -> tuple[bool, str]:
    """Refuse to run against any database that contains non-synthetic emails or reports."""
    non_local_users = (
        await db.execute(select(func.count(User.id)).where(~User.email.like("%.local")))
    ).scalar() or 0
    if non_local_users > 0:
        return False, "Refusing to seed public demo: database contains non-.local user accounts."

    non_demo_reports = (
        await db.execute(select(func.count(Report.id)).where(~Report.public_ref.like("PAV-DEMO%")))
    ).scalar() or 0
    if non_demo_reports > 0:
        return False, "Refusing to seed public demo: database contains non-synthetic reports."

    return True, "ok"


async def _reset_existing_synthetic_reports(db, storage: StorageService) -> None:
    """Remove only PAV-DEMO* reports inside an already-verified synthetic database."""
    demo_ids = list(
        (await db.execute(select(Report.id).where(Report.public_ref.like("PAV-DEMO%")))).scalars().all()
    )
    if not demo_ids:
        return

    assets = list(
        (await db.execute(select(MediaAsset).where(MediaAsset.report_id.in_(demo_ids)))).scalars().all()
    )
    for model_cls in (DuplicateLink,):
        await db.execute(
            delete(model_cls).where(
                model_cls.primary_report_id.in_(demo_ids) | model_cls.duplicate_report_id.in_(demo_ids)
            )
        )
    for model_cls in (Notification, FuzzyPriorityAssessment, RepairAssignment, ReportStatusHistory, MediaAsset):
        await db.execute(delete(model_cls).where(model_cls.report_id.in_(demo_ids)))
    await db.execute(delete(Report).where(Report.id.in_(demo_ids)))
    await db.commit()

    for asset in assets:
        folder = "completions" if asset.asset_type == "completion_photo" else "reports"
        await storage.delete_file(asset.file_path, folder, asset.file_name)
    print(f"Reset {len(demo_ids)} synthetic PAV-DEMO* report(s) cleanly.")


async def seed_public_demo(
    citizen_password: str,
    coordinator_email: str,
    admin_email: str,
    reset_synthetic: bool = False,
) -> None:
    await init_db()
    storage = StorageService()

    async with AsyncSessionLocal() as db:
        safe, reason = await check_safe_for_synthetic_seed(db)
        if not safe:
            raise RuntimeError(reason)

        if reset_synthetic:
            await _reset_existing_synthetic_reports(db, storage)

        citizen = (await db.execute(select(User).where(User.email == DEMO_CITIZEN_EMAIL))).scalar_one_or_none()
        if not citizen:
            citizen = User(
                email=DEMO_CITIZEN_EMAIL,
                full_name="Synthetic Demo Citizen",
                hashed_password=hash_password(citizen_password),
                role=UserRole.CITIZEN,
                is_active=True,
            )
            db.add(citizen)
            await db.flush()
            print(f"Created synthetic demo citizen: {DEMO_CITIZEN_EMAIL}")
        else:
            print(f"Synthetic demo citizen already exists: {DEMO_CITIZEN_EMAIL} (password unchanged)")

        coordinator = (await db.execute(select(User).where(User.email == coordinator_email))).scalar_one_or_none()
        admin = (await db.execute(select(User).where(User.email == admin_email))).scalar_one_or_none()
        actor = coordinator or admin or citizen

        teams = {
            t.name: t
            for t in (await db.execute(select(RepairTeam))).scalars().all()
        }

        now = datetime.now(timezone.utc)
        use_yolo = await asyncio.to_thread(detector.is_available)

        for spec in SYNTHETIC_REPORTS:
            existing = (
                await db.execute(select(Report).where(Report.public_ref == spec["public_ref"]))
            ).scalar_one_or_none()
            if existing:
                print(f"Synthetic report already exists: {spec['public_ref']}")
                continue

            img_path = SYNTHETIC_IMAGES_DIR / spec["image_name"]
            if not img_path.is_file():
                raise FileNotFoundError(f"Synthetic sample image missing: {img_path}")

            img_bytes = img_path.read_bytes()
            safe_name = f"{uuid.uuid4().hex}.jpg"
            saved_path, _ = await storage.save_file(img_bytes, safe_name, folder="reports", content_type="image/jpeg")

            created_at = now - timedelta(days=int(spec["days_ago"]))
            report = Report(
                public_ref=spec["public_ref"],
                source=ReportSource.CITIZEN,
                status=ReportStatus.SUBMITTED,
                submitter_id=citizen.id,
                submitter_email=DEMO_CITIZEN_EMAIL,
                description=spec["description"],
                latitude=spec["lat"],
                longitude=spec["lon"],
                location_source=LocationSource.MANUAL,
                location_accuracy_meters=12.0,
                address_hint=spec["address_hint"],
                created_at=created_at,
                updated_at=created_at,
            )
            db.add(report)
            await db.flush()

            db.add(MediaAsset(
                report_id=report.id,
                file_path=saved_path,
                file_name=safe_name,
                mime_type="image/jpeg",
                file_size_bytes=len(img_bytes),
                asset_type="report_photo",
                uploaded_at=created_at,
            ))

            if use_yolo:
                await run_automatic_assessment(report, str(Path(settings.UPLOAD_DIR) / "reports" / safe_name), db)
            else:
                # Public Demo mode: zero AGPL YOLO runtime. Populate honest manual triage + real fuzzy priority.
                report.damage_type = spec["manual_damage_type"]
                report.severity = spec["manual_severity"]
                report.severity_is_estimated = False
                report.ai_damage_type = None
                report.ai_confidence = None
                report.ai_bounding_boxes = None
                report.ai_inference_ms = None
                report.ai_model_name = "Disabled in public demo (available in private/local build)"
                report.assessment_status = "MANUAL_TRIAGE"
                report.ai_assessed_at = created_at

                traffic_score, traffic_prov = derive_traffic_exposure(report.address_hint)
                safety_score, safety_prov = derive_safety_urgency(report.severity, report.damage_type, report.address_hint)
                days_open = max(0.0, (now - created_at).total_seconds() / 86400.0)
                pr = compute_priority(
                    severity_label=report.severity.value,
                    traffic_exposure=traffic_score,
                    time_unresolved_days=days_open,
                    safety_urgency=safety_score,
                )
                report.priority_score = pr.priority_score
                report.original_severity = report.severity
                report.original_priority_score = pr.priority_score
                report.priority_explanation = {
                    "label": pr.priority_label,
                    "score": pr.priority_score,
                    "factors": pr.top_contributing_factors,
                    "engine": pr.engine_used,
                    "inputs": pr.inputs,
                    "baseline_score": pr.baseline_score,
                    "provenance": {
                        "mode": "synthetic_manual_triage",
                        "traffic_exposure": traffic_prov,
                        "safety_urgency": safety_prov,
                        "days_unresolved": round(days_open, 2),
                    },
                }
                db.add(FuzzyPriorityAssessment(
                    report_id=report.id,
                    severity_input=pr.inputs["severity"],
                    traffic_exposure_input=pr.inputs["traffic_exposure"],
                    time_unresolved_days=pr.inputs["time_unresolved_days"],
                    safety_urgency_input=pr.inputs["safety_urgency"],
                    priority_score=pr.priority_score,
                    priority_label=pr.priority_label,
                    top_contributing_factors=pr.top_contributing_factors,
                    baseline_score=pr.baseline_score,
                    computed_at=now,
                ))

            target_status: ReportStatus = spec["status"]
            db.add(ReportStatusHistory(
                report_id=report.id,
                from_status=None,
                to_status=ReportStatus.SUBMITTED.value,
                changed_by_id=citizen.id,
                changed_by_email=citizen.email,
                notes="Synthetic demo submission",
                changed_at=created_at,
            ))

            if target_status != ReportStatus.SUBMITTED:
                report.status = target_status
                report.reviewed_by_id = actor.id
                report.reviewed_at = created_at + timedelta(hours=6)
                report.updated_at = now - timedelta(days=int(spec.get("resolved_days_ago", 1)))
                db.add(ReportStatusHistory(
                    report_id=report.id,
                    from_status=ReportStatus.SUBMITTED.value,
                    to_status=target_status.value,
                    changed_by_id=actor.id,
                    changed_by_email=actor.email,
                    notes=f"Synthetic demo state initialized to {target_status.value}",
                    changed_at=report.updated_at,
                ))

            team_name = spec.get("team_name")
            if team_name and team_name in teams:
                completion_path = None
                completion_notes = None
                if target_status == ReportStatus.RESOLVED:
                    comp_bytes = _build_synthetic_repaired_jpeg()
                    comp_name = f"{uuid.uuid4().hex}.jpg"
                    completion_path, _ = await storage.save_file(
                        comp_bytes, comp_name, folder="completions", content_type="image/jpeg"
                    )
                    completion_notes = "Synthetic demo completion proof"
                    report.resolved_at = now - timedelta(days=int(spec.get("resolved_days_ago", 2)))
                    db.add(MediaAsset(
                        report_id=report.id,
                        file_path=completion_path,
                        file_name=comp_name,
                        mime_type="image/jpeg",
                        file_size_bytes=len(comp_bytes),
                        asset_type="completion_photo",
                        uploaded_at=report.resolved_at,
                    ))

                db.add(RepairAssignment(
                    report_id=report.id,
                    team_id=teams[team_name].id,
                    assigned_by_id=actor.id,
                    notes="Synthetic demo assignment",
                    completion_notes=completion_notes,
                    completion_photo_path=completion_path,
                    assigned_at=created_at + timedelta(days=1),
                ))

            db.add(AuditEvent(
                actor_id=actor.id,
                actor_email=actor.email,
                action="synthetic_demo_seeded",
                resource_type="report",
                resource_id=report.id,
                details={"public_ref": report.public_ref, "status": report.status.value, "yolo_used": use_yolo},
            ))
            print(f"Created synthetic report: {spec['public_ref']} (status={report.status.value}, score={report.priority_score}, yolo={use_yolo})")

        await db.commit()
        print("Public synthetic demo seed complete.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed strictly synthetic public demo data.")
    parser.add_argument("--reset-synthetic", action="store_true", help="Reset existing PAV-DEMO* rows cleanly before re-seeding.")
    args = parser.parse_args()

    try:
        creds = resolve_seed_credentials(os.environ, settings.ENVIRONMENT)
    except SeedConfigError as exc:
        print(f"Seed aborted: {exc}", file=sys.stderr)
        return 2

    citizen_pw = (os.environ.get("SEED_CITIZEN_PASSWORD") or "").strip()
    local = (settings.ENVIRONMENT or "").strip().lower() in LOCAL_ENVIRONMENTS
    if not citizen_pw:
        if local:
            citizen_pw = creds.team_password
        else:
            print("Seed aborted: SEED_CITIZEN_PASSWORD must be set (>= 12 chars) outside local env.", file=sys.stderr)
            return 2
    elif len(citizen_pw) < MIN_PASSWORD_LENGTH:
        print(f"Seed aborted: SEED_CITIZEN_PASSWORD must be at least {MIN_PASSWORD_LENGTH} characters.", file=sys.stderr)
        return 2

    async def _run_all() -> None:
        await seed(creds)
        await seed_public_demo(
            citizen_pw,
            creds.coordinator_email,
            creds.admin_email,
            reset_synthetic=args.reset_synthetic,
        )

    asyncio.run(_run_all())
    return 0


if __name__ == "__main__":
    sys.exit(main())
