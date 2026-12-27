import { useState, type FormEvent } from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { isApiError } from '@/api/client';
import { useAuth } from '@/auth/AuthContext';
import { AuthSectionOne } from '@/components/ui/auth-section-1';
import { useReducedMotionPref } from '@/lib/env';
import { usePreloaderGone } from './Preloader';

export function SignIn() {
  const { user, login } = useAuth();
  const still = useReducedMotionPref();
  const preloaderGone = usePreloaderGone();
  const loc = useLocation();
  const rawFrom = (loc.state as { from?: string } | null)?.from ?? '/';
  const from = rawFrom === '/signin' ? '/' : rawFrom;
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPw, setShowPw] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (user) return <Navigate to={from} replace />;
  if (!preloaderGone) return null;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!email.trim() || !password) return setError('Enter e-mail and password.');
    setBusy(true);
    try {
      await login(email.trim(), password);
      // Let the `if (user)` <Navigate> render perform a single redirect once AuthContext commits.
    } catch (err) {
      setError(isApiError(err) ? err.message : 'Sign-in failed.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthSectionOne
      email={email}
      password={password}
      showPw={showPw}
      error={error}
      busy={busy}
      still={still}
      onEmailChange={setEmail}
      onPasswordChange={setPassword}
      onToggleShowPw={() => setShowPw((v) => !v)}
      onSubmit={submit}
    />
  );
}
