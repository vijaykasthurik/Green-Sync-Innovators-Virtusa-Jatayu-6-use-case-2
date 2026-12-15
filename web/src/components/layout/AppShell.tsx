import * as Dropdown from '@radix-ui/react-dropdown-menu';
import clsx from 'clsx';
import {
  BookOpen,
  ChevronsLeft,
  ChevronsRight,
  Database,
  FilePlus2,
  History,
  Home,
  LogOut,
  Search,
  ShieldCheck,
  User as UserIcon,
  WifiOff,
} from 'lucide-react';
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Link, NavLink, useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { useAuth } from '@/auth/AuthContext';
import { useRuns } from '@/api/queries';
import { Pill } from '@/components/ui';

const NAV = [
  { to: '/', label: 'Home', icon: Home, end: true },
  { to: '/new', label: 'New check', icon: FilePlus2 },
  { to: '/runs', label: 'Runs', icon: History },
  { to: '/reference', label: 'Reference data', icon: Database },
  { to: '/audit', label: 'Audit', icon: ShieldCheck },
  { to: '/how-it-works', label: 'How it works', icon: BookOpen },
];

function useSidebar(): [boolean, (v: boolean) => void] {
  const [collapsed, set] = useState(() => {
    try {
      return localStorage.getItem('cc.sidebar') === '1';
    } catch {
      return false;
    }
  });
  return [
    collapsed,
    (v) => {
      set(v);
      try {
        localStorage.setItem('cc.sidebar', v ? '1' : '0');
      } catch {
        /* storage unavailable */
      }
    },
  ];
}

export function OfflineBanner() {
  const health = useQuery({
    queryKey: ['health'],
    queryFn: async () => {
      const r = await fetch('/api/health', { cache: 'no-store' });
      if (!r.ok && r.status !== 503) throw new Error('down');
      return r.status;
    },
    refetchInterval: (q) => (q.state.status === 'error' ? 3000 : 30_000),
    retry: false,
  });
  const [online, setOnline] = useState(typeof navigator === 'undefined' ? true : navigator.onLine);
  useEffect(() => {
    const on = () => setOnline(true);
    const off = () => setOnline(false);
    window.addEventListener('online', on);
    window.addEventListener('offline', off);
    return () => {
      window.removeEventListener('online', on);
      window.removeEventListener('offline', off);
    };
  }, []);
  const down = !online || health.status === 'error' || health.data === 503;
  if (!down) return null;
  return (
    <div role="status" className="flex items-center justify-center gap-2 border-b border-review/20 bg-review-bg px-4 py-2 text-sm text-review">
      <WifiOff className="h-4 w-4" aria-hidden />
      {health.data === 503
        ? 'The service is starting up or not ready. Live checks resume when it is back.'
        : 'The service cannot be reached. Retrying automatically — live checks resume when it is back.'}
    </div>
  );
}

function GlobalSearch() {
  const [q, setQ] = useState('');
  const nav = useNavigate();
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === '/' && !(e.target instanceof HTMLInputElement) && !(e.target instanceof HTMLTextAreaElement)) {
        e.preventDefault();
        ref.current?.focus();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);
  return (
    <form
      role="search"
      onSubmit={(e) => {
        e.preventDefault();
        nav(`/runs?q=${encodeURIComponent(q.trim())}`);
      }}
      className="relative hidden w-full max-w-sm md:block"
    >
      <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-500" aria-hidden />
      <label htmlFor="global-search" className="sr-only">
        Search checks by circular name or Check ID
      </label>
      <input
        id="global-search"
        ref={ref}
        value={q}
        onChange={(e) => setQ(e.target.value)}
        placeholder="Search circulars or Check ID"
        className="h-9 w-full rounded-lg border border-line bg-white/80 pl-9 pr-10 text-sm placeholder:text-ink-500 focus:border-accent"
      />
      <kbd className="absolute right-2 top-1/2 -translate-y-1/2 rounded border border-line px-1.5 text-xs text-ink-500">/</kbd>
    </form>
  );
}

function RunChip() {
  const runs = useRuns({ page_size: 10 }, true);
  const active = runs.data?.items.find((r) => r.status === 'running' || r.status === 'starting');
  const queued = runs.data?.items.filter((r) => r.status === 'queued').length ?? 0;
  if (!active && !queued) return null;
  return (
    <Link to={active ? `/runs/${active.run_id}/live` : '/runs?status=queued'} className="hidden lg:block">
      <Pill tone="accent" tip={active ? `Checking ${active.display_name}` : 'Checks waiting to start'}>
        {active ? `Checking · ${active.display_name.slice(0, 24)}` : `${queued} waiting`}
      </Pill>
    </Link>
  );
}

function UserMenu() {
  const { user, logout } = useAuth();
  const nav = useNavigate();
  if (!user) return null;
  return (
    <Dropdown.Root>
      <Dropdown.Trigger className="flex items-center gap-2 rounded-lg px-2 py-1.5 hover:bg-subtle" aria-label="Account menu">
        <span className="flex h-8 w-8 items-center justify-center rounded-full bg-accent-soft text-sm font-semibold text-accent">
          {user.name.slice(0, 1).toUpperCase()}
        </span>
        <span className="hidden text-sm text-ink-700 sm:block">{user.name}</span>
      </Dropdown.Trigger>
      <Dropdown.Portal>
        <Dropdown.Content align="end" sideOffset={6} className="z-50 min-w-[220px] rounded-xl border border-line bg-white p-1.5 shadow-pop">
          <div className="px-3 py-2">
            <div className="text-sm font-medium text-ink-900">{user.name}</div>
            <div className="text-sm text-ink-500">{user.email}</div>
            <div className="mt-1 text-sm capitalize text-ink-500">Role: {user.role}</div>
          </div>
          <Dropdown.Separator className="my-1 h-px bg-line" />
          <Dropdown.Item
            onSelect={() => {
              void logout().then(() => nav('/signin', { replace: true, state: null }));
            }}
            className="flex cursor-pointer items-center gap-2 rounded-lg px-3 py-2 text-sm text-ink-700 outline-none data-[highlighted]:bg-subtle"
          >
            <LogOut className="h-4 w-4" aria-hidden /> Sign out
          </Dropdown.Item>
        </Dropdown.Content>
      </Dropdown.Portal>
    </Dropdown.Root>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const [collapsed, setCollapsed] = useSidebar();
  return (
    <div className="min-h-screen bg-bg">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-lg focus:bg-white focus:px-4 focus:py-2 focus:shadow-pop">
        Skip to content
      </a>
      <header className="glass sticky top-0 z-30 border-b border-line">
        <OfflineBanner />
        <div className="flex h-16 items-center gap-4 px-4 sm:px-6">
          <Link to="/" aria-label="Circular Check — home" className="flex items-center gap-2.5 font-semibold text-ink-900">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-accent text-white">
              <ShieldCheck className="h-4.5 w-4.5" aria-hidden />
            </span>
            <span className="hidden sm:block">Circular Check</span>
          </Link>
          <div className="flex flex-1 justify-center">
            <GlobalSearch />
          </div>
          <RunChip />
          <UserMenu />
        </div>
      </header>
      <div className="flex">
        <nav
          aria-label="Main"
          className={clsx(
            'sticky top-16 hidden h-[calc(100vh-4rem)] shrink-0 flex-col border-r border-line bg-subtle py-4 transition-[width] duration-200 md:flex',
            collapsed ? 'w-[68px]' : 'w-sidebar',
          )}
        >
          <ul className="flex-1 space-y-1 px-3">
            {NAV.map(({ to, label, icon: Icon, end }) => (
              <li key={to}>
                <NavLink
                  to={to}
                  end={end}
                  title={collapsed ? label : undefined}
                  className={({ isActive }) =>
                    clsx(
                      'flex h-10 items-center gap-3 rounded-lg px-3 text-base transition-colors',
                      isActive ? 'bg-accent-soft font-medium text-accent' : 'text-ink-700 hover:bg-white',
                    )
                  }
                >
                  <Icon className="h-[18px] w-[18px] shrink-0" aria-hidden />
                  <span className={clsx(collapsed && 'sr-only')}>{label}</span>
                </NavLink>
              </li>
            ))}
          </ul>
          <div className="px-3">
            <button
              type="button"
              onClick={() => setCollapsed(!collapsed)}
              className="flex h-9 w-full items-center gap-3 rounded-lg px-3 text-sm text-ink-500 hover:bg-white"
              aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            >
              {collapsed ? <ChevronsRight className="h-4 w-4" aria-hidden /> : <ChevronsLeft className="h-4 w-4" aria-hidden />}
              {!collapsed && 'Collapse'}
            </button>
          </div>
        </nav>
        <main id="main" className="min-w-0 flex-1 px-4 pb-28 pt-8 sm:px-8">
          <div className="mx-auto max-w-content">{children}</div>
        </main>
      </div>
      <MobileNav />
    </div>
  );
}

function MobileNav() {
  return (
    <nav aria-label="Main (mobile)" className="glass fixed inset-x-0 bottom-0 z-30 flex justify-around border-t border-line py-1.5 md:hidden">
      {NAV.slice(0, 5).map(({ to, label, icon: Icon, end }) => (
        <NavLink key={to} to={to} end={end} className={({ isActive }) => clsx('flex flex-col items-center gap-0.5 px-2 py-1 text-xs', isActive ? 'text-accent' : 'text-ink-500')}>
          <Icon className="h-5 w-5" aria-hidden />
          {label.split(' ')[0]}
        </NavLink>
      ))}
    </nav>
  );
}

export function UserBadge() {
  const { user } = useAuth();
  return user ? <UserIcon className="h-4 w-4" aria-label={user.name} /> : null;
}
