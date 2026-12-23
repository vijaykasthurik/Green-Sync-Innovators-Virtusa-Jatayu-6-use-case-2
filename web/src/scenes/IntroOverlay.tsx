import { motion, useReducedMotion } from 'framer-motion';
import { ShieldCheck } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { QuoteLift } from '@/ui/QuoteLift';

const INTRO_STORAGE_KEY = 'vincara_intro_seen_v1';

function readSeenFlag(): boolean {
  try {
    return window.localStorage.getItem(INTRO_STORAGE_KEY) === '1';
  } catch {
    return false;
  }
}

function writeSeenFlag(): void {
  try {
    window.localStorage.setItem(INTRO_STORAGE_KEY, '1');
  } catch {
    /* localStorage may throw in embedded/private contexts — never block the app */
  }
}

function shouldShowIntro(): boolean {
  try {
    const sp = new URLSearchParams(window.location.search);
    if (sp.get('intro') === '1') return true;
    if (sp.get('intro') === '0') return false;
    if (
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches
    ) {
      return false;
    }
  } catch {
    /* ignore */
  }
  return !readSeenFlag();
}

const SAMPLE_QUOTE =
  'Banks shall extend collateral-free loans up to Rs. 25 lakh to all units in the MSE sector.';
const SAMPLE_SOURCE = 'RBI/2026-27/118 · p.4 · ch 1,203–1,291';

/**
 * Six-beat intro (~7.6s) on the dark ink canvas with subtle 2% grain:
 *  0: VINCARA OS wordmark
 *  1: "Circular in. Verified rule out." settles 400ms later
 *  2: Circular page appears; quote lifts off the page (reuses QuoteLift)
 *  3: Three columns form — CIRCULAR / POLICY / LIVE RULE; right gutter reads DIFFERS
 *  4: Human authorisation lands; three columns resolve into one verified rule
 *  5: Workspace fades up underneath
 *
 * Opacity + transform only. No audio. No model/provider/library names.
 */
export function IntroOverlay() {
  const reduce = useReducedMotion();
  const [visible, setVisible] = useState<boolean>(() => shouldShowIntro());
  const [beat, setBeat] = useState<number>(() => (reduce ? 4 : 0));

  useEffect(() => {
    if (reduce) setBeat(4);
  }, [reduce]);

  const dismiss = useCallback(() => {
    writeSeenFlag();
    setVisible(false);
  }, []);

  useEffect(() => {
    if (!visible) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        dismiss();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [visible, dismiss]);

  useEffect(() => {
    if (!visible || reduce) return;
    const timers: number[] = [
      window.setTimeout(() => setBeat(1), 400),
      window.setTimeout(() => setBeat(2), 1800),
      window.setTimeout(() => setBeat(3), 3800),
      window.setTimeout(() => setBeat(4), 5800),
      window.setTimeout(() => dismiss(), 7600),
    ];
    return () => timers.forEach((t) => window.clearTimeout(t));
  }, [visible, reduce, dismiss]);

  if (!visible) return null;

  return (
    <motion.div
      role="dialog"
      aria-modal="true"
      aria-label="VINCARA OS introduction"
      data-intro-overlay="true"
      initial={{ opacity: 1 }}
      animate={{ opacity: 1 }}
      transition={{ duration: reduce ? 0.001 : 0.35, ease: [0.16, 1, 0.3, 1] }}
      className="on-dark dark-grain fixed inset-0 z-[120] flex flex-col items-center justify-center overflow-hidden bg-ink-900 px-6 text-ivory-light"
    >
      {/* Visible Skip control */}
      <div className="absolute right-6 top-6 z-20 flex items-center gap-3">
        <span className="mono hidden text-[11px] text-foam sm:inline">Esc</span>
        <button
          type="button"
          onClick={dismiss}
          className="rounded-sm border border-ink-500 bg-ink-800 px-3.5 py-1.5 text-xs font-medium text-ivory-light transition-colors hover:bg-ink-700"
        >
          {reduce ? 'Enter workspace' : 'Skip'}
        </button>
      </div>

      <div className="relative z-10 flex w-full max-w-[820px] flex-col items-center gap-8 text-center">
        {/* Beat 0 & 1: Wordmark + tagline */}
        <div className="space-y-3">
          <motion.h1
            initial={reduce ? false : { opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: reduce ? 0.001 : 0.52, ease: [0.16, 1, 0.3, 1] }}
            className="font-display text-display font-bold tracking-[0.06em] text-ivory-light"
          >
            VINCARA OS
          </motion.h1>
          <motion.p
            initial={reduce ? false : { opacity: 0, y: 8 }}
            animate={{ opacity: beat >= 1 ? 1 : 0, y: beat >= 1 ? 0 : 8 }}
            transition={{ duration: reduce ? 0.001 : 0.45, ease: [0.16, 1, 0.3, 1] }}
            className="font-sans text-lg text-foam"
          >
            Circular in. Verified rule out.
          </motion.p>
        </div>

        {/* Beat 2: Circular page + QuoteLift (shared component with C3) */}
        <motion.div
          initial={false}
          animate={{
            opacity: beat === 2 ? 1 : 0,
            y: beat === 2 ? 0 : 16,
            scale: beat === 2 ? 1 : 0.96,
          }}
          transition={{ duration: reduce ? 0.001 : 0.45, ease: [0.16, 1, 0.3, 1] }}
          className="w-full max-w-[560px] text-left"
          style={{ position: beat === 2 ? 'relative' : 'absolute', pointerEvents: 'none' }}
          aria-hidden={beat !== 2}
        >
          <div className="rounded-card border border-ink-500 bg-ink-800 p-5">
            <div className="label mb-2 !text-foam">Regulatory Circular · Page 4</div>
            <p className="mb-2 text-xs text-foam">
              2.1 With reference to revised collateral-free lending norms for Micro and Small Enterprises:
            </p>
            <QuoteLift
              quote={SAMPLE_QUOTE}
              sourceRef={SAMPLE_SOURCE}
              lifted={beat >= 2}
              badge="Extracted obligation"
              tone="dark"
              offsetY={-8}
            />
          </div>
        </motion.div>

        {/* Beat 3 & 4: Three columns (CIRCULAR / POLICY / LIVE RULE) -> Authorised into one */}
        <motion.div
          initial={false}
          animate={{
            opacity: beat >= 3 ? 1 : 0,
            y: beat >= 3 ? 0 : 16,
          }}
          transition={{ duration: reduce ? 0.001 : 0.45, ease: [0.16, 1, 0.3, 1] }}
          className="w-full max-w-[740px]"
          style={{ position: beat >= 3 ? 'relative' : 'absolute', pointerEvents: 'none' }}
          aria-hidden={beat < 3}
        >
          {beat === 3 ? (
            <div className="grid grid-cols-[1fr_auto_1fr_auto_1fr] items-stretch overflow-hidden rounded-card border border-ink-500 bg-ink-800 text-left">
              <div className="p-4">
                <div className="label !text-foam">Circular</div>
                <div className="mono mt-2 text-sm text-ivory-light">≤ ₹25 lakh</div>
              </div>
              <div className="flex items-center border-x border-ink-500 px-3 text-[11px] font-medium text-foam">
                aligned
              </div>
              <div className="p-4">
                <div className="label !text-foam">Policy</div>
                <div className="mono mt-2 text-sm text-ivory-light">≤ ₹25 lakh</div>
              </div>
              <div className="flex items-center border-x border-action-fg bg-action-bg px-4 text-[11px] font-semibold uppercase tracking-[0.1em] text-action-fg">
                Differs
              </div>
              <div className="p-4">
                <div className="label !text-foam">Live Rule</div>
                <div className="mono mt-2 text-sm text-ivory-light">≤ ₹5 lakh</div>
              </div>
            </div>
          ) : (
            <motion.div
              initial={reduce ? false : { opacity: 0, scale: 0.96 }}
              animate={{ opacity: 1, scale: 1 }}
              transition={{ duration: reduce ? 0.001 : 0.42, ease: [0.16, 1, 0.3, 1] }}
              className="mx-auto max-w-[460px] rounded-card border border-yellow bg-ink-800 p-5 text-left"
            >
              <div className="flex items-center justify-between gap-3">
                <span className="label !text-yellow">Human authorisation recorded</span>
                <ShieldCheck className="h-4 w-4 text-yellow" strokeWidth={1.75} aria-hidden />
              </div>
              <div className="mono mt-2 text-base text-ivory-light">
                RULE-MSE-COLLATERAL-01 · draft → verified → staged rollout
              </div>
              <div className="mt-2 text-xs text-foam">
                AI interprets. Code verifies. Humans authorise.
              </div>
            </motion.div>
          )}
        </motion.div>
      </div>
    </motion.div>
  );
}
