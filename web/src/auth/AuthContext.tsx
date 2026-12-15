import { useQuery, useQueryClient } from '@tanstack/react-query';
import { createContext, useCallback, useContext, useMemo, type ReactNode } from 'react';
import { api, isApiError } from '@/api/client';
import type { Session, SessionState, User } from '@/api/types';

interface AuthValue {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  can: (role: 'analyst' | 'approver' | 'admin') => boolean;
}

const Ctx = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const me = useQuery({
    queryKey: ['me'],
    queryFn: async () => {
      const s = await api<SessionState>('/api/auth/session');
      return s.user ? (s as Session) : null;
    },
    staleTime: 60_000,
    retry: (n, e) => !(isApiError(e) && e.status === 401) && n < 3,
  });

  const login = useCallback(
    async (email: string, password: string) => {
      const s = await api<Session>('/api/auth/login', { json: { email, password } });
      qc.clear();
      qc.setQueryData(['me'], s);
    },
    [qc],
  );
  const logout = useCallback(async () => {
    try {
      await api('/api/auth/logout', { method: 'POST' });
    } finally {
      qc.clear();
      qc.setQueryData(['me'], null);
    }
  }, [qc]);

  const user = me.data?.user ?? null;
  const value = useMemo<AuthValue>(
    () => ({
      user,
      loading: me.isLoading,
      login,
      logout,
      can: (role) => {
        if (!user) return false;
        if (user.role === 'admin') return true;
        if (role === 'approver') return user.role === 'approver';
        return true;
      },
    }),
    [user, me.isLoading, login, logout],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth(): AuthValue {
  const v = useContext(Ctx);
  if (!v) throw new Error('useAuth outside AuthProvider');
  return v;
}
