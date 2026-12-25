import { useQuery, useQueryClient } from '@tanstack/react-query';
import { createContext, useCallback, useContext, useMemo, useRef, type ReactNode } from 'react';
import { api, isApiError } from '@/api/client';
import type { Session, SessionState, User } from '@/api/types';

interface AuthValue {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  can: (role: 'analyst' | 'approver' | 'admin') => boolean;
  /** True after an explicit sign-out: the next sign-in starts at Home, not the old page. */
  signedOut: () => boolean;
}

const Ctx = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const signedOutRef = useRef(false);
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
      signedOutRef.current = false;
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== 'me' });
      qc.setQueryData(['me'], s);
    },
    [qc],
  );
  const logout = useCallback(async () => {
    signedOutRef.current = true;
    try {
      await api('/api/auth/logout', { method: 'POST' });
    } finally {
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== 'me' });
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
      signedOut: () => signedOutRef.current,
      can: (role) => {
        if (!user) return false;
        const rank: Record<string, number> = {
          viewer: 0,
          compliance: 0,
          risk: 0,
          it: 0,
          analyst: 1,
          approver: 2,
          admin: 3,
        };
        return (rank[user.role] ?? -1) >= (rank[role] ?? 99);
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
