import * as Dialog from '@radix-ui/react-dialog';
import * as Dropdown from '@radix-ui/react-dropdown-menu';
import clsx from 'clsx';
import { Command } from 'cmdk';
import { motion } from 'framer-motion';
import { ChevronDown, ChevronRight, FileSearch, LayoutGrid, LogOut, Plus, ScanLine, Search } from 'lucide-react';
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';
import { useRun, useRuns } from '@/api/queries';
import { useObligations } from '@/api/studio';
import { useAuth } from '@/auth/AuthContext';
import { fmtDateTime } from '@/lib/format';
import { Btn, Kbd } from '@/ui/kit';

// ------------------------------------------------------------------ depth model

export function depthOf(pathname: string): number {
  if (pathname === '/' || pathname === '/signin') return 0;
  if (/^\/runs\/[^/]+\/(pages|obligations)\//.test(pathname)) return 2;
  return 1;
}

export function parentOf(pathname: string): string | null {
  const m = /^\/runs\/([^/]+)\/(pages|obligations)\//.exec(pathname);
  if (m) return `/runs/${m[1]}`;
  if (pathname.startsWith('/runs/') || pathname === '/new') return '/';
  return null;
}

// ------------------------------------------------------------------ breadcrumb

function Crumbs() {
  const loc = useLocation();
  const m = /^\/runs\/([^/]+)(?:\/(live|pages|obligations)(?:\/([^/]+))?)?/.exec(loc.pathname);
  const runId = m?.[1];
  const run = useRun(runId);
  const parts: { to: string; label: ReactNode }[] = [{ to: '/', label: 'Command Center' }];
  if (loc.pathname === '/new') parts.push({ to: '/new', label: 'New analysis' });
  if (runId) {
    const when = run.data ? fmtDateTime(run.data.created_at) : '…';
    parts.push({ to: `/runs/${runId}`, label: <>Run <span className="mono text-ink-2">{when}</span></> });
    if (m?.[2] === 'live') parts.push({ to: loc.pathname, label: 'Live pipeline' });
    if (m?.[2] === 'pages') parts.push({ to: loc.pathname, label: <>Page <span className="mono">{m[3]}</span></> });
    if (m?.[2] === 'obligations') parts.push({ to: loc.pathname, label: <>Obligation <span className="mono">{m[3]}</span></> });
  }
  return (
    <nav aria-label="Breadcrumb" className="flex min-w-0 items-center gap-1 text-sm">
      {parts.map((p, i) => (
        <span key={i} className="flex min-w-0 items-center gap-1">
          {i > 0 && <ChevronRight className="h-3.5 w-3.5 shrink-0 text-ink-3" strokeWidth={1.5} aria-hidden />}
          {i === parts.length - 1 ? (
            <span aria-current="page" className="truncate text-ink">{p.label}</span>
          ) : (
            <Link to={p.to} className="truncate text-ink-2 hover:text-ink">{p.label}</Link>
          )}
        </span>
      ))}
    </nav>
  );
}

// ------------------------------------------------------------------ run switcher

function RunSwitcher() {
  const runs = useRuns({ page_size: 50 }, true);
  const nav = useNavigate();
  const loc = useLocation();
  const params = new URLSearchParams(loc.search);
  const current = params.get('run') ?? /^\/runs\/([^/]+)/.exec(loc.pathname)?.[1];
  const sel = runs.data?.items.find((r) => r.run_id === current) ?? runs.data?.items[0];
  return (
    <Dropdown.Root>
      <Dropdown.Trigger className="glass flex h-9 max-w-[320px] items-center gap-2 rounded-chip px-3 text-sm" title="Switch run">
        <span className="label !text-[11px]">Run</span>
        <span className="truncate text-ink">{sel ? sel.display_name : 'No runs yet'}</span>
        <ChevronDown className="h-4 w-4 shrink-0 text-ink-2" strokeWidth={1.5} aria-hidden />
      </Dropdown.Trigger>
      <Dropdown.Portal>
        <Dropdown.Content align="start" sideOffset={8} className="glass scroll-panel z-[70] max-h-[60vh] w-[380px] rounded-card p-1.5">
          {runs.data?.items.length === 0 && <div className="px-3 py-2 text-sm text-ink-2">No runs yet</div>}
          {runs.data?.items.map((r) => (
            <Dropdown.Item
              key={r.run_id}
              onSelect={() => nav(loc.pathname === '/' ? `/?run=${r.run_id}` : `/runs/${r.run_id}`)}
              className={clsx('flex cursor-pointer items-center justify-between gap-3 rounded-chip px-3 py-2 text-sm outline-none data-[highlighted]:bg-white/80', r.run_id === sel?.run_id && 'bg-white/70')}
            >
              <span className="min-w-0">
                <span className="block truncate text-ink">{r.display_name}</span>
                <span className="mono block truncate text-xs text-ink-2">{r.check_id}</span>
              </span>
              <span className={clsx('mono shrink-0 text-xs', r.status === 'succeeded' ? 'text-ok' : r.status === 'failed' ? 'text-bad' : 'text-ink-2')}>{r.status}</span>
            </Dropdown.Item>
          ))}
        </Dropdown.Content>
      </Dropdown.Portal>
    </Dropdown.Root>
  );
}

// ------------------------------------------------------------------ ⌘K palette

function Palette({ open, onOpenChange }: { open: boolean; onOpenChange: (v: boolean) => void }) {
  const nav = useNavigate();
  const loc = useLocation();
  const runs = useRuns({ page_size: 100 });
  const runId = /^\/runs\/([^/]+)/.exec(loc.pathname)?.[1] ?? new URLSearchParams(loc.search).get('run') ?? undefined;
  const run = useRun(runId);
  const obs = useObligations(runId, run.data?.status);
  const go = (to: string) => {
    onOpenChange(false);
    nav(to);
  };
  const item = 'flex cursor-pointer items-center gap-3 rounded-chip px-3 py-2 text-sm text-ink aria-selected:bg-white/80';
  return (
    <Command.Dialog open={open} onOpenChange={onOpenChange} label="Command palette" className="fixed inset-0 z-[90] flex items-start justify-center bg-ink/10 pt-[14vh] backdrop-blur-[2px]">
      <Dialog.Title className="sr-only">Command palette</Dialog.Title>
      <Dialog.Description className="sr-only">Jump to a run, page, obligation, clause id or action</Dialog.Description>
      <div className="glass w-[640px] max-w-[92vw] overflow-hidden rounded-panel">
        <div className="flex items-center gap-3 border-b border-white/70 px-4">
          <Search className="h-4 w-4 text-ink-2" strokeWidth={1.5} aria-hidden />
          <Command.Input autoFocus placeholder="Jump to a run, page, obligation, clause id or action…" className="h-12 w-full bg-transparent text-base outline-none placeholder:text-ink-3" />
          <Kbd>esc</Kbd>
        </div>
        <Command.List className="scroll-panel max-h-[52vh] p-2">
          <Command.Empty className="px-3 py-6 text-center text-sm text-ink-2">No match</Command.Empty>
          <Command.Group heading="Actions" className="[&_[cmdk-group-heading]]:label [&_[cmdk-group-heading]]:px-3 [&_[cmdk-group-heading]]:py-2">
            <Command.Item className={item} onSelect={() => go('/')}><LayoutGrid className="h-4 w-4" strokeWidth={1.5} />Command Center</Command.Item>
            <Command.Item className={item} onSelect={() => go('/new')}><Plus className="h-4 w-4" strokeWidth={1.5} />New analysis</Command.Item>
          </Command.Group>
          {run.data && (
            <Command.Group heading={`Pages · ${run.data.display_name}`} className="[&_[cmdk-group-heading]]:label [&_[cmdk-group-heading]]:px-3 [&_[cmdk-group-heading]]:py-2">
              {Array.from({ length: run.data.pages }, (_, i) => (
                <Command.Item key={i} value={`page ${i + 1}`} className={item} onSelect={() => go(`/runs/${run.data?.run_id}/pages/${i + 1}`)}>
                  <ScanLine className="h-4 w-4" strokeWidth={1.5} />Page <span className="mono">{i + 1}</span>
                </Command.Item>
              ))}
            </Command.Group>
          )}
          {obs.data && obs.data.length > 0 && (
            <Command.Group heading="Obligations" className="[&_[cmdk-group-heading]]:label [&_[cmdk-group-heading]]:px-3 [&_[cmdk-group-heading]]:py-2">
              {obs.data.map((o) => (
                <Command.Item key={o.id} value={`${o.id} ${o.obligation_id} ${o.clause_id ?? ''} ${o.subject ?? ''}`} className={item} onSelect={() => go(`/runs/${runId}/obligations/${o.id}`)}>
                  <FileSearch className="h-4 w-4 shrink-0" strokeWidth={1.5} />
                  <span className="mono shrink-0">{o.id}</span>
                  <span className="mono truncate text-xs text-ink-2">{o.clause_id}</span>
                </Command.Item>
              ))}
            </Command.Group>
          )}
          <Command.Group heading="Runs" className="[&_[cmdk-group-heading]]:label [&_[cmdk-group-heading]]:px-3 [&_[cmdk-group-heading]]:py-2">
            {runs.data?.items.map((r) => (
              <Command.Item key={r.run_id} value={`${r.display_name} ${r.check_id} ${r.run_id}`} className={item} onSelect={() => go(r.status === 'succeeded' ? `/runs/${r.run_id}` : `/runs/${r.run_id}/live`)}>
                <span className="truncate">{r.display_name}</span>
                <span className="mono ml-auto shrink-0 text-xs text-ink-2">{r.check_id}</span>
              </Command.Item>
            ))}
          </Command.Group>
        </Command.List>
      </div>
    </Command.Dialog>
  );
}

// ------------------------------------------------------------------ shortcuts sheet

const SHORTCUTS: [string, string][] = [
  ['⌘ K / Ctrl K', 'Command palette'],
  ['Esc', 'Zoom out one level'],
  ['← / →', 'Previous / next page or obligation'],
  ['?', 'This sheet'],
];

function Shortcuts({ open, onOpenChange }: { open: boolean; onOpenChange: (v: boolean) => void }) {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-[90] bg-ink/10 backdrop-blur-[2px]" />
        <Dialog.Content className="glass fixed left-1/2 top-1/2 z-[91] w-[420px] -translate-x-1/2 -translate-y-1/2 rounded-panel p-6">
          <Dialog.Title className="text-xl">Keyboard</Dialog.Title>
          <Dialog.Description className="sr-only">Keyboard shortcuts</Dialog.Description>
          <dl className="mt-4 space-y-2">
            {SHORTCUTS.map(([k, v]) => (
              <div key={k} className="flex items-center justify-between text-sm">
                <dt><Kbd>{k}</Kbd></dt>
                <dd className="text-ink-2">{v}</dd>
              </div>
            ))}
          </dl>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

// ------------------------------------------------------------------ top bar + keyboard

function UserMenu() {
  const { user, logout } = useAuth();
  const nav = useNavigate();
  if (!user) return null;
  return (
    <Dropdown.Root>
      <Dropdown.Trigger className="glass flex h-9 items-center gap-2 rounded-chip px-2.5" aria-label="Account menu">
        <span className="grad-fill flex h-6 w-6 items-center justify-center rounded-full text-xs font-medium text-white">{user.name.slice(0, 1)}</span>
        <span className="hidden text-sm lg:block">{user.name}</span>
      </Dropdown.Trigger>
      <Dropdown.Portal>
        <Dropdown.Content align="end" sideOffset={8} className="glass z-[70] min-w-[240px] rounded-card p-1.5">
          <div className="px-3 py-2">
            <div className="text-sm text-ink">{user.name}</div>
            <div className="mono text-xs text-ink-2">{user.email}</div>
            <div className="mono mt-1 text-xs text-ink-2">role={user.role}</div>
          </div>
          <Dropdown.Separator className="my-1 h-px bg-hair" />
          <Dropdown.Item onSelect={() => void logout().then(() => nav('/signin', { replace: true, state: null }))} className="flex cursor-pointer items-center gap-2 rounded-chip px-3 py-2 text-sm outline-none data-[highlighted]:bg-white/80">
            <LogOut className="h-4 w-4" strokeWidth={1.5} /> Sign out
          </Dropdown.Item>
        </Dropdown.Content>
      </Dropdown.Portal>
    </Dropdown.Root>
  );
}

export function TopBar() {
  const nav = useNavigate();
  const loc = useLocation();
  const [palette, setPalette] = useState(false);
  const [keys, setKeys] = useState(false);
  const typing = useRef(false);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      typing.current = t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable;
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setPalette((v) => !v);
        return;
      }
      if (typing.current) return;
      if (e.key === '?') setKeys(true);
      if (e.key === 'Escape' && !palette && !keys && !document.querySelector('[role="dialog"]')) {
        const up = parentOf(loc.pathname);
        if (up) nav(up);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [loc.pathname, nav, palette, keys]);

  return (
    <header className="relative z-40 flex h-16 shrink-0 items-center gap-4 px-6">
      <Link to="/" className="flex shrink-0 items-baseline gap-1.5" aria-label="circular studio — Command Center">
        <span className="text-lg font-medium tracking-[-0.02em]">circular</span>
        <span className="grad-text text-lg font-medium tracking-[-0.02em]">studio</span>
      </Link>
      <div className="h-5 w-px bg-hair" aria-hidden />
      <div className="min-w-0 flex-1"><Crumbs /></div>
      <RunSwitcher />
      <button type="button" onClick={() => setPalette(true)} className="glass flex h-9 items-center gap-2 rounded-chip px-3 text-sm text-ink-2" aria-label="Open command palette">
        <Search className="h-4 w-4" strokeWidth={1.5} aria-hidden /> <Kbd>⌘K</Kbd>
      </button>
      <Btn kind="grad" icon={Plus} onClick={() => nav('/new')}>New analysis</Btn>
      <UserMenu />
      <Palette open={palette} onOpenChange={setPalette} />
      <Shortcuts open={keys} onOpenChange={setKeys} />
    </header>
  );
}

// ------------------------------------------------------------------ scene frame

/** Full-viewport scene. The page never scrolls; children scroll inside their own panels. */
export function Scene({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={clsx('absolute inset-0 flex flex-col overflow-hidden px-6 pb-5', className)}>{children}</div>;
}

export function useParamsRun(): string {
  return useParams().id ?? '';
}

export function SceneTitle({ eyebrow, title, right }: { eyebrow?: ReactNode; title: ReactNode; right?: ReactNode }) {
  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="mb-4 flex shrink-0 items-end justify-between gap-6">
      <div className="min-w-0">
        {eyebrow && <div className="label mb-1">{eyebrow}</div>}
        <h1 className="truncate text-xl">{title}</h1>
      </div>
      {right && <div className="flex shrink-0 items-center gap-2">{right}</div>}
    </motion.div>
  );
}
