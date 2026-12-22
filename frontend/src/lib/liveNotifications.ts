/** Pure helpers for the live notification stream (kept free of React and the browser so they can be unit-tested). */

export interface AppNotification {
  id: string;
  title: string;
  body: string;
  notification_type: string;
  is_read: boolean;
  report_id: string | null;
  action_url: string | null;
  created_at: string;
  read_at?: string | null;
}

/** How many notifications the browser keeps in memory. The server keeps all of them. */
export const MAX_KEPT = 100;

/**
 * Split a chunk of a text/event-stream into complete events. Whatever is left over (an event that has not fully
 * arrived yet) is returned as `rest` and must be put in front of the next chunk. Comment lines such as the
 * ": heartbeat" keep-alive are skipped.
 */
export function parseSseChunk(buffer: string): { events: string[]; rest: string } {
  const normalised = buffer.replace(/\r\n/g, '\n');
  const parts = normalised.split('\n\n');
  const rest = parts.pop() ?? '';
  const events: string[] = [];
  for (const part of parts) {
    const data = part
      .split('\n')
      .filter((line) => line.startsWith('data:'))
      .map((line) => line.slice(5).replace(/^ /, ''))
      .join('\n');
    if (data) events.push(data);
  }
  return { events, rest };
}

/** Turn one stream payload (or one row from the list endpoint) into the shape the app uses. Unknown input is dropped. */
export function normalizeNotification(raw: unknown): AppNotification | null {
  if (!raw || typeof raw !== 'object') return null;
  const r = raw as Record<string, unknown>;
  if (typeof r.id !== 'string' || typeof r.title !== 'string') return null;
  const type = (r.notification_type ?? r.type) as unknown;
  return {
    id: r.id,
    title: r.title,
    body: typeof r.body === 'string' ? r.body : '',
    notification_type: typeof type === 'string' ? type : 'info',
    is_read: r.is_read === true,
    report_id: typeof r.report_id === 'string' ? r.report_id : null,
    action_url: typeof r.action_url === 'string' ? r.action_url : null,
    created_at: typeof r.created_at === 'string' ? r.created_at : new Date().toISOString(),
    read_at: typeof r.read_at === 'string' ? r.read_at : null,
  };
}

/** Put a notification at the top of the list. Receiving the same id twice (stream plus refetch) keeps one copy. */
export function mergeNotification(list: AppNotification[], incoming: AppNotification): AppNotification[] {
  const existing = list.find((n) => n.id === incoming.id);
  const rest = list.filter((n) => n.id !== incoming.id);
  // a copy the user already read must not turn unread again because a late event arrived
  const merged = existing?.is_read ? { ...incoming, is_read: true } : incoming;
  return [merged, ...rest].slice(0, MAX_KEPT);
}

export function countUnread(list: AppNotification[] | undefined): number {
  return list ? list.reduce((n, item) => n + (item.is_read ? 0 : 1), 0) : 0;
}

/** Seconds-scale wait before reconnecting: 2s, 4s, 8s ... capped at 30s, with a little jitter. */
export function backoffDelay(attempt: number, random: () => number = Math.random): number {
  const base = Math.min(30000, 1000 * 2 ** Math.max(1, attempt));
  return Math.round(base * (0.8 + random() * 0.4));
}

/** Which cached lists a notification makes stale, so open pages refresh without a manual reload. */
export function queryKeysToRefresh(type: string): string[] {
  switch (type) {
    case 'assignment':
    case 'assignment_withdrawn':
    case 'repair_verified':
    case 'completion_rejected':
      return ['team-jobs'];
    case 'new_report':
    case 'work_started':
    case 'completion_submitted':
      return ['reports', 'report', 'analytics-summary', 'analytics-trends', 'map-markers'];
    case 'status_change':
    case 'report_submitted':
      return ['my-reports', 'reports', 'report', 'track'];
    default:
      return [];
  }
}

/** Tone for the toast and list icon. */
export function notificationTone(type: string): 'action' | 'good' | 'warn' | 'info' {
  if (type === 'assignment' || type === 'new_report' || type === 'completion_submitted') return 'action';
  if (type === 'repair_verified') return 'good';
  if (type === 'completion_rejected' || type === 'assignment_withdrawn') return 'warn';
  return 'info';
}
