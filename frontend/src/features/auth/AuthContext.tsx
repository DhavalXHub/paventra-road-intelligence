import React, { createContext, useContext, useState, useCallback, useEffect } from 'react';
import type { ReactNode } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import type { User, AuthTokens } from '../../types';
import api from '../../lib/api';
import { SESSION_EXPIRED_EVENT } from '../../lib/session';

interface AuthState {
  user: User | null;
  token: string | null;
  role: string | null;
  isInitializing: boolean;
}

interface AuthContextType extends AuthState {
  login: (email: string, password: string) => Promise<User>;
  loginWithGoogle: (payload: string | { credential: string; link_existing?: boolean; password_for_linking?: string }) => Promise<User>;
  logout: () => void;
  isAuthenticated: boolean;
  /** True after a previously valid session was rejected by the API (cleared again on the next sign-in). */
  sessionExpired: boolean;
  isCoordinator: boolean;
  isRepairTeam: boolean;
  isAdmin: boolean;
}

const AuthContext = createContext<AuthContextType | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [sessionExpired, setSessionExpired] = useState(false);

  const [state, setState] = useState<AuthState>(() => {
    const token = localStorage.getItem('access_token');
    const role = localStorage.getItem('user_role');
    return {
      token,
      role,
      user: null,
      isInitializing: !!token,
    };
  });

  const login = useCallback(async (email: string, password: string): Promise<User> => {
    const res = await api.post<AuthTokens>('/auth/login', { email, password });
    const { access_token, refresh_token, role } = res.data;
    localStorage.setItem('access_token', access_token);
    localStorage.setItem('refresh_token', refresh_token);
    localStorage.setItem('user_role', role);

    const meRes = await api.get<User>('/auth/me', {
      headers: { Authorization: `Bearer ${access_token}` },
    });
    setSessionExpired(false);
    setState({ token: access_token, role, user: meRes.data, isInitializing: false });
    return meRes.data;
  }, []);

  const loginWithGoogle = useCallback(
    async (payload: string | { credential: string; link_existing?: boolean; password_for_linking?: string }): Promise<User> => {
      const body = typeof payload === 'string' ? { credential: payload } : payload;
      const res = await api.post<AuthTokens>('/auth/google', body);
      const { access_token, refresh_token, role } = res.data;
      localStorage.setItem('access_token', access_token);
      localStorage.setItem('refresh_token', refresh_token);
      localStorage.setItem('user_role', role);

      const meRes = await api.get<User>('/auth/me', {
        headers: { Authorization: `Bearer ${access_token}` },
      });
      setSessionExpired(false);
      setState({ token: access_token, role, user: meRes.data, isInitializing: false });
      return meRes.data;
    },
    []
  );

  const logout = useCallback(() => {
    localStorage.removeItem('access_token');
    localStorage.removeItem('refresh_token');
    localStorage.removeItem('user_role');
    // Session isolation: purge cached queries so no previous user data persists in memory
    queryClient.clear();
    setSessionExpired(false);
    setState({ token: null, role: null, user: null, isInitializing: false });
  }, [queryClient]);

  // The API client reports a rejected session (HTTP 401 on an authenticated request). Leave the signed-in
  // state so the route guards send the user to the sign-in page.
  useEffect(() => {
    const onExpired = () => {
      queryClient.clear();
      setSessionExpired(true);
      setState({ token: null, role: null, user: null, isInitializing: false });
    };
    window.addEventListener(SESSION_EXPIRED_EVENT, onExpired);
    return () => window.removeEventListener(SESSION_EXPIRED_EVENT, onExpired);
  }, [queryClient]);

  useEffect(() => {
    const token = localStorage.getItem('access_token');
    if (!token) {
      setState((prev) => ({ ...prev, isInitializing: false }));
      return;
    }
    api.get<User>('/auth/me')
      .then((res) => {
        setState({
          user: res.data,
          role: res.data.role,
          token,
          isInitializing: false,
        });
        localStorage.setItem('user_role', res.data.role);
      })
      .catch(() => {
        localStorage.removeItem('access_token');
        localStorage.removeItem('refresh_token');
        localStorage.removeItem('user_role');
        queryClient.clear();
        setState({ token: null, role: null, user: null, isInitializing: false });
      });
  }, [queryClient]);

  const roleLower = (state.role || '').toLowerCase();
  const isCoordinator = roleLower === 'coordinator' || roleLower === 'admin';
  const isRepairTeam = roleLower === 'repair_team';
  const isAdmin = roleLower === 'admin';

  return (
    <AuthContext.Provider
      value={{
        ...state,
        login,
        loginWithGoogle,
        logout,
        isAuthenticated: !!state.token,
        sessionExpired,
        isCoordinator,
        isRepairTeam,
        isAdmin,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
