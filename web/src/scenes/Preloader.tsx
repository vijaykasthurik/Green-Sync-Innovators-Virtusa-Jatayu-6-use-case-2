import { motion } from 'framer-motion';
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { useReducedMotionPref } from '@/lib/env';
import { PALETTE } from '@/theme/palette';

const SEEN_KEY = 'vincara_preloader_seen_v1';

/** Nothing outlives this, fade included. */
const CAP_MS = 2500;
const FADE_MS = 200;
/** How long the finished wordmark stands still when reduced motion is on. */
const STILL_MS = 800;
const STAGGER_S = 0.0125;
const SHARD_S = 0.75;
/** Slow away, fast through the middle, slow to settle (fifth power). */
const ease = (t: number) => (t < 0.5 ? 16 * t ** 5 : 1 - (2 - 2 * t) ** 5 / 2);

const { wordmark, shard, hairline, background } = PALETTE.preloader;

type Session = 'loading' | 'in' | 'out';
type Shape = { points: string; accent?: boolean };

/** Our own letterforms, cap height 100. Every shard is both a piece of the letter and a fragment. */
const LETTERS: { x: number; shapes: Shape[] }[] = [
  {
    x: 0, // V
    shapes: [
      { points: '0,0 22,0 34.4,34 16.6,46' },
      { points: '17.5,48.5 35.3,36.5 45,63.3 45,100 36,100' },
      { points: '47,63.3 51,52.2 78.2,38.3 56,100 47,100', accent: true },
      { points: '70,0 92,0 79,36 51.8,50' },
    ],
  },
  {
    x: 104, // I
    shapes: [
      { points: '0,0 20,0 20,30 0,42' },
      { points: '0,44.5 20,32.5 20,66 0,58', accent: true },
      { points: '0,60.5 20,68.5 20,100 0,100' },
    ],
  },
  {
    x: 140, // N
    shapes: [
      { points: '0,4.5 20,37.8 20,62 0,74' },
      { points: '0,76.5 20,64.5 20,100 0,100' },
      { points: '0,0 24,0 52.8,48 31.2,52' },
      { points: '32.7,54.5 54.3,50.5 84,100 60,100', accent: true },
      { points: '64,0 84,0 84,30 64,40' },
      { points: '64,42.5 84,32.5 84,95.5 64,62.2' },
    ],
  },
  {
    x: 238, // C
    shapes: [
      { points: '27,0 78,0 70,20 34.5,20' },
      { points: '25,1 32.5,21.5 20,34 20,47 0,38 0,26' },
      { points: '0,40.7 20,49.7 20,66 32.5,78.5 25,99 0,74' },
      { points: '34.5,80 70,80 78,100 27,100', accent: true },
    ],
  },
  {
    x: 318, // A
    shapes: [
      { points: '37,0 47,0 47,32.7 40.6,50 15.5,58' },
      { points: '14.6,60.5 39.7,52.5 22,100 0,100' },
      { points: '49,0 59,0 75.7,45 57.6,56 49,32.7', accent: true },
      { points: '76.6,47.5 58.5,58.5 74,100 96,100' },
      { points: '36.3,66 59.7,66 65.6,82 30.4,82' },
    ],
  },
  {
    x: 426, // R
    shapes: [
      { points: '0,0 20,0 20,44 0,54' },
      { points: '0,56.5 20,46.5 20,100 0,100' },
      { points: '22,0 58,0 78,18 78,28.5 58,28.5 58,27 50,20 22,20' },
      { points: '58,31 78,31 78,42 60,60 22,60 22,41 50,41 58,35' },
      { points: '36,62.5 58,62.5 80,100 56,100', accent: true },
    ],
  },
  {
    x: 510, // A, cut the other way
    shapes: [
      { points: '37,0 47,0 47,32.7 38.4,56 20.3,45', accent: true },
      { points: '19.4,47.5 37.5,58.5 22,100 0,100' },
      { points: '49,0 59,0 80.5,58 55.4,50 49,32.7' },
      { points: '81.4,60.5 56.3,52.5 74,100 96,100' },
      { points: '36.3,66 59.7,66 65.6,82 30.4,82' },
    ],
  },
];

/** OS: one shape each. The O runs round the outside, then back round the inside. */
const OS: { x: number; shapes: Shape[] }[] = [
  {
    x: 251,
    shapes: [
      {
        points:
          '9,0 27,0 36,9 36,27 27,36 9,36 0,27 0,9 9,0 12,8 8,12 8,24 12,28 24,28 28,24 28,12 24,8 12,8',
      },
    ],
  },
  {
    x: 321,
    shapes: [
      {
        points:
          '8,0 34,0 31,8 11,8 8,11 8,13 9,14 27,14 34,21 34,28 26,36 0,36 3,28 23,28 26,25 26,23 25,22 7,22 0,15 0,8',
      },
    ],
  },
];
const OS_Y = 134;

const SHARDS = [
  ...LETTERS.flatMap((l) => l.shapes.map((s) => ({ ...s, x: l.x, y: 0 }))),
  ...OS.flatMap((l) => l.shapes.map((s) => ({ ...s, x: l.x, y: OS_Y }))),
];
/** The last shard has landed, and the wordmark has stood long enough to read. */
const PLAYED_MS = (SHARDS.length * STAGGER_S + SHARD_S) * 1000 + 350;
const HAIRLINES = ['0,151.5 227,151.5 227,152.5 0,152.5', '379,151.5 606,151.5 606,152.5 379,152.5'];

const between = (limit: number) => (Math.random() * 2 - 1) * limit;

function wasForced(): boolean {
  return new URLSearchParams(window.location.search).get('preloader') === '1';
}

function wasSeen(): boolean {
  try {
    return window.localStorage.getItem(SEEN_KEY) === '1';
  } catch {
    return false;
  }
}

function markSeen(): void {
  try {
    window.localStorage.setItem(SEEN_KEY, '1');
  } catch {
    /* storage throws in private and embedded contexts; the app must start anyway */
  }
}

function Wordmark({ still }: { still: boolean }) {
  const [from] = useState(() =>
    SHARDS.map(() => ({ x: between(500), y: between(500), rotate: between(720), scale: 0, opacity: 0 })),
  );
  return (
    <svg viewBox="0 0 606 170" className="max-h-[60vh] w-[min(80vw,960px)] overflow-visible">
      {HAIRLINES.map((points) =>
        still ? (
          <polygon key={points} points={points} fill={hairline} />
        ) : (
          <motion.polygon
            key={points}
            points={points}
            fill={hairline}
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            transition={{ duration: SHARD_S, delay: SHARDS.length * STAGGER_S, ease }}
          />
        ),
      )}
      {SHARDS.map((s, i) => (
        <g key={i} transform={`translate(${s.x} ${s.y})`} fill={s.accent ? shard : wordmark}>
          {still ? (
            <polygon points={s.points} />
          ) : (
            <motion.polygon
              points={s.points}
              initial={from[i]}
              animate={{ x: 0, y: 0, rotate: 0, scale: 1, opacity: 1 }}
              transition={{ duration: SHARD_S, delay: i * STAGGER_S, ease }}
            />
          )}
        </g>
      ))}
    </svg>
  );
}

/**
 * VINCARA OS assembles from fragments every time the site is opened or reloaded signed out, and on
 * a browser's very first visit. Someone signed in who reloads a page goes straight back to it.
 * It leaves once the wordmark is whole and the page behind it is ready, or at the cap, and lets
 * every click and key through meanwhile. `?preloader=1` shows it again, up to the cap.
 */
export function Preloader({ ready, session, onGone }: { ready: boolean; session: Session; onGone?: () => void }) {
  const still = useReducedMotionPref();
  const [forced] = useState(wasForced);
  const [phase, setPhase] = useState<'waiting' | 'shown' | 'leaving' | 'gone'>(() =>
    forced || !wasSeen() || window.location.pathname === '/signin' ? 'shown' : 'waiting',
  );
  const on = phase === 'shown' || phase === 'leaving';
  const [played, setPlayed] = useState(false);
  const leaveNow = ready && played && !forced && !still;

  useEffect(() => {
    if (session !== 'loading') setPhase((p) => (p === 'waiting' ? (session === 'out' ? 'shown' : 'gone') : p));
  }, [session]);

  // Timers, not animation callbacks: those stop in a background tab and would leave the cover up.
  useEffect(() => {
    if (!on) return;
    markSeen();
    const t = still
      ? window.setTimeout(() => setPhase('gone'), STILL_MS)
      : window.setTimeout(() => setPhase((p) => (p === 'shown' ? 'leaving' : p)), CAP_MS - FADE_MS);
    return () => window.clearTimeout(t);
  }, [on, still]);

  useEffect(() => {
    if (!on) return;
    const t = window.setTimeout(() => setPlayed(true), PLAYED_MS);
    return () => window.clearTimeout(t);
  }, [on]);

  useEffect(() => {
    if (leaveNow) setPhase((p) => (p === 'shown' ? 'leaving' : p));
  }, [leaveNow]);

  useEffect(() => {
    if (phase !== 'leaving') return;
    const t = window.setTimeout(() => setPhase('gone'), FADE_MS);
    return () => window.clearTimeout(t);
  }, [phase]);

  useEffect(() => {
    if (phase === 'gone') onGone?.();
  }, [phase, onGone]);

  if (!on) return null;
  return (
    <div
      aria-hidden="true"
      data-preloader={phase}
      className="pointer-events-none fixed inset-0 z-[120] flex items-center justify-center overflow-hidden"
      style={{
        backgroundColor: background,
        opacity: phase === 'leaving' ? 0 : 1,
        transition: still ? undefined : `opacity ${FADE_MS}ms ease-in-out`,
      }}
    >
      <Wordmark still={still} />
    </div>
  );
}

const GateCtx = createContext<{ gone: boolean; onShown: (path: string) => void }>({ gone: true, onShown: () => {} });

/** False while the preloader still has the screen. */
export const usePreloaderGone = () => useContext(GateCtx).gone;

/**
 * The preloader and the app behind it. What it learns stays in here on purpose: re-rendering App
 * while one page is leaving for another can strand AnimatePresence on the invisible old page.
 */
export function PreloaderGate({ path, session, children }: { path: string; session: Session; children: ReactNode }) {
  const [shown, setShown] = useState<string | null>(null);
  const [gone, setGone] = useState(false);
  const [onGone] = useState(() => () => setGone(true));
  const value = useMemo(() => ({ gone, onShown: setShown }), [gone]);
  return (
    <GateCtx.Provider value={value}>
      <Preloader ready={session !== 'loading' && shown === path} session={session} onGone={onGone} />
      {children}
    </GateCtx.Provider>
  );
}

/** Sits beside a page inside its Suspense, so it mounts only once the page's own code has arrived. */
export function PageShown({ path }: { path: string }) {
  const { onShown } = useContext(GateCtx);
  useEffect(() => onShown(path), [path, onShown]);
  return null;
}
