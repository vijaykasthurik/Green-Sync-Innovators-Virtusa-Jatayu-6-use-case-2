import * as RTooltip from '@radix-ui/react-tooltip';
import clsx from 'clsx';
import { AnimatePresence, animate, motion, useMotionValue, useReducedMotion, useTransform } from 'framer-motion';
import { AlertTriangle, Check, CircleDashed, Loader2, X, type LucideIcon } from 'lucide-react';
import { forwardRef, useEffect, useRef, useState, type ButtonHTMLAttributes, type HTMLAttributes, type ReactNode } from 'react';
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

export type Status = 'ok' | 'bad' | 'warn' | 'idle' | 'info' | 'live';
const CHIP: Record<Status, string> = {
  ok: 'text-ok-ink bg-ok-bg border-ok-border',
  bad: 'text-bad-ink bg-bad-bg border-bad-border',
  warn: 'text-warn-ink bg-warn-bg border-warn-border',
  idle: 'text-idle-ink bg-idle-bg border-idle-border',
  info: 'text-info-ink bg-info-bg border-info-border',
  live: 'text-brand-700 bg-brand-50 border-brand-100',
};
const CHIP_ICON: Record<Status, LucideIcon> = { ok: Check, bad: X, warn: AlertTriangle, idle: CircleDashed, info: CircleDashed, live: Loader2 };

export function Chip({ s, children, mono, tip, dashed, className }: { s: Status; children: ReactNode; mono?: boolean; tip?: ReactNode; dashed?: boolean; className?: string }) {
  const Icon = CHIP_ICON[s];
  const el = (
    <span
      tabIndex={tip ? 0 : undefined}
      className={clsx('inline-flex max-w-full items-center gap-1.5 whitespace-nowrap rounded-chip border px-2 py-0.5 text-xs font-medium', CHIP[s], dashed && 'border-dashed', mono && 'mono', className)}
    >
      <Icon className={clsx('h-3 w-3 shrink-0', s === 'live' && 'animate-spin')} strokeWidth={2} aria-hidden />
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
        <div className={clsx(mono && 'mono', 'mt-2 font-light leading-none', big ? 'text-[44px]' : 'text-[36px]', accent ? 'grad-text' : 'text-ink')}>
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
          'inline-flex select-none items-center justify-center gap-2 rounded-chip font-medium transition-[transform,background,box-shadow] duration-200 ease-studio disabled:cursor-not-allowed disabled:opacity-50',
          size === 'md' ? 'h-10 px-4 text-sm' : 'h-8 px-3 text-xs',
          kind === 'primary' && 'bg-brand-600 text-white shadow-card hover:-translate-y-px hover:bg-brand-700 hover:shadow-lift',
          kind === 'grad' && 'grad-border text-ink shadow-glass backdrop-blur-xl hover:-translate-y-px hover:shadow-lift',
          kind === 'solid' && 'border border-hair bg-paper text-ink hover:bg-mist',
          kind === 'ghost' && 'text-ink-2 hover:bg-white/60 hover:text-ink',
          kind === 'danger' && 'border border-bad-border bg-paper text-bad-ink hover:bg-bad-bg',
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

// ------------------------------------------------------------------ GSI wordmark

export function GsiWordmark({ size = 'lg', align = 'left' }: { size?: 'lg' | '3xl'; align?: 'left' | 'center' }) {
  const [open, setOpen] = useState(false);
  return (
    <span
      className="gsi-trigger relative inline-flex items-baseline"
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => setOpen(false)}
      onFocus={() => setOpen(true)}
      onBlur={() => setOpen(false)}
    >
      <span
        tabIndex={0}
        aria-label="Green Sync Innovators"
        className={clsx('gsi-wordmark inline-block select-none rounded-md', size === '3xl' ? 'text-3xl' : 'text-lg')}
      >
        GSI
      </span>
      <AnimatePresence>
        {open && (
          <motion.span
            role="tooltip"
            initial={{ opacity: 0, y: -4 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -4 }}
            transition={{ duration: 0.18, ease: 'easeOut' }}
            className={clsx(
              'gsi-tooltip pointer-events-none absolute top-[calc(100%+6px)] z-50',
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
