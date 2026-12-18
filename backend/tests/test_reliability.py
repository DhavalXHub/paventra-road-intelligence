"""Backend reliability: off-loop inference, job recovery, backfill query, SSE bounds."""
import asyncio
import threading
import time
import uuid

import pytest
from sqlalchemy import text

from app.core.config import settings
from app.db.database import AsyncSessionLocal
from app.main import app, lifespan
from app.models.inspection import InspectionJob, InspectionStatus
from app.models.report import Report
from app.models.user import UserRole
from app.services.notifications import service as sse
from app.services.vision import inference as inference_module
from app.services.vision.inference import InferenceResult, detector
from app.services.vision.video_inspection import recover_interrupted_inspection_jobs
from support import client, make_report, make_user

pytestmark = pytest.mark.asyncio


# ── inference runs off the event loop and one at a time ───────────────────────

class _FakeEngine:
    def __init__(self, delay=0.15):
        self.delay, self.active, self.max_active = delay, 0, 0
        self.thread_names: list[str] = []
        self._lock = threading.Lock()

    def is_available(self):
        return True

    def infer(self, image_path, save_annotated=True):
        with self._lock:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
            self.thread_names.append(threading.current_thread().name)
        time.sleep(self.delay)
        with self._lock:
            self.active -= 1
        return InferenceResult(model_available=True)


@pytest.fixture
def fake_engine(monkeypatch):
    engine = _FakeEngine()
    monkeypatch.setattr(settings, "MODEL_ENABLED", True)
    monkeypatch.setattr(detector, "_engine", engine)
    return engine


async def test_inference_does_not_block_the_event_loop(fake_engine):
    ticks = 0

    async def ticker():
        nonlocal ticks
        while True:
            await asyncio.sleep(0.01)
            ticks += 1

    task = asyncio.create_task(ticker())
    result = await detector.infer_async("ignored.jpg")
    task.cancel()
    assert result.model_available
    assert ticks >= 5                                       # the loop kept running during a 150 ms inference
    assert all(name != threading.main_thread().name for name in fake_engine.thread_names)


async def test_concurrent_inferences_are_serialised(fake_engine):
    await asyncio.gather(*(detector.infer_async(f"{i}.jpg") for i in range(4)))
    assert fake_engine.max_active == 1


async def test_disabled_model_returns_a_clean_error_without_touching_the_engine(monkeypatch):
    monkeypatch.setattr(settings, "MODEL_ENABLED", False)
    result = await detector.infer_async("x.jpg")
    assert result.model_available is False and "disabled" in result.error.lower()


# ── interrupted video jobs ────────────────────────────────────────────────────

async def _job(owner_id: str, status: InspectionStatus) -> str:
    async with AsyncSessionLocal() as db:
        job = InspectionJob(submitted_by_id=owner_id, status=status, media_type="video",
                            source_path=f"uploads/inspections/{uuid.uuid4().hex}.mp4")
        db.add(job)
        await db.commit()
        return job.id


async def _status(job_id: str):
    async with AsyncSessionLocal() as db:
        return await db.get(InspectionJob, job_id)


async def test_interrupted_jobs_are_failed_and_finished_jobs_are_untouched():
    owner = await make_user(UserRole.COORDINATOR)
    queued = await _job(owner.id, InspectionStatus.QUEUED)
    processing = await _job(owner.id, InspectionStatus.PROCESSING)
    done = await _job(owner.id, InspectionStatus.COMPLETED)
    recovered = await recover_interrupted_inspection_jobs(AsyncSessionLocal)
    assert recovered >= 2
    for job_id in (queued, processing):
        job = await _status(job_id)
        assert job.status == InspectionStatus.FAILED and "restart" in job.error_message and job.completed_at
    assert (await _status(done)).status == InspectionStatus.COMPLETED


async def test_application_startup_runs_the_recovery():
    owner = await make_user(UserRole.COORDINATOR)
    stuck = await _job(owner.id, InspectionStatus.PROCESSING)
    async with lifespan(app):
        pass
    assert (await _status(stuck)).status == InspectionStatus.FAILED


# ── backfill selection ────────────────────────────────────────────────────────

async def test_backfill_selects_rows_with_null_status_and_never_overridden_rows():
    coordinator = await make_user(UserRole.COORDINATOR)
    async with AsyncSessionLocal() as db:                    # isolate: nothing else is eligible
        await db.execute(text("UPDATE reports SET assessment_status='COMPLETED' "
                              "WHERE assessment_status IS NULL OR assessment_status='PENDING'"))
        await db.commit()
    null_id, _ = await make_report()
    overridden_id, _ = await make_report()
    async with AsyncSessionLocal() as db:
        await db.execute(text("UPDATE reports SET assessment_status=NULL WHERE id=:i"), {"i": null_id})
        await db.execute(text("UPDATE reports SET assessment_status='OVERRIDDEN' WHERE id=:i"), {"i": overridden_id})
        await db.commit()
    async with client() as c:
        r = await c.post("/api/v1/reports/backfill-assessments?dry_run=true&limit=1000", headers=coordinator.headers)
    assert r.status_code == 200
    assert r.json()["total_eligible"] == 1                  # the NULL row; not the OVERRIDDEN one


# ── SSE streams are bounded ───────────────────────────────────────────────────

async def test_sse_streams_per_user_are_capped_and_the_oldest_is_closed():
    user_id = f"sse-{uuid.uuid4().hex}"
    queues = [sse.subscribe_sse(user_id) for _ in range(sse.MAX_SSE_STREAMS_PER_USER + 2)]
    try:
        assert len(sse._sse_subscribers[user_id]) == sse.MAX_SSE_STREAMS_PER_USER
        assert queues[0].get_nowait() is sse.SSE_CLOSED and queues[1].get_nowait() is sse.SSE_CLOSED
        assert sse.broadcast_to_user(user_id, {"x": 1}) == sse.MAX_SSE_STREAMS_PER_USER
    finally:
        for q in queues:
            sse.unsubscribe_sse(user_id, q)
    assert user_id not in sse._sse_subscribers
