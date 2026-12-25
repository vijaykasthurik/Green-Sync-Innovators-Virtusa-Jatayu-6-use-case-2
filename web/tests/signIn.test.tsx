import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { AuthProvider } from '@/auth/AuthContext';
import { PreloaderGate } from '@/scenes/Preloader';
import { SignIn } from '@/scenes/SignIn';

function show(ui = <SignIn />) {
  const qc = new QueryClient();
  qc.setQueryData(['me'], null);
  return render(
    <QueryClientProvider client={qc}>
      <AuthProvider>
        <MemoryRouter>{ui}</MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  );
}

describe('SignIn', () => {
  it('keeps what a password manager needs', async () => {
    show();
    expect(screen.getByLabelText('Email')).toHaveAttribute('type', 'email');
    expect(screen.getByLabelText('Email')).toHaveAttribute('autocomplete', 'username');
    const pw = screen.getByLabelText('Password');
    expect(pw).toHaveAttribute('type', 'password');
    expect(pw).toHaveAttribute('autocomplete', 'current-password');
    await userEvent.click(screen.getByRole('button', { name: 'Show secret' }));
    expect(pw).toHaveAttribute('type', 'text');
  });

  it('says what is wrong next to the field, and marks both fields', async () => {
    show();
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }));
    expect(screen.getByRole('alert')).toHaveTextContent('Enter e-mail and password.');
    expect(screen.getByLabelText('Email')).toHaveAttribute('aria-invalid', 'true');
    expect(screen.getByLabelText('Password')).toHaveAccessibleDescription('Enter e-mail and password.');
  });

  it('has no form until the preloader is gone', () => {
    show(<PreloaderGate path="/signin" session="out"><SignIn /></PreloaderGate>);
    expect(document.querySelector('[data-preloader]')).not.toBeNull();
    expect(screen.queryByLabelText('Email')).toBeNull();
  });

  it('keeps the background out of the way of clicks, keys and screen readers', () => {
    show();
    const bg = document.querySelector('[data-signin-background]');
    expect(bg).toHaveClass('pointer-events-none');
    expect(bg).toHaveAttribute('aria-hidden');
  });
});
