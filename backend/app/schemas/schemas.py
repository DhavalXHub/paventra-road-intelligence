"""Pydantic schemas for all domain objects."""
from __future__ import annotations
import uuid
from datetime import datetime
from typing import Optional, Any
from pydantic import BaseModel, EmailStr, Field, field_validator, computed_field
from app.core.config import settings
from app.services import assessment_state


# ─── Auth ────────────────────────────────────────────────────────────────────

class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    role: str


class UserOut(BaseModel):
    id: str
    email: str
    full_name: str
    role: str
    team_id: Optional[str] = None
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class UserCreate(BaseModel):
    email: str
    full_name: str
    password: str = Field(min_length=8)
    role: str = "citizen"


class AuthConfigResponse(BaseModel):
    google_enabled: bool
    google_client_id: Optional[str] = None
    environment: str = "development"


class GoogleAuthRequest(BaseModel):
    credential: str  # Google ID token (JWT)
    link_existing: bool = False
    password_for_linking: Optional[str] = None


class ReportClaimRequest(BaseModel):
    public_ref: str
    # Deprecated and ignored: an e-mail address is not accepted as proof of ownership.
    # Kept only so older clients that still send it are not rejected.
    verification_email: Optional[str] = None
    claim_token: Optional[str] = None


class ReportClaimResponse(BaseModel):
    status: str
    message: str
    public_ref: str
    claimed_at: datetime


# ─── Reports ─────────────────────────────────────────────────────────────────

class ReportSubmit(BaseModel):
    description: Optional[str] = Field(None, max_length=2000)
    damage_type: str = "unknown"
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    location_source: str = "unknown"
    location_accuracy_meters: Optional[float] = None
    address_hint: Optional[str] = Field(None, max_length=512)
    submitter_email: Optional[str] = None

    @field_validator("latitude")
    @classmethod
    def validate_lat(cls, v: Optional[float]) -> Optional[float]:
        if v is not None and not (-90 <= v <= 90):
            raise ValueError("Latitude must be between -90 and 90")
        return v

    @field_validator("longitude")
    @classmethod
    def validate_lon(cls, v: Optional[float]) -> Optional[float]:
        if v is not None and not (-180 <= v <= 180):
            raise ValueError("Longitude must be between -180 and 180")
        return v


class MediaAssetOut(BaseModel):
    id: str
    file_name: str
    file_path: Optional[str] = None
    mime_type: str
    file_size_bytes: int
    asset_type: str
    uploaded_at: datetime

    @computed_field
    @property
    def url(self) -> str:
        if self.file_path and (self.file_path.startswith("http://") or self.file_path.startswith("https://")):
            return self.file_path
        folder = "completions" if self.asset_type == "completion_photo" else "reports"
        from app.services.storage import storage_service
        return storage_service.get_asset_url(self.file_name, folder)

    model_config = {"from_attributes": True}


class StatusHistoryOut(BaseModel):
    from_status: Optional[str]
    to_status: str
    changed_by_email: Optional[str]
    reason: Optional[str]
    notes: Optional[str]
    changed_at: datetime

    model_config = {"from_attributes": True}


class AssignmentOut(BaseModel):
    id: str
    team_id: str
    team_name: Optional[str] = None
    target_date: Optional[datetime]
    notes: Optional[str]
    completion_notes: Optional[str]
    assigned_at: datetime

    model_config = {"from_attributes": True}


class PriorityAssessmentOut(BaseModel):
    priority_score: float
    priority_label: str
    top_contributing_factors: list[dict]
    baseline_score: float
    computed_at: datetime

    model_config = {"from_attributes": True}


class ReportOut(BaseModel):
    id: str
    public_ref: str
    source: str
    status: str
    description: Optional[str]
    damage_type: str
    severity: Optional[str]
    severity_is_estimated: bool
    latitude: Optional[float]
    longitude: Optional[float]
    location_source: str
    location_accuracy_meters: Optional[float]
    address_hint: Optional[str]
    ai_confidence: Optional[float]
    ai_damage_type: Optional[str]
    ai_bounding_boxes: Optional[dict] = None
    ai_inference_ms: Optional[float] = None
    priority_score: Optional[float]
    priority_label: Optional[str] = None
    priority_explanation: Optional[dict] = None
    assessment_status: Optional[str] = None
    ai_model_name: Optional[str] = None
    ai_assessed_at: Optional[datetime] = None
    original_severity: Optional[str] = None
    original_priority_score: Optional[float] = None
    override_reason: Optional[str] = None
    override_at: Optional[datetime] = None
    review_reason: Optional[str]
    created_at: datetime
    updated_at: datetime
    resolved_at: Optional[datetime]
    media_assets: list[MediaAssetOut] = []
    status_history: list[StatusHistoryOut] = []
    assignment: Optional[AssignmentOut] = None
    priority_assessment: Optional[PriorityAssessmentOut] = None

    model_config = {"from_attributes": True}

    # Derived, never stored: keeps "did the AI run", "who set the severity" and "where is the repair" separate.
    @computed_field
    @property
    def ai_assessment_state(self) -> str:
        return assessment_state.ai_assessment_state(
            self.ai_assessed_at, self.assessment_status, settings.MODEL_ENABLED,
            has_ai_result=any(v is not None for v in (self.ai_inference_ms, self.ai_confidence, self.ai_bounding_boxes)),
        )

    @computed_field
    @property
    def severity_source(self) -> str:
        return assessment_state.severity_source(self.severity, self.severity_is_estimated)

    @computed_field
    @property
    def assessment_label(self) -> str:
        return assessment_state.assessment_label(self.ai_assessment_state, self.severity_source)

    @computed_field
    @property
    def repair_label(self) -> str:
        return assessment_state.repair_label(self.status)


class ReportListItem(BaseModel):
    id: str
    public_ref: str
    source: str
    status: str
    damage_type: str
    severity: Optional[str]
    severity_is_estimated: bool = True
    assessment_status: Optional[str] = None
    latitude: Optional[float]
    longitude: Optional[float]
    address_hint: Optional[str]
    priority_score: Optional[float]
    priority_label: Optional[str] = None
    ai_confidence: Optional[float]
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ReportListResponse(BaseModel):
    items: list[ReportListItem]
    total: int
    page: int
    page_size: int
    pages: int


class StatusUpdateRequest(BaseModel):
    status: str
    severity: Optional[str] = None
    reason: Optional[str] = None
    notes: Optional[str] = None


class AssessmentOverrideRequest(BaseModel):
    severity: str
    damage_type: Optional[str] = None
    reason: str
    notes: Optional[str] = None


class AssignRequest(BaseModel):
    team_id: str
    target_date: Optional[datetime] = None
    notes: Optional[str] = None


class CompletionRequest(BaseModel):
    completion_notes: str
    target_date: Optional[datetime] = None


# ─── Teams ───────────────────────────────────────────────────────────────────

class TeamCreate(BaseModel):
    name: str = Field(min_length=2, max_length=255)
    description: Optional[str] = None
    contact_email: Optional[str] = None
    contact_phone: Optional[str] = None


class TeamUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=255)
    description: Optional[str] = None
    contact_email: Optional[str] = None
    contact_phone: Optional[str] = None
    is_active: Optional[bool] = None


class TeamOut(BaseModel):
    id: str
    name: str
    description: Optional[str]
    contact_email: Optional[str]
    contact_phone: Optional[str]
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


# ─── Notifications ────────────────────────────────────────────────────────────

class NotificationOut(BaseModel):
    id: str
    title: str
    body: str
    notification_type: str
    is_read: bool
    report_id: Optional[str]
    action_url: Optional[str] = None
    created_at: datetime
    read_at: Optional[datetime]

    model_config = {"from_attributes": True}


# ─── Analytics ───────────────────────────────────────────────────────────────

class AnalyticsSummary(BaseModel):
    total_reports: int
    by_status: dict[str, int]
    by_source: dict[str, int]
    by_severity: dict[str, int]
    recent_7_days: int
    overdue_count: int
    high_severity_unverified: int


class TrendPoint(BaseModel):
    date: str
    count: int


# ─── BDA dataset analytics ────────────────────────────────────────────────────

class BdaDatasetSummary(BaseModel):
    data_source: str
    source_type: str
    source_path: str
    total_images: int
    total_annotations: int
    images_with_damage: int
    images_without_damage: int
    average_annotations_per_image: float
    maximum_annotations_on_one_image: int
    spark_startup_seconds: float
    spark_query_execution_seconds: float
    spark_master: str


class BdaClassDistribution(BaseModel):
    damage_class: str
    annotation_count: int
    average_bbox_area: float
    minimum_bbox_area: int
    maximum_bbox_area: int


class BdaTopImage(BaseModel):
    image_id: str
    filename: str
    object_count: int


class BdaBoundingBoxSummary(BaseModel):
    average_bbox_width: float
    average_bbox_height: float
    average_bbox_area: float


class BdaBenchmark(BaseModel):
    operation: str
    input: str
    pandas_seconds_including_read: float
    spark_startup_seconds_separate: float
    spark_query_seconds_after_cache: float
    spark_master: str
    results_equivalent: bool
    fairness_note: str
    pandas_result: list[dict[str, Any]]
    spark_result: list[dict[str, Any]]


# ─── Inspections ─────────────────────────────────────────────────────────────

class InspectionFrameOut(BaseModel):
    id: str
    job_id: str
    frame_index: int
    frame_path: str
    annotated_path: Optional[str]
    timestamp_seconds: Optional[float]
    latitude: Optional[float]
    longitude: Optional[float]
    detections: list[dict]
    confidence: Optional[float]
    is_duplicate: bool
    report_id: Optional[str]
    created_at: datetime

    model_config = {"from_attributes": True}


class InspectionJobOut(BaseModel):
    id: str
    status: str
    media_type: str
    frame_sample_rate: int
    total_frames_sampled: Optional[int]
    progress_percent: float
    detections_count: int
    reports_created: int
    has_gps_track: bool
    notes: Optional[str]
    error_message: Optional[str]
    created_at: datetime
    started_at: Optional[datetime]
    completed_at: Optional[datetime]

    model_config = {"from_attributes": True}


# ─── Submission confirmation ──────────────────────────────────────────────────

class SubmitConfirmation(BaseModel):
    public_ref: str
    report_id: str
    status: str
    ai_assessment: Optional[dict[str, Any]] = None
    message: str
    claim_token: Optional[str] = None


# ── BDA Extended Schemas ──────────────────────────────────────────────────────

class BdaRecordsResponse(BaseModel):
    items: list[dict[str, Any]]
    total: int
    page: int
    page_size: int
    total_pages: int
    record_type: str


class BdaAdvancedAnalytics(BaseModel):
    class_statistics: dict[str, Any]
    object_count_distribution: dict[str, int]
    iqr_outlier_threshold: float
    outliers_by_object_count: list[dict[str, Any]]
    outliers_by_bbox_area: list[dict[str, Any]]
    class_imbalance_ratio: float
    dominant_class: str
    rarest_class: str
    annotation_density_percentiles: dict[str, float]
    images_with_multiple_classes: int
    images_with_3_plus_classes: int
    bbox_width_stats: dict[str, float]
    bbox_height_stats: dict[str, float]
    aspect_ratio_stats: dict[str, float]
    total_images: int
    total_annotations: int
    images_with_damage: int
    images_without_damage: int


class BdaProcessingStatus(BaseModel):
    pipeline_stages: list[dict[str, Any]]
    output_files: dict[str, Any]
    preprocessing: dict[str, Any]
    spark: dict[str, Any]
    inspection: dict[str, Any]
    execution_report_md: str
