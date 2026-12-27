import * as RTooltip from '@radix-ui/react-tooltip';
import clsx from 'clsx';
import { PALETTE } from '@/theme/palette';
import { AnimatePresence, animate, motion, useMotionValue, useReducedMotion, useTransform } from 'framer-motion';
import { AlertTriangle, Check, CircleDashed, HelpCircle, Loader2, X, type LucideIcon } from 'lucide-react';
import { Link } from 'react-router-dom';
import { createContext, forwardRef, Suspense, useContext, useEffect, useLayoutEffect, useRef, useState, type ButtonHTMLAttributes, type HTMLAttributes, type ReactNode } from 'react';
import loadingGif from '@/assets/loading.gif';
import loadingStill from '@/assets/loading-still.png';
import { useReducedMotionPref } from '@/lib/env';
import { rise } from '@/lib/motion';

export const NOT_REPORTED = 'not reported by backend';

// ------------------------------------------------------------------ surfaces

export function Glass({ className, children, lift, ...rest }: HTMLAttributes<HTMLDivElement> & { lift?: boolean }) {
  return (
    <div className={clsx('glass rounded-panel', lift && 'transition-[transform,box-shadow] duration-300 ease-studio hover:-translate-y-0.5 hover:shadow-lift', className)} {...rest}>
      {children}
    </div>
  );
}

export function Solid({ className, children, ...rest }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={clsx('solid', className)} {...rest}>
      {children}
    </div>
  );
}

export function Label({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={clsx('label', className)}>{children}</div>;
}

export function Mono({ children, className, title }: { children: ReactNode; className?: string; title?: string }) {
  return (
    <span className={clsx('mono', className)} title={title}>
      {children}
    </span>
  );
}

// ------------------------------------------------------------------ tooltip

export function Tip({ content, children, side }: { content: ReactNode; children: ReactNode; side?: 'top' | 'bottom' | 'left' | 'right' }) {
  return (
    <RTooltip.Root delayDuration={200}>
      <RTooltip.Trigger asChild>{children}</RTooltip.Trigger>
      <RTooltip.Portal>
        <RTooltip.Content side={side} sideOffset={8} className="z-[80] max-w-sm rounded-chip bg-ink px-3 py-2 text-sm text-white shadow-lift">
          {content}
        </RTooltip.Content>
      </RTooltip.Portal>
    </RTooltip.Root>
  );
}

// ------------------------------------------------------------------ status chip (colour + word)

export type Status = 'ok' | 'bad' | 'warn' | 'idle' | 'info' | 'live' | 'unknown';
const CHIP_DOT: Record<Status, string> = {
  ok: 'bg-compliant-dot',
  bad: 'bg-action-dot',
  warn: 'bg-pending-dot',
  idle: 'bg-assessing-dot',
  info: 'bg-assessing-dot',
  live: 'bg-yellow border border-black',
  unknown: 'bg-assessing-dot',
};
const CHIP_ICON: Record<Status, LucideIcon> = { ok: Check, bad: X, warn: AlertTriangle, idle: CircleDashed, info: CircleDashed, live: Loader2, unknown: HelpCircle };

export function Chip({ s, children, mono, tip, dashed, className }: { s: Status; children: ReactNode; mono?: boolean; tip?: ReactNode; dashed?: boolean; className?: string }) {
  const Icon = CHIP_ICON[s];
  const el = (
    <span
      tabIndex={tip ? 0 : undefined}
      className={clsx(
        'inline-flex max-w-full items-center gap-1.5 whitespace-nowrap rounded-pill border border-foam bg-white px-2.5 py-0.5 text-xs font-medium text-black',
        dashed && 'border-dashed',
        // Unknown is a finding with a reason, not a blank: a full dark edge and its own mark.
        s === 'unknown' && 'border-black',
        mono && 'mono',
        className,
      )}
    >
      <span className={clsx('h-2 w-2 shrink-0 rounded-full', CHIP_DOT[s])} aria-hidden />
      <Icon className={clsx('h-3 w-3 shrink-0 text-ink-3', s === 'live' && 'animate-spin', s === 'unknown' && '!text-black')} strokeWidth={2} aria-hidden />
      <span className="truncate">{children}</span>
    </span>
  );
  return tip ? <Tip content={tip}>{el}</Tip> : el;
}

// ------------------------------------------------------------------ numbers

/** Number that rolls (spring) to its new value. Renders "—" for null. */
export function Roll({ value, format, className }: { value: number | null | undefined; format?: (n: number) => string; className?: string }) {
  const reduce = useReducedMotion();
  const mv = useMotionValue(value ?? 0);
  const text = useTransform(mv, (v) => (format ? format(v) : Math.round(v).toLocaleString('en-IN')));
  // Numbers roll when they change; the first value is shown as-is (no work on initial load).
  const seen = useRef(false);
  useEffect(() => {
    if (value === null || value === undefined) return;
    if (reduce || !seen.current) {
      seen.current = true;
      mv.set(value);
      return;
    }
    const c = animate(mv, value, { type: 'spring', stiffness: 120, damping: 22 });
    return () => c.stop();
  }, [value, mv, reduce]);
  if (value === null || value === undefined) return <span className={className}>—</span>;
  return <motion.span className={className}>{text}</motion.span>;
}

export const pct = (n: number) => `${(n * 100).toFixed(1)}%`;

// ------------------------------------------------------------------ metric tile

export function Metric({
  label,
  value,
  sub,
  format,
  mono = true,
  onClick,
  tip,
  big,
  accent,
}: {
  label: string;
  value: number | null | undefined;
  sub?: ReactNode;
  format?: (n: number) => string;
  mono?: boolean;
  onClick?: () => void;
  tip?: ReactNode;
  big?: boolean;
  accent?: boolean;
}) {
  const missing = value === null || value === undefined;
  const Tag = onClick ? 'button' : 'div';
  const body = (
    <Tag
      onClick={onClick}
      className={clsx(
        'solid group flex h-full min-h-[150px] w-full flex-col justify-between gap-2 p-5 text-left',
        onClick && 'transition-[transform,box-shadow] duration-300 ease-studio hover:-translate-y-0.5 hover:shadow-lift',
      )}
    >
      <div className="line-clamp-2 text-[12px] font-medium uppercase tracking-[0.08em] text-ink-3">{label}</div>
      {missing ? (
        <div className="mt-2 text-sm italic text-ink-3">{NOT_REPORTED}</div>
      ) : (
        <div className={clsx(mono && 'mono', 'mt-2 font-light leading-none', big ? 'text-[44px]' : 'text-[36px]', accent ? 'text-ink' : 'text-ink')}>
          <Roll value={value} format={format} />
        </div>
      )}
      {sub && <div className="text-[13px] leading-snug text-ink-3">{sub}</div>}
    </Tag>
  );
  return tip ? <Tip content={tip}>{body}</Tip> : body;
}

// ------------------------------------------------------------------ buttons

type BtnKind = 'primary' | 'grad' | 'ghost' | 'solid' | 'danger';
export const Btn = forwardRef<HTMLButtonElement, ButtonHTMLAttributes<HTMLButtonElement> & { kind?: BtnKind; icon?: LucideIcon; busy?: boolean; size?: 'sm' | 'md' }>(
  function Btn({ kind = 'solid', icon: Icon, busy, size = 'md', className, children, disabled, ...rest }, ref) {
    return (
      <button
        ref={ref}
        disabled={disabled || busy}
        aria-busy={busy || undefined}
        className={clsx(
          'inline-flex select-none items-center justify-center gap-2 rounded-sm font-medium transition-[transform,background-color,box-shadow,border-color] duration-150 ease-e-out disabled:cursor-not-allowed disabled:opacity-50',
          size === 'md' ? 'h-10 px-4 text-sm' : 'h-8 px-3 text-xs',
          kind === 'primary' && 'btn-primary-key',
          kind === 'grad' && 'border border-black bg-white text-black hover:bg-ivory-medium',
          kind === 'solid' && 'border border-foam bg-transparent text-black hover:bg-ivory-medium',
          kind === 'ghost' && 'btn-ghost-underline text-ink-2 hover:text-black',
          kind === 'danger' && 'border border-black bg-black text-white hover:ring-1 hover:ring-action-fg hover:ring-offset-1',
          className,
        )}
        {...rest}
      >
        {busy ? <Loader2 className="h-4 w-4 animate-spin" strokeWidth={1.5} aria-hidden /> : Icon ? <Icon className="h-4 w-4" strokeWidth={1.5} aria-hidden /> : null}
        {children}
      </button>
    );
  },
);

export function Kbd({ children }: { children: ReactNode }) {
  return <kbd className="mono rounded-md border border-hair bg-paper px-1.5 py-0.5 text-[11px] text-ink-2">{children}</kbd>;
}

export function Rise({ children, className, ...rest }: HTMLAttributes<HTMLDivElement>) {
  return (
    <motion.div variants={rise} className={className} {...(rest as object)}>
      {children}
    </motion.div>
  );
}

export function Empty({ title, action }: { title: string; action?: ReactNode }) {
  return (
    <div className="flex h-full flex-col items-center justify-center gap-4 p-8 text-center">
      <p className="text-ink-2">{title}</p>
      {action}
    </div>
  );
}

export function Failure({ message, onRetry, detail }: { message: string; onRetry?: () => void; detail?: string | null }) {
  return (
    <div role="alert" className="solid border-bad-border p-4">
      <div className="flex items-start gap-3">
        <X className="mt-0.5 h-4 w-4 text-bad-ink" strokeWidth={2} aria-hidden />
        <div className="min-w-0 flex-1">
          <p className="text-sm text-ink">{message}</p>
          {detail && <p className="mono mt-1 break-words text-xs text-ink-2">{detail}</p>}
          {onRetry && (
            <Btn size="sm" className="mt-3" onClick={onRetry}>
              Retry
            </Btn>
          )}
        </div>
      </div>
    </div>
  );
}

export function Skel({ className }: { className?: string }) {
  return <div aria-hidden className={clsx('animate-pulse rounded-card bg-mist', className)} />;
}

// ------------------------------------------------------------------ waiting

const WAIT_DELAY_MS = 300;
const WAIT_MIN_MS = 500;

/** 'quiet': waiting, too soon to say so. 'shown': the animation is up. null: show the content. */
export type Wait = 'quiet' | 'shown' | null;

/**
 * When to show a wait: nothing for the first 300ms, then for at least 500ms even if the data has
 * arrived. The caller renders <Loading> while this is not null. It lives here, not in <Loading>,
 * because a component cannot keep itself on screen once its parent stops rendering it.
 */
export function useWait(waiting: boolean): Wait {
  const [shown, setShown] = useState(false);
  const since = useRef(0);
  useEffect(() => {
    if (shown === waiting) return;
    const ms = waiting ? WAIT_DELAY_MS : Math.max(0, WAIT_MIN_MS - (Date.now() - since.current));
    const t = window.setTimeout(() => {
      since.current = Date.now();
      setShown(waiting);
    }, ms);
    return () => window.clearTimeout(t);
  }, [waiting, shown]);
  return shown ? 'shown' : waiting ? 'quiet' : null;
}

const LOADING_SIZE = {
  page: { box: 'absolute inset-x-0 top-0 h-[70vh]', px: 128 },
  panel: { box: 'h-96', px: 96 },
  small: { box: 'h-16', px: 64 },
};

/** The one loading animation. `wait` comes from useWait; `label` says what is loading. */
export function Loading({ wait, label, size = 'panel' }: { wait: NonNullable<Wait>; label: string; size?: keyof typeof LOADING_SIZE }) {
  const still = useReducedMotionPref(); // a GIF in an <img> cannot be paused
  const { box, px } = LOADING_SIZE[size];
  // The box is held from the start, so nothing below jumps when the animation appears.
  if (wait === 'quiet') return <div aria-hidden className={box} />;
  return (
    <div role="status" aria-label={label} className={clsx('grid place-items-center', box)}>
      <img src={still ? loadingStill : loadingGif} alt="" aria-hidden width={px} height={px} />
    </div>
  );
}

const PageWaitCtx = createContext<(by: 1 | -1) => void>(() => {});

/** Put this where a page would be while it waits. It draws nothing: the PageWait above it does. */
export function PageWaiting() {
  const add = useContext(PageWaitCtx);
  useLayoutEffect(() => {
    add(1);
    return () => add(-1);
  }, [add]);
  return null;
}

/** One wait for a whole page, whether it is for the session or for the page's own code. */
export function PageWait({ children }: { children: ReactNode }) {
  const [waits, setWaits] = useState(0);
  const [add] = useState(() => (by: 1 | -1) => setWaits((n) => n + by));
  const wait = useWait(waits > 0);
  return (
    <PageWaitCtx.Provider value={add}>
      {wait && <Loading wait={wait} label="Loading page" size="page" />}
      <div className="contents" style={{ visibility: wait === 'shown' ? 'hidden' : undefined }}>
        <Suspense fallback={<PageWaiting />}>{children}</Suspense>
      </div>
    </PageWaitCtx.Provider>
  );
}

// ------------------------------------------------------------------ Product wordmark

export function Wordmark({ size = 'lg', align = 'left', to }: { size?: 'lg' | '3xl'; align?: 'left' | 'center'; to?: string }) {
  const [open, setOpen] = useState(false);
  const mark = clsx('wordmark inline-block select-none whitespace-nowrap rounded-md', size === '3xl' ? 'text-3xl' : 'text-lg');
  const text = (
    <>
      VINCARA<span className="wordmark-os"> OS</span>
    </>
  );
  return (
    <span
      className="wordmark-trigger relative inline-flex items-baseline"
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => setOpen(false)}
      onFocus={() => setOpen(true)}
      onBlur={() => setOpen(false)}
    >
      {/* One tab stop: as a home link the link itself is the focus target. */}
      {to ? (
        <Link to={to} aria-label="VINCARA OS" className="flex h-10 items-center">
          <span className={mark}>{text}</span>
        </Link>
      ) : (
        <span tabIndex={0} aria-label="VINCARA OS" className={mark}>
          {text}
        </span>
      )}
      <AnimatePresence>
        {open && (
          <motion.span
            role="tooltip"
            initial={{ opacity: 0, y: -4 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -4 }}
            transition={{ duration: 0.18, ease: 'easeOut' }}
            className={clsx(
              'wordmark-tooltip pointer-events-none absolute top-[calc(100%+6px)] z-50',
              align === 'center' ? 'left-1/2 -translate-x-1/2' : 'left-0',
            )}
          >
            Green Sync Innovators
          </motion.span>
        )}
      </AnimatePresence>
    </span>
  );
}

// ------------------------------------------------------------------ HoldButton (700ms press-and-hold confirm)

export function HoldButton({
  children,
  onConfirm,
  durationMs = 700,
  armed = false,
  disabled = false,
  tone = 'destructive',
  className,
  ariaLabel,
  subLabel = 'Hold to confirm',
}: {
  children: ReactNode;
  onConfirm: () => void;
  durationMs?: number;
  armed?: boolean;
  disabled?: boolean;
  tone?: 'primary' | 'destructive';
  className?: string;
  ariaLabel?: string;
  subLabel?: string;
}) {
  const reduce = useReducedMotion();
  const [holding, setHolding] = useState(false);
  const [progress, setProgress] = useState(0);
  const rafRef = useRef<number | null>(null);
  const startRef = useRef<number | null>(null);
  const firedRef = useRef(false);

  const cancelHold = () => {
    if (rafRef.current !== null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    startRef.current = null;
    setHolding(false);
    setProgress(0);
    firedRef.current = false;
  };

  const beginHold = () => {
    if (disabled || startRef.current !== null) return;
    firedRef.current = false;
    setHolding(true);
    const effectiveMs = reduce ? 120 : durationMs;
    startRef.current = performance.now();
    const tick = (now: number) => {
      if (startRef.current === null) return;
      const p = Math.min(1, (now - startRef.current) / effectiveMs);
      setProgress(p);
      if (p >= 1) {
        if (!firedRef.current) {
          firedRef.current = true;
          onConfirm();
        }
        rafRef.current = null;
        startRef.current = null;
        setHolding(false);
        setProgress(0);
        return;
      }
      rafRef.current = requestAnimationFrame(tick);
    };
    rafRef.current = requestAnimationFrame(tick);
  };

  useEffect(() => () => {
    if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
  }, []);

  const ringStroke = tone === 'primary' ? PALETTE.ivoryLight : armed ? PALETTE.dangerInk : PALETTE.pine;

  return (
    <button
      type="button"
      disabled={disabled}
      aria-label={ariaLabel}
      aria-pressed={holding}
      onPointerDown={(e) => {
        if (e.button !== 0) return;
        beginHold();
      }}
      onPointerUp={cancelHold}
      onPointerLeave={cancelHold}
      onPointerCancel={cancelHold}
      onKeyDown={(e) => {
        if ((e.key === ' ' || e.key === 'Enter') && !e.repeat) {
          e.preventDefault();
          beginHold();
        }
      }}
      onKeyUp={(e) => {
        if (e.key === ' ' || e.key === 'Enter') {
          e.preventDefault();
          cancelHold();
        }
      }}
      onBlur={cancelHold}
      className={clsx(
        'relative inline-flex h-10 select-none items-center justify-center gap-2 overflow-hidden rounded-sm px-4 text-sm font-medium transition-[transform,box-shadow,background-color] duration-150 ease-e-out',
        disabled
          ? 'cursor-not-allowed border border-[#889098]/50 bg-transparent text-[#6C747C] opacity-60'
          : tone === 'primary'
            ? 'btn-primary-key'
            : armed
              ? 'border border-action-fg bg-action-bg text-action-fg shadow-1'
              : 'border border-black bg-black text-white hover:ring-1 hover:ring-action-fg hover:ring-offset-1',
        !disabled && holding && 'scale-[0.985]',
        className,
      )}
    >
      {/* Clockwise perimeter progress arc */}
      <svg
        className="pointer-events-none absolute inset-0 h-full w-full"
        viewBox="0 0 100 40"
        preserveAspectRatio="none"
        aria-hidden
      >
        <rect
          x="1"
          y="1"
          width="98"
          height="38"
          rx="5"
          fill="none"
          stroke={ringStroke}
          strokeWidth={holding ? 3 : 0}
          pathLength={100}
          strokeDasharray={100}
          strokeDashoffset={100 - progress * 100}
          style={{
            transition: holding ? 'none' : 'stroke-dashoffset 220ms cubic-bezier(0.16, 1, 0.3, 1)',
          }}
        />
      </svg>
      <span className="relative z-10 inline-flex items-center gap-2">
        <span>{children}</span>
        {subLabel && !disabled && (
          <span className={clsx('text-[10px] uppercase tracking-[0.08em]', tone === 'primary' || armed ? 'opacity-75' : 'text-foam')}>
            {holding ? `${Math.round(progress * 100)}%` : subLabel}
          </span>
        )}
      </span>
    </button>
  );
}

// ------------------------------------------------------------------ StageTrack (connected rollout ladder)

export interface RolloutStageItem {
  stage: number;
  userCount: number;
  blockedBy?: string | null;
}

export function StageTrack({
  stages,
  currentStage,
  onSelectStage,
  className,
}: {
  stages: RolloutStageItem[];
  currentStage: number | null;
  /** Left out for a role that may not move the rollout: the stages are then shown, not offered. */
  onSelectStage?: (stage: number) => void;
  className?: string;
}) {
  const reduce = useReducedMotion();
  const isUnknown = currentStage === null;
  const activeIdx = isUnknown ? -1 : stages.findIndex((s) => s.stage === currentStage);
  const count = stages.length;
  const fillPct = activeIdx >= 0 ? activeIdx : 0;

  return (
    <div className={clsx('space-y-1.5', className)}>
      <div
        role="group"
        aria-label="Rollout stage track"
        data-stage-unknown={isUnknown ? 'true' : undefined}
        className={clsx(
          'relative isolate grid overflow-hidden rounded-pill border bg-white p-0.5',
          isUnknown ? 'border-dashed border-foam opacity-50' : 'border-foam',
        )}
        style={{ gridTemplateColumns: `repeat(${count}, minmax(0, 1fr))` }}
      >
        {/* Animated sliding fill (transform ONLY — 520ms ease-inout) */}
        {activeIdx >= 0 && (
          <div
            aria-hidden
            data-stage-indicator="true"
            className="pointer-events-none absolute inset-y-0.5 left-0.5 rounded-pill bg-yellow"
            style={{
              width: `calc((100% - 4px) / ${count})`,
              transform: `translateX(${fillPct * 100}%)`,
              transition: reduce ? 'none' : 'transform 520ms cubic-bezier(0.65, 0, 0.35, 1)',
            }}
          />
        )}

        {stages.map((item, idx) => {
          const isCurrent = !isUnknown && item.stage === currentStage;
          const isPassed = activeIdx >= 0 && idx < activeIdx;
          const isAhead = activeIdx < 0 ? true : idx > activeIdx;
          const isBlocked = Boolean(item.blockedBy) && isAhead;
          const isPromoteAll = item.stage === 100 && !isCurrent && !isBlocked;
          // Where every rule starts: shown, never offered. Taking everyone off is what Roll back is for.
          const isStart = item.stage === 0;

          const cell = clsx(
            'relative z-10 flex min-h-[54px] flex-col items-center justify-center px-3 py-2 text-center transition-colors duration-200',
            idx > 0 && 'border-l border-foam/60',
            isUnknown && 'text-ink-3',
            isCurrent && 'rounded-pill font-semibold text-black',
            isPassed && 'bg-ivory-dark/70 text-black',
          );
          const text = (
            <>
              <span className="text-[15px] font-medium leading-tight">{item.stage}%</span>
              <span className="label mt-0.5 !text-[10px]">
                {item.userCount} {item.userCount === 1 ? 'user' : 'users'}
                {onSelectStage && isPromoteAll ? ' · press and hold' : ''}
              </span>
            </>
          );
          if (!onSelectStage || isStart) {
            return (
              <div key={item.stage} aria-current={isCurrent ? 'step' : undefined} className={cell}>
                {text}
              </div>
            );
          }

          const inner = (
            <button
              type="button"
              disabled={isBlocked}
              aria-current={isCurrent ? 'step' : undefined}
              aria-label={`Stage ${item.stage} percent, ${item.userCount} ${item.userCount === 1 ? 'user' : 'users'}${isBlocked ? `, blocked by ${item.blockedBy}` : ''}`}
              onClick={() => {
                if (!isBlocked && !isPromoteAll) onSelectStage(item.stage);
              }}
              onPointerDown={(e) => {
                if (isPromoteAll && e.button === 0) {
                  (e.currentTarget as HTMLButtonElement).dataset.holdStart = String(performance.now());
                }
              }}
              onPointerUp={(e) => {
                if (!isPromoteAll) return;
                const start = Number((e.currentTarget as HTMLButtonElement).dataset.holdStart || 0);
                delete (e.currentTarget as HTMLButtonElement).dataset.holdStart;
                if (start && (reduce || performance.now() - start >= 700)) onSelectStage(item.stage);
              }}
              onKeyDown={(e) => {
                if (isPromoteAll && (e.key === ' ' || e.key === 'Enter') && !e.repeat) {
                  e.preventDefault();
                  (e.currentTarget as HTMLButtonElement).dataset.holdStart = String(performance.now());
                }
              }}
              onKeyUp={(e) => {
                if (!isPromoteAll) return;
                if (e.key === ' ' || e.key === 'Enter') {
                  const start = Number((e.currentTarget as HTMLButtonElement).dataset.holdStart || 0);
                  delete (e.currentTarget as HTMLButtonElement).dataset.holdStart;
                  if (start && (reduce || performance.now() - start >= 700)) onSelectStage(item.stage);
                }
              }}
              className={clsx(
                cell,
                !isUnknown && isAhead && !isBlocked && 'text-black hover:bg-ivory-medium/70',
                isBlocked && 'cursor-not-allowed text-ink-3 opacity-60',
              )}
            >
              {text}
            </button>
          );

          return isBlocked ? (
            <Tip key={item.stage} content={<span className="mono text-xs">Blocked by gate: {item.blockedBy}</span>}>
              <span className="contents" tabIndex={0}>
                {inner}
              </span>
            </Tip>
          ) : (
            <span key={item.stage} className="contents">
              {inner}
            </span>
          );
        })}
      </div>
      {isUnknown && (
        <p className="text-xs italic text-ink-3">stage not known</p>
      )}
      {(() => {
        const reasons = Array.from(
          new Set(
            stages
              .filter((s, i) => Boolean(s.blockedBy) && (activeIdx < 0 || i > activeIdx))
              .map((s) => s.blockedBy as string),
          ),
        );
        if (reasons.length === 0) return null;
        return (
          <p className="mono mt-2 text-xs text-action-fg" role="status">
            Blocked by gate: {reasons.join(' · ')}
          </p>
        );
      })()}
    </div>
  );
}

// ------------------------------------------------------------------ EvidenceCard

export function EvidenceCard({
  obligationId,
  title,
  valueLabel,
  status = 'ok',
  statusLabel = 'VERIFIED',
  quote,
  sourceRef,
  page,
  charStart,
  charEnd,
  onOpenSource,
  className,
}: {
  obligationId: string;
  title: string;
  valueLabel?: string;
  status?: Status;
  statusLabel?: string;
  quote: string;
  sourceRef: string;
  page?: number | null;
  charStart?: number | null;
  charEnd?: number | null;
  onOpenSource?: () => void;
  className?: string;
}) {
  const [expanded, setExpanded] = useState(false);
  const needsToggle = quote.length > 180;
  const shownQuote = !needsToggle || expanded ? quote : `${quote.slice(0, 180)}…`;

  const sourceParts = [sourceRef];
  if (page != null) sourceParts.push(`p.${page}`);
  if (charStart != null && charEnd != null) {
    sourceParts.push(`ch ${charStart.toLocaleString('en-IN')}–${charEnd.toLocaleString('en-IN')}`);
  }

  return (
    <article className={clsx('rounded-card border border-foam bg-white p-5 shadow-1', className)}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="label">Obligation</span>
          <Mono className="text-xs font-medium text-ink-2">{obligationId}</Mono>
        </div>
        <Chip s={status}>{statusLabel}</Chip>
      </div>

      <h3 className="mt-2 font-sans text-[18px] font-medium leading-snug text-black">{title}</h3>
      {valueLabel && <div className="mono mt-1 text-[15px] text-black">{valueLabel}</div>}

      <blockquote className="mt-3 border-l-2 border-yellow bg-white py-1 pl-3">
        <p className="mono text-[13.5px] leading-relaxed text-black">“{shownQuote}”</p>
        {needsToggle && (
          <button
            type="button"
            onClick={() => setExpanded((v) => !v)}
            className="mt-1 text-xs font-medium text-ink-2 underline underline-offset-2 hover:text-black"
          >
            {expanded ? 'Collapse quote' : 'Expand full quote'}
          </button>
        )}
      </blockquote>

      <div className="mt-2.5 flex items-center justify-between gap-2 text-xs text-ink-3">
        {onOpenSource ? (
          <button
            type="button"
            onClick={onOpenSource}
            className="mono text-left text-xs text-ink-2 underline decoration-foam underline-offset-2 hover:text-black hover:decoration-black"
          >
            {sourceParts.join(' · ')}
          </button>
        ) : (
          <Mono className="text-xs text-ink-3">{sourceParts.join(' · ')}</Mono>
        )}
      </div>
    </article>
  );
}

// ------------------------------------------------------------------ ThreeWayCompare

export type ComparisonStatus =
  | 'compared'
  | 'not_compared_missing_circular'
  | 'not_compared_missing_policy'
  | 'not_compared_missing_rule'
  | 'not_compared_missing_both'
  | 'skipped'
  | 'not_recorded';

const STATUS_REASON: Record<ComparisonStatus, string> = {
  compared: 'Compared',
  not_compared_missing_circular: 'not compared — circular obligation unavailable',
  not_compared_missing_policy: 'not compared — policy clause unavailable',
  not_compared_missing_rule: 'not compared — live rule unavailable',
  not_compared_missing_both: 'not compared — both sides unavailable',
  skipped: 'not compared — comparison skipped',
  not_recorded: 'not compared — the check did not record it',
};

export interface ThreeWayCompareProps {
  circularValue?: string | null;
  circularSource?: string | null;
  /** Why a side has no value, in the API's words. */
  circularReason?: string | null;
  policyReason?: string | null;
  ruleReason?: string | null;
  /** Why a comparison was not made, in the API's words. Replaces the general text. */
  circularVsPolicyReason?: string | null;
  policyVsRuleReason?: string | null;
  policyValue?: string | null;
  policySource?: string | null;
  ruleValue?: string | null;
  ruleSource?: string | null;
  circularVsPolicyStatus: ComparisonStatus;
  policyVsRuleStatus: ComparisonStatus;
  /** Left out when the differences are not known: the pair then reads "not compared", never "aligned". */
  circularVsPolicyDiffers?: boolean;
  policyVsRuleDiffers?: boolean;
  /** The fields that differ, to name them in the gutter. */
  circularVsPolicyFields?: string[];
  policyVsRuleFields?: string[];
  className?: string;
}

export function ThreeWayCompare({
  circularValue,
  circularSource,
  circularReason,
  policyReason,
  ruleReason,
  circularVsPolicyReason,
  policyVsRuleReason,
  policyValue,
  policySource,
  ruleValue,
  ruleSource,
  circularVsPolicyStatus,
  policyVsRuleStatus,
  circularVsPolicyDiffers,
  policyVsRuleDiffers,
  circularVsPolicyFields,
  policyVsRuleFields,
  className,
}: ThreeWayCompareProps) {
  const driftActive = policyVsRuleStatus === 'compared' && policyVsRuleDiffers === true;
  const leftDiffers = circularVsPolicyStatus === 'compared' && circularVsPolicyDiffers === true;

  const gutterLabel = (
    status: ComparisonStatus,
    differs: boolean | undefined,
    reason?: string | null,
    fields?: string[],
  ): string => {
    if (status !== 'compared') {
      const why = reason ?? STATUS_REASON[status];
      return /^not compared/i.test(why) ? why : `not compared: ${why}`;
    }
    if (differs === undefined) return 'not compared: the differences were not reported';
    if (!differs) return 'aligned';
    return fields?.length ? `differs in ${fields.map((f) => f.replace(/_/g, ' ')).join(', ')}` : 'differs';
  };

  return (
    <div
      data-three-way-compare="true"
      className={clsx(
        'relative grid items-stretch gap-0 overflow-hidden rounded-card border border-foam bg-white shadow-1',
        driftActive
          ? 'grid-cols-[minmax(0,1fr)_88px_minmax(0,1fr)_164px_minmax(0,1fr)]'
          : 'grid-cols-[minmax(0,1fr)_120px_minmax(0,1fr)_120px_minmax(0,1fr)]',
        className,
      )}
    >
      {/* Column 1: CIRCULAR */}
      <div className="flex min-w-0 flex-col justify-between overflow-hidden p-4">
        <div className="label mb-2">Circular</div>
        <div className="mono break-words text-sm text-black">{circularValue ?? <span className="italic text-ink-3">{circularReason ?? NOT_REPORTED}</span>}</div>
        {circularSource && <div className="mono mt-2 break-all text-xs text-ink-3">{circularSource}</div>}
      </div>

      {/* Gutter 1: Circular <-> Policy */}
      <div
        data-gutter="circular-policy"
        className={clsx(
          'flex flex-col items-center justify-center border-x border-foam px-2 py-3 text-center',
          circularVsPolicyStatus !== 'compared' || circularVsPolicyDiffers === undefined
            ? 'bg-assessing-bg text-assessing-fg'
            : leftDiffers
              ? 'bg-pending-bg text-pending-fg'
              : 'bg-ivory-light text-ink-2',
        )}
      >
        <span className="label !text-[10px]">Δ</span>
        <span className="mt-1 text-[11px] font-medium leading-tight">
          {gutterLabel(circularVsPolicyStatus, circularVsPolicyDiffers, circularVsPolicyReason, circularVsPolicyFields)}
        </span>
      </div>

      {/* Column 2: POLICY */}
      <div className="flex min-w-0 flex-col justify-between overflow-hidden p-4">
        <div className="label mb-2">Policy</div>
        <div className="mono break-words text-sm text-black">{policyValue ?? <span className="italic text-ink-3">{policyReason ?? NOT_REPORTED}</span>}</div>
        {policySource && <div className="mono mt-2 break-all text-xs text-ink-3">{policySource}</div>}
      </div>

      {/* Gutter 2: Drift gutter (Policy <-> Live Rule) */}
      <div
        data-gutter="policy-rule"
        data-drift={driftActive ? 'true' : 'false'}
        className={clsx(
          'relative flex flex-col items-center justify-center border-x border-foam px-2 py-3 text-center',
          policyVsRuleStatus !== 'compared' || policyVsRuleDiffers === undefined
            ? 'bg-assessing-bg text-assessing-fg'
            : driftActive
              ? 'bg-action-bg text-action-fg'
              : 'bg-ivory-light text-ink-2',
        )}
      >
        {driftActive && (
          <svg
            aria-hidden
            viewBox="0 0 164 40"
            className="pointer-events-none mb-1 h-6 w-full"
            preserveAspectRatio="none"
          >
            <line x1="0" y1="20" x2="164" y2="20" stroke={PALETTE.dangerInk} strokeWidth="2" />
            <circle cx="6" cy="20" r="3.5" fill={PALETTE.dangerInk} />
            <circle cx="158" cy="20" r="3.5" fill={PALETTE.dangerInk} />
          </svg>
        )}
        <span className="label !text-[10px]" style={driftActive ? { color: PALETTE.dangerInk } : undefined}>
          {driftActive ? 'Drift' : 'Δ'}
        </span>
        <span className="mt-1 text-[11px] font-semibold leading-tight">
          {gutterLabel(policyVsRuleStatus, policyVsRuleDiffers, policyVsRuleReason, policyVsRuleFields)}
        </span>
      </div>

      {/* Column 3: LIVE RULE */}
      <div className="flex min-w-0 flex-col justify-between overflow-hidden p-4">
        <div className="label mb-2">Live Rule</div>
        <div className="mono break-words text-sm text-black">{ruleValue ?? <span className="italic text-ink-3">{ruleReason ?? NOT_REPORTED}</span>}</div>
        {ruleSource && <div className="mono mt-2 break-all text-xs text-ink-3">{ruleSource}</div>}
      </div>
    </div>
  );
}
