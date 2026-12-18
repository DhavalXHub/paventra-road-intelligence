"""Coordinator-only endpoints for offline RDD2022 BDA results.

All endpoints read from materialised offline outputs.
No Spark session is started inside any request handler.
"""

from __future__ import annotations

import io
import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse

from app.core.deps import require_coordinator
from app.models.user import User
from app.schemas.schemas import (
    BdaBenchmark,
    BdaBoundingBoxSummary,
    BdaClassDistribution,
    BdaDatasetSummary,
    BdaTopImage,
    BdaRecordsResponse,
    BdaAdvancedAnalytics,
    BdaProcessingStatus,
)
from app.services.analytics.bda import (
    BdaOutputError,
    get_bbox_summary,
    get_benchmark,
    get_class_distribution,
    get_dataset_summary,
    get_top_images,
    get_dataset_inspection,
    get_preprocessing_summary,
    get_records,
    get_image_detail,
    get_image_file_path,
    export_records_csv,
)
from app.services.analytics.advanced_analytics_service import get_advanced_analytics
from app.services.analytics.processing_status_service import get_processing_status

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/bda", tags=["bda"])


def _available(loader):
    try:
        return loader()
    except BdaOutputError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


# ── Original 5 endpoints (preserved exactly) ─────────────────────────────────

@router.get("/dataset-summary", response_model=BdaDatasetSummary)
async def dataset_summary(_: User = Depends(require_coordinator)):
    return _available(get_dataset_summary)


@router.get("/class-distribution", response_model=list[BdaClassDistribution])
async def class_distribution(_: User = Depends(require_coordinator)):
    return _available(get_class_distribution)


@router.get("/top-images", response_model=list[BdaTopImage])
async def top_images(_: User = Depends(require_coordinator)):
    return _available(get_top_images)


@router.get("/bbox-summary", response_model=BdaBoundingBoxSummary)
async def bbox_summary(_: User = Depends(require_coordinator)):
    return _available(get_bbox_summary)


@router.get("/benchmark", response_model=BdaBenchmark)
async def benchmark(_: User = Depends(require_coordinator)):
    return _available(get_benchmark)


# ── New extended endpoints ────────────────────────────────────────────────────

@router.get("/inspection")
async def inspection(_: User = Depends(require_coordinator)):
    """Full dataset inspection report (empty XML list trimmed for response size)."""
    try:
        return get_dataset_inspection()
    except BdaOutputError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/preprocessing")
async def preprocessing(_: User = Depends(require_coordinator)):
    """Preprocessing summary: record counts and output file list."""
    try:
        return get_preprocessing_summary()
    except BdaOutputError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/records", response_model=BdaRecordsResponse)
async def records(
    record_type: str = Query("images", pattern="^(images|objects)$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    damage_class: str | None = None,
    min_objects: int | None = Query(None, ge=0),
    has_damage: bool | None = None,
    search: str | None = None,
    sort_by: str | None = None,
    sort_desc: bool = True,
    _: User = Depends(require_coordinator),
):
    """Paginated, filterable dataset records for the Data Explorer."""
    try:
        return get_records(
            record_type=record_type,
            page=page,
            page_size=page_size,
            damage_class=damage_class,
            min_objects=min_objects,
            has_damage=has_damage,
            search=search,
            sort_by=sort_by,
            sort_desc=sort_desc,
        )
    except BdaOutputError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/image-detail/{filename}")
async def image_detail(filename: str, _: User = Depends(require_coordinator)):
    """Full metadata and bounding-box list for a single training image."""
    try:
        return get_image_detail(filename)
    except BdaOutputError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/image/{filename}")
async def serve_image(filename: str, _: User = Depends(require_coordinator)):
    """Serve a training image from the local RDD2022 dataset directory."""
    try:
        path = get_image_file_path(filename)
        return FileResponse(str(path), media_type="image/jpeg")
    except BdaOutputError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/export")
async def export_csv(
    record_type: str = Query("images", pattern="^(images|objects)$"),
    damage_class: str | None = None,
    search: str | None = None,
    limit: int = Query(5000, ge=1, le=10000),
    _: User = Depends(require_coordinator),
):
    """Export filtered dataset records as a CSV download."""
    try:
        csv_text = export_records_csv(
            record_type=record_type,
            damage_class=damage_class,
            search=search,
            limit=limit,
        )
    except BdaOutputError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    fname = f"rdd2022_{record_type}.csv"
    return StreamingResponse(
        io.StringIO(csv_text),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.get("/advanced-analytics", response_model=BdaAdvancedAnalytics)
async def advanced_analytics(_: User = Depends(require_coordinator)):
    """Statistical insights: class stats, outlier detection, imbalance analysis."""
    try:
        return get_advanced_analytics()
    except BdaOutputError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception:
        logger.exception("BDA advanced analytics computation failed")
        raise HTTPException(status_code=500, detail="Analytics computation failed")


@router.get("/processing-status", response_model=BdaProcessingStatus)
async def processing_status(_: User = Depends(require_coordinator)):
    """Full BDA pipeline status: stage completeness, output files, Spark config."""
    try:
        return get_processing_status()
    except Exception:
        logger.exception("BDA processing status check failed")
        raise HTTPException(status_code=500, detail="Status check failed")
