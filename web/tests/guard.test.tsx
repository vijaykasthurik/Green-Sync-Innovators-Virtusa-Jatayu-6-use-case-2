import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { AreaName, Role } from '@/auth/access';
import { AuthProvider } from '@/auth/AuthContext';
import { Guard } from '@/auth/Guard';

const ROLES: Role[] = ['viewer', 'compliance', 'risk', 'it', 'analyst', 'approver', 'admin'];

function Where() {
  const loc = useLocation();
  return <output data-testid="where">{`${loc.pathname}${loc.search} from=${(loc.state as { from?: string } | null)?.from ?? '-'}`}</output>;
}

function open(role: Role | null, area: AreaName, url: string) {
  const user = role && { id: 'u-1', email: 'a@bank.test', name: 'Asha Menon', role };
  const pageLoaded = vi.fn();
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL) =>
      String(input).includes('/api/auth/logout')
        ? new Response(null, { status: 204 })
        : new Response(JSON.stringify({ user, csrf: 'x' }), { status: 200, headers: { 'Content-Type': 'application/json' } }),
    ),
  );
  function Page() {
    pageLoaded();
    return <p>the page</p>;
  }
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[url]}>
        <AuthProvider>
          <Where />
          <Routes>
            <Route path="/signin" element={<p>sign in</p>} />
            <Route path="/" element={<p>home</p>} />
            <Route path="*" element={<Guard area={area} loading={<p>loading</p>}><Page /></Guard>} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return pageLoaded;
}

afterEach(() => vi.unstubAllGlobals());

describe('guarded pages', () => {
  it.each(ROLES)('/admin for %s', async (role) => {
    const pageLoaded = open(role, 'admin', '/admin?x=1');
    if (role === 'admin') {
      expect(await screen.findByText('the page')).toBeInTheDocument();
      return;
    }
    expect(await screen.findByRole('heading', { name: 'This area is for admins' })).toBeInTheDocument();
    expect(screen.getByText(`You are signed in as Asha Menon (${role}).`)).toBeInTheDocument();
    expect(screen.getByTestId('where')).toHaveTextContent('/admin?x=1');
    expect(pageLoaded).not.toHaveBeenCalled();
  });

  it.each(ROLES)('/new for %s', async (role) => {
    open(role, 'newAnalysis', '/new');
    const allowed = ['analyst', 'approver', 'admin'].includes(role);
    const shown = allowed
      ? await screen.findByText('the page')
      : await screen.findByRole('heading', { name: 'This area is for analysts, approvers and admins' });
    expect(shown).toBeInTheDocument();
  });

  it.each(ROLES)('/users for %s (admin rail only)', async (role) => {
    const pageLoaded = open(role, 'users', '/users');
    if (role === 'admin') {
      expect(await screen.findByText('the page')).toBeInTheDocument();
      return;
    }
    expect(await screen.findByRole('heading', { name: 'This area is for admins' })).toBeInTheDocument();
    expect(pageLoaded).not.toHaveBeenCalled();
  });

  it('sends a signed-out person to sign-in and remembers the page', async () => {
    open(null, 'admin', '/admin?x=1');
    expect(await screen.findByText('sign in')).toBeInTheDocument();
    expect(screen.getByTestId('where')).toHaveTextContent('/signin from=/admin?x=1');
  });

  it('goes home on request', async () => {
    open('viewer', 'admin', '/admin');
    await userEvent.click(await screen.findByRole('button', { name: 'Go to my work' }));
    expect(screen.getByText('home')).toBeInTheDocument();
  });

  it('changing account keeps the page the person came for', async () => {
    open('viewer', 'admin', '/admin?x=1');
    await userEvent.click(await screen.findByRole('button', { name: 'Sign in as someone else' }));
    expect(await screen.findByText('sign in')).toBeInTheDocument();
    expect(screen.getByTestId('where')).toHaveTextContent('/signin from=/admin?x=1');
  });
});
