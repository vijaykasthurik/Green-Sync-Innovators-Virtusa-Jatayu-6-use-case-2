import * as Dialog from '@radix-ui/react-dialog';
import * as Dropdown from '@radix-ui/react-dropdown-menu';
import clsx from 'clsx';
import { Command } from 'cmdk';
import { motion } from 'framer-motion';
import { ChevronDown, FileSearch, LayoutGrid, LogOut, Plus, ScanLine, Search, X } from 'lucide-react';
import { useEffect, useRef, useState, type ReactNode, type RefObject } from 'react';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';
import { useRun, useRuns } from '@/api/queries';
import { useObligations } from '@/api/studio';
import { HOME_NAME } from '@/auth/access';
import { useAuth } from '@/auth/AuthContext';
import { Btn, Kbd, Wordmark } from '@/ui/kit';
import { RolloutStrip } from '@/components/RolloutStrip';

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

function PageTitle() {
  const loc = useLocation();
  const params = new URLSearchParams(loc.search);
  const { user } = useAuth();
  let title = user ? HOME_NAME[user.role] : '';
  if (loc.pathname === '/new') title = 'New analysis';
  else if (loc.pathname === '/dashboard') title = 'Demo dashboard';
  else if (loc.pathname === '/admin') title = 'Admin';
  else if (loc.pathname === '/users') title = 'Users';
  else if (loc.pathname === '/drafts') title = 'Rule drafts';
  else if (loc.pathname === '/design') title = 'Design system';
  else if (/^\/runs\/[^/]+\/live/.test(loc.pathname)) title = 'Live analysis';
  else if (/^\/runs\/[^/]+\/pages\//.test(loc.pathname)) title = 'Page inspector';
  else if (/^\/runs\/[^/]+/.test(loc.pathname)) {
    title = params.get('tab') === 'audit' ? 'Audit' : 'Review';
  }
  return (
    <span className="hidden truncate font-display text-[18px] font-medium text-ivory-light xl:block">
      {title}
    </span>
  );
}

// ------------------------------------------------------------------ run switcher (shared Dialog primitive)

function RunSwitcher() {
  const { user } = useAuth();
  const runs = useRuns({ page_size: 50 }, true);
  const nav = useNavigate();
  const loc = useLocation();
  const [open, setOpen] = useState(false);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const params = new URLSearchParams(loc.search);
  const current = params.get('run') ?? /^\/runs\/([^/]+)/.exec(loc.pathname)?.[1];
  const sel = runs.data?.items.find((r) => r.run_id === current) ?? runs.data?.items[0];

  useEffect(() => {
    setOpen(false);
  }, [loc.pathname, loc.search]);

  return (
    <Dialog.Root open={open} onOpenChange={setOpen}>
      <Dialog.Trigger asChild>
        <button
          ref={triggerRef}
          type="button"
          className="flex h-10 w-[180px] items-center gap-2.5 rounded-sm border border-ink-500 bg-ink-800 px-3.5 text-sm text-ivory-light transition-colors hover:bg-ink-700 xl:w-[260px] min-[1440px]:w-[360px]"
          title="Switch run"
          aria-expanded={open}
          aria-haspopup="menu"
        >
          <span className="label shrink-0 !text-[10px] !text-foam">Run</span>
          <span className="min-w-0 flex-1 truncate text-left text-ivory-light">{sel ? sel.display_name : 'No runs yet'}</span>
          <ChevronDown className="h-4 w-4 shrink-0 text-foam" strokeWidth={1.5} aria-hidden />
        </button>
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-[85] bg-ink/10" />
        <Dialog.Content
          onCloseAutoFocus={(e) => {
            e.preventDefault();
            triggerRef.current?.focus();
          }}
          className="glass fixed left-1/2 top-[80px] z-[86] w-[440px] max-w-[92vw] -translate-x-1/2 overflow-hidden rounded-card p-1.5 shadow-lift outline-none"
        >
          <div className="flex items-center justify-between border-b border-line/60 px-3 py-2">
            <Dialog.Title className="label !text-[11px]">Select run</Dialog.Title>
            <Dialog.Description className="sr-only">Choose an analysis run to inspect</Dialog.Description>
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="rounded-md p-1 text-ink-3 hover:bg-white/70 hover:text-ink"
              aria-label="Close run switcher"
            >
              <X className="h-3.5 w-3.5" strokeWidth={1.75} />
            </button>
          </div>
          <div role="menu" className="scroll-panel max-h-[60vh] p-1">
            {runs.data && runs.data.total > runs.data.items.length && (
              <div className="px-3 py-2 text-xs text-ink-3">Newest {runs.data.items.length} of {runs.data.total} runs. Older ones are not listed.</div>
            )}
            {runs.data?.items.length === 0 && <div className="px-3 py-2 text-sm text-ink-2">No runs yet</div>}
            {runs.data?.items.map((r) => (
              <button
                key={r.run_id}
                type="button"
                role="menuitem"
                onClick={() => {
                  setOpen(false);
                  // Only the analyst's home shows one run.
                  nav(loc.pathname === '/' && user?.role === 'analyst' ? `/?run=${r.run_id}` : `/runs/${r.run_id}`);
                }}
                className={clsx(
                  'flex w-full cursor-pointer items-center justify-between gap-3 rounded-chip px-3 py-2 text-left text-sm outline-none hover:bg-white/80 focus-visible:bg-white/80',
                  r.run_id === sel?.run_id && 'bg-white/70',
                )}
              >
                <span className="min-w-0">
                  <span className="block truncate text-ink">{r.display_name}</span>
                  <span className="mono block truncate text-xs text-ink-2">{r.check_id}</span>
                </span>
                <span className={clsx('mono shrink-0 text-xs', r.status === 'succeeded' ? 'text-ok-ink' : r.status === 'failed' ? 'text-bad-ink' : 'text-ink-2')}>
                  {r.status}
                </span>
              </button>
            ))}
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

// ------------------------------------------------------------------ ⌘K palette (shared Dialog primitive)

function Palette({
  open,
  onOpenChange,
  returnFocusRef,
}: {
  open: boolean;
  onOpenChange: (v: boolean) => void;
  returnFocusRef: RefObject<HTMLButtonElement | null>;
}) {
  const nav = useNavigate();
  const loc = useLocation();
  const runs = useRuns({ page_size: 100 });
  const runId = /^\/runs\/([^/]+)/.exec(loc.pathname)?.[1] ?? new URLSearchParams(loc.search).get('run') ?? undefined;
  const run = useRun(runId);
  const obs = useObligations(runId, run.data?.status);
  const { user, can } = useAuth();
  const [query, setQuery] = useState('');
  useEffect(() => {
    if (!open) setQuery('');
  }, [open]);
  const go = (to: string) => {
    onOpenChange(false);
    nav(to);
  };
  const item = 'flex cursor-pointer items-center gap-3 rounded-chip px-3 py-2 text-sm text-ink aria-selected:bg-white/80';

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-[90] bg-ink/10" />
        <Dialog.Content
          onCloseAutoFocus={(e) => {
            e.preventDefault();
            returnFocusRef.current?.focus();
          }}
          className="glass fixed left-1/2 top-[14vh] z-[91] w-[640px] max-w-[92vw] -translate-x-1/2 overflow-hidden rounded-panel shadow-lift outline-none"
        >
          <Dialog.Title className="sr-only">Command palette</Dialog.Title>
          <Dialog.Description className="sr-only">Jump to a run, page, obligation, clause id or action</Dialog.Description>
          {/* The list picks its selection once. When the obligations arrive late it must pick again,
              or Enter opens whatever matched before they did. */}
          <Command key={obs.data ? 'listed' : 'waiting'} label="Command palette">
            <div className="flex items-center gap-3 border-b border-white/70 px-4">
              <Search className="h-4 w-4 shrink-0 text-ink-2" strokeWidth={1.5} aria-hidden />
              <Command.Input
                autoFocus
                value={query}
                onValueChange={setQuery}
                placeholder="Jump to a run, page, obligation, clause id or action…"
                className="h-12 w-full bg-transparent text-base outline-none placeholder:text-ink-3 focus:outline-none focus:shadow-none"
              />
              <Kbd>esc</Kbd>
              <button
                type="button"
                onClick={() => onOpenChange(false)}
                className="rounded-md p-1.5 text-ink-3 hover:bg-white/70 hover:text-ink"
                aria-label="Close command palette"
              >
                <X className="h-4 w-4" strokeWidth={1.75} />
              </button>
            </div>
            <Command.List className="scroll-panel max-h-[52vh] p-2">
              <Command.Empty className="px-3 py-6 text-center text-sm text-ink-2">No match</Command.Empty>
              <Command.Group heading="Actions" className="[&_[cmdk-group-heading]]:label [&_[cmdk-group-heading]]:px-3 [&_[cmdk-group-heading]]:py-2">
                <Command.Item className={item} onSelect={() => go('/')}><LayoutGrid className="h-4 w-4" strokeWidth={1.5} />{user ? HOME_NAME[user.role] : 'Home'}</Command.Item>
                {can('start_run') && (
                  <Command.Item className={item} onSelect={() => go('/new')}><Plus className="h-4 w-4" strokeWidth={1.5} />New analysis</Command.Item>
                )}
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
                {runs.data && runs.data.total > runs.data.items.length && (
                  <div className="px-3 py-2 text-xs text-ink-3">Newest {runs.data.items.length} of {runs.data.total} runs. Older ones are not listed.</div>
                )}
                {runs.data?.items.map((r) => (
                  <Command.Item key={r.run_id} value={`${r.display_name} ${r.check_id} ${r.run_id}`} className={item} onSelect={() => go(r.status === 'succeeded' ? `/runs/${r.run_id}` : `/runs/${r.run_id}/live`)}>
                    <span className="truncate">{r.display_name}</span>
                    <span className="mono ml-auto shrink-0 text-xs text-ink-2">{r.check_id}</span>
                  </Command.Item>
                ))}
              </Command.Group>
            </Command.List>
          </Command>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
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
        <Dialog.Overlay className="fixed inset-0 z-[90] bg-ink/10" />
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
      <Dropdown.Trigger className="flex h-10 items-center gap-2.5 rounded-sm border border-ink-500 bg-ink-800 px-3 text-ivory-light transition-colors hover:bg-ink-700" aria-label="Account menu">
        <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-yellow text-xs font-semibold text-black">{user.name.slice(0, 1)}</span>
        <span className="hidden text-sm min-[1440px]:block">{user.name}</span>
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
  const { user, can } = useAuth();
  const isSigner = user?.role === 'compliance' || user?.role === 'risk' || user?.role === 'it';
  const [palette, setPalette] = useState(false);
  const [keys, setKeys] = useState(false);
  const searchBtnRef = useRef<HTMLButtonElement>(null);

  const stateRef = useRef({ nav, pathname: loc.pathname, palette, keys });
  stateRef.current = { nav, pathname: loc.pathname, palette, keys };

  // Close palette on route change
  useEffect(() => {
    setPalette(false);
  }, [loc.pathname, loc.search]);

  // Single global keyboard listener (registered once, cleaned up on unmount)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const s = stateRef.current;
      const t = e.target as HTMLElement;
      const typing = t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable;
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setPalette((v) => !v);
        return;
      }
      if (typing) return;
      if (e.key === '?') setKeys(true);
      if (e.key === 'Escape' && !s.palette && !s.keys && !document.querySelector('[role="dialog"]')) {
        const up = parentOf(s.pathname);
        if (up) s.nav(up);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  return (
    <header className="on-dark sticky top-0 z-40 h-[72px] shrink-0 border-b border-ink-500 bg-ink-900 text-ivory-light">
      <div className="mx-auto flex h-full w-full max-w-[1440px] items-center justify-between gap-2 px-4 xl:gap-4 xl:px-10">
        {/* Left: product wordmark + divider + page title */}
        <div className="flex min-w-0 shrink-0 items-center gap-3 xl:gap-4">
          <Wordmark size="lg" align="left" to="/" />
          <div className="hidden h-6 w-px bg-ink-500 xl:block" aria-hidden />
          <PageTitle />
        </div>

        {/* Centre: Run switcher + Search/⌘K button (hidden for Gate 2 signers per flow.md) */}
        {!isSigner && (
          <div className="flex shrink-0 items-center gap-3">
            <RunSwitcher />
            <button
              ref={searchBtnRef}
              type="button"
              onClick={() => setPalette(true)}
              className="flex h-10 items-center gap-2 rounded-sm border border-ink-500 bg-ink-800 px-3 text-sm text-ivory-light transition-colors hover:bg-ink-700"
              aria-label="Open command palette"
            >
              <Search className="h-4 w-4 shrink-0 text-foam" strokeWidth={1.5} aria-hidden />
              <span className="mono rounded border border-ink-500 bg-ink-700 px-1.5 py-0.5 text-[11px] text-ivory-light">⌘K</span>
            </button>
          </div>
        )}

        {/* Right: Role-appropriate links + User chip (API stays the only enforcer) */}
        <div className="flex shrink-0 items-center gap-3">
          {isSigner ? (
            <Link
              to="/"
              className="rounded-sm px-2.5 py-1.5 text-xs font-medium text-foam transition-colors hover:text-ivory-light"
            >
              Home
            </Link>
          ) : (
            <>
              <Link
                to="/dashboard"
                className="hidden rounded-sm px-1.5 py-1.5 text-xs font-medium xl:px-2.5 text-foam transition-colors hover:text-ivory-light lg:inline-flex"
              >
                Dashboard
              </Link>
              {can('draft_rule') && (
                <Link
                  to="/drafts"
                  className="hidden rounded-sm px-1.5 py-1.5 text-xs font-medium xl:px-2.5 text-foam transition-colors hover:text-ivory-light lg:inline-flex"
                >
                  Drafts
                </Link>
              )}
              {can('report_issue') && (
                <Link
                  to="/users"
                  className="hidden rounded-sm px-1.5 py-1.5 text-xs font-medium xl:px-2.5 text-foam transition-colors hover:text-ivory-light lg:inline-flex"
                >
                  Users
                </Link>
              )}
              {can('move_rollout') && (
                <Link
                  to="/admin"
                  className="hidden rounded-sm px-1.5 py-1.5 text-xs font-medium xl:px-2.5 text-foam transition-colors hover:text-ivory-light lg:inline-flex"
                >
                  Admin
                </Link>
              )}
              {can('start_run') && (
                <Btn kind="solid" className="!border-ink-500 !bg-ink-800 !text-ivory-light hover:!bg-ink-700" icon={Plus} onClick={() => nav('/new')}>
                  <span className="max-xl:sr-only">New analysis</span>
                </Btn>
              )}
            </>
          )}
          <UserMenu />
        </div>
      </div>

      <Palette open={palette} onOpenChange={setPalette} returnFocusRef={searchBtnRef} />
      <Shortcuts open={keys} onOpenChange={setKeys} />
    </header>
  );
}

const DEMO_ROUTES = ['/dashboard', '/admin', '/users'];

export function DemoRolloutStrip() {
  const loc = useLocation();
  if (!DEMO_ROUTES.includes(loc.pathname)) return null;
  return <RolloutStrip initialState={null} />;
}

// ------------------------------------------------------------------ scene frame

/** Page-scrolling shell: starts 24px below the sticky navbar, grows with content. */
export function AppShell({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={clsx('w-full px-6 pb-12 pt-6', className)}>{children}</div>;
}

/** Scene wrapper: defaults to AppShell (page scroll); pass fixed for Live analysis viewport lock. */
export function Scene({ children, className, fixed }: { children: ReactNode; className?: string; fixed?: boolean }) {
  if (fixed) {
    return (
      <div className={clsx('flex h-[calc(100vh-72px)] flex-col overflow-hidden px-6 pb-5 pt-4', className)}>
        {children}
      </div>
    );
  }
  return <AppShell className={className}>{children}</AppShell>;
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
