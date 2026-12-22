/** Sorting, filtering and counting for the repair team's work orders (pure, so it is unit-tested). */

export interface RepairJob {
  assignment_id: string;
  report_id: string;
  public_ref: string;
  status: string;
  damage_type: string;
  severity: string | null;
  latitude: number | null;
  longitude: number | null;
  address_hint: string | null;
  description: string | null;
  team_id: string;
  team_name: string | null;
  target_date: string | null;
  assignment_notes: string | null;
  completion_notes: string | null;
  assigned_at: string;
  priority_score?: number | null;
  priority_label?: string | null;
  reported_at?: string | null;
  resolved_at?: string | null;
  sent_back_reason?: string | null;
  sent_back_at?: string | null;
  media_assets: Array<{
    id: string;
    file_name: string;
    file_path?: string;
    url?: string;
    asset_type: string;
    uploaded_at: string;
  }>;
}

export type JobGroup = 'todo' | 'active' | 'review' | 'done';
export type JobTab = 'open' | 'review' | 'done' | 'all';
export type JobSort = 'newest' | 'priority' | 'due' | 'severity';

export const SORT_LABELS: Record<JobSort, string> = {
  newest: 'Newest assigned',
  priority: 'Highest priority',
  due: 'Target date',
  severity: 'Severity',
};

export function groupOf(status: string): JobGroup {
  if (status === 'assigned') return 'todo';
  if (status === 'in_progress') return 'active';
  if (status === 'pending_verification') return 'review';
  return 'done';
}

export function tabOf(job: RepairJob): Exclude<JobTab, 'all'> {
  const g = groupOf(job.status);
  return g === 'todo' || g === 'active' ? 'open' : g;
}

export function isOverdue(job: RepairJob, now: number = Date.now()): boolean {
  if (!job.target_date) return false;
  const g = groupOf(job.status);
  if (g !== 'todo' && g !== 'active') return false;
  return new Date(job.target_date).getTime() < now;
}

export interface JobSummary { todo: number; active: number; review: number; done: number; overdue: number; total: number }

export function summarize(jobs: RepairJob[], now: number = Date.now()): JobSummary {
  const out: JobSummary = { todo: 0, active: 0, review: 0, done: 0, overdue: 0, total: jobs.length };
  for (const j of jobs) {
    out[groupOf(j.status)] += 1;
    if (isOverdue(j, now)) out.overdue += 1;
  }
  return out;
}

export function filterJobs(jobs: RepairJob[], tab: JobTab, query: string): RepairJob[] {
  const q = query.trim().toLowerCase();
  return jobs.filter((j) => {
    if (tab !== 'all' && tabOf(j) !== tab) return false;
    if (!q) return true;
    return [j.public_ref, j.address_hint, j.damage_type.replace(/_/g, ' '), j.description, j.assignment_notes]
      .some((field) => (field ?? '').toLowerCase().includes(q));
  });
}

const SEVERITY_RANK: Record<string, number> = { critical: 4, high: 3, moderate: 2, low: 1 };

function byNewest(a: RepairJob, b: RepairJob): number {
  return new Date(b.assigned_at).getTime() - new Date(a.assigned_at).getTime();
}

/** Returns a new array; the input is never changed. Ties always fall back to newest first. */
export function sortJobs(jobs: RepairJob[], sort: JobSort): RepairJob[] {
  const copy = [...jobs];
  const compare: Record<JobSort, (a: RepairJob, b: RepairJob) => number> = {
    newest: byNewest,
    priority: (a, b) => (b.priority_score ?? -1) - (a.priority_score ?? -1) || byNewest(a, b),
    due: (a, b) => {
      const ad = a.target_date ? new Date(a.target_date).getTime() : Infinity;
      const bd = b.target_date ? new Date(b.target_date).getTime() : Infinity;
      return ad === bd ? byNewest(a, b) : ad - bd;
    },
    severity: (a, b) => (SEVERITY_RANK[b.severity ?? ''] ?? 0) - (SEVERITY_RANK[a.severity ?? ''] ?? 0) || byNewest(a, b),
  };
  return copy.sort(compare[sort]);
}

/** A job is "new" when the coordinator assigned it after the crew last had this page open. */
export function isNewSince(job: RepairJob, lastSeenIso: string | null): boolean {
  if (!lastSeenIso) return false;
  return new Date(job.assigned_at).getTime() > new Date(lastSeenIso).getTime();
}

export function directionsUrl(job: RepairJob): string | null {
  if (job.latitude == null || job.longitude == null) return null;
  return `https://www.google.com/maps/dir/?api=1&destination=${job.latitude},${job.longitude}`;
}
