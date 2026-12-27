import { GrainGradient } from '@paper-design/shaders-react';
import { motion } from 'framer-motion';
import { ArrowRight, Eye, EyeOff, Loader2, Lock, Mail, ShieldCheck } from 'lucide-react';
import { useMemo, useState, type CSSProperties, type FormEvent } from 'react';
import { EASE } from '@/lib/motion';
import { PALETTE } from '@/theme/palette';

const C = PALETTE.signIn;
const COLOURS = {
  '--heading': C.heading,
  '--label': C.label,
  '--muted': C.muted,
  '--pine': C.pine,
  '--field-edge': C.fieldEdge,
  '--card-edge': C.cardEdge,
  '--placeholder': C.placeholder,
  '--error': C.error,
  '--on-pine': C.card,
  backgroundColor: C.page,
} as CSSProperties;

export interface AuthSectionOneProps {
  email: string;
  password: string;
  showPw: boolean;
  error: string | null;
  busy: boolean;
  still?: boolean;
  onEmailChange: (value: string) => void;
  onPasswordChange: (value: string) => void;
  onToggleShowPw: () => void;
  onSubmit: (e: FormEvent) => void;
}

function hasWebGL(): boolean {
  if (typeof document === 'undefined') return false;
  try {
    const canvas = document.createElement('canvas');
    return !!(canvas.getContext('webgl2') || canvas.getContext('webgl'));
  } catch {
    return false;
  }
}

export function AuthSectionOne({
  email,
  password,
  showPw,
  error,
  busy,
  still = false,
  onEmailChange,
  onPasswordChange,
  onToggleShowPw,
  onSubmit,
}: AuthSectionOneProps) {
  const [webgl] = useState(hasWebGL);
  const shaderColors = useMemo(() => ['#FAFAF7', '#1E3B25', '#2F5B3A', '#D6DBD1'], []);

  const fieldWrap =
    'group flex h-12 w-full items-center gap-3 rounded-[12px] border border-[color:var(--field-edge)]/80 bg-white/80 px-4 transition-all duration-150 hover:border-[color:var(--label)] focus-within:border-[color:var(--pine)] focus-within:bg-white focus-within:ring-2 focus-within:ring-[color:var(--pine)]/15';
  const fieldInput =
    'h-full w-full bg-transparent text-[15px] text-[color:var(--label)] placeholder:text-[color:var(--placeholder)] placeholder:opacity-100 focus:outline-none [&:-webkit-autofill]:shadow-[inset_0_0_0_1000px_#ffffff] [&:-webkit-autofill]:[-webkit-text-fill-color:var(--label)]';
  const fieldLabel = 'mb-2 block text-[13px] font-medium tracking-[0.01em] text-[color:var(--label)]';

  return (
    <section className="min-h-screen p-3 antialiased [font-synthesis:none]" style={COLOURS}>
      <div className="grid min-h-[calc(100vh-1.5rem)] gap-3 lg:grid-cols-[0.94fr_1.06fr]">
        {/* Left: Sign-In Form */}
        <motion.div
          initial={still ? false : { opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.35, ease: EASE }}
          data-signin-card="true"
          className="flex items-center justify-center rounded-[16px] border px-6 py-12 shadow-[0_12px_36px_-16px_rgba(20,20,15,0.08)] sm:px-10"
          style={{ backgroundColor: C.card, borderColor: C.cardEdge }}
        >
          <div className="w-full max-w-[440px]">
            <div className="mb-8 text-center">
              <p className="font-display font-bold text-[color:var(--pine)]">
                <span className="block pl-[0.14em] text-[28px] leading-none tracking-[0.14em]">VINCARA</span>{' '}
                <span className="mt-2.5 block pl-[0.4em] text-[14px] font-medium leading-none tracking-[0.4em]">OS</span>
              </p>
              <h1 className="mt-5 font-display text-[36px] font-semibold leading-tight tracking-[-0.025em] text-[color:var(--heading)] sm:text-[42px]">
                Welcome
              </h1>
            </div>

            <form onSubmit={onSubmit} noValidate className="space-y-5">
              <div>
                <label htmlFor="email" className={fieldLabel}>
                  Email
                </label>
                <div className={fieldWrap}>
                  <Mail
                    className="h-[18px] w-[18px] shrink-0 text-[color:var(--muted)] transition-colors group-focus-within:text-[color:var(--pine)]"
                    strokeWidth={1.75}
                    aria-hidden
                  />
                  <input
                    id="email"
                    type="email"
                    autoComplete="username"
                    placeholder="name@company.com"
                    value={email}
                    onChange={(e) => onEmailChange(e.target.value)}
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
                  <Lock
                    className="h-[18px] w-[18px] shrink-0 text-[color:var(--muted)] transition-colors group-focus-within:text-[color:var(--pine)]"
                    strokeWidth={1.75}
                    aria-hidden
                  />
                  <input
                    id="password"
                    type={showPw ? 'text' : 'password'}
                    autoComplete="current-password"
                    placeholder="••••••••"
                    value={password}
                    onChange={(e) => onPasswordChange(e.target.value)}
                    className={fieldInput}
                    aria-invalid={!!error}
                    aria-describedby={error ? 'err' : undefined}
                  />
                  <button
                    type="button"
                    onClick={onToggleShowPw}
                    className="-mr-1 rounded-md p-1.5 text-[color:var(--muted)] transition-colors hover:text-[color:var(--pine)]"
                    aria-label={showPw ? 'Hide secret' : 'Show secret'}
                  >
                    {showPw ? <EyeOff className="h-[18px] w-[18px]" strokeWidth={1.75} /> : <Eye className="h-[18px] w-[18px]" strokeWidth={1.75} />}
                  </button>
                </div>
                {error && (
                  <p id="err" role="alert" className="mt-2 text-[13px] font-medium text-[color:var(--error)]">
                    {error}
                  </p>
                )}
              </div>

              <button
                type="submit"
                disabled={busy}
                aria-busy={busy || undefined}
                className="group !mt-6 flex h-12 w-full items-center justify-center gap-2 rounded-[12px] bg-[color:var(--pine)] text-[15px] font-medium text-[color:var(--on-pine)] shadow-sm transition-all duration-150 hover:bg-[color:var(--heading)] active:scale-[0.99] focus-visible:outline-[color:var(--pine)] disabled:cursor-not-allowed disabled:bg-[color:var(--label)]"
              >
                {busy && <Loader2 className="h-4 w-4 animate-spin" strokeWidth={1.75} aria-hidden />}
                <span>Sign in</span>
                {!busy && (
                  <ArrowRight
                    className="h-4 w-4 transition-transform duration-150 group-hover:translate-x-0.5"
                    strokeWidth={2}
                    aria-hidden
                  />
                )}
              </button>
            </form>

            <p className="mt-7 border-t border-[color:var(--card-edge)] pt-5 text-center text-[13px] text-[color:var(--muted)]">
              Need an account? Ask your administrator.
            </p>
          </div>
        </motion.div>

        {/* Right: Animated GrainGradient Showcase */}
        <div
          className="relative hidden overflow-hidden rounded-[16px] p-10 text-[#FAFAF7] lg:flex"
          style={{
            backgroundColor: '#14140F',
            backgroundImage: 'radial-gradient(circle at 25% 20%, rgba(47,91,58,0.65), transparent 55%), radial-gradient(circle at 80% 85%, rgba(250,250,247,0.14), transparent 50%)',
          }}
        >
          {webgl && (
            <GrainGradient
              speed={still ? 0 : 0.85}
              scale={1}
              rotation={0}
              offsetX={0}
              offsetY={0}
              softness={0.55}
              intensity={0.45}
              noise={0.22}
              shape="corners"
              frame={2854.5}
              colors={shaderColors}
              colorBack="#14140F"
              className="absolute inset-0 h-full w-full"
            />
          )}

          <div
            aria-hidden
            className="pointer-events-none absolute inset-0"
            style={{ background: 'linear-gradient(180deg, rgba(20,20,15,0.28) 0%, rgba(20,20,15,0.08) 50%, rgba(20,20,15,0.52) 100%)' }}
          />

          <div className="relative z-10 flex h-full w-full flex-col justify-between">
            <div className="inline-flex w-fit items-center gap-2 rounded-full border border-white/20 bg-black/25 px-3.5 py-1.5 text-[11px] font-medium tracking-[0.18em] text-[#FAFAF7]/90 backdrop-blur-md">
              <ShieldCheck className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden />
              <span>VERIFIED COMPLIANCE WORKSPACE</span>
            </div>

            <div className="max-w-[480px]">
              <h2 className="font-display text-[44px] font-medium leading-[1.04] tracking-[-0.03em] text-[#FAFAF7] xl:text-[52px]">
                Circular in,
                <br />
                Verified rule out.
              </h2>
              <p className="mt-4 max-w-[380px] text-[14px] leading-relaxed text-[#FAFAF7]/75">
                Deterministic regulatory extraction, clause traceability, and audit-ready rule verification in one workspace.
              </p>
            </div>

            <div className="flex items-center justify-between border-t border-white/15 pt-4 text-[12px] text-[#FAFAF7]/70">
              <span>VINCARA OS</span>
              <span>Audit-ready · Traceable · Verified</span>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

export default AuthSectionOne;
