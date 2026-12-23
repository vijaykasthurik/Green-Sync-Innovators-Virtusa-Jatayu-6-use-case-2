import clsx from 'clsx';
import { motion, useReducedMotion } from 'framer-motion';

export interface QuoteLiftProps {
  /** Exact verbatim sentence lifted off the circular page. */
  quote: string;
  /** Source line beneath the lifted card (circular number, page, offsets). */
  sourceRef: string;
  /** Whether the sentence is currently lifted into its traveling card state. */
  lifted: boolean;
  /** Optional label above the lifted card (e.g. "Obligation" or "Extractor"). */
  badge?: string;
  /** Dark surface variant (intro & live pipeline) vs light surface. */
  tone?: 'dark' | 'light';
  /** Travel direction offset (px) — GPU transform only. */
  offsetX?: number;
  offsetY?: number;
  className?: string;
}

/**
 * Signature VINCARA OS motion — shared by Milestone C2 (Intro step 2)
 * and Milestone C3 (Live Pipeline Extractor lifting a quote off the page).
 * Animates ONLY opacity and transform (60fps on integrated graphics).
 */
export function QuoteLift({
  quote,
  sourceRef,
  lifted,
  badge = 'Obligation',
  tone = 'dark',
  offsetX = 0,
  offsetY = -44,
  className,
}: QuoteLiftProps) {
  const reduce = useReducedMotion();
  const isDark = tone === 'dark';

  return (
    <div
      data-quote-lift="true"
      data-lifted={lifted ? 'true' : 'false'}
      className={clsx('relative isolate', className)}
    >
      {/* Underlying circular sentence slot */}
      <div
        className={clsx(
          'rounded-sm border px-3 py-2 text-xs leading-relaxed transition-opacity duration-300',
          isDark
            ? 'border-ink-500 bg-ink-800/70 text-foam'
            : 'border-foam bg-ivory-medium text-ink-3',
          lifted ? 'opacity-35' : 'opacity-100',
        )}
      >
        <span
          className={clsx(
            'mono inline rounded px-1 py-0.5',
            isDark ? 'bg-yellow/15 text-ivory-light' : 'bg-yellow/45 text-black',
          )}
        >
          “{quote}”
        </span>
      </div>

      {/* Lifted obligation card — transform + opacity only */}
      <motion.div
        aria-live="polite"
        initial={false}
        animate={
          lifted
            ? { opacity: 1, x: offsetX, y: offsetY, scale: 1 }
            : { opacity: 0, x: 0, y: 0, scale: 0.96 }
        }
        transition={{
          duration: reduce ? 0.001 : 0.52,
          ease: [0.16, 1, 0.3, 1],
        }}
        className={clsx(
          'pointer-events-none relative mt-2 rounded-card border p-3.5 shadow-3 will-change-transform',
          isDark
            ? 'border-yellow/50 bg-ink-800 text-ivory-light'
            : 'border-foam bg-white text-black',
        )}
        style={{
          boxShadow: lifted && isDark
            ? '0 0 0 1px rgba(235,219,188,.22), 0 0 16px rgba(235,219,188,.18), 0 0 48px rgba(235,219,188,.07)'
            : undefined,
        }}
      >
        <div className="mb-1.5 flex items-center justify-between gap-2">
          <span className={clsx('label !text-[10px]', isDark && '!text-yellow')}>{badge}</span>
          <span className={clsx('mono text-[10px]', isDark ? 'text-foam' : 'text-ink-3')}>verbatim</span>
        </div>
        <blockquote className="border-l-2 border-yellow pl-3">
          <p className={clsx('mono text-[13px] leading-relaxed', isDark ? 'text-ivory-light' : 'text-black')}>
            “{quote}”
          </p>
        </blockquote>
        <div className={clsx('mono mt-2 text-[11px]', isDark ? 'text-foam' : 'text-ink-3')}>
          {sourceRef}
        </div>
      </motion.div>
    </div>
  );
}
