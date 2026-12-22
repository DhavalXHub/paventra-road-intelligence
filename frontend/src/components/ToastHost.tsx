import { X } from 'lucide-react';
import { useNotifications } from '../features/notifications/notificationsCore';
import { NotificationIcon } from './NotificationBell';

/** Pop-ups for notifications that arrive while the page is open. Announced politely to screen readers. */
export function ToastHost() {
  const { toasts, dismissToast, open } = useNotifications();
  return (
    <div
      role="region"
      aria-label="New notifications"
      aria-live="polite"
      className="fixed bottom-4 right-4 z-[60] flex w-[22rem] max-w-[calc(100vw-2rem)] flex-col gap-2 pointer-events-none"
    >
      {toasts.map((n) => (
        <div
          key={n.id}
          className="pointer-events-auto flex items-start gap-3 rounded-xl border border-gray-200 bg-white p-3 shadow-lg"
        >
          <span className="mt-0.5 flex-shrink-0"><NotificationIcon type={n.notification_type} className="w-5 h-5" /></span>
          <button type="button" onClick={() => open(n)} className="min-w-0 flex-1 text-left focus:outline-none focus-visible:underline">
            <span className="block text-sm font-semibold text-gray-900">{n.title}</span>
            {n.body && <span className="block text-xs text-gray-700 mt-0.5 line-clamp-3">{n.body}</span>}
          </button>
          <button
            type="button"
            onClick={() => dismissToast(n.id)}
            aria-label={`Dismiss: ${n.title}`}
            className="flex-shrink-0 rounded p-1 text-gray-500 hover:bg-gray-100 hover:text-gray-800"
          >
            <X className="w-4 h-4" aria-hidden="true" />
          </button>
        </div>
      ))}
    </div>
  );
}
