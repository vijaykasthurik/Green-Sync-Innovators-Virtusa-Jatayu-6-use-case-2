import { useQuery, useQueryClient } from '@tanstack/react-query';
import { createContext, useCallback, useContext, useMemo, useRef, type ReactNode } from 'react';
import { api, isApiError } from '@/api/client';
import type { Session, SessionState, User } from '@/api/types';
import { roleCan, type Action } from './access';

interface AuthValue {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  /** With `returnHere`, the next sign-in comes back to this page. Otherwise it starts at Home. */
  logout: (opts?: { returnHere?: boolean }) => Promise<void>;
  /** Whether to offer an action. The API still decides. */
  can: (action: Action) => boolean;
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
  const logout = useCallback(async (opts?: { returnHere?: boolean }) => {
    signedOutRef.current = !opts?.returnHere;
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
      can: (action) => !!user && roleCan(user.role, action),
    }),
    [user, me.isLoading, login, logout],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

/** For a drawing that can stand on its own: without a signed-in person it simply offers no links. */
export function useAuthIfAny(): AuthValue | null {
  return useContext(Ctx);
}

export function useAuth(): AuthValue {
  const v = useContext(Ctx);
  if (!v) throw new Error('useAuth outside AuthProvider');
  return v;
}
