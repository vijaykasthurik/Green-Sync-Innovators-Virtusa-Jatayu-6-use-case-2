import { motion } from 'framer-motion';
import { Eye, EyeOff, Loader2 } from 'lucide-react';
import { useState, type CSSProperties, type FormEvent } from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { isApiError } from '@/api/client';
import { useAuth } from '@/auth/AuthContext';
import { useReducedMotionPref } from '@/lib/env';
import { EASE } from '@/lib/motion';
import { PALETTE } from '@/theme/palette';
import { Wordmark } from '@/ui/kit';
import LineSpiral from '@/ui/line-spiral/LineSpiral';
import { usePreloaderGone } from './Preloader';

const { background: LIGHTEST, wordmark: NAVY, shard: SLATE, hairline: MIST } = PALETTE.preloader;
const COLOURS = { '--navy': NAVY, '--slate': SLATE, '--mist': MIST, '--lightest': LIGHTEST } as CSSProperties;
const LIGHTS = [LIGHTEST, MIST, SLATE];
/** The light bands pass every 2.5s as supplied. At this rate it is about 22s. */
const TIME_SCALE = 0.11;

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
    'flex h-12 w-full items-center gap-2 rounded-[10px] border border-[rgba(52,58,64,0.6)] bg-white/70 px-4 transition-shadow duration-150 hover:border-[color:var(--slate)] focus-within:border-[color:var(--navy)] focus-within:ring-2 focus-within:ring-[color:var(--navy)]';
  const fieldInput =
    'h-full w-full bg-transparent text-[15px] text-[color:var(--navy)] placeholder:text-[color:var(--slate)] placeholder:opacity-80 focus:outline-none';
  const fieldLabel = 'mb-1.5 block text-[13px] font-medium text-[color:var(--slate)]';

  return (
    <div className="relative flex min-h-screen items-center justify-center px-4 py-10 sm:px-6" style={{ ...COLOURS, backgroundColor: NAVY }}>
      <div className="pointer-events-none absolute inset-0" aria-hidden data-signin-background="true">
        {/* Without WebGL this draws nothing and the navy field shows. Reduced motion gets one still frame. */}
        <LineSpiral
          key={String(still)}
          colors={LIGHTS}
          timeScale={TIME_SCALE}
          paused={still}
          intro={false}
          mouseInteraction={false}
          clickBurst={false}
          dpr={1}
        />
      </div>

      {preloaderGone && (
        <motion.div
          initial={still ? false : { opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.5, ease: EASE }}
          data-signin-card="true"
          className="relative w-full max-w-[420px] rounded-[20px] border border-white/60 px-4 py-6 shadow-lift min-[360px]:px-6 sm:p-9"
          style={{ backgroundColor: 'rgba(248, 249, 250, 0.82)', backdropFilter: 'blur(20px)', WebkitBackdropFilter: 'blur(20px)' }}
        >
          <div className="mb-8 text-center">
            <h1 className="sr-only">Sign in</h1>
            <div className="on-light relative z-20 inline-block">
              <Wordmark size="3xl" align="center" />
            </div>
            <p className="mt-2 text-sm text-[color:var(--slate)]">Circular in. Verified rule out.</p>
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
                  className="-mr-1.5 rounded-md p-1.5 text-[color:var(--slate)] transition-colors hover:text-[color:var(--navy)]"
                  aria-label={showPw ? 'Hide secret' : 'Show secret'}
                >
                  {showPw ? <EyeOff className="h-4 w-4" strokeWidth={1.75} /> : <Eye className="h-4 w-4" strokeWidth={1.75} />}
                </button>
              </div>
              {error && (
                <p id="err" role="alert" className="mt-2 text-sm font-medium text-bad-ink">
                  {error}
                </p>
              )}
            </div>

            <button
              type="submit"
              disabled={busy}
              aria-busy={busy || undefined}
              className="flex h-12 w-full items-center justify-center gap-2 rounded-[10px] bg-[color:var(--navy)] text-[15px] font-medium text-[color:var(--lightest)] transition-colors duration-150 hover:bg-[color:var(--slate)] disabled:cursor-not-allowed disabled:bg-[color:var(--slate)]"
            >
              {busy && <Loader2 className="h-4 w-4 animate-spin" strokeWidth={1.75} aria-hidden />}
              <span>Sign in</span>
            </button>
          </form>
        </motion.div>
      )}
    </div>
  );
}
