import clsx from 'clsx';
import { createContext, lazy, Suspense, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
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
  // Keep WebGL off the first-load critical path: mount the persistent canvas on the first user
  // interaction, or at once when a scene needs it (page stack, carousel, active run). The static
  // mesh covers first paint; the canvas fades in over it and then stays for the session.
  const needed = state.mode !== 'none' || (state.energy ?? 0) > 0;
  const [armed, setArmed] = useState(false);
  useEffect(() => {
    if (!enabled || armed) return;
    if (needed) return setArmed(true);
    const arm = () => setArmed(true);
    const evs = ['pointermove', 'pointerdown', 'keydown', 'wheel', 'touchstart'] as const;
    evs.forEach((e) => window.addEventListener(e, arm, { once: true, passive: true }));
    return () => evs.forEach((e) => window.removeEventListener(e, arm));
  }, [enabled, armed, needed]);
  return (
    <Context.Provider value={value}>
      <div className={clsx('mesh grain', enabled && 'drift')} aria-hidden />
      {enabled && armed && (
        <Suspense fallback={null}>
          <div className="animate-[fadein_.8s_cubic-bezier(.2,.8,.2,1)_both]">
            <Space depth={depth} {...state} />
          </div>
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
