import { AnimatePresence, motion } from 'framer-motion';
import { lazy, Suspense, useEffect, useRef, useState, type ComponentType, type ReactNode } from 'react';
import { Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { AREAS, type AreaName } from './auth/access';
import { useAuth } from './auth/AuthContext';
import { Guard as AuthGuard } from './auth/Guard';
import { useReducedMotionPref } from './lib/env';
import { reducedScene, sceneVariants } from './lib/motion';
import { DemoRolloutStrip, depthOf, TopBar } from './shell/Shell';
import { SignIn } from './scenes/SignIn';
import { Preloader } from './scenes/Preloader';
import { SpaceProvider } from './three/SpaceContext';
import { Skel } from './ui/kit';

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

const AdminPage = lazyWithRetry(() => import('./scenes/AdminPage'));
const ApproverHome = lazyWithRetry(() => import('./scenes/ApproverHome'));
const CommandCenter = lazyWithRetry(() => import('./scenes/CommandCenter'));
const DemoDashboard = lazyWithRetry(() => import('./scenes/DemoDashboard'));
const DesignSystem = lazyWithRetry(() => import('./scenes/DesignSystem'));
const DraftsPage = lazyWithRetry(() => import('./scenes/DraftsPage'));
const NewAnalysis = lazyWithRetry(() => import('./scenes/NewAnalysis'));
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
  if (user?.role === 'admin') return <Navigate to="/admin" replace />;
  return <CommandCenter />;
}

function Loading() {
  return (
    <div className="absolute inset-0 grid grid-cols-12 gap-4 px-6 pb-5 pt-2" role="status" aria-label="Loading">
      <Skel className="col-span-12 h-40" />
      <Skel className="col-span-4 h-56" />
      <Skel className="col-span-4 h-56" />
      <Skel className="col-span-4 h-56" />
    </div>
  );
}

/** Sits beside the page inside Suspense, so it mounts only once the page's own code has arrived. */
function PageShown({ path, onShown }: { path: string; onShown: (path: string) => void }) {
  useEffect(() => onShown(path), [path, onShown]);
  return null;
}

function Guard({ area, children }: { area?: AreaName; children: ReactNode }) {
  return <AuthGuard area={area} loading={<Loading />}>{children}</AuthGuard>;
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
  const [shown, setShown] = useState<string | null>(null);
  const refused = Object.values(AREAS).some((a) => a.path === loc.pathname && !can(a.needs));

  return (
    <SpaceProvider depth={depth}>
      <Preloader ready={!loading && shown === key} session={loading ? 'loading' : user ? 'in' : 'out'} />
      <div className="relative z-10 flex min-h-screen flex-col">
        {user && loc.pathname !== '/signin' && (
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
              <Suspense fallback={<Loading />}>
                {!loading && <PageShown path={key} onShown={setShown} />}
                <Routes location={loc}>
                  <Route path="/signin" element={<SignIn />} />
                  <Route path="/design" element={<DesignSystem />} />
                  <Route path="/dashboard" element={<Guard><DemoDashboard /></Guard>} />
                  <Route path="/admin" element={<Guard area="admin"><AdminPage /></Guard>} />
                  <Route path="/sign" element={<Guard area="sign"><SignGate2Page /></Guard>} />
                  <Route path="/sign/:rule/:version" element={<Guard area="sign"><SignGate2Page /></Guard>} />
                  <Route path="/drafts" element={<Guard area="drafts"><DraftsPage /></Guard>} />
                  <Route path="/users" element={<Guard><UsersRoute /></Guard>} />
                  <Route path="/" element={<Guard><HomeRoute /></Guard>} />
                  <Route path="/new" element={<Guard area="newAnalysis"><NewAnalysis /></Guard>} />
                  <Route path="/runs/:id/live" element={<Guard><LivePipeline /></Guard>} />
                  <Route path="/runs/:id" element={<Guard><RunReview /></Guard>} />
                  <Route path="/runs/:id/obligations/:oid" element={<Guard><RunReview /></Guard>} />
                  <Route path="/runs/:id/pages/:page" element={<Guard><PageInspector /></Guard>} />
                  <Route path="*" element={<Navigate to="/" replace />} />
                </Routes>
              </Suspense>
            </motion.div>
          </AnimatePresence>
        </main>
      </div>
    </SpaceProvider>
  );
}
