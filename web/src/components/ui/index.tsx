import * as RTooltip from '@radix-ui/react-tooltip';
import * as Collapsible from '@radix-ui/react-collapsible';
import clsx from 'clsx';
import {
  AlertTriangle,
  Check,
  ChevronDown,
  Copy,
  Loader2,
  MinusCircle,
  RefreshCw,
  XCircle,
  type LucideIcon,
} from 'lucide-react';
import { forwardRef, useState, type ButtonHTMLAttributes, type ReactNode } from 'react';

// ------------------------------------------------------------------ Button

type Variant = 'primary' | 'secondary' | 'ghost' | 'danger';
interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  loading?: boolean;
  icon?: LucideIcon;
  size?: 'sm' | 'md';
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = 'secondary', loading, icon: Icon, size = 'md', className, children, disabled, ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={clsx(
        'inline-flex select-none items-center justify-center gap-2 rounded-lg font-medium transition-colors duration-150 disabled:cursor-not-allowed disabled:opacity-60',
        size === 'md' ? 'h-10 px-4 text-base' : 'h-8 px-3 text-sm',
        variant === 'primary' && 'bg-accent text-white hover:bg-accent-hover',
        variant === 'secondary' && 'border border-line bg-white text-ink-900 hover:bg-subtle',
        variant === 'ghost' && 'text-ink-700 hover:bg-subtle',
        variant === 'danger' && 'border border-danger/30 bg-white text-danger hover:bg-danger-bg',
        className,
      )}
      {...rest}
    >
      {loading ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : Icon ? <Icon className="h-4 w-4" aria-hidden /> : null}
      {children}
    </button>
  );
});

// ------------------------------------------------------------------ Tooltip

export function Tip({ content, children }: { content: ReactNode; children: ReactNode }) {
  return (
    <RTooltip.Root delayDuration={250}>
      <RTooltip.Trigger asChild>{children}</RTooltip.Trigger>
      <RTooltip.Portal>
        <RTooltip.Content
          sideOffset={6}
          className="z-50 max-w-xs rounded-lg bg-ink-900 px-3 py-2 text-sm text-white shadow-pop"
        >
          {content}
          <RTooltip.Arrow className="fill-ink-900" />
        </RTooltip.Content>
      </RTooltip.Portal>
    </RTooltip.Root>
  );
}

// ------------------------------------------------------------------ Pill

export type Tone = 'success' | 'danger' | 'review' | 'neutral' | 'accent';
const TONE: Record<Tone, string> = {
  success: 'bg-success-bg text-success border-success/20',
  danger: 'bg-danger-bg text-danger border-danger/20',
  review: 'bg-review-bg text-review border-review/25',
  neutral: 'bg-neutral-bg text-[#556074] border-neutral/20', // AA: #64748B on #F1F5F9 is 4.34:1
  accent: 'bg-accent-soft text-accent border-accent/20',
};
const TONE_ICON: Record<Tone, LucideIcon> = {
  success: Check,
  danger: XCircle,
  review: AlertTriangle,
  neutral: MinusCircle,
  accent: Loader2,
};

export function Pill({
  tone,
  children,
  tip,
  dashed,
  icon,
  className,
}: {
  tone: Tone;
  children: ReactNode;
  tip?: string;
  dashed?: boolean;
  icon?: LucideIcon | null;
  className?: string;
}) {
  const Icon = icon === null ? null : (icon ?? TONE_ICON[tone]);
  const pill = (
    <span
      tabIndex={tip ? 0 : undefined}
      className={clsx(
        'inline-flex max-w-full items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-sm font-medium',
        TONE[tone],
        dashed && 'border-dashed bg-white',
        className,
      )}
    >
      {Icon && <Icon className={clsx('h-3.5 w-3.5 shrink-0', Icon === Loader2 && 'animate-spin')} aria-hidden />}
      <span className="truncate">{children}</span>
    </span>
  );
  return tip ? <Tip content={tip}>{pill}</Tip> : pill;
}

// ------------------------------------------------------------------ Card, headings

export function Card({ className, children, as: As = 'section', ...rest }: { className?: string; children: ReactNode; as?: 'section' | 'div' | 'article' } & Record<string, unknown>) {
  return (
    <As className={clsx('card', className)} {...rest}>
      {children}
    </As>
  );
}

export function PageHeader({ title, subtitle, actions }: { title: ReactNode; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
        {subtitle && <p className="mt-1 text-ink-500">{subtitle}</p>}
      </div>
      {actions && <div className="flex items-center gap-2">{actions}</div>}
    </div>
  );
}

// ------------------------------------------------------------------ Skeleton / states

export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden className={clsx('skeleton', className)} />;
}

export function LoadingBlock({ label = 'Loading' }: { label?: string }) {
  return (
    <div role="status" aria-live="polite" className="space-y-3">
      <span className="sr-only">{label}…</span>
      <Skeleton className="h-6 w-1/3" />
      <Skeleton className="h-24 w-full" />
      <Skeleton className="h-24 w-full" />
    </div>
  );
}

export function EmptyState({ title, action, icon: Icon }: { title: string; action?: ReactNode; icon?: LucideIcon }) {
  return (
    <div className="flex flex-col items-center justify-center gap-4 rounded-card border border-dashed border-line bg-subtle px-6 py-12 text-center">
      {Icon && <Icon className="h-8 w-8 text-ink-500" aria-hidden />}
      <p className="text-ink-700">{title}</p>
      {action}
    </div>
  );
}

export function ErrorCard({ message, onRetry, technical }: { message: string; onRetry?: () => void; technical?: string | null }) {
  return (
    <div role="alert" className="rounded-card border border-danger/20 bg-danger-bg p-4">
      <div className="flex items-start gap-3">
        <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-danger" aria-hidden />
        <div className="min-w-0 flex-1">
          <p className="font-medium text-ink-900">{message}</p>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            {onRetry && (
              <Button size="sm" icon={RefreshCw} onClick={onRetry}>
                Try again
              </Button>
            )}
            {technical && <Technical text={technical} />}
          </div>
        </div>
      </div>
    </div>
  );
}

export function Technical({ text, label = 'Technical details' }: { text: string; label?: string }) {
  const [open, setOpen] = useState(false);
  return (
    <Collapsible.Root open={open} onOpenChange={setOpen} className="w-full">
      <Collapsible.Trigger className="inline-flex items-center gap-1 text-sm text-ink-500 hover:text-ink-900">
        <ChevronDown className={clsx('h-4 w-4 transition-transform', open && 'rotate-180')} aria-hidden />
        {label}
      </Collapsible.Trigger>
      <Collapsible.Content>
        <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-white p-3 font-mono text-xs text-ink-700">{text}</pre>
      </Collapsible.Content>
    </Collapsible.Root>
  );
}

// ------------------------------------------------------------------ Stat tile

export function StatTile({ label, value, tone, icon: Icon, hint }: { label: string; value: number | string | null; tone?: Tone; icon?: LucideIcon; hint?: string }) {
  return (
    <div className="card flex flex-col gap-1 p-4">
      <div className="flex items-center gap-2 text-sm text-ink-500">
        {Icon && <Icon className={clsx('h-4 w-4', tone && TONE[tone].split(' ')[1])} aria-hidden />}
        <span>{label}</span>
      </div>
      <div className="num text-2xl font-semibold text-ink-900">{value ?? '—'}</div>
      {hint && <div className="text-sm text-ink-500">{hint}</div>}
    </div>
  );
}

// ------------------------------------------------------------------ Copy

export function CopyButton({ value, label }: { value: string; label: string }) {
  const [done, setDone] = useState(false);
  return (
    <button
      type="button"
      onClick={() => {
        void navigator.clipboard?.writeText(value).then(() => {
          setDone(true);
          window.setTimeout(() => setDone(false), 1500);
        });
      }}
      className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-sm text-ink-500 hover:bg-subtle hover:text-ink-900"
      aria-label={done ? 'Copied' : label}
    >
      {done ? <Check className="h-3.5 w-3.5 text-success" aria-hidden /> : <Copy className="h-3.5 w-3.5" aria-hidden />}
      <span>{done ? 'Copied' : 'Copy'}</span>
    </button>
  );
}
