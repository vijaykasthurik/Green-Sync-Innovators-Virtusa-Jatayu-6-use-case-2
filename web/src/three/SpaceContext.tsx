import clsx from 'clsx';
import { createContext, lazy, Suspense, useCallback, useContext, useMemo, useState, type ReactNode } from 'react';
import { canUse3D } from '@/lib/env';
import type { SpaceProps } from './Space';

const Space = lazy(() => import('./Space'));

type SpaceState = Omit<SpaceProps, 'depth'>;
interface Ctx {
  enabled: boolean;
  set: (patch: Partial<SpaceState>) => void;
  reset: () => void;
  state: SpaceState;
}

const Context = createContext<Ctx | null>(null);
const INITIAL: SpaceState = { energy: 0, mode: 'none', pages: [], lit: {}, pulse: 0 };

/** Persistent background: three.js space when allowed, otherwise the static gradient mesh. */
export function SpaceProvider({ depth, children }: { depth: number; children: ReactNode }) {
  const [enabled] = useState(canUse3D);
  const [state, setState] = useState<SpaceState>(INITIAL);
  const set = useCallback((patch: Partial<SpaceState>) => setState((s) => ({ ...s, ...patch })), []);
  const reset = useCallback(() => setState((s) => ({ ...INITIAL, pulse: s.pulse })), []);
  const value = useMemo(() => ({ enabled, set, reset, state }), [enabled, set, reset, state]);
  return (
    <Context.Provider value={value}>
      <div className={clsx('mesh grain', enabled && 'drift')} aria-hidden />
      {enabled && (
        <Suspense fallback={null}>
          <Space depth={depth} {...state} />
        </Suspense>
      )}
      {children}
    </Context.Provider>
  );
}

export function useSpace(): Ctx {
  const c = useContext(Context);
  if (!c) throw new Error('useSpace outside SpaceProvider');
  return c;
}
