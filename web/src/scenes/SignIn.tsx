import { motion } from 'framer-motion';
import { useState, type FormEvent } from 'react';
import { Navigate, useLocation, useNavigate } from 'react-router-dom';
import { isApiError } from '@/api/client';
import { useAuth } from '@/auth/AuthContext';
import { EASE } from '@/lib/motion';
import { Btn, Glass } from '@/ui/kit';

export function SignIn() {
  const { user, login } = useAuth();
  const nav = useNavigate();
  const loc = useLocation();
  const from = (loc.state as { from?: string } | null)?.from ?? '/';
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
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

  const field = 'h-11 w-full rounded-chip border border-white/80 bg-white/70 px-3 text-base outline-none transition focus:border-g2';
  return (
    <div className="flex h-full items-center justify-center px-6">
      <motion.div initial={{ opacity: 0, y: 12, filter: 'blur(8px)' }} animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }} transition={{ duration: 0.6, ease: EASE }} className="w-full max-w-[420px]">
        <div className="mb-8 text-center">
          <div className="text-3xl font-light tracking-[-0.03em]">
            circular <span className="grad-text">studio</span>
          </div>
          <p className="mt-2 text-sm text-ink-2">Regulatory circular → obligations → policy &amp; rule drift</p>
        </div>
        <Glass className="p-7">
          <form onSubmit={submit} noValidate className="space-y-5">
            <div>
              <label htmlFor="email" className="label mb-2 block">E-mail</label>
              <input id="email" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} className={field} aria-invalid={!!error} />
            </div>
            <div>
              <label htmlFor="password" className="label mb-2 block">Password</label>
              <input id="password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} className={field} aria-invalid={!!error} aria-describedby={error ? 'err' : undefined} />
            </div>
            {error && <p id="err" role="alert" className="rounded-chip border border-[#FECACA] bg-[#FEF2F2] px-3 py-2 text-sm text-[#B91C1C]">{error}</p>}
            <Btn kind="grad" type="submit" busy={busy} className="w-full">Sign in</Btn>
          </form>
        </Glass>
      </motion.div>
    </div>
  );
}
