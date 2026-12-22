import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate, Link, useSearchParams } from 'react-router-dom';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import {
  AlertTriangle, Calendar, CheckCircle2, ClipboardList, Clock, ExternalLink, Flag, Home, LogOut, MapPin,
  Navigation, Play, Search, Upload, Wrench,
} from 'lucide-react';
import api from '../lib/api';
import { apiErrorMessage } from '../lib/errors';
import { useAuth } from '../features/auth/AuthContext';
import { useNotifications } from '../features/notifications/notificationsCore';
import { NotificationBell } from '../components/NotificationBell';
import { StatusBadge, SeverityBadge } from '../components/Badge';
import { Button } from '../components/Button';
import { Card } from '../components/Card';
import { Alert, EmptyState, Skeleton } from '../components/Feedback';
import { Textarea } from '../components/FormElements';
import { formatDateTime, formatDate, formatRelative } from '../lib/constants';
import { resolveAssetUrl } from '../lib/assets';
import {
  SORT_LABELS, directionsUrl, filterJobs, isNewSince, isOverdue, sortJobs, summarize, tabOf,
  type JobSort, type JobTab, type RepairJob,
} from '../lib/teamJobs';

const PAGE_SIZE = 20;

const SEVERITY_STRIPE: Record<string, string> = {
  critical: 'border-l-red-600',
  high: 'border-l-orange-500',
  moderate: 'border-l-amber-400',
  low: 'border-l-green-500',
};

function StatCard({
  label, value, hint, tone, active, onClick,
}: { label: string; value: number; hint: string; tone: string; active: boolean; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      className={`text-left rounded-xl border bg-white p-4 shadow-sm transition-colors hover:border-accent/50 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent ${
        active ? 'border-accent ring-1 ring-accent' : 'border-gray-200'
      }`}
    >
      <span className={`block text-2xl font-bold tabular-nums ${tone}`}>{value}</span>
      <span className="block text-sm font-semibold text-gray-900 mt-0.5">{label}</span>
      <span className="block text-xs text-gray-600 mt-0.5">{hint}</span>
    </button>
  );
}

export default function TeamJobsPage() {
  const { user, logout } = useAuth();
  const { status: liveStatus } = useNotifications();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [params, setParams] = useSearchParams();

  const [tab, setTab] = useState<JobTab>('open');
  const [sort, setSort] = useState<JobSort>('newest');
  const [query, setQuery] = useState('');
  const [shown, setShown] = useState(PAGE_SIZE);

  const [activeJobId, setActiveJobId] = useState<string | null>(null);
  const [completionNotes, setCompletionNotes] = useState('');
  const [completionPhoto, setCompletionPhoto] = useState<File | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [actionSuccess, setActionSuccess] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  // Jobs the coordinator assigned after this crew last had the page open are marked "New".
  const seenKey = `paventra.team.lastSeen.${user?.id ?? 'unknown'}`;
  // A first-ever visit has no saved time, so anything assigned while this page stays open still counts as new.
  const [lastSeen] = useState<string>(() => localStorage.getItem(seenKey) ?? new Date().toISOString());
  useEffect(() => {
    const save = () => localStorage.setItem(seenKey, new Date().toISOString());
    window.addEventListener('pagehide', save);
    return () => { save(); window.removeEventListener('pagehide', save); };
  }, [seenKey]);

  const { data: jobs, isLoading, isError } = useQuery<RepairJob[]>({
    queryKey: ['team-jobs'],
    queryFn: () => api.get('/teams/my-jobs').then((r) => r.data),
    refetchInterval: 60_000, // the live stream refreshes this at once; polling is only the safety net
  });

  const all = useMemo(() => jobs ?? [], [jobs]);
  const counts = useMemo(() => summarize(all), [all]);

  // Opened from a notification: show that job's tab, scroll to it and highlight it for a few seconds.
  const focusId = params.get('job');
  const focusJob = focusId ? all.find((j) => j.report_id === focusId) : undefined;
  const activeTab: JobTab = focusJob ? tabOf(focusJob) : tab;
  const focusReportId = focusJob?.report_id ?? null;
  const focusTab = focusJob ? tabOf(focusJob) : null;
  useEffect(() => {
    if (!focusReportId || !focusTab) return;
    document.getElementById(`job-${focusReportId}`)?.scrollIntoView({ block: 'center', behavior: 'smooth' });
    const t = setTimeout(() => { setTab(focusTab); setParams({}, { replace: true }); }, 5000);
    return () => clearTimeout(t);
  }, [focusReportId, focusTab, setParams]);

  const visibleJobs = useMemo(
    () => sortJobs(filterJobs(all, activeTab, focusJob ? '' : query), sort),
    [all, activeTab, query, sort, focusJob],
  );
  const pageOfJobs = visibleJobs.slice(0, shown);

  const startJobMutation = useMutation({
    mutationFn: (reportId: string) => api.patch(`/teams/jobs/${reportId}/start`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['team-jobs'] });
      setActionError(null);
      setActionSuccess('Work marked as IN PROGRESS');
    },
    onError: (err: unknown) => {
      setActionSuccess(null);
      setActionError(apiErrorMessage(err, 'Failed to update job status'));
    },
  });

  const completionMutation = useMutation({
    mutationFn: (reportId: string) => {
      const form = new FormData();
      if (completionNotes) form.append('notes', completionNotes);
      if (completionPhoto) form.append('photo', completionPhoto);
      return api.post(`/reports/${reportId}/completion`, form, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['team-jobs'] });
      setActionError(null);
      setActionSuccess('Completion evidence submitted. The report is now Pending Coordinator Verification.');
      setTab('review'); // the job has left "Open"; show it where it now lives instead of letting it vanish
      setShown(PAGE_SIZE);
      setActiveJobId(null);
      setCompletionNotes('');
      setCompletionPhoto(null);
    },
    onError: (err: unknown) => {
      setActionSuccess(null);
      setActionError(apiErrorMessage(err, 'Failed to submit repair completion'));
    },
  });

  function handleLogout() {
    logout();
    navigate('/login', { replace: true });
  }

  function chooseTab(next: JobTab) {
    setTab(next);
    setShown(PAGE_SIZE);
    if (focusId) setParams({}, { replace: true });
  }

  const tabs: Array<{ key: JobTab; label: string; count: number }> = [
    { key: 'open', label: 'Open', count: counts.todo + counts.active },
    { key: 'review', label: 'Awaiting check', count: counts.review },
    { key: 'done', label: 'Completed', count: counts.done },
    { key: 'all', label: 'All', count: counts.total },
  ];
  const teamName = all.find((j) => j.team_name)?.team_name ?? null;

  return (
    <div className="min-h-screen bg-gray-50">
      <header className="sticky top-0 z-30 bg-white border-b border-gray-200 px-4 py-3 flex items-center justify-between">
        <Link
          to="/"
          className="flex items-center gap-2 group hover:opacity-90 transition-opacity"
          title="Return to Public Homepage"
        >
          <div className="w-7 h-7 bg-accent rounded-md flex items-center justify-center">
            <Wrench className="w-4 h-4 text-white" aria-hidden="true" />
          </div>
          <div>
            <span className="font-semibold text-gray-900 text-sm">Paventra</span>
            <span className="ml-2 text-xs bg-violet-50 text-violet-700 px-2 py-0.5 rounded border border-violet-200 font-medium">
              Repair Operations Portal
            </span>
          </div>
        </Link>

        <div className="flex items-center gap-3 sm:gap-4">
          <Link
            to="/"
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-stone-600 hover:text-stone-900 hover:bg-stone-100 rounded-md border border-stone-200 transition-colors"
            title="Return to public homepage"
          >
            <Home className="w-3.5 h-3.5 text-stone-500" aria-hidden="true" />
            <span className="hidden sm:inline">Public Home</span>
          </Link>
          <NotificationBell />
          <div className="text-right hidden sm:block">
            <p className="text-xs font-semibold text-gray-900">{user?.full_name}</p>
            <p className="text-[11px] text-gray-500">{user?.email}</p>
          </div>
          <button
            onClick={handleLogout}
            className="flex items-center gap-1.5 text-xs text-gray-600 hover:text-red-700 transition-colors"
          >
            <LogOut className="w-3.5 h-3.5" aria-hidden="true" />
            Sign out
          </button>
        </div>
      </header>

      <main className="max-w-5xl mx-auto px-4 py-6 space-y-5">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h1 className="text-xl font-bold text-gray-900">Repair Work Orders</h1>
            <p className="text-sm text-gray-600 mt-1">
              {teamName ? <><strong className="font-semibold text-gray-800">{teamName}</strong> · </> : null}
              {counts.todo + counts.active === 0
                ? 'Nothing open right now.'
                : `${counts.todo + counts.active} open ${counts.todo + counts.active === 1 ? 'job' : 'jobs'}`}
              {counts.overdue > 0 && <span className="text-red-700 font-medium"> · {counts.overdue} overdue</span>}
            </p>
          </div>
          <span
            className="inline-flex items-center gap-1.5 text-xs text-gray-600"
            title={liveStatus === 'live' ? 'New work orders appear here as soon as a coordinator assigns them' : 'Checking for new work orders every 30 seconds'}
          >
            <span
              aria-hidden="true"
              className={`w-2 h-2 rounded-full ${liveStatus === 'live' ? 'bg-green-600' : 'bg-amber-500'}`}
            />
            {liveStatus === 'live' ? 'Live updates on' : 'Reconnecting…'}
          </span>
        </div>

        {actionSuccess && <Alert type="success" message={actionSuccess} />}
        {actionError && <Alert type="error" message={actionError} />}
        {isError && <Alert type="error" message="Could not load your work orders. Check your connection and try again." />}

        {!isLoading && !isError && all.length > 0 && (
          <>
            <section aria-label="Work order summary" className="grid grid-cols-2 lg:grid-cols-4 gap-3">
              <StatCard label="To start" value={counts.todo} hint="Assigned, not begun" tone="text-violet-700"
                active={false} onClick={() => chooseTab('open')} />
              <StatCard label="In progress" value={counts.active} hint="Work under way" tone="text-cyan-800"
                active={false} onClick={() => chooseTab('open')} />
              <StatCard label="Awaiting check" value={counts.review} hint="Sent to coordinator" tone="text-orange-700"
                active={activeTab === 'review'} onClick={() => chooseTab('review')} />
              <StatCard label="Completed" value={counts.done} hint="Verified and closed" tone="text-green-700"
                active={activeTab === 'done'} onClick={() => chooseTab('done')} />
            </section>

            <div className="flex flex-wrap items-center gap-3">
              <div role="group" aria-label="Filter work orders" className="inline-flex rounded-lg border border-gray-200 bg-white p-0.5">
                {tabs.map((t) => (
                  <button
                    key={t.key}
                    type="button"
                    aria-pressed={activeTab === t.key}
                    onClick={() => chooseTab(t.key)}
                    className={`px-3 py-1.5 text-xs font-medium rounded-md transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-accent ${
                      activeTab === t.key ? 'bg-accent text-white' : 'text-gray-700 hover:bg-gray-100'
                    }`}
                  >
                    {t.label} <span className="tabular-nums">({t.count})</span>
                  </button>
                ))}
              </div>

              <div className="relative flex-1 min-w-[12rem]">
                <Search className="w-4 h-4 text-gray-500 absolute left-3 top-1/2 -translate-y-1/2" aria-hidden="true" />
                <input
                  type="search"
                  aria-label="Search work orders"
                  placeholder="Search reference, place or notes"
                  value={query}
                  onChange={(e) => { setQuery(e.target.value); setShown(PAGE_SIZE); }}
                  className="w-full pl-9 pr-3 py-2 text-sm border border-gray-200 rounded-md bg-white text-gray-900 placeholder-gray-500 focus:outline-none focus:ring-2 focus:ring-accent focus:border-transparent"
                />
              </div>

              <label className="inline-flex items-center gap-2 text-xs text-gray-700">
                Sort by
                <select
                  value={sort}
                  onChange={(e) => setSort(e.target.value as JobSort)}
                  className="px-2 py-2 text-sm border border-gray-200 rounded-md bg-white text-gray-900 focus:outline-none focus:ring-2 focus:ring-accent"
                >
                  {(Object.keys(SORT_LABELS) as JobSort[]).map((k) => (
                    <option key={k} value={k}>{SORT_LABELS[k]}</option>
                  ))}
                </select>
              </label>
            </div>
          </>
        )}

        {isLoading ? (
          <div className="space-y-4">
            {[1, 2, 3].map((i) => (
              <Skeleton key={i} className="h-32 rounded-xl" />
            ))}
          </div>
        ) : !all.length ? (
          <Card>
            <EmptyState
              icon={<Wrench className="w-10 h-10 text-gray-500" />}
              title="No active repair jobs assigned"
              description="Your team currently has no open road damage repair assignments. New work orders appear here the moment a coordinator assigns them."
            />
          </Card>
        ) : !visibleJobs.length ? (
          <Card>
            <EmptyState
              icon={<ClipboardList className="w-10 h-10 text-gray-500" />}
              title={query.trim() ? 'No work orders match your search' : 'Nothing in this list'}
              description={query.trim() ? 'Try a different word, or clear the search box.' : 'Switch to another tab to see the rest of your work.'}
            />
          </Card>
        ) : (
          <div className="space-y-4">
            {pageOfJobs.map((job) => {
              const primaryPhoto = job.media_assets?.find((m) => m.asset_type === 'report_photo') ?? job.media_assets?.[0];
              const photoUrl = primaryPhoto
                ? (primaryPhoto.url || resolveAssetUrl(primaryPhoto.file_path || primaryPhoto.file_name, 'reports'))
                : null;
              const isCompleting = activeJobId === job.report_id;
              const overdue = isOverdue(job);
              const fresh = isNewSince(job, lastSeen);
              const directions = directionsUrl(job);
              const starting = startJobMutation.isPending && startJobMutation.variables === job.report_id;
              const submitting = completionMutation.isPending && completionMutation.variables === job.report_id;

              return (
                <article
                  key={job.assignment_id}
                  id={`job-${job.report_id}`}
                  aria-label={`Work order ${job.public_ref}`}
                  className={`bg-white border border-gray-200 border-l-4 ${SEVERITY_STRIPE[job.severity ?? ''] ?? 'border-l-gray-300'} rounded-xl p-5 shadow-sm space-y-4 transition-shadow ${
                    focusId === job.report_id ? 'ring-2 ring-accent shadow-md' : 'hover:border-accent/40'
                  }`}
                >
                  <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
                    <div className="space-y-1.5 min-w-0">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="font-mono font-bold text-base text-gray-900">{job.public_ref}</span>
                        {fresh && (
                          <span className="text-[11px] font-semibold uppercase tracking-wide bg-accent text-white px-2 py-0.5 rounded">
                            New
                          </span>
                        )}
                        <StatusBadge status={job.status} />
                        {job.severity && <SeverityBadge severity={job.severity} />}
                        {overdue && (
                          <span className="inline-flex items-center gap-1 text-xs font-semibold text-red-800 bg-red-50 border border-red-200 px-2 py-0.5 rounded">
                            <AlertTriangle className="w-3 h-3" aria-hidden="true" />
                            Overdue
                          </span>
                        )}
                        {job.priority_score != null && (
                          <span className="inline-flex items-center gap-1 text-xs font-medium text-gray-800 bg-gray-100 border border-gray-200 px-2 py-0.5 rounded">
                            <Flag className="w-3 h-3" aria-hidden="true" />
                            Priority {job.priority_score.toFixed(1)}{job.priority_label ? ` · ${job.priority_label}` : ''}
                          </span>
                        )}
                      </div>
                      <p className="text-sm font-medium text-gray-900 capitalize flex items-start gap-1.5">
                        <MapPin className="w-4 h-4 text-gray-500 mt-0.5 flex-shrink-0" aria-hidden="true" />
                        <span>
                          {job.damage_type.replace(/_/g, ' ')}
                          {job.address_hint && <span className="font-normal normal-case text-gray-600"> · {job.address_hint}</span>}
                        </span>
                      </p>
                    </div>

                    <div className="flex flex-col items-start sm:items-end gap-1 text-xs flex-shrink-0">
                      {job.target_date && (
                        <span className={`flex items-center gap-1 px-2 py-1 rounded border font-medium ${
                          overdue ? 'text-red-800 bg-red-50 border-red-200' : 'text-amber-800 bg-amber-50 border-amber-200'
                        }`}>
                          <Calendar className="w-3.5 h-3.5" aria-hidden="true" />
                          Target: {formatDate(job.target_date)}
                        </span>
                      )}
                      <span className="text-gray-600" title={formatDateTime(job.assigned_at)}>
                        Assigned {formatRelative(job.assigned_at)}
                      </span>
                    </div>
                  </div>

                  {job.sent_back_at && (job.status === 'in_progress' || job.status === 'assigned') && (
                    <div role="note" className="p-3 bg-amber-50 border border-amber-300 rounded-lg text-xs text-amber-900">
                      <span className="font-semibold">Sent back by the coordinator: </span>
                      {job.sent_back_reason || 'More work or better evidence is needed.'}
                    </div>
                  )}

                  <div className="grid grid-cols-1 md:grid-cols-3 gap-4 pt-2 border-t border-gray-100 text-xs">
                    {photoUrl && (
                      <div className="rounded-lg overflow-hidden border border-gray-200 bg-gray-50 h-36">
                        <img src={photoUrl} alt="Damage site" loading="lazy" className="w-full h-full object-cover" />
                      </div>
                    )}

                    <div className={`${photoUrl ? 'md:col-span-2' : 'md:col-span-3'} space-y-2`}>
                      {job.assignment_notes && (
                        <div className="p-3 bg-blue-50 border border-blue-200 rounded-lg text-blue-900">
                          <span className="font-semibold">Coordinator instructions: </span>
                          {job.assignment_notes}
                        </div>
                      )}

                      {job.description && (
                        <p className="text-gray-700">
                          <span className="font-semibold text-gray-800">Citizen description: </span>
                          {job.description}
                        </p>
                      )}

                      {job.status === 'resolved' && job.completion_notes && (
                        <p className="text-gray-700">
                          <span className="font-semibold text-gray-800">Your completion notes: </span>
                          {job.completion_notes}
                        </p>
                      )}

                      {job.latitude != null && job.longitude != null && (
                        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-gray-600 pt-1">
                          <span className="font-mono">
                            GPS: {job.latitude.toFixed(5)}, {job.longitude.toFixed(5)}
                          </span>
                          <a
                            href={`https://www.google.com/maps?q=${job.latitude},${job.longitude}`}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="text-accent inline-flex items-center gap-1 font-medium hover:underline"
                          >
                            Open in Maps
                            <ExternalLink className="w-3 h-3" aria-hidden="true" />
                          </a>
                          {directions && (
                            <a
                              href={directions}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="text-accent inline-flex items-center gap-1 font-medium hover:underline"
                            >
                              <Navigation className="w-3 h-3" aria-hidden="true" />
                              Get directions
                            </a>
                          )}
                        </div>
                      )}

                      <p className="text-[11px] text-gray-600">
                        Reported {job.reported_at ? formatDateTime(job.reported_at) : '—'} · Assigned {formatDateTime(job.assigned_at)}
                        {job.resolved_at && <> · Closed {formatDateTime(job.resolved_at)}</>}
                      </p>
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2 pt-3 border-t border-gray-100">
                    <div className="text-xs text-gray-600">
                      Current work status: <strong className="capitalize text-gray-800">{job.status.replace(/_/g, ' ')}</strong>
                    </div>

                    <div className="flex items-center gap-2">
                      {job.status === 'assigned' && (
                        <Button
                          size="sm"
                          loading={starting}
                          onClick={() => startJobMutation.mutate(job.report_id)}
                          icon={<Play className="w-3.5 h-3.5" />}
                        >
                          Start On-Site Work
                        </Button>
                      )}

                      {job.status === 'in_progress' && !isCompleting && (
                        <Button
                          size="sm"
                          onClick={() => {
                            setActiveJobId(job.report_id);
                            setActionSuccess(null);
                            setActionError(null);
                          }}
                          icon={<CheckCircle2 className="w-3.5 h-3.5" />}
                        >
                          Submit Completion Evidence
                        </Button>
                      )}

                      {job.status === 'pending_verification' && (
                        <span className="text-xs bg-orange-50 text-orange-800 border border-orange-200 px-3 py-1.5 rounded-md font-medium flex items-center gap-1.5">
                          <Clock className="w-3.5 h-3.5" aria-hidden="true" />
                          Pending Coordinator Verification
                        </span>
                      )}

                      {job.status === 'resolved' && (
                        <span className="text-xs bg-green-50 text-green-800 border border-green-200 px-3 py-1.5 rounded-md font-medium flex items-center gap-1.5">
                          <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" />
                          Verified and closed
                        </span>
                      )}
                    </div>
                  </div>

                  {isCompleting && (
                    <div className="p-4 bg-gray-50 rounded-xl border border-gray-200 space-y-3 mt-3">
                      <div className="flex items-center justify-between">
                        <span className="text-xs font-bold text-gray-900">
                          Submit Repair Completion for {job.public_ref}
                        </span>
                        <button
                          type="button"
                          onClick={() => setActiveJobId(null)}
                          className="text-xs text-gray-600 hover:text-gray-800"
                        >
                          Cancel
                        </button>
                      </div>

                      <Textarea
                        label="Work notes / Materials used"
                        value={completionNotes}
                        onChange={(e) => setCompletionNotes(e.target.value)}
                        placeholder="e.g. Cleared debris, laid hot-mix asphalt patch, compacted to grade."
                        rows={2}
                      />

                      <div>
                        <label className="block text-xs font-semibold text-gray-700 mb-1">
                          After-repair photograph (required)
                        </label>
                        <input
                          ref={fileInputRef}
                          type="file"
                          accept="image/*"
                          className="hidden"
                          onChange={(e) => setCompletionPhoto(e.target.files?.[0] ?? null)}
                        />
                        <button
                          type="button"
                          onClick={() => fileInputRef.current?.click()}
                          className="w-full flex items-center justify-center gap-2 px-3 py-2 border border-dashed border-gray-300 rounded-md bg-white hover:border-accent text-xs text-gray-700 transition-colors"
                        >
                          <Upload className="w-3.5 h-3.5" aria-hidden="true" />
                          {completionPhoto ? completionPhoto.name : 'Choose after-repair photo…'}
                        </button>
                      </div>

                      <div className="flex justify-end gap-2 pt-1">
                        <Button size="sm" variant="ghost" onClick={() => setActiveJobId(null)}>
                          Cancel
                        </Button>
                        <Button
                          size="sm"
                          disabled={!completionPhoto}
                          loading={submitting}
                          onClick={() => completionMutation.mutate(job.report_id)}
                        >
                          Confirm & Submit to Coordinator
                        </Button>
                      </div>
                    </div>
                  )}
                </article>
              );
            })}

            {visibleJobs.length > pageOfJobs.length && (
              <div className="text-center pt-1">
                <Button variant="secondary" size="sm" onClick={() => setShown((n) => n + PAGE_SIZE)}>
                  Show {Math.min(PAGE_SIZE, visibleJobs.length - pageOfJobs.length)} more ({visibleJobs.length - pageOfJobs.length} hidden)
                </Button>
              </div>
            )}
          </div>
        )}
      </main>
    </div>
  );
}
