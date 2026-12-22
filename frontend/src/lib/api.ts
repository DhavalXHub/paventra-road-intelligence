import axios from 'axios';
import { endsSession, SESSION_EXPIRED_EVENT } from './session';

export const API_BASE = import.meta.env.VITE_API_URL
  ? `${import.meta.env.VITE_API_URL.replace(/\/+$/, '')}/api/v1`
  : '/api/v1';

const api = axios.create({
  baseURL: API_BASE,
  headers: { 'Content-Type': 'application/json' },
});

// Attach token from localStorage
api.interceptors.request.use((config) => {
  const token = localStorage.getItem('access_token');
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

// A rejected session must also reach the UI, not just storage: otherwise the signed-in shell stays on screen
// while every request fails. See lib/session.ts for the rule.
api.interceptors.response.use(
  (r) => r,
  (err) => {
    const headers = err.config?.headers;
    if (endsSession({
      status: err.response?.status,
      url: err.config?.url,
      sentToken: !!(headers?.Authorization ?? headers?.get?.('Authorization')),
    })) {
      const hadSession = !!localStorage.getItem('access_token');
      localStorage.removeItem('access_token');
      localStorage.removeItem('refresh_token');
      localStorage.removeItem('user_role');
      if (hadSession) window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
    }
    return Promise.reject(err);
  }
);

export default api;
