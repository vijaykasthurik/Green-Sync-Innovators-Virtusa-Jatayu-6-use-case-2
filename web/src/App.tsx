import { lazy, Suspense, type ReactNode } from 'react';
import { Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { useAuth } from './auth/AuthContext';
import { AppShell } from './components/layout/AppShell';
import { ErrorBoundary } from './components/layout/ErrorBoundary';
import { LoadingBlock } from './components/ui';
import { SignIn } from './pages/SignIn';
import { Home } from './pages/Home';

const NewCheck = lazy(() => import('./pages/NewCheck'));
const LiveRun = lazy(() => import('./pages/LiveRun'));
const Results = lazy(() => import('./pages/Results'));
const Changes = lazy(() => import('./pages/Changes'));
const Runs = lazy(() => import('./pages/Runs'));
const Reference = lazy(() => import('./pages/Reference'));
const Audit = lazy(() => import('./pages/Audit'));
const HowItWorks = lazy(() => import('./pages/HowItWorks'));
const NotFound = lazy(() => import('./pages/NotFound'));

function Protected({ children }: { children: ReactNode }) {
  const { user, loading, signedOut } = useAuth();
  const loc = useLocation();
  if (loading) {
    return (
      <div className="mx-auto max-w-content p-8">
        <LoadingBlock label="Checking your session" />
      </div>
    );
  }
  if (!user) return <Navigate to="/signin" replace state={signedOut() ? null : { from: loc.pathname + loc.search }} />;
  return (
    <AppShell>
      <ErrorBoundary>
        <Suspense fallback={<LoadingBlock />}>{children}</Suspense>
      </ErrorBoundary>
    </AppShell>
  );
}

export function App() {
  return (
    <Routes>
      <Route path="/signin" element={<SignIn />} />
      <Route path="/" element={<Protected><Home /></Protected>} />
      <Route path="/new" element={<Protected><NewCheck /></Protected>} />
      <Route path="/runs" element={<Protected><Runs /></Protected>} />
      <Route path="/runs/:id/live" element={<Protected><LiveRun /></Protected>} />
      <Route path="/runs/:id" element={<Protected><Results /></Protected>} />
      <Route path="/runs/:id/changes" element={<Protected><Changes /></Protected>} />
      <Route path="/runs/:id/audit" element={<Protected><Audit /></Protected>} />
      <Route path="/audit" element={<Protected><Audit /></Protected>} />
      <Route path="/reference" element={<Protected><Reference /></Protected>} />
      <Route path="/how-it-works" element={<Protected><HowItWorks /></Protected>} />
      <Route path="*" element={<Protected><NotFound /></Protected>} />
    </Routes>
  );
}
