// API types matching backend schemas

export type UserRole = 'citizen' | 'coordinator' | 'repair_team' | 'admin';

export interface User {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  team_id?: string | null;
  is_active: boolean;
  created_at: string;
}

export interface PrivacyPolicy {
  storage_backend: string;
  photos_publicly_accessible: boolean;
  signed_media_ttl_seconds: number | null;
  public_tracking_exposes_exact_gps: boolean;
  public_tracking_exposes_email: boolean;
  model_enabled?: boolean;
  llm_provider: string;
  llm_receives_submitter_pii: boolean;
  retention_days: number;
  retention_policy_approved: boolean;
  auto_deletion_enabled: boolean;
  privacy_contact: string | null;
  demo_hosted_notice: string | null;
}

export interface SystemConfig {
  app_version: string;
  environment: string;
  database_driver: string;
  storage_backend: string;
  public_uploads_enabled: boolean;
  api_docs_enabled: boolean;
  media_url_ttl_seconds: number;
  max_upload_size_mb: number;
  max_video_upload_size_mb: number;
  max_image_pixels: number;
  behind_trusted_proxy: boolean;
  trusted_proxy_hops: number;
  model_enabled: boolean;
  model_available: boolean;
  model_confidence_threshold: number;
  hotspot_analysis_enabled: boolean;
  ai_copilot_enabled: boolean;
  llm_provider: string;
  llm_model: string | null;
  data_retention_days: number;
  retention_policy_approved: boolean;
  privacy_contact_configured: boolean;
  demo_hosted_notice: string;
  rate_limits: Record<string, boolean | number>;
}

export interface RetentionPreview {
  retention_days: number;
  retention_policy_approved: boolean;
  cutoff_iso: string;
  eligible_closed_reports: number;
  auto_delete_enabled: boolean;
  note: string;
}

export interface AuthTokens {
  access_token: string;
  refresh_token: string;
  token_type: string;
  role: UserRole;
}

export interface GoogleAuthRequest {
  credential: string;
  link_existing?: boolean;
  password_for_linking?: string;
}

export type ReportStatus =
  | 'submitted'
  | 'under_review'
  | 'verified'
  | 'assigned'
  | 'in_progress'
  | 'pending_verification'
  | 'resolved'
  | 'rejected';

export type DamageType =
  | 'pothole'
  | 'crack'
  | 'surface_deterioration'
  | 'rutting'
  | 'edge_break'
  | 'other'
  | 'unknown';

export type SeverityLevel = 'low' | 'moderate' | 'high' | 'critical';
export type LocationSource = 'gps' | 'manual' | 'video_sync' | 'metadata' | 'unknown';
export type ReportSource = 'citizen' | 'inspection';

export interface MediaAsset {
  id: string;
  file_name: string;
  file_path?: string;
  url?: string;
  mime_type: string;
  file_size_bytes: number;
  asset_type: string;
  uploaded_at: string;
}

export interface StatusHistory {
  from_status: string | null;
  to_status: string;
  changed_by_email: string | null;
  reason: string | null;
  notes: string | null;
  changed_at: string;
}

export interface Assignment {
  id: string;
  team_id: string;
  team_name: string | null;
  target_date: string | null;
  notes: string | null;
  completion_notes: string | null;
  assigned_at: string;
}

export interface PriorityAssessment {
  priority_score: number;
  priority_label: string;
  top_contributing_factors: Array<{ factor: string; weight: string; value: number }>;
  baseline_score: number;
  computed_at: string;
}

export interface Report {
  id: string;
  public_ref: string;
  source: ReportSource;
  status: ReportStatus;
  description: string | null;
  damage_type: DamageType;
  severity: SeverityLevel | null;
  severity_is_estimated: boolean;
  assessment_status?: string | null;
  ai_assessment_state?: 'ai_assessed' | 'not_available' | 'pending';
  severity_source?: 'none' | 'ai_estimate' | 'manual';
  assessment_label?: string;
  repair_label?: string;
  ai_model_name?: string | null;
  ai_assessed_at?: string | null;
  original_severity?: SeverityLevel | null;
  original_priority_score?: number | null;
  override_reason?: string | null;
  override_at?: string | null;
  latitude: number | null;
  longitude: number | null;
  location_source: LocationSource;
  location_accuracy_meters: number | null;
  address_hint: string | null;
  ai_confidence: number | null;
  ai_damage_type: string | null;
  ai_bounding_boxes?: Record<string, any> | null;
  ai_inference_ms?: number | null;
  priority_score: number | null;
  priority_label?: string | null;
  priority_explanation?: Record<string, any> | null;
  review_reason: string | null;
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
  media_assets: MediaAsset[];
  status_history: StatusHistory[];
  assignment: Assignment | null;
  priority_assessment: PriorityAssessment | null;
}

export interface ReportListItem {
  id: string;
  public_ref: string;
  source: ReportSource;
  status: ReportStatus;
  damage_type: DamageType;
  severity: SeverityLevel | null;
  severity_is_estimated?: boolean;
  assessment_status?: string | null;
  latitude: number | null;
  longitude: number | null;
  address_hint: string | null;
  priority_score: number | null;
  priority_label?: string | null;
  ai_confidence: number | null;
  created_at: string;
  updated_at: string;
}

export interface ReportListResponse {
  items: ReportListItem[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
}

export interface Team {
  id: string;
  name: string;
  description: string | null;
  contact_email: string | null;
  contact_phone: string | null;
  is_active: boolean;
  created_at: string;
}

export interface Notification {
  id: string;
  title: string;
  body: string;
  notification_type: string;
  is_read: boolean;
  report_id: string | null;
  created_at: string;
  read_at: string | null;
}

export interface AnalyticsSummary {
  total_reports: number;
  by_status: Record<string, number>;
  by_source: Record<string, number>;
  by_severity: Record<string, number>;
  recent_7_days: number;
  overdue_count: number;
  high_severity_unverified: number;
}

export interface TrendPoint {
  date: string;
  count: number;
}

export interface BdaDatasetSummary {
  data_source: string;
  source_type: string;
  source_path: string;
  total_images: number;
  total_annotations: number;
  images_with_damage: number;
  images_without_damage: number;
  average_annotations_per_image: number | null;
  maximum_annotations_on_one_image: number;
  spark_startup_seconds: number | null;
  spark_query_execution_seconds: number | null;
  spark_master: string;
}

export interface BdaClassDistribution {
  damage_class: string;
  annotation_count: number;
  average_bbox_area: number | null;
  minimum_bbox_area: number | null;
  maximum_bbox_area: number | null;
}

export interface BdaTopImage {
  image_id: string;
  filename: string;
  object_count: number;
}

export interface BdaBoundingBoxSummary {
  average_bbox_width: number | null;
  average_bbox_height: number | null;
  average_bbox_area: number | null;
}

export interface BdaBenchmark {
  operation: string;
  input: string;
  pandas_seconds_including_read: number | null;
  spark_startup_seconds_separate: number | null;
  spark_query_seconds_after_cache: number | null;
  spark_master: string;
  results_equivalent: boolean;
  fairness_note: string;
  pandas_result?: Array<{ damage_class: string; annotation_count: number; average_bbox_area: number | null }>;
  spark_result?: Array<{ damage_class: string; annotation_count: number; average_bbox_area: number | null }>;
}

export interface SubmitConfirmation {
  public_ref: string;
  report_id: string;
  status: string;
  ai_assessment: Record<string, unknown> | null;
  message: string;
  claim_token?: string | null;
}

export interface MapMarker {
  id: string;
  public_ref: string;
  status: string;
  severity: string | null;
  damage_type: string;
  lat: number;
  lon: number;
  priority_score: number | null;
  created_at: string;
}

export interface AuditEvent {
  id: string;
  action: string;
  actor_email: string | null;
  details: Record<string, unknown> | null;
  created_at: string;
}

export interface TrackResponse {
  public_ref: string;
  status: string;
  damage_type: string;
  severity: string | null;
  latitude?: number | null;
  longitude?: number | null;
  address_hint?: string | null;
  is_claimed?: boolean;
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
  review_reason: string | null;
  history: Array<{ status: string; changed_at: string; notes: string | null }>;
}

export interface InspectionJob {
  id: string;
  status: 'queued' | 'processing' | 'completed' | 'failed' | 'partial';
  media_type: string;
  frame_sample_rate: number;
  total_frames_sampled: number | null;
  progress_percent: number;
  detections_count: number;
  reports_created: number;
  has_gps_track: boolean;
  notes: string | null;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
}

export interface InspectionFrame {
  id: string;
  job_id: string;
  frame_index: number;
  frame_path: string;
  annotated_path: string | null;
  timestamp_seconds: number | null;
  latitude: number | null;
  longitude: number | null;
  detections: Array<{
    class_code: string;
    damage_type: string;
    confidence: number;
    bbox: number[];
  }>;
  confidence: number | null;
  is_duplicate: boolean;
  report_id: string | null;
  created_at: string;
}

// ── BDA Extended Types ────────────────────────────────────────────────────────

export interface BdaRecordsResponse {
  items: Record<string, unknown>[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  record_type: string;
}

export interface BdaAdvancedAnalytics {
  class_statistics: Record<string, {
    count: number;
    mean_area: number | null;
    median_area: number | null;
    std_area: number | null;
    q25: number | null;
    q75: number | null;
    min_area: number | null;
    max_area: number | null;
  }>;
  object_count_distribution: Record<string, number>;
  iqr_outlier_threshold: number;
  outliers_by_object_count: Array<{ image_id: string; filename?: string; object_count: number }>;
  outliers_by_bbox_area: Array<{ image_id: string; damage_class: string; bbox_area: number | null }>;
  class_imbalance_ratio: number;
  dominant_class: string;
  rarest_class: string;
  annotation_density_percentiles: Record<string, number | null>;
  images_with_multiple_classes: number;
  images_with_3_plus_classes: number;
  bbox_width_stats: Record<string, number | null>;
  bbox_height_stats: Record<string, number | null>;
  aspect_ratio_stats: Record<string, number | null>;
  total_images: number;
  total_annotations: number;
  images_with_damage: number;
  images_without_damage: number;
}

export interface BdaProcessingStatus {
  pipeline_stages: Array<{ stage: string; description: string; status: string; detail?: string }>;
  output_files: Record<string, { exists: boolean; size_bytes: number; size_kb: number }>;
  preprocessing: {
    total_images: number;
    total_objects: number;
    images_with_damage: number;
    images_without_damage: number;
    errors: number;
  };
  spark: {
    pyspark_version: string;
    java_version: string;
    master: string;
    startup_seconds: number | null;
    query_seconds: number | null;
    pandas_seconds: number | null;
    results_equivalent: boolean;
    fairness_note: string;
  };
  inspection: {
    total_images: number;
    total_annotations: number;
    images_with_damage: number;
    empty_xml_count: number;
    generated_at: string | null;
  };
  execution_report_md: string;
}
