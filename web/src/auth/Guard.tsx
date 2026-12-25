import { useMemo, type ReactNode } from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { NotYourArea } from '@/scenes/NotYourArea';
import { AREAS, type AreaName } from './access';
import { useAuth } from './AuthContext';

/** Signed in, and in a role the page is for. A refused page is never rendered, so it never loads. */
export function Guard({ area, loading: wait, children }: { area?: AreaName; loading: ReactNode; children: ReactNode }) {
  const { user, loading, signedOut, can } = useAuth();
  const loc = useLocation();
  const from = loc.pathname + loc.search;
  // One object per URL. <Navigate> runs again whenever its state is a new object, and the leaving
  // scene keeps re-rendering this guard, so an inline object redirects in a loop.
  const back = useMemo(() => ({ from }), [from]);
  if (loading) return <>{wait}</>;
  if (!user) return <Navigate to="/signin" replace state={signedOut() ? null : back} />;
  if (area && !can(AREAS[area].needs)) return <NotYourArea area={area} />;
  return <>{children}</>;
}
