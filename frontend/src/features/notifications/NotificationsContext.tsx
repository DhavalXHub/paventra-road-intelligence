import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import api, { API_BASE } from '../../lib/api';
import { useAuth } from '../auth/AuthContext';
import {
  backoffDelay,
  countUnread,
  mergeNotification,
  normalizeNotification,
  parseSseChunk,
  queryKeysToRefresh,
  type AppNotification,
} from '../../lib/liveNotifications';
import { NotificationsCtx, type NotificationsValue, type StreamStatus } from './notificationsCore';

/** No bytes for this long (the server sends a heartbeat every 20 s) means the connection is dead, e.g. after sleep. */
const SILENCE_LIMIT_MS = 65_000;
const TOAST_MS = 9_000;
const MAX_TOASTS = 4;

function sleep(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    const timer = setTimeout(resolve, ms);
    signal.addEventListener('abort', () => { clearTimeout(timer); resolve(); }, { once: true });
  });
}

export function NotificationsProvider({ children }: { children: ReactNode }) {
  const { token, isAuthenticated } = useAuth();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [streamStatus, setStatus] = useState<StreamStatus>('off');
  const status: StreamStatus = token ? streamStatus : 'off';
  const [toasts, setToasts] = useState<AppNotification[]>([]);
  const [desktopAlerts, setDesktopAlerts] = useState<NotificationsValue['desktopAlerts']>(
    typeof Notification === 'undefined' ? 'unsupported' : (Notification.permission as 'default' | 'granted' | 'denied'),
  );
  const toastTimers = useRef(new Map<string, ReturnType<typeof setTimeout>>());

  const { data } = useQuery<AppNotification[]>({
    queryKey: ['notifications'],
    enabled: isAuthenticated,
    queryFn: async () => {
      const rows = (await api.get('/notifications')).data as unknown[];
      return rows.map(normalizeNotification).filter((n): n is AppNotification => n !== null);
    },
    // While the live stream is down, fall back to asking every 30 s so nothing is missed.
    refetchInterval: status === 'live' ? false : 30_000,
  });
  const notifications = useMemo(() => data ?? [], [data]);
  const unread = countUnread(notifications);

  const dismissToast = useCallback((id: string) => {
    const timer = toastTimers.current.get(id);
    if (timer) clearTimeout(timer);
    toastTimers.current.delete(id);
    setToasts((list) => list.filter((n) => n.id !== id));
  }, []);

  const showToast = useCallback((n: AppNotification) => {
    setToasts((list) => [n, ...list.filter((x) => x.id !== n.id)].slice(0, MAX_TOASTS));
    toastTimers.current.set(n.id, setTimeout(() => dismissToast(n.id), TOAST_MS));
  }, [dismissToast]);

  const handleIncoming = useCallback((n: AppNotification) => {
    qc.setQueryData<AppNotification[]>(['notifications'], (old) => mergeNotification(old ?? [], n));
    showToast(n);
    for (const key of queryKeysToRefresh(n.notification_type)) {
      void qc.invalidateQueries({ queryKey: [key] });
    }
    if (document.hidden && typeof Notification !== 'undefined' && Notification.permission === 'granted') {
      try { new Notification(n.title, { body: n.body, tag: n.id }); } catch { /* some browsers only allow this from a service worker */ }
    }
  }, [qc, showToast]);

  // The live connection. fetch() is used instead of EventSource because EventSource cannot send the sign-in header.
  useEffect(() => {
    if (!token) return;
    const life = new AbortController();
    let attempt = 0;

    async function run() {
      let firstConnection = true;
      while (!life.signal.aborted) {
        const link = new AbortController();
        const stop = () => link.abort();
        life.signal.addEventListener('abort', stop, { once: true });
        let watchdog: ReturnType<typeof setTimeout> | undefined;
        const arm = () => { clearTimeout(watchdog); watchdog = setTimeout(() => link.abort(), SILENCE_LIMIT_MS); };
        try {
          setStatus(firstConnection ? 'connecting' : 'reconnecting');
          arm();
          const res = await fetch(`${API_BASE}/notifications/stream`, {
            headers: { Authorization: `Bearer ${token}`, Accept: 'text/event-stream' },
            cache: 'no-store',
            signal: link.signal,
          });
          if (res.status === 401 || res.status === 403) { setStatus('off'); return; }
          if (!res.ok || !res.body) throw new Error(`stream answered ${res.status}`);
          attempt = 0;
          setStatus('live');
          // Anything that happened while we were not connected is picked up from the list.
          if (!firstConnection) void qc.invalidateQueries({ queryKey: ['notifications'] });
          firstConnection = false;

          const reader = res.body.getReader();
          const decoder = new TextDecoder();
          let buffer = '';
          for (;;) {
            const { value, done } = await reader.read();
            if (done) break;
            arm();
            const parsed = parseSseChunk(buffer + decoder.decode(value, { stream: true }));
            buffer = parsed.rest;
            for (const raw of parsed.events) {
              try {
                const n = normalizeNotification(JSON.parse(raw));
                if (n) handleIncoming(n);
              } catch { /* ignore a malformed frame */ }
            }
          }
        } catch {
          if (life.signal.aborted) return;
        } finally {
          clearTimeout(watchdog);
          life.signal.removeEventListener('abort', stop);
        }
        if (life.signal.aborted) return;
        attempt += 1;
        setStatus('reconnecting');
        await sleep(backoffDelay(attempt), life.signal);
      }
    }

    void run();
    // Coming back to the tab (or the network returning) is a good moment to catch up straight away.
    const refresh = () => { if (!document.hidden) void qc.invalidateQueries({ queryKey: ['notifications'] }); };
    document.addEventListener('visibilitychange', refresh);
    window.addEventListener('online', refresh);
    const timers = toastTimers.current;
    return () => {
      life.abort();
      document.removeEventListener('visibilitychange', refresh);
      window.removeEventListener('online', refresh);
      timers.forEach((t) => clearTimeout(t));
      timers.clear();
      setToasts([]);
      setStatus('off');
    };
  }, [token, qc, handleIncoming]);

  const markRead = useCallback((id: string) => {
    qc.setQueryData<AppNotification[]>(['notifications'], (old) => old?.map((n) => (n.id === id ? { ...n, is_read: true } : n)));
    api.patch(`/notifications/${id}/read`).catch(() => qc.invalidateQueries({ queryKey: ['notifications'] }));
  }, [qc]);

  const markAllRead = useCallback(() => {
    qc.setQueryData<AppNotification[]>(['notifications'], (old) => old?.map((n) => ({ ...n, is_read: true })));
    api.patch('/notifications/read-all').catch(() => qc.invalidateQueries({ queryKey: ['notifications'] }));
  }, [qc]);

  const open = useCallback((n: AppNotification) => {
    if (!n.is_read) markRead(n.id);
    dismissToast(n.id);
    if (n.action_url) navigate(n.action_url);
  }, [markRead, dismissToast, navigate]);

  const enableDesktopAlerts = useCallback(() => {
    if (typeof Notification === 'undefined') return;
    void Notification.requestPermission().then((p) => setDesktopAlerts(p as 'default' | 'granted' | 'denied'));
  }, []);

  const value = useMemo<NotificationsValue>(
    () => ({ notifications, unread, status, toasts, dismissToast, markRead, markAllRead, open, desktopAlerts, enableDesktopAlerts }),
    [notifications, unread, status, toasts, dismissToast, markRead, markAllRead, open, desktopAlerts, enableDesktopAlerts],
  );

  return <NotificationsCtx.Provider value={value}>{children}</NotificationsCtx.Provider>;
}
