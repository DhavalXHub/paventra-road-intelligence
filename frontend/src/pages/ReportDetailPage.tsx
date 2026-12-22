import React, { useState, useRef } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { useParams, useNavigate } from 'react-router-dom';
import { ArrowLeft, Upload, Link2, Clock, ShieldCheck, Image as ImageIcon, RefreshCw, Trash2 } from 'lucide-react';
import api from '../lib/api';
import { apiErrorMessage } from '../lib/errors';
import { useAuth } from '../features/auth/AuthContext';
import type { Report, Team, AuditEvent } from '../types';
import { StatusBadge, SeverityBadge } from '../components/Badge';
import { Button } from '../components/Button';
import { Alert } from '../components/Feedback';
import { Select, Textarea } from '../components/FormElements';
import { formatDateTime, NEXT_TRANSITIONS, STATUS_LABELS } from '../lib/constants';
import { Card, CardHeader, CardTitle } from '../components/Card';
import { resolveAssetUrl } from '../lib/assets';
import { ReportCopilotPanel } from '../components/copilot/ReportCopilotPanel';
import { usePrivacyPolicy } from '../lib/usePrivacyPolicy';

export default function ReportDetailPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const { isAdmin } = useAuth();
  const { data: policy } = usePrivacyPolicy();
  const modelEnabled = policy?.model_enabled ?? true;
  const [showDeleteConfirm, setShowDeleteConfirm] = useState(false);
  const [deleteReason, setDeleteReason] = useState('');
  const [actionStatus, setActionStatus] = useState('');
  const [reason, setReason] = useState('');
  const [notes, setNotes] = useState('');
  const [teamId, setTeamId] = useState('');
  const [targetDate, setTargetDate] = useState('');
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionSuccess, setActionSuccess] = useState<string | null>(null);
  const [completionNotes, setCompletionNotes] = useState('');
  const [completionPhoto, setCompletionPhoto] = useState<File | null>(null);
  const completionFileRef = useRef<HTMLInputElement>(null);
  const [showDuplicates, setShowDuplicates] = useState(false);

  // Human Override State
  const [showOverrideModal, setShowOverrideModal] = useState(false);
  const [overrideSeverity, setOverrideSeverity] = useState<string>('moderate');
  const [overrideDamageType, setOverrideDamageType] = useState<string>('');
  const [overrideReason, setOverrideReason] = useState<string>('');

  const { data: report, isLoading } = useQuery<Report>({
    queryKey: ['report', id],
    queryFn: () => api.get(`/reports/${id}`).then((r) => r.data),
  });

  const { data: teams } = useQuery<Team[]>({
    queryKey: ['teams'],
    queryFn: () => api.get('/teams').then((r) => r.data),
  });

  const { data: auditEvents } = useQuery<AuditEvent[]>({
    queryKey: ['audit', id],
    queryFn: () => api.get(`/audit/${id}`).then((r) => r.data),
    enabled: !!id,
  });

  interface DuplicateCandidate {
    id: string;
    public_ref: string;
    distance_meters: number | null;
    similarity_score: number;
    same_damage_type: boolean;
    time_diff_days: number;
    distinction_category?: string;
    recommendation?: string;
    reasoning?: string;
  }

  const { data: duplicates, isFetching: dupesFetching } = useQuery<DuplicateCandidate[]>({
    queryKey: ['report-duplicates', id],
    queryFn: () => api.get(`/reports/${id}/duplicates`).then((r) => r.data),
    enabled: showDuplicates,
    staleTime: 60000,
  });

  const completionMutation = useMutation({
    mutationFn: ({ notes, photo }: { notes: string; photo: File | null }) => {
      const form = new FormData();
      if (notes) form.append('notes', notes);
      if (photo) form.append('photo', photo);
      return api.post(`/reports/${id}/completion`, form, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['report', id] });
      setActionSuccess('Completion evidence submitted — report moved to Pending Verification');
      setCompletionNotes('');
      setCompletionPhoto(null);
    },
    onError: (err: { response?: { data?: { detail?: string } } }) => {
      setActionError(apiErrorMessage(err, 'Failed to submit completion'));
    },
  });

  const linkDupeMutation = useMutation({
    mutationFn: (duplicateId: string) =>
      api.post(`/reports/${id}/duplicates/link`, { duplicate_id: duplicateId }),
    onSuccess: () => {
      setActionSuccess('Duplicate linked successfully');
    },
    onError: (err: { response?: { data?: { detail?: string } } }) => {
      setActionError(apiErrorMessage(err, 'Failed to link duplicate'));
    },
  });

  const statusMutation = useMutation({
    mutationFn: ({ status, reason, notes }: { status: string; reason?: string; notes?: string }) =>
      api.patch(`/reports/${id}/status`, { status, reason, notes }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['report', id] });
      qc.invalidateQueries({ queryKey: ['reports'] });
      setActionSuccess('Status updated successfully');
      setActionStatus('');
      setReason('');
      setNotes('');
    },
    onError: (err: { response?: { data?: { detail?: string } } }) => {
      setActionError(apiErrorMessage(err, 'Failed to update status'));
    },
  });

  const overrideMutation = useMutation({
    mutationFn: ({ severity, damage_type, reason, notes }: { severity: string; damage_type?: string; reason: string; notes?: string }) =>
      api.post(`/reports/${id}/override`, { severity, damage_type: damage_type || undefined, reason, notes }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['report', id] });
      qc.invalidateQueries({ queryKey: ['reports'] });
      qc.invalidateQueries({ queryKey: ['audit', id] });
      setActionSuccess('Assessment override recorded successfully with audit trail.');
      setShowOverrideModal(false);
      setOverrideReason('');
    },
    onError: (err: { response?: { data?: { detail?: string } } }) => {
      setActionError(apiErrorMessage(err, 'Failed to override assessment'));
    },
  });

  const reassessMutation = useMutation({
    mutationFn: () => api.post(`/reports/${id}/assess`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['report', id] });
      qc.invalidateQueries({ queryKey: ['reports'] });
      setActionSuccess('AI Assessment re-run successfully with calibrated multi-tier sensitivity.');
    },
    onError: (err: { response?: { data?: { detail?: string } } }) => {
      setActionError(apiErrorMessage(err, 'Failed to re-run AI assessment'));
    },
  });

  const assignMutation = useMutation({
    mutationFn: ({ team_id, target_date, notes }: { team_id: string; target_date?: string; notes?: string }) =>
      api.post(`/reports/${id}/assign`, {
        team_id,
        target_date: target_date || undefined,
        notes,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['report', id] });
      setActionSuccess('Team assigned successfully');
      setTeamId('');
    },
    onError: (err: { response?: { data?: { detail?: string } } }) => {
      setActionError(apiErrorMessage(err, 'Failed to assign team'));
    },
  });

  const deleteMutation = useMutation({
    mutationFn: () =>
      api.delete(`/reports/${id}`, {
        params: deleteReason.trim() ? { reason: deleteReason.trim() } : undefined,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['reports'] });
      navigate('/coordinator/reports', { replace: true });
    },
    onError: (err: { response?: { data?: { detail?: string } } }) => {
      setActionError(apiErrorMessage(err, 'Failed to delete report'));
      setShowDeleteConfirm(false);
    },
  });

  if (isLoading) {
    return (
      <div className="p-6 flex items-center gap-2 text-gray-500">
        <Clock className="w-4 h-4 animate-spin" />
        Loading report…
      </div>
    );
  }
  if (!report) return <div className="p-6 text-gray-500">Report not found.</div>;

  const nextStatuses = NEXT_TRANSITIONS[report.status] ?? [];

  return (
    <div className="p-6 space-y-5 max-w-4xl">
      {/* Header */}
      <div className="flex items-center gap-3">
        <button onClick={() => navigate(-1)} aria-label="Go back" className="p-1.5 rounded-md hover:bg-gray-100 text-gray-500">
          <ArrowLeft className="w-5 h-5" />
        </button>
        <div className="flex-1">
          <div className="flex items-center gap-2 flex-wrap">
            <h1 className="text-base font-semibold text-gray-900 font-mono">{report.public_ref}</h1>
            <StatusBadge status={report.status} />
            {report.severity && <SeverityBadge severity={report.severity} />}
            {report.severity_source === 'ai_estimate' && (
              <span className="text-xs text-amber-700 border border-amber-200 bg-amber-50 px-1.5 py-0.5 rounded">
                AI-estimated
              </span>
            )}
            {report.severity_source === 'manual' && (
              <span className="text-xs text-purple-800 border border-purple-200 bg-purple-50 px-1.5 py-0.5 rounded">
                Manually verified
              </span>
            )}
          </div>
          {/* Three separate facts: who assessed it, did the AI run, where is the repair */}
          <dl className="mt-2 flex flex-wrap gap-x-6 gap-y-1 text-xs">
            <div className="flex gap-1.5"><dt className="text-gray-500">Assessment:</dt><dd className="font-medium text-gray-900">{report.assessment_label}</dd></div>
            <div className="flex gap-1.5"><dt className="text-gray-500">AI:</dt><dd className="font-medium text-gray-900">
              {report.ai_assessment_state === 'ai_assessed' ? 'AI assessed' : report.ai_assessment_state === 'not_available' ? 'Not available' : 'Pending'}
            </dd></div>
            <div className="flex gap-1.5"><dt className="text-gray-500">Repair:</dt><dd className="font-medium text-gray-900">{report.repair_label}</dd></div>
          </dl>
          <p className="text-xs text-gray-500 mt-0.5">
            {formatDateTime(report.created_at)} · {report.source} · {report.location_source}
          </p>
        </div>
      </div>

      {actionError && <Alert type="error" message={actionError} />}
      {actionSuccess && <Alert type="success" message={actionSuccess} />}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        {/* Left: evidence + details */}
        <div className="lg:col-span-2 space-y-4">
          {/* Details */}
          <Card>
            <CardHeader><CardTitle>Report information</CardTitle></CardHeader>
            <div className="grid grid-cols-2 gap-4 text-sm">
              <div>
                <p className="text-xs text-gray-500">Damage type</p>
                <p className="text-gray-900 capitalize font-medium">{report.damage_type.replace(/_/g, ' ')}</p>
              </div>
              <div>
                <p className="text-xs text-gray-500">Source</p>
                <p className="text-gray-900 capitalize">{report.source}</p>
              </div>
              {report.latitude != null && (
                <div>
                  <p className="text-xs text-gray-500">Coordinates</p>
                  <p className="text-gray-900 font-mono text-xs">
                    {report.latitude.toFixed(5)}, {report.longitude != null ? report.longitude.toFixed(5) : '—'}
                  </p>
                </div>
              )}
              {report.address_hint && (
                <div className="col-span-2">
                  <p className="text-xs text-gray-500">Address</p>
                  <p className="text-gray-900">{report.address_hint}</p>
                </div>
              )}
              {report.description && (
                <div className="col-span-2">
                  <p className="text-xs text-gray-500">Description</p>
                  <p className="text-gray-700">{report.description}</p>
                </div>
              )}
            </div>
          </Card>

          {/* Media Evidence Gallery */}
          {report.media_assets?.length > 0 && (
            <Card padding={false} className="overflow-hidden">
              <div className="p-3 border-b border-gray-100 flex items-center justify-between">
                <span className="text-xs font-semibold text-gray-800 flex items-center gap-1.5">
                  <ImageIcon className="w-3.5 h-3.5 text-accent" />
                  Visual Evidence ({report.media_assets.length})
                </span>
              </div>
              <div className="p-3 grid grid-cols-1 sm:grid-cols-2 gap-3">
                {report.media_assets.map((asset, assetIdx) => {
                  const url = asset.url || resolveAssetUrl(
                    asset.file_path && (asset.file_path.startsWith('http://') || asset.file_path.startsWith('https://'))
                      ? asset.file_path
                      : asset.file_name,
                    asset.asset_type === 'completion_photo' ? 'completions' : 'reports'
                  );

                  const label =
                    asset.asset_type === 'completion_photo'
                      ? 'After-Repair Evidence'
                      : asset.asset_type === 'additional_evidence'
                      ? 'Citizen Additional Evidence'
                      : 'Initial Report Photo';

                  const isInitialPhoto = asset.asset_type === 'initial' || asset.asset_type === 'report_photo' || assetIdx === 0;
                  const detections = isInitialPhoto && Array.isArray(report.ai_bounding_boxes?.detections)
                    ? report.ai_bounding_boxes.detections
                    : [];

                  return (
                    <div key={asset.id} className="relative rounded-lg overflow-hidden border border-gray-200 bg-gray-50 flex flex-col">
                      <div className="relative w-full h-48 bg-slate-900 flex items-center justify-center overflow-hidden">
                        <img src={url} alt={label} className="w-full h-full object-contain" />
                        {detections.map((d: any, idx: number) => {
                          const [x1, y1, x2, y2] = d.bbox || [0, 0, 0, 0];
                          const left = `${Math.max(0, Math.min(100, x1 * 100)).toFixed(1)}%`;
                          const top = `${Math.max(0, Math.min(100, y1 * 100)).toFixed(1)}%`;
                          const width = `${Math.max(0, Math.min(100, (x2 - x1) * 100)).toFixed(1)}%`;
                          const height = `${Math.max(0, Math.min(100, (y2 - y1) * 100)).toFixed(1)}%`;
                          const isPothole = d.damage_type === 'pothole' || d.class_code === 'D40';
                          return (
                            <div
                              key={idx}
                              className={`absolute border-2 pointer-events-none transition-all ${
                                isPothole ? 'border-red-500 bg-red-500/15' : 'border-amber-400 bg-amber-400/15'
                              }`}
                              style={{ left, top, width, height }}
                            >
                              <span
                                className={`absolute -top-5 left-0 text-[10px] font-mono font-bold px-1.5 py-0.2 rounded shadow whitespace-nowrap ${
                                  isPothole ? 'bg-red-600 text-white' : 'bg-amber-500 text-slate-950'
                                }`}
                              >
                                {d.class_code ? `${d.class_code} ` : ''}{d.damage_type} {Math.round(d.confidence * 100)}%
                              </span>
                            </div>
                          );
                        })}
                      </div>
                      <div className="p-2 flex items-center justify-between text-[11px] bg-white border-t border-gray-100 mt-auto">
                        <span className="font-medium text-gray-700">{label}</span>
                        <span className="text-gray-500">{formatDateTime(asset.uploaded_at)}</span>
                      </div>
                    </div>
                  );
                })}
              </div>
            </Card>
          )}

          {/* 3. Human verification */}
          <Card>
            <CardHeader>
              <div className="flex items-center justify-between w-full">
                <CardTitle>Human verification</CardTitle>
                {report.severity_source === 'manual' ? (
                  <span className="text-[11px] bg-purple-100 text-purple-800 font-semibold px-2 py-0.5 rounded border border-purple-200">
                    Manually assessed
                  </span>
                ) : (
                  <span className="text-[11px] bg-gray-100 text-gray-700 font-semibold px-2 py-0.5 rounded border border-gray-200">
                    Awaiting assessment
                  </span>
                )}
              </div>
            </CardHeader>
            <div className="space-y-3 text-sm">
              {report.severity_source === 'manual' ? (
                <div className="p-3 bg-purple-50 border border-purple-200 rounded-md text-xs space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-purple-900">
                      Severity verified manually by a coordinator: {report.severity}
                    </span>
                    {report.override_at && (
                      <span className="text-purple-600 text-[11px]">{formatDateTime(report.override_at)}</span>
                    )}
                  </div>
                  {report.override_reason && (
                    <p className="text-purple-800"><strong>Reason:</strong> {report.override_reason}</p>
                  )}
                  <p className="text-purple-600 text-[11px]">
                    {report.original_severity
                      ? `The AI had estimated: severity ${report.original_severity}, priority ${report.original_priority_score?.toFixed(0) ?? '—'} (kept for the record).`
                      : 'No AI estimate existed for this report; this severity is a human decision, not an AI prediction.'}
                  </p>
                </div>
              ) : (
                <p className="text-xs text-gray-600">
                  A coordinator checks the photo and confirms the damage type and severity. Repairs can be assigned,
                  completed and verified whether or not an AI assessment exists.
                </p>
              )}
              {/* Action Buttons */}
              <div className="pt-1 flex flex-wrap items-center gap-2">
                {!showOverrideModal ? (
                <>
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => {
                      setShowOverrideModal(true);
                      setOverrideSeverity(report.severity ?? 'moderate');
                      setOverrideDamageType(report.damage_type ?? 'pothole');
                    }}
                  >
                    {report.ai_assessment_state === 'ai_assessed' ? 'Correct AI assessment' : 'Verify severity manually'}
                  </Button>
                </>
                ) : (
                <div className="p-4 bg-purple-50/50 border border-purple-200 rounded-lg space-y-3">
                  <h4 className="text-xs font-bold text-purple-900">{report.ai_assessment_state === 'ai_assessed' ? 'Correct the AI assessment' : 'Verify severity manually'}</h4>
                  <p className="text-[11px] text-purple-700">
                    An override needs a written reason. The original model scores are kept next to it.
                  </p>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <Select
                      label="Corrected Severity"
                      value={overrideSeverity}
                      options={[
                        { value: 'low', label: 'Low — minor defect' },
                        { value: 'moderate', label: 'Moderate — standard repair' },
                        { value: 'high', label: 'High — safety concern' },
                        { value: 'critical', label: 'Critical — immediate hazard' },
                      ]}
                      onChange={(e) => setOverrideSeverity(e.target.value)}
                    />
                    <Select
                      label="Corrected Damage Type"
                      value={overrideDamageType}
                      options={[
                        { value: 'pothole', label: 'Pothole' },
                        { value: 'crack', label: 'Crack' },
                        { value: 'surface_deterioration', label: 'Surface Deterioration' },
                        { value: 'rutting', label: 'Rutting' },
                        { value: 'other', label: 'Other' },
                      ]}
                      onChange={(e) => setOverrideDamageType(e.target.value)}
                    />
                  </div>
                  <Textarea
                    label="Mandatory Reason for Override *"
                    value={overrideReason}
                    onChange={(e) => setOverrideReason(e.target.value)}
                    rows={2}
                    placeholder="e.g. Field inspection reveals deep sub-base cavitation posing two-wheeler tipping hazard."
                  />
                  <div className="flex gap-2 justify-end">
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => setShowOverrideModal(false)}
                    >
                      Cancel
                    </Button>
                    <Button
                      size="sm"
                      disabled={!overrideReason || overrideReason.length < 5}
                      loading={overrideMutation.isPending}
                      onClick={() => overrideMutation.mutate({
                        severity: overrideSeverity,
                        damage_type: overrideDamageType,
                        reason: overrideReason,
                      })}
                    >
                      Save Human Override
                    </Button>
                  </div>
                </div>
                )}
              </div>
            </div>
          </Card>

          {/* 4. AI assessment */}
          <Card>
            <CardHeader>
              <div className="flex items-center justify-between w-full">
                <CardTitle>AI assessment</CardTitle>
                <div className="flex items-center gap-2">
                  {report.ai_assessment_state === 'ai_assessed' ? (
                    <span className={`text-[11px] font-semibold px-2 py-0.5 rounded border ${
                      report.assessment_status === 'REVIEW_REQUIRED' ? 'bg-amber-100 text-amber-800 border-amber-200'
                      : report.assessment_status === 'NO_DETECTIONS' ? 'bg-slate-100 text-slate-800 border-slate-200'
                      : 'bg-green-100 text-green-800 border-green-200'}`}>
                      {report.assessment_status === 'REVIEW_REQUIRED' ? 'AI assessed · review required'
                        : report.assessment_status === 'NO_DETECTIONS' ? 'AI ran · nothing detected' : 'AI assessed'}
                    </span>
                  ) : report.ai_assessment_state === 'not_available' ? (
                    <span className="text-[11px] bg-gray-100 text-gray-700 font-semibold px-2 py-0.5 rounded border border-gray-200">
                      Not available
                    </span>
                  ) : (
                    <span className="text-[11px] bg-yellow-100 text-yellow-800 font-semibold px-2 py-0.5 rounded border border-yellow-200">
                      Pending
                    </span>
                  )}
                  {report.ai_inference_ms && (
                    <span className="text-[11px] text-gray-600 font-mono bg-gray-100 px-1.5 py-0.5 rounded">
                      {Math.round(report.ai_inference_ms)}ms
                    </span>
                  )}
                </div>
              </div>
            </CardHeader>
            <div className="space-y-4 text-sm">
              {report.ai_assessment_state === 'ai_assessed' && report.ai_damage_type && report.assessment_status !== 'NO_DETECTIONS' ? (
                <p className="text-xs text-gray-700">
                  The model detected <strong className="capitalize">{report.ai_damage_type.replace(/_/g, ' ')}</strong>
                  {report.ai_confidence !== null && report.ai_confidence !== undefined ? ` (${Math.round(report.ai_confidence * 100)}% confidence)` : ''}
                  {report.ai_model_name ? ` using ${report.ai_model_name}` : ''}. Citizen-reported category: <span className="capitalize">{report.damage_type.replace(/_/g, ' ')}</span>.
                </p>
              ) : report.ai_assessment_state === 'not_available' ? (
                <p className="text-xs text-gray-600">
                  {modelEnabled
                    ? 'No AI assessment was made for this report (for example it has no photo, or the model could not process it).'
                    : 'Automatic photo detection is not run in this deployment, so there is no AI assessment. This does not block verification or repair.'}
                </p>
              ) : (
                <p className="text-xs text-gray-600">The AI assessment has not run yet.</p>
              )}
              {/* Notice for No Image or No Detections */}
              {report.assessment_status === 'NO_IMAGE' && (
                <div className="p-3 bg-gray-50 border border-gray-200 rounded-md text-xs text-gray-600">
                  <p className="font-semibold text-gray-800">No Photo Attached</p>
                  <p className="mt-0.5">This report was submitted without an image. Computer vision severity estimation is unavailable. Assessment requires physical coordinator review.</p>
                </div>
              )}

              {report.assessment_status === 'NO_DETECTIONS' && (
                <div className="p-3 bg-slate-50 border border-slate-200 rounded-md text-xs text-slate-700">
                  <p className="font-semibold text-slate-900">No Road Distress Detected</p>
                  <p className="mt-0.5">The YOLO model processed the photo but found no defects meeting the confidence threshold (&ge; 0.20). Coordinator review or re-analysis is required.</p>
                </div>
              )}

              {/* 2D Geometric Evidence breakdown */}
              {report.ai_bounding_boxes?.severity_estimation && (
                <div className="p-2.5 bg-white border border-gray-200 rounded-md text-xs space-y-1.5">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-gray-800">
                      Measurable 2D Geometry Evidence:
                    </span>
                    <span className="text-[11px] text-gray-500">
                      Score: {report.ai_bounding_boxes.severity_estimation.score}/10
                    </span>
                  </div>
                  {report.ai_bounding_boxes.severity_estimation.features && (
                    <div className="grid grid-cols-2 gap-2 text-gray-600 text-[11px] pt-1">
                      <div>
                        Footprint area:{' '}
                        <span className="font-mono font-medium text-gray-900">
                          {report.ai_bounding_boxes.severity_estimation.features.visible_area_percent}%
                        </span>
                      </div>
                      <div>
                        Elongation:{' '}
                        <span className="font-mono font-medium text-gray-900">
                          {report.ai_bounding_boxes.severity_estimation.features.max_aspect_ratio}x
                        </span>
                      </div>
                    </div>
                  )}
                  <p className="text-[10px] text-gray-500 italic pt-1 border-t border-gray-200">
                    Method: 2D visible area & distress geometry. True structural cavity depth cannot be determined from optical imagery.
                  </p>
                </div>
              )}

              {/* Detected Distress Features Chips */}
              {Array.isArray(report.ai_bounding_boxes?.detections) && report.ai_bounding_boxes.detections.length > 0 && (
                <div className="p-2.5 bg-slate-50 border border-slate-200 rounded-md text-xs space-y-1.5">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-slate-800">
                      Detected Damage Features ({report.ai_bounding_boxes.detections.length}):
                    </span>
                    <span className="text-[10px] text-slate-500">YOLOv8n-RDD2022</span>
                  </div>
                  <div className="flex flex-wrap gap-1.5 pt-0.5">
                    {report.ai_bounding_boxes.detections.map((d: any, i: number) => (
                      <span
                        key={i}
                        className="inline-flex items-center gap-1 text-[11px] font-medium bg-white text-slate-800 px-2 py-0.5 rounded border border-slate-200 shadow-xs"
                      >
                        <span className={`w-1.5 h-1.5 rounded-full ${d.damage_type === 'pothole' || d.class_code === 'D40' ? 'bg-red-500' : 'bg-amber-500'}`}></span>
                        {d.class_code ? `${d.class_code} · ` : ''}{d.damage_type} ({Math.round(d.confidence * 100)}%)
                      </span>
                    ))}
                  </div>
                </div>
              )}

              {modelEnabled && report.severity_source !== 'manual' && !['resolved', 'rejected'].includes(report.status) && (
                <div className="pt-1 flex flex-wrap items-center gap-2">
                  <Button
                    variant="secondary"
                    size="sm"
                    loading={reassessMutation.isPending}
                    onClick={() => reassessMutation.mutate()}
                  >
                    <RefreshCw className="w-3.5 h-3.5 mr-1" />
                    Re-run AI assessment
                  </Button>
                </div>
              )}
            </div>
          </Card>

          {/* 5. Severity and priority */}
          <Card>
            <CardHeader>
              <CardTitle>Severity and priority</CardTitle>
            </CardHeader>
            <div className="grid grid-cols-2 gap-4 text-sm">
              <div>
                <p className="text-xs text-gray-500">Severity</p>
                {report.severity ? (
                  <div className="mt-0.5 flex items-center gap-1.5">
                    <SeverityBadge severity={report.severity} />
                    <span className="text-[11px] text-gray-500">
                      {report.severity_source === 'manual' ? 'manually verified' : 'AI estimate'}
                    </span>
                  </div>
                ) : (
                  <p className="mt-0.5 text-gray-700">Awaiting assessment <span className="text-[11px] text-gray-500">(needs a coordinator or the AI)</span></p>
                )}
              </div>
              <div>
                <p className="text-xs text-gray-500">Priority score (fuzzy engine)</p>
                {report.priority_score != null ? (
                  <p className="mt-0.5 font-semibold text-gray-900">
                    {report.priority_score.toFixed(0)}/100
                    {report.priority_label && <span className="ml-1.5 text-xs font-normal text-gray-500">{report.priority_label}</span>}
                  </p>
                ) : (
                  <p className="mt-0.5 text-gray-700">Not scored yet <span className="text-[11px] text-gray-500">(needs a severity)</span></p>
                )}
              </div>
            </div>
            {report.priority_assessment && (
              <div className="mt-3 space-y-2 border-t border-gray-100 pt-3">
                <p className="text-xs font-medium text-gray-500">Why this score</p>
                {report.priority_assessment.top_contributing_factors.map((f, i) => (
                  <div key={i} className="flex items-center gap-2 text-xs">
                    <div className={`w-2 h-2 rounded-full flex-shrink-0 ${
                      f.weight === 'strong' ? 'bg-red-500' : f.weight === 'medium' ? 'bg-amber-500' : 'bg-green-500'
                    }`} />
                    <span className="text-gray-700">{f.factor}</span>
                  </div>
                ))}
              </div>
            )}
          </Card>

          {id && <ReportCopilotPanel reportId={id} />}

          {/* Status history */}
          <Card>
            <CardHeader><CardTitle>Status history and audit trail</CardTitle></CardHeader>
            <div className="space-y-3">
              {report.status_history.map((h, i) => (
                <div key={i} className="flex gap-3 items-start text-xs">
                  <div className="w-2 h-2 rounded-full bg-accent mt-1.5 flex-shrink-0" />
                  <div>
                    <StatusBadge status={h.to_status} />
                    <span className="ml-2 text-gray-500">{formatDateTime(h.changed_at)}</span>
                    {h.changed_by_email && <span className="ml-2 text-gray-500">· {h.changed_by_email}</span>}
                    {h.reason && <p className="text-gray-600 mt-0.5">{h.reason}</p>}
                    {h.notes && <p className="text-gray-500 mt-0.5">{h.notes}</p>}
                  </div>
                </div>
              ))}
            </div>
          </Card>

          {/* Audit trail */}
          {auditEvents && auditEvents.length > 0 && (
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-1.5">
                  <ShieldCheck className="w-4 h-4 text-accent" />
                  Audit Trail
                </CardTitle>
              </CardHeader>
              <div className="space-y-2.5">
                {auditEvents.map((ev) => (
                  <div key={ev.id} className="p-2.5 bg-gray-50 rounded-md border border-gray-100 text-xs space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-gray-800 uppercase tracking-wider text-[10px] bg-white px-1.5 py-0.5 rounded border border-gray-200">
                        {ev.action.replace(/_/g, ' ')}
                      </span>
                      <span className="text-[11px] text-gray-500">{formatDateTime(ev.created_at)}</span>
                    </div>
                    {ev.actor_email && (
                      <p className="text-gray-500 text-[11px]">Actor: {ev.actor_email}</p>
                    )}
                    {ev.details && Object.keys(ev.details).length > 0 && (
                      <div
                        tabIndex={0}
                        role="region"
                        aria-label="Event details"
                        className="text-[11px] text-gray-600 font-mono bg-white p-1.5 rounded border border-gray-100 mt-1 overflow-x-auto"
                      >
                        {JSON.stringify(ev.details)}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </Card>
          )}
        </div>

        {/* Right: actions */}
        <div className="space-y-4">
          {/* Status action */}
          {nextStatuses.length > 0 && (
            <Card>
              <CardHeader><CardTitle>Update status</CardTitle></CardHeader>
              <div className="space-y-3">
                <Select
                  label="New status"
                  value={actionStatus}
                  options={[
                    { value: '', label: 'Select…' },
                    ...nextStatuses.map((s) => ({ value: s, label: STATUS_LABELS[s] ?? s })),
                  ]}
                  onChange={(e) => { setActionStatus(e.target.value); setActionError(null); setActionSuccess(null); }}
                />
                {actionStatus === 'rejected' && (
                  <Textarea
                    label="Rejection reason *"
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                    rows={2}
                    placeholder="Explain why this report is rejected"
                  />
                )}
                <Textarea
                  label="Notes (optional)"
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  rows={2}
                  placeholder="Additional notes for the record"
                />
                <Button
                  className="w-full"
                  disabled={!actionStatus || (actionStatus === 'rejected' && !reason)}
                  loading={statusMutation.isPending}
                  onClick={() => statusMutation.mutate({
                    status: actionStatus,
                    reason,
                    notes,
                  })}
                >
                  Apply
                </Button>
              </div>
            </Card>
          )}

          {/* Assign or reassign team */}
          {(report.status === 'verified' || report.status === 'assigned') && teams && (
            <Card>
              <CardHeader>
                <CardTitle>{report.status === 'assigned' ? 'Reassign repair team' : 'Assign repair team'}</CardTitle>
              </CardHeader>
              <div className="space-y-3">
                <Select
                  label="Team"
                  value={teamId}
                  options={[
                    { value: '', label: 'Select team…' },
                    ...teams.map((t) => ({ value: t.id, label: t.name })),
                  ]}
                  onChange={(e) => setTeamId(e.target.value)}
                />
                <div className="space-y-1">
                  <label className="block text-xs font-medium text-gray-700">Target date (optional)</label>
                  <input
                    type="date"
                    value={targetDate}
                    onChange={(e) => setTargetDate(e.target.value)}
                    className="w-full px-3 py-2 text-sm border border-gray-200 rounded-md
                      focus:outline-none focus:ring-2 focus:ring-accent"
                  />
                </div>
                <Button
                  className="w-full"
                  disabled={!teamId}
                  loading={assignMutation.isPending}
                  onClick={() => assignMutation.mutate({ team_id: teamId, target_date: targetDate || undefined })}
                >
                  {report.status === 'assigned' ? 'Reassign team' : 'Assign team'}
                </Button>
              </div>
            </Card>
          )}

          {/* Current assignment */}
          {report.assignment && (
            <Card>
              <CardHeader><CardTitle>Repair assignment and progress</CardTitle></CardHeader>
              <div className="text-sm space-y-2">
                <div>
                  <p className="text-xs text-gray-500">Team</p>
                  <p className="font-medium text-gray-900">{report.assignment.team_name ?? report.assignment.team_id}</p>
                </div>
                {report.assignment.target_date && (
                  <div>
                    <p className="text-xs text-gray-500">Target date</p>
                    <p className="text-gray-900">{formatDateTime(report.assignment.target_date)}</p>
                  </div>
                )}
                {report.assignment.notes && (
                  <div>
                    <p className="text-xs text-gray-500">Notes</p>
                    <p className="text-gray-700">{report.assignment.notes}</p>
                  </div>
                )}
              </div>
            </Card>
          )}

          {/* Completion evidence upload (in-progress/assigned) */}
          {(report.status === 'in_progress' || report.status === 'assigned') && (
            <Card>
              <CardHeader>
                <CardTitle>Completion evidence</CardTitle>
              </CardHeader>
              <div className="space-y-3">
                <p className="text-xs text-gray-500">
                  Upload evidence that work is complete. This moves the report to Pending Verification.
                </p>
                <Textarea
                  label="Completion notes"
                  value={completionNotes}
                  onChange={(e) => setCompletionNotes(e.target.value)}
                  rows={2}
                  placeholder="Describe what was done"
                />
                <div>
                  <label className="block text-xs font-medium text-gray-700 mb-1">
                    After-repair photo (required)
                  </label>
                  <input
                    ref={completionFileRef}
                    type="file"
                    accept="image/*"
                    className="hidden"
                    onChange={(e) => setCompletionPhoto(e.target.files?.[0] ?? null)}
                  />
                  <button
                    onClick={() => completionFileRef.current?.click()}
                    className="flex items-center gap-2 px-3 py-2 text-xs border border-dashed border-gray-300
                      rounded-md text-gray-500 hover:border-accent hover:text-accent transition-colors w-full"
                  >
                    <Upload className="w-3.5 h-3.5" />
                    {completionPhoto ? completionPhoto.name : 'Choose photo…'}
                  </button>
                </div>
                <Button
                  className="w-full"
                  disabled={!completionPhoto}
                  loading={completionMutation.isPending}
                  onClick={() => completionMutation.mutate({ notes: completionNotes, photo: completionPhoto })}
                >
                  Submit completion
                </Button>
              </div>
            </Card>
          )}

          {/* Duplicate candidate review */}
          <Card>
            <CardHeader>
              <CardTitle>Duplicate check</CardTitle>
              <button
                onClick={() => setShowDuplicates((v) => !v)}
                className="text-xs text-accent hover:underline"
              >
                {showDuplicates ? 'Hide' : 'Check duplicates'}
              </button>
            </CardHeader>
            {showDuplicates && (
              <div className="mt-2">
                {dupesFetching ? (
                  <p className="text-xs text-gray-500">Searching…</p>
                ) : !duplicates?.length ? (
                  <p className="text-xs text-gray-500">No likely duplicates found nearby.</p>
                ) : (
                  <ul className="space-y-2">
                    {duplicates.map((d) => (
                      <li key={d.id} className="p-2.5 bg-gray-50 border border-gray-200 rounded-md text-xs space-y-1.5">
                        <div className="flex items-center justify-between">
                          <span className="font-mono font-semibold text-gray-900">{d.public_ref}</span>
                          <span className="font-mono font-medium text-accent">{Math.round(d.similarity_score * 100)}% match</span>
                        </div>
                        {d.distinction_category && (
                          <div className="flex items-center gap-1.5 flex-wrap">
                            <span className="px-1.5 py-0.5 rounded text-[10px] font-medium bg-blue-50 text-blue-700 border border-blue-200">
                              {d.distinction_category.replace(/_/g, ' ')}
                            </span>
                            {d.recommendation && (
                              <span className={`px-1.5 py-0.5 rounded text-[10px] font-medium ${
                                d.recommendation === 'keep_separate'
                                  ? 'bg-amber-50 text-amber-700 border border-amber-200'
                                  : d.recommendation === 'auto_link'
                                  ? 'bg-green-50 text-green-700 border border-green-200'
                                  : 'bg-gray-100 text-gray-700'
                              }`}>
                                {d.recommendation.replace(/_/g, ' ')}
                              </span>
                            )}
                          </div>
                        )}
                        <div className="text-gray-500 space-x-3 text-[11px]">
                          {d.distance_meters !== null && <span>{Math.round(d.distance_meters)}m away</span>}
                          <span>{d.time_diff_days.toFixed(0)}d apart</span>
                          {d.same_damage_type && <span className="text-gray-700">Same damage type</span>}
                        </div>
                        {d.reasoning && (
                          <p className="text-[11px] text-gray-600 italic">
                            {d.reasoning}
                          </p>
                        )}
                        <Button
                          size="sm"
                          variant="ghost"
                          loading={linkDupeMutation.isPending}
                          onClick={() => linkDupeMutation.mutate(d.id)}
                          className="!text-xs !py-0.5 mt-1 border border-gray-200"
                        >
                          <Link2 className="w-3 h-3 mr-1" />
                          Mark as duplicate
                        </Button>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </Card>

          {isAdmin && (
            <Card className="border-red-200">
              <CardHeader>
                <CardTitle className="text-red-700 flex items-center gap-1.5 text-sm">
                  <Trash2 className="w-4 h-4" />
                  Admin: Delete report
                </CardTitle>
              </CardHeader>
              {!showDeleteConfirm ? (
                <div className="space-y-2">
                  <p className="text-xs text-gray-600">
                    Permanently removes this report, related assignments, notifications, and stored photos.
                    The audit log keeps only the reference code, file count, and optional reason.
                  </p>
                  <Button
                    size="sm"
                    variant="secondary"
                    className="!text-red-700 !border-red-300 hover:!bg-red-50"
                    onClick={() => setShowDeleteConfirm(true)}
                  >
                    <Trash2 className="w-3.5 h-3.5 mr-1" />
                    Delete report permanently
                  </Button>
                </div>
              ) : (
                <div className="space-y-3">
                  <Alert
                    type="error"
                    message={`Confirm permanent deletion of ${report.public_ref}. This cannot be undone.`}
                  />
                  <Textarea
                    label="Reason (optional, stored without PII)"
                    rows={2}
                    value={deleteReason}
                    onChange={(e) => setDeleteReason(e.target.value)}
                    placeholder="e.g. Privacy deletion request"
                  />
                  <div className="flex gap-2">
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => { setShowDeleteConfirm(false); setDeleteReason(''); }}
                    >
                      Cancel
                    </Button>
                    <Button
                      size="sm"
                      loading={deleteMutation.isPending}
                      className="!bg-red-700 hover:!bg-red-800 !text-white"
                      onClick={() => deleteMutation.mutate()}
                    >
                      Confirm permanent delete
                    </Button>
                  </div>
                </div>
              )}
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}
