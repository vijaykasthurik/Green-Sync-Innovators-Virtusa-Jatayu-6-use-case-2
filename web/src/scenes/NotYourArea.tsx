import { useNavigate } from 'react-router-dom';
import { AREAS, whoCan, type AreaName } from '@/auth/access';
import { useAuth } from '@/auth/AuthContext';
import { Scene } from '@/shell/Shell';
import { Btn } from '@/ui/kit';

/** Shown in place of a page the signed-in role has no use for. The URL stays as typed. */
export function NotYourArea({ area }: { area: AreaName }) {
  const { user, logout } = useAuth();
  const nav = useNavigate();
  if (!user) return null;
  const { needs, purpose } = AREAS[area];

  return (
    <Scene>
      <section aria-labelledby="not-your-area" className="mx-auto max-w-[640px] py-16">
        <h1 id="not-your-area" className="font-display text-3xl text-black">
          This area is for {whoCan(needs)}
        </h1>
        <p className="mt-4 text-base text-ink-2">{purpose}</p>
        <p className="mt-2 text-base text-ink-2">
          You are signed in as {user.name} ({user.role}).
        </p>
        <div className="mt-8 flex flex-wrap items-center gap-3">
          <Btn kind="primary" onClick={() => nav('/')}>
            Go to my work
          </Btn>
          <Btn kind="ghost" onClick={() => void logout({ returnHere: true }).catch(() => undefined)}>
            Sign in as someone else
          </Btn>
        </div>
      </section>
    </Scene>
  );
}
