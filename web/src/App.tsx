import { AnimatePresence, motion } from 'framer-motion';
import { lazy, useRef, type ComponentType, type ReactNode } from 'react';
import { Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { AREAS, type AreaName } from './auth/access';
import { useAuth } from './auth/AuthContext';
import { Guard as AuthGuard } from './auth/Guard';
import { useReducedMotionPref } from './lib/env';
import { reducedScene, sceneVariants } from './lib/motion';
import { DemoRolloutStrip, depthOf, SideNav, TopBar } from './shell/Shell';
import { SignIn } from './scenes/SignIn';
import { PageShown, PreloaderGate } from './scenes/Preloader';
import { Background } from './shell/Background';
import { PageWait, PageWaiting } from './ui/kit';

function lazyWithRetry<T extends ComponentType<unknown>>(factory: () => Promise<{ default: T }>) {
  return lazy(async () => {
    const key = 'chunk_reload_attempted';
    try {
      const mod = await factory();
      sessionStorage.removeItem(key);
      return mod;
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      const isChunkErr =
        msg.includes('Failed to fetch dynamically imported module') ||
        msg.includes('Importing a module script failed') ||
        msg.includes('Loading chunk');
      if (isChunkErr && !sessionStorage.getItem(key)) {
        sessionStorage.setItem(key, '1');
        window.location.reload();
        return new Promise<{ default: T }>(() => {});
      }
      throw err;
    }
  });
}

const AdminPoliciesPage = lazyWithRetry(() => import('./scenes/AdminPoliciesPage'));
const ApproverHome = lazyWithRetry(() => import('./scenes/ApproverHome'));
const CommandCenter = lazyWithRetry(() => import('./scenes/CommandCenter'));
const RoleDashboard = lazyWithRetry(() => import('./scenes/RoleDashboard'));
const DesignSystem = lazyWithRetry(() => import('./scenes/DesignSystem'));
const DraftsPage = lazyWithRetry(() => import('./scenes/DraftsPage'));
const NewAnalysis = lazyWithRetry(() => import('./scenes/NewAnalysis'));
const RunsPage = lazyWithRetry(() => import('./scenes/RunsPage'));
const LivePipeline = lazyWithRetry(() => import('./scenes/LivePipeline'));
const RunReview = lazyWithRetry(() => import('./scenes/RunReview'));
const PageInspector = lazyWithRetry(() => import('./scenes/PageInspector'));
const SignGate2Page = lazyWithRetry(() => import('./scenes/SignGate2Page'));
const ViewerHome = lazyWithRetry(() => import('./scenes/ViewerHome'));
const UsersRoute = lazyWithRetry(() => import('./scenes/users/UsersRoute'));

function HomeRoute() {
  const { user } = useAuth();
  if (user?.role === 'compliance' || user?.role === 'risk' || user?.role === 'it') {
    return <SignGate2Page />;
  }
  if (user?.role === 'viewer') return <ViewerHome />;
  if (user?.role === 'approver') return <ApproverHome />;
  if (user?.role === 'admin') return <Navigate to="/dashboard" replace />;
  return <CommandCenter />;
}

function Guard({ area, children }: { area?: AreaName; children: ReactNode }) {
  return <AuthGuard area={area} loading={<PageWaiting />}>{children}</AuthGuard>;
}

export function App() {
  const loc = useLocation();
  const { user, loading, can } = useAuth();
  const reduce = useReducedMotionPref();
  const depth = depthOf(loc.pathname);
  const prev = useRef(depth);
  const dir = depth - prev.current;
  prev.current = depth;
  // Each run-level scene is its own key so moving between them zooms; query-string changes do not.
  const key = loc.pathname;
  const refused = Object.values(AREAS).some((a) => a.path === loc.pathname && !can(a.needs));

  const showChrome = Boolean(user && loc.pathname !== '/signin');

  return (
    <Background>
      <PreloaderGate path={key} session={loading ? 'loading' : user ? 'in' : 'out'}>
      {showChrome && <SideNav />}
      <div className={showChrome ? 'relative z-10 flex min-h-screen flex-col pl-14' : 'relative z-10 flex min-h-screen flex-col'}>
        {showChrome && (
          <>
            <TopBar />
            {!refused && <DemoRolloutStrip />}
          </>
        )}
        <main className="relative min-w-0 flex-1">
          <AnimatePresence mode="wait" initial={false} custom={dir}>
            <motion.div
              key={key}
              custom={dir}
              variants={reduce ? reducedScene : sceneVariants}
              initial="initial"
              animate="animate"
              exit="exit"
              className="w-full origin-center will-change-transform"
            >
              <PageWait>
                {!loading && <PageShown path={key} />}
                <Routes location={loc}>
                  <Route path="/signin" element={<SignIn />} />
                  <Route path="/design" element={<DesignSystem />} />
                  <Route path="/dashboard" element={<Guard><RoleDashboard /></Guard>} />
                  <Route path="/admin" element={<Guard area="admin"><Navigate to="/dashboard" replace /></Guard>} />
                  <Route path="/admin/policies" element={<Guard area="admin"><AdminPoliciesPage /></Guard>} />
                  <Route path="/sign" element={<Guard area="sign"><SignGate2Page /></Guard>} />
                  <Route path="/sign/:rule/:version" element={<Guard area="sign"><SignGate2Page /></Guard>} />
                  <Route path="/drafts" element={<Guard area="drafts"><DraftsPage /></Guard>} />
                  <Route path="/users" element={<Guard area="users"><UsersRoute /></Guard>} />
                  <Route path="/" element={<Guard><HomeRoute /></Guard>} />
                  <Route path="/new" element={<Guard area="newAnalysis"><NewAnalysis /></Guard>} />
                  <Route path="/runs" element={<Guard><RunsPage /></Guard>} />
                  <Route path="/runs/:id/live" element={<Guard><LivePipeline /></Guard>} />
                  <Route path="/runs/:id" element={<Guard><RunReview /></Guard>} />
                  <Route path="/runs/:id/obligations/:oid" element={<Guard><RunReview /></Guard>} />
                  <Route path="/runs/:id/pages/:page" element={<Guard><PageInspector /></Guard>} />
                  <Route path="*" element={<Navigate to="/" replace />} />
                </Routes>
              </PageWait>
            </motion.div>
          </AnimatePresence>
        </main>
      </div>
      </PreloaderGate>
    </Background>
  );
}
