import { motion } from 'framer-motion';
import { ArrowRight, Eye, EyeOff, Lock, Mail, ShieldCheck } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { Navigate, useLocation, useNavigate } from 'react-router-dom';
import { isApiError } from '@/api/client';
import { useAuth } from '@/auth/AuthContext';
import { EASE } from '@/lib/motion';
import { Btn, Glass, Wordmark } from '@/ui/kit';

export function SignIn() {
  const { user, login } = useAuth();
  const nav = useNavigate();
  const loc = useLocation();
  const from = (loc.state as { from?: string } | null)?.from ?? '/';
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
      nav(from, { replace: true });
    } catch (err) {
      setError(isApiError(err) ? err.message : 'Sign-in failed.');
    } finally {
      setBusy(false);
    }
  };

  const fieldWrap =
    'group flex h-11 w-full items-center gap-2.5 rounded-chip border border-line-strong bg-white px-3.5 transition-all duration-200 hover:border-brand-500/70 focus-within:border-brand-600 focus-within:shadow-focus';
  const fieldInput =
    'h-full w-full bg-transparent text-sm text-ink placeholder:text-ink-3/55 focus:outline-none focus:shadow-none';

  return (
    <div className="flex min-h-screen items-center justify-center px-6 py-10">
      <motion.div
        initial={{ opacity: 0, y: 12, filter: 'blur(8px)' }}
        animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
        transition={{ duration: 0.6, ease: EASE }}
        className="w-full max-w-[420px]"
      >
        <div className="mb-8 text-center">
          <div className="on-light relative z-20 inline-block">
            <Wordmark size="3xl" align="center" />
          </div>
          <p className="mt-2 font-sans text-sm text-ink-3">Circular in. Verified rule out.</p>
          <p className="mt-2 text-sm text-ink-3">Regulatory circular → obligations → policy &amp; rule drift</p>
        </div>

        <Glass className="border-line/80 bg-white/85 p-8 shadow-lift">
          <div className="mb-6">
            <h1 className="text-xl font-medium tracking-[-0.02em] text-ink">Sign in</h1>
            <p className="mt-1 text-sm text-ink-3">Use your workspace credentials to continue</p>
          </div>

          <form onSubmit={submit} noValidate className="space-y-4">
            <div>
              <label htmlFor="email" className="label mb-1.5 block">
                E-mail
              </label>
              <div className={fieldWrap}>
                <Mail className="h-4 w-4 shrink-0 text-ink-3 transition-colors group-focus-within:text-black" strokeWidth={1.75} aria-hidden />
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
              <label htmlFor="password" className="label mb-1.5 block">
                Password
              </label>
              <div className={fieldWrap}>
                <Lock className="h-4 w-4 shrink-0 text-ink-3 transition-colors group-focus-within:text-black" strokeWidth={1.75} aria-hidden />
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
                  className="rounded-md p-1 text-ink-3 transition-colors hover:text-ink"
                  aria-label={showPw ? 'Hide secret' : 'Show secret'}
                >
                  {showPw ? <EyeOff className="h-4 w-4" strokeWidth={1.75} /> : <Eye className="h-4 w-4" strokeWidth={1.75} />}
                </button>
              </div>
            </div>

            {error && (
              <p id="err" role="alert" className="rounded-chip border border-bad-border bg-bad-bg px-3 py-2 text-sm text-bad-ink">
                {error}
              </p>
            )}

            <Btn kind="primary" type="submit" busy={busy} className="mt-2 h-11 w-full">
              <span>Sign in</span>
              {!busy && <ArrowRight className="h-4 w-4" strokeWidth={1.75} aria-hidden />}
            </Btn>
          </form>

          <div className="mt-6 flex items-center justify-center gap-1.5 border-t border-hair pt-4 text-xs text-ink-3">
            <ShieldCheck className="h-3.5 w-3.5 text-black" strokeWidth={1.75} aria-hidden />
            <span>Protected session · Audit-logged access</span>
          </div>
        </Glass>
      </motion.div>
    </div>
  );
}
