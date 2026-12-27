import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import type { Role } from '@/auth/access';
import RoleDashboard from '@/scenes/RoleDashboard';
import { SideNav, TopBar } from '@/shell/Shell';

const authState = vi.hoisted(() => ({
  user: { id: 'u-1', email: 'susai@gmail.com', name: 'Susai', role: 'analyst' as Role },
}));

vi.mock('@/auth/AuthContext', () => ({
  useAuth: () => ({
    user: authState.user,
    loading: false,
    can: () => false,
    login: vi.fn(),
    logout: vi.fn(),
  }),
}));

vi.mock('@/api/client', () => ({
  api: vi.fn(async (url: string) => {
    if (url.startsWith('/api/runs')) return { items: [], total: 0 };
    if (url === '/api/rules') return { items: [] };
    if (url === '/api/overview/paths') return { items: [] };
    if (url === '/api/overview/changes') return { items: [], unreadable: [] };
    if (url === '/api/overview/rollouts') return { items: [] };
    if (url === '/api/gate2/waiting') return { items: [] };
    if (url === '/api/admin/dashboard') {
      return {
        pending_updates: { value: [], reason: null },
        rulebook_source: { value: { connected: false }, reason: null },
        comparison: { value: null, reason: 'No completed run' },
        stages: { value: null, reason: 'No active rollout' },
        rollout: { value: null, reason: 'No active rollout' },
        open_issues: { value: [], reason: null },
        gate2: { value: null, reason: null },
        monitors: {
          value: {
            status: 'unknown',
            summary: '1 unknown',
            monitors: [{ name: 'shadow', status: 'unknown', reason: 'No shadow traffic yet' }],
          },
          reason: null,
        },
      };
    }
    return {};
  }),
  isApiError: () => false,
}));

function show(ui: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('RoleDashboard & Shell', () => {
  it.each<[Role, string]>([
    ['analyst', 'Analysis & authoring'],
    ['approver', 'Change decisions'],
    ['compliance', 'Compliance Gate 2 sign-off'],
    ['risk', 'Risk Gate 2 sign-off'],
    ['it', 'IT Gate 2 sign-off'],
    ['admin', 'Rollout, monitors & governance'],
    ['viewer', 'Read-only compliance overview'],
  ])('renders dedicated dashboard for %s', async (role, heading) => {
    authState.user = { id: `u-${role}`, email: `${role}@gmail.com`, name: role, role };
    show(<RoleDashboard />);
    expect(await screen.findByRole('heading', { name: heading })).toBeInTheDocument();
  });

  it('TopBar renders only Search and signed-in user name', () => {
    authState.user = { id: 'u-1', email: 'susai@gmail.com', name: 'Susai', role: 'analyst' };
    show(<TopBar />);
    expect(screen.getByRole('button', { name: 'Open command palette' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Account menu' })).toHaveTextContent('Susai');
    expect(screen.queryByRole('link', { name: 'Dashboard' })).toBeNull();
    expect(screen.queryByRole('link', { name: 'Drafts' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'New analysis' })).toBeNull();
  });

  it('SideNav is closed by default, opens/closes by click and Escape, and filters by roleCan', async () => {
    localStorage.clear();
    authState.user = { id: 'u-v', email: 'maadu.viewer@gmail.com', name: 'Maadu', role: 'viewer' };
    show(<SideNav />);

    const toggle = screen.getByRole('button', { name: 'Open navigation' });
    expect(toggle).toHaveAttribute('aria-expanded', 'false');

    await userEvent.click(toggle);
    expect(screen.getByRole('button', { name: 'Close navigation' })).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByRole('link', { name: 'Dashboard' })).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'New analysis' })).toBeNull();
    expect(screen.queryByRole('link', { name: 'Admin' })).toBeNull();
    expect(screen.queryByRole('link', { name: 'Policies' })).toBeNull();

    await userEvent.keyboard('{Escape}');
    expect(screen.getByRole('button', { name: 'Open navigation' })).toHaveFocus();
  });

  it('SideNav still renders if localStorage throws', () => {
    const spy = vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    authState.user = { id: 'u-1', email: 'susai@gmail.com', name: 'Susai', role: 'analyst' };
    show(<SideNav />);
    expect(screen.getByRole('button', { name: 'Open navigation' })).toBeInTheDocument();
    spy.mockRestore();
  });

  it.each<[Role, string[]]>([
    ['analyst', ['Home', 'New analysis', 'Runs', 'Dashboard']],
    ['approver', ['Home', 'New analysis', 'Drafts', 'Runs', 'Dashboard']],
    ['compliance', ['Sign', 'Runs', 'Dashboard']],
    ['risk', ['Sign', 'Runs', 'Dashboard']],
    ['it', ['Sign', 'Runs', 'Dashboard']],
    ['admin', ['Dashboard', 'Policies', 'Users', 'Runs']],
    ['viewer', ['Home', 'Runs', 'Dashboard']],
  ])('SideNav shows exact rail items for %s', async (role, expectedLabels) => {
    localStorage.clear();
    authState.user = { id: `u-rail-${role}`, email: `${role}@gmail.com`, name: role, role };
    show(<SideNav />);
    await userEvent.click(screen.getByRole('button', { name: 'Open navigation' }));
    const nav = screen.getByRole('navigation');
    const links = within(nav).getAllByRole('link').map((el) => el.textContent);
    expect(links).toEqual(expectedLabels);
  });
});
