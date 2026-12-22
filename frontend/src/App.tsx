import React, { Suspense, lazy } from 'react';
import { BrowserRouter, Routes, Route, Navigate, useLocation } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AuthProvider, useAuth } from './features/auth/AuthContext';
import { NotificationsProvider } from './features/notifications/NotificationsContext';
import { useNotifications } from './features/notifications/notificationsCore';
import { ToastHost } from './components/ToastHost';
import { CoordinatorLayout } from './components/CoordinatorLayout';
import { ErrorBoundary } from './components/ErrorBoundary';
import { SourceFooter } from './components/SourceFooter';
import { getAuthorizedRedirect } from './features/auth/routing';
import { titleForPath } from './lib/pageTitle';

// Pages are loaded per route so that e.g. charts and maps are only downloaded where they are used
const HomePage = lazy(() => import('./pages/HomePage'));
const ReportPage = lazy(() => import('./pages/ReportPage'));
const TrackPage = lazy(() => import('./pages/TrackPage'));
const LoginPage = lazy(() => import('./pages/LoginPage'));
const CopilotPage = lazy(() => import('./pages/CopilotPage'));
const DashboardPage = lazy(() => import('./pages/DashboardPage'));
const ReportsListPage = lazy(() => import('./pages/ReportsListPage'));
const ReportDetailPage = lazy(() => import('./pages/ReportDetailPage'));
const MapPage = lazy(() => import('./pages/MapPage'));
const TeamsPage = lazy(() => import('./pages/TeamsPage'));
const AnalyticsPage = lazy(() => import('./pages/AnalyticsPage'));
const NotificationsPage = lazy(() => import('./pages/NotificationsPage'));
const InspectionsPage = lazy(() => import('./pages/InspectionsPage'));
const RegisterPage = lazy(() => import('./pages/RegisterPage'));
const MyReportsPage = lazy(() => import('./pages/MyReportsPage'));
const TeamJobsPage = lazy(() => import('./pages/TeamJobsPage'));
const HowItWorksPage = lazy(() => import('./pages/HowItWorksPage'));
const RoadIntelligencePage = lazy(() => import('./pages/RoadIntelligencePage'));
const LifecyclePage = lazy(() => import('./pages/LifecyclePage'));
const PrivacyPage = lazy(() => import('./pages/PrivacyPage'));
const AdminPage = lazy(() => import('./pages/AdminPage'));
const NotFoundPage = lazy(() => import('./pages/NotFoundPage'));

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30000,
      retry: 1,
    },
  },
});

/** Keeps the browser tab title in step with the page that is open. */
function RouteTitle() {
  const { pathname } = useLocation();
  const { unread } = useNotifications();
  React.useEffect(() => {
    // "(2) Work orders · Paventra": the count shows in the tab even when another tab is in front.
    document.title = `${unread > 0 ? `(${unread > 9 ? '9+' : unread}) ` : ''}${titleForPath(pathname)}`;
  }, [pathname, unread]);
  return null;
}

function FullScreenLoading({ message = 'Loading Paventra...' }: { message?: string }) {
  return (
    <div className="min-h-screen bg-[#faf9f6] flex flex-col items-center justify-center p-4">
      <div className="w-8 h-8 border-3 border-stone-200 border-t-[#14462a] rounded-full animate-spin mb-3" />
      <p className="text-xs font-medium text-stone-600 tracking-wide">{message}</p>
    </div>
  );
}

function RequireCoordinator({ children }: { children: React.ReactNode }) {
  const { isAuthenticated, isCoordinator, isInitializing, role } = useAuth();
  const location = useLocation();
  if (isInitializing) {
    return <FullScreenLoading message="Verifying coordinator authorization..." />;
  }
  if (!isAuthenticated) return <Navigate to="/login" state={{ from: location }} replace />;
  // A signed-in user without coordinator rights goes to their own home (a repair-team user used to land
  // on the citizen page, where nothing pointed back to their work orders).
  if (!isCoordinator) return <Navigate to={getAuthorizedRedirect(role)} replace />;
  return <>{children}</>;
}

function RequireTeam({ children }: { children: React.ReactNode }) {
  const { isAuthenticated, isRepairTeam, isCoordinator, isInitializing, role } = useAuth();
  const location = useLocation();
  if (isInitializing) {
    return <FullScreenLoading message="Verifying team authorization..." />;
  }
  if (!isAuthenticated) return <Navigate to="/login" state={{ from: location }} replace />;
  if (!isRepairTeam && !isCoordinator) return <Navigate to={getAuthorizedRedirect(role)} replace />;
  return <>{children}</>;
}

function RequireAuth({ children }: { children: React.ReactNode }) {
  const { isAuthenticated, isInitializing } = useAuth();
  const location = useLocation();
  if (isInitializing) {
    return <FullScreenLoading message="Verifying session..." />;
  }
  if (!isAuthenticated) return <Navigate to="/login" state={{ from: location }} replace />;
  return <>{children}</>;
}

function RequireAdmin({ children }: { children: React.ReactNode }) {
  const { isAuthenticated, isAdmin, isInitializing, role } = useAuth();
  const location = useLocation();
  if (isInitializing) {
    return <FullScreenLoading message="Verifying administrator authorization..." />;
  }
  if (!isAuthenticated) return <Navigate to="/login" state={{ from: location }} replace />;
  if (!isAdmin) return <Navigate to={getAuthorizedRedirect(role)} replace />;
  return <>{children}</>;
}

function CoordinatorRoutes() {
  return (
    <RequireCoordinator>
      <CoordinatorLayout>
        <Routes>
          <Route index element={<DashboardPage />} />
          <Route path="reports" element={<ReportsListPage />} />
          <Route path="reports/:id" element={<ReportDetailPage />} />
          <Route path="inspections" element={<InspectionsPage />} />
          <Route path="map" element={<MapPage />} />
          <Route path="teams" element={<TeamsPage />} />
          <Route path="analytics" element={<AnalyticsPage />} />
          <Route path="copilot" element={<CopilotPage />} />
          <Route path="admin" element={<RequireAdmin><AdminPage /></RequireAdmin>} />
          <Route path="notifications" element={<NotificationsPage />} />
          <Route path="*" element={<Navigate to="/coordinator" replace />} />
        </Routes>
      </CoordinatorLayout>
    </RequireCoordinator>
  );
}

function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ErrorBoundary>
        <AuthProvider>
          <BrowserRouter>
            <NotificationsProvider>
            <RouteTitle />
            <Suspense fallback={<FullScreenLoading />}>
            <Routes>
              {/* Public */}
              <Route path="/" element={<HomePage />} />
              <Route path="/report" element={<ReportPage />} />
              <Route path="/track" element={<TrackPage />} />
              <Route path="/track/:ref" element={<TrackPage />} />
              <Route path="/my-reports" element={<RequireAuth><MyReportsPage /></RequireAuth>} />
              <Route path="/team/jobs" element={<RequireTeam><TeamJobsPage /></RequireTeam>} />
              <Route path="/login" element={<LoginPage />} />
              <Route path="/register" element={<RegisterPage />} />
              {/* Informational public pages */}
              <Route path="/how-it-works" element={<HowItWorksPage />} />
              <Route path="/road-intelligence" element={<RoadIntelligencePage />} />
              <Route path="/lifecycle" element={<LifecyclePage />} />
              <Route path="/privacy" element={<PrivacyPage />} />
              {/* Coordinator */}
              <Route path="/coordinator/*" element={<CoordinatorRoutes />} />
              <Route path="*" element={<NotFoundPage />} />
            </Routes>
            </Suspense>
            <SourceFooter />
            <ToastHost />
            </NotificationsProvider>
          </BrowserRouter>
        </AuthProvider>
      </ErrorBoundary>
    </QueryClientProvider>
  );
}

export default App;
