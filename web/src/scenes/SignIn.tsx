import { motion } from 'framer-motion';
import { Eye, EyeOff, Loader2 } from 'lucide-react';
import { useState, type CSSProperties, type FormEvent } from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { isApiError } from '@/api/client';
import { useAuth } from '@/auth/AuthContext';
import { useReducedMotionPref } from '@/lib/env';
import { EASE } from '@/lib/motion';
import { PALETTE } from '@/theme/palette';
import { usePreloaderGone } from './Preloader';

const C = PALETTE.signIn;
const COLOURS = {
  '--heading': C.heading,
  '--label': C.label,
  '--muted': C.muted,
  '--pine': C.pine,
  '--field-edge': C.fieldEdge,
  '--placeholder': C.placeholder,
  '--error': C.error,
  '--on-pine': C.card,
  backgroundColor: C.page,
} as CSSProperties;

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

  const fieldWrap =
    'flex h-12 w-full items-center gap-2 rounded-[12px] border border-[color:var(--field-edge)] px-4 transition-shadow duration-150 hover:border-[color:var(--label)] focus-within:border-[color:var(--pine)] focus-within:ring-2 focus-within:ring-[color:var(--pine)]';
  const fieldInput =
    'h-full w-full bg-transparent text-[15px] text-[color:var(--label)] placeholder:text-[color:var(--placeholder)] placeholder:opacity-100 focus:outline-none';
  const fieldLabel = 'mb-2 block text-[13px] font-medium text-[color:var(--label)]';

  return (
    <div className="flex min-h-screen items-center justify-center px-4 py-10" style={COLOURS}>
      {preloaderGone && (
        <motion.div
          initial={still ? false : { opacity: 0, y: 8 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.4, ease: EASE }}
          data-signin-card="true"
          className="w-full max-w-[380px] rounded-[18px] border px-6 py-10 shadow-lift min-[360px]:px-[34px]"
          style={{ backgroundColor: C.card, borderColor: C.cardEdge }}
        >
          <div className="mb-8 text-center">
            <p className="font-display font-bold text-[color:var(--pine)] motion-safe:animate-pulse">
              <span className="block pl-[0.14em] text-[28px] leading-none tracking-[0.14em]">VINCARA</span>{' '}
              <span className="mt-2.5 block pl-[0.4em] text-[15px] font-medium leading-none tracking-[0.4em]">OS</span>
            </p>
            <h1 className="mt-9 font-display text-[36px] font-medium leading-none tracking-[-0.02em] text-[color:var(--heading)]">
              Welcome
            </h1>
            <p className="mt-3 text-sm text-[color:var(--muted)]">Circular in. Verified rule out.</p>
          </div>

          <form onSubmit={submit} noValidate className="space-y-5">
            <div>
              <label htmlFor="email" className={fieldLabel}>
                Email
              </label>
              <div className={fieldWrap}>
                <input
                  id="email"
                  type="email"
                  autoComplete="username"
                  placeholder="name@company.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className={fieldInput}
                  aria-invalid={!!error}
                />
              </div>
            </div>

            <div>
              <label htmlFor="password" className={fieldLabel}>
                Password
              </label>
              <div className={fieldWrap}>
                <input
                  id="password"
                  type={showPw ? 'text' : 'password'}
                  autoComplete="current-password"
                  placeholder="••••••••"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className={fieldInput}
                  aria-invalid={!!error}
                  aria-describedby={error ? 'err' : undefined}
                />
                <button
                  type="button"
                  onClick={() => setShowPw((v) => !v)}
                  className="-mr-1.5 rounded-md p-1.5 text-[color:var(--label)] transition-colors hover:text-[color:var(--pine)]"
                  aria-label={showPw ? 'Hide secret' : 'Show secret'}
                >
                  {showPw ? <EyeOff className="h-4 w-4" strokeWidth={1.75} /> : <Eye className="h-4 w-4" strokeWidth={1.75} />}
                </button>
              </div>
              {error && (
                <p id="err" role="alert" className="mt-2 text-sm font-medium text-[color:var(--error)]">
                  {error}
                </p>
              )}
            </div>

            <button
              type="submit"
              disabled={busy}
              aria-busy={busy || undefined}
              className="flex !mt-7 h-12 w-full items-center justify-center gap-2 rounded-[12px] bg-[color:var(--pine)] text-[15px] font-medium text-[color:var(--on-pine)] transition-colors duration-150 hover:bg-[color:var(--heading)] focus-visible:outline-[color:var(--pine)] disabled:cursor-not-allowed disabled:bg-[color:var(--label)]"
            >
              {busy && <Loader2 className="h-4 w-4 animate-spin" strokeWidth={1.75} aria-hidden />}
              <span>Sign in</span>
            </button>
          </form>

          <p className="mt-8 text-center text-[13px] text-[color:var(--muted)]">Need an account? Ask your administrator.</p>
        </motion.div>
      )}
    </div>
  );
}
