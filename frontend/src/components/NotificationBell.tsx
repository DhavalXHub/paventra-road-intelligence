import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { AlertCircle, Bell, BellRing, CheckCheck, CheckCircle2, Info, RotateCcw } from 'lucide-react';
import { useNotifications } from '../features/notifications/notificationsCore';
import { notificationTone, type AppNotification } from '../lib/liveNotifications';
import { formatRelative } from '../lib/constants';

export function NotificationIcon({ type, className = 'w-4 h-4' }: { type: string; className?: string }) {
  const tone = notificationTone(type);
  if (tone === 'good') return <CheckCircle2 className={`${className} text-green-700`} aria-hidden="true" />;
  if (tone === 'warn') return <RotateCcw className={`${className} text-amber-700`} aria-hidden="true" />;
  if (tone === 'action') return <AlertCircle className={`${className} text-accent`} aria-hidden="true" />;
  return <Info className={`${className} text-blue-700`} aria-hidden="true" />;
}

const STATUS_TEXT = { live: 'Live', connecting: 'Connecting', reconnecting: 'Reconnecting', off: '' } as const;

/** Bell with an unread count and a panel of recent notifications. Works for every signed-in role. */
export function NotificationBell({ viewAllHref }: { viewAllHref?: string }) {
  const { notifications, unread, status, markAllRead, open: openNotification, desktopAlerts, enableDesktopAlerts } =
    useNotifications();
  const [isOpen, setIsOpen] = useState(false);
  const wrapper = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!isOpen) return;
    const onPointer = (e: MouseEvent) => {
      if (wrapper.current && !wrapper.current.contains(e.target as Node)) setIsOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { setIsOpen(false); button.current?.focus(); }
    };
    document.addEventListener('mousedown', onPointer);
    document.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('mousedown', onPointer); document.removeEventListener('keydown', onKey); };
  }, [isOpen]);

  const recent = notifications.slice(0, 20);
  // The label must contain the text sighted users see on the badge ("9+" once there are more than nine).
  const badge = unread > 9 ? '9+' : String(unread);
  const label = unread ? `Notifications, ${badge} unread` : 'Notifications';

  function choose(n: AppNotification) {
    setIsOpen(false);
    openNotification(n);
  }

  return (
    <div ref={wrapper} className="relative">
      <button
        ref={button}
        type="button"
        onClick={() => setIsOpen((v) => !v)}
        aria-label={label}
        aria-haspopup="dialog"
        aria-expanded={isOpen}
        className="relative p-1.5 rounded-md hover:bg-gray-100 text-gray-600 transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      >
        {unread ? <BellRing className="w-5 h-5" aria-hidden="true" /> : <Bell className="w-5 h-5" aria-hidden="true" />}
        {unread > 0 && (
          <span
            aria-hidden="true"
            className="absolute -top-0.5 -right-0.5 min-w-[16px] h-4 px-1 rounded-full bg-red-700 text-white text-[10px] leading-4 text-center font-semibold"
          >
            {badge}
          </span>
        )}
      </button>

      {isOpen && (
        <div
          role="dialog"
          aria-label="Notifications"
          className="absolute right-0 mt-2 w-[22rem] max-w-[calc(100vw-1rem)] bg-white border border-gray-200 rounded-xl shadow-lg z-50 overflow-hidden"
        >
          <div className="flex items-center justify-between gap-2 px-4 py-2.5 border-b border-gray-100">
            <div className="flex items-center gap-2">
              <span className="text-sm font-semibold text-gray-900">Notifications</span>
              {STATUS_TEXT[status] && (
                <span className="inline-flex items-center gap-1 text-[11px] text-gray-600">
                  <span
                    aria-hidden="true"
                    className={`w-1.5 h-1.5 rounded-full ${status === 'live' ? 'bg-green-600' : 'bg-amber-500'}`}
                  />
                  {STATUS_TEXT[status]}
                </span>
              )}
            </div>
            {unread > 0 && (
              <button
                type="button"
                onClick={markAllRead}
                className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline"
              >
                <CheckCheck className="w-3.5 h-3.5" aria-hidden="true" />
                Mark all read
              </button>
            )}
          </div>

          {recent.length === 0 ? (
            <p className="px-4 py-8 text-center text-sm text-gray-600">You are all caught up.</p>
          ) : (
            <ul className="max-h-96 overflow-y-auto divide-y divide-gray-100">
              {recent.map((n) => (
                <li key={n.id}>
                  <button
                    type="button"
                    onClick={() => choose(n)}
                    className={`w-full text-left flex items-start gap-3 px-4 py-3 hover:bg-gray-50 focus:outline-none focus-visible:bg-gray-50 ${
                      n.is_read ? '' : 'bg-accent-light/40'
                    }`}
                  >
                    <span className="mt-0.5 flex-shrink-0"><NotificationIcon type={n.notification_type} /></span>
                    <span className="min-w-0 flex-1">
                      <span className={`block text-sm ${n.is_read ? 'text-gray-700' : 'font-semibold text-gray-900'}`}>
                        {n.title}
                      </span>
                      {n.body && <span className="block text-xs text-gray-600 mt-0.5 line-clamp-2">{n.body}</span>}
                      <span className="block text-[11px] text-gray-600 mt-1">{formatRelative(n.created_at)}</span>
                    </span>
                    {!n.is_read && <span className="sr-only">Unread</span>}
                  </button>
                </li>
              ))}
            </ul>
          )}

          <div className="flex items-center justify-between gap-2 px-4 py-2 border-t border-gray-100 bg-gray-50">
            {desktopAlerts === 'default' ? (
              <button type="button" onClick={enableDesktopAlerts} className="text-xs font-medium text-accent hover:underline">
                Turn on desktop alerts
              </button>
            ) : (
              <span className="text-xs text-gray-600">
                {desktopAlerts === 'granted' ? 'Desktop alerts on' : ''}
              </span>
            )}
            {viewAllHref && (
              <Link to={viewAllHref} onClick={() => setIsOpen(false)} className="text-xs font-medium text-accent hover:underline">
                View all
              </Link>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
