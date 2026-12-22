import { createContext, useContext } from 'react';
import type { AppNotification } from '../../lib/liveNotifications';

export type StreamStatus = 'off' | 'connecting' | 'live' | 'reconnecting';

export interface NotificationsValue {
  notifications: AppNotification[];
  unread: number;
  status: StreamStatus;
  toasts: AppNotification[];
  dismissToast: (id: string) => void;
  markRead: (id: string) => void;
  markAllRead: () => void;
  open: (n: AppNotification) => void;
  desktopAlerts: 'unsupported' | 'default' | 'granted' | 'denied';
  enableDesktopAlerts: () => void;
}

export const NotificationsCtx = createContext<NotificationsValue | null>(null);

export function useNotifications(): NotificationsValue {
  const v = useContext(NotificationsCtx);
  if (!v) throw new Error('useNotifications must be used inside NotificationsProvider');
  return v;
}
