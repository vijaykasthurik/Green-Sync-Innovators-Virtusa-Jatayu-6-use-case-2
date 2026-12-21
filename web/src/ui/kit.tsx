import * as RTooltip from '@radix-ui/react-tooltip';
import clsx from 'clsx';
import { animate, motion, useMotionValue, useReducedMotion, useTransform } from 'framer-motion';
import { AlertTriangle, Check, CircleDashed, Loader2, X, type LucideIcon } from 'lucide-react';
import { forwardRef, useEffect, useRef, type ButtonHTMLAttributes, type HTMLAttributes, type ReactNode } from 'react';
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
  ok: 'text-[#047857] bg-[#ECFDF5] border-[#A7F3D0]',
  bad: 'text-[#B91C1C] bg-[#FEF2F2] border-[#FECACA]',
  warn: 'text-[#B45309] bg-[#FFFBEB] border-[#FDE68A]',
  idle: 'text-[#475569] bg-[#F8FAFC] border-[#E2E8F0]',
  info: 'text-[#1D4ED8] bg-[#EFF6FF] border-[#BFDBFE]',
  live: 'text-[#6D28D9] bg-[#F5F3FF] border-[#DDD6FE]',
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
        'solid group flex h-full w-full flex-col justify-between gap-2 p-4 text-left',
        onClick && 'transition-[transform,box-shadow] duration-300 ease-studio hover:-translate-y-0.5 hover:shadow-lift',
      )}
    >
      <Label>{label}</Label>
      {missing ? (
        <div className="text-sm italic text-ink-3">{NOT_REPORTED}</div>
      ) : (
        <div className={clsx(mono && 'mono', big ? 'text-2xl' : 'text-xl', 'font-light', accent ? 'grad-text' : 'text-ink')}>
          <Roll value={value} format={format} />
        </div>
      )}
      {sub && <div className="truncate text-xs text-ink-2">{sub}</div>}
    </Tag>
  );
  return tip ? <Tip content={tip}>{body}</Tip> : body;
}

// ------------------------------------------------------------------ buttons

type BtnKind = 'grad' | 'ghost' | 'solid' | 'danger';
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
          kind === 'grad' && 'grad-border text-ink shadow-glass backdrop-blur-xl hover:-translate-y-px hover:shadow-lift',
          kind === 'solid' && 'border border-hair bg-paper text-ink hover:bg-mist',
          kind === 'ghost' && 'text-ink-2 hover:bg-white/60 hover:text-ink',
          kind === 'danger' && 'border border-[#FECACA] bg-paper text-[#B91C1C] hover:bg-[#FEF2F2]',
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
    <div role="alert" className="solid border-[#FECACA] p-4">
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
