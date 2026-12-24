import { useEffect } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { LoaderCircle, ShieldAlert } from "lucide-react";
import "@/App.css";
import AppLayout from "@/layout/AppLayout";
import LoginPage from "@/pages/LoginPage";
import DashboardPage from "@/pages/DashboardPage";
import NewReferralPage from "@/pages/NewReferralPage";
import ReferralsListPage from "@/pages/ReferralsListPage";
import ReferralWorkspacePage from "@/pages/ReferralWorkspacePage";
import WorkQueuePage from "@/pages/WorkQueuePage";
import TrackingPage from "@/pages/TrackingPage";
import DirectoryPage from "@/pages/DirectoryPage";
import AboutPage from "@/pages/AboutPage";
import { AuthProvider, useAuth } from "@/auth/AuthContext";
import { isValidRole } from "@/constants/roles";

function SessionLoading() {
  return (
    <main className="session-state" role="status" aria-live="polite">
      <LoaderCircle className="h-5 w-5 animate-spin" aria-hidden="true" />
      <span>Verifying your ClinBridge session…</span>
    </main>
  );
}

function SessionError({ onRetry, onSignOut, message }) {
  return (
    <main className="session-state session-state--error" role="alert">
      <ShieldAlert className="h-6 w-6" aria-hidden="true" />
      <h1>We couldn’t verify your session</h1>
      <p>{message}</p>
      <button className="cb-button cb-button--primary" onClick={onRetry} type="button">
        Try again
      </button>
      {onSignOut && <button className="cb-button cb-button--secondary" onClick={onSignOut} type="button">Return to sign in</button>}
    </main>
  );
}

function PublicEntry() {
  const { status, sessionError, retrySession, signOut } = useAuth();
  if (status === "loading") return <SessionLoading />;
  if (status === "authenticated") return <Navigate to="/app" replace />;
  if (status === "error") return <SessionError onRetry={retrySession} onSignOut={signOut} message={sessionError} />;
  return <LoginPage />;
}

function RequireRole({ children, allowedRoles }) {
  const { status, user, sessionError, retrySession, signOut } = useAuth();
  const location = useLocation();

  if (status === "loading") return <SessionLoading />;
  if (status === "error") return <SessionError onRetry={retrySession} onSignOut={signOut} message={sessionError} />;
  if (status !== "authenticated" || !user || !isValidRole(user.role)) {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }
  if (allowedRoles && !allowedRoles.includes(user.role)) {
    return <Navigate to="/app" replace />;
  }
  return children;
}

function AppRoutes() {
  const { status, user } = useAuth();
  useEffect(() => {
    document.documentElement.dataset.authenticated = status === "authenticated" ? "true" : "false";
    return () => { delete document.documentElement.dataset.authenticated; };
  }, [status]);

  return (
    <Routes>
      <Route path="/" element={<PublicEntry />} />
      <Route path="/login" element={<PublicEntry />} />
      <Route path="/pricing" element={<Navigate to="/" replace />} />
      <Route
        path="/app"
        element={
          <RequireRole>
            <AppLayout />
          </RequireRole>
        }
      >
        <Route index element={<DashboardPage />} />
        <Route
          path="new"
          element={
            <RequireRole allowedRoles={["admin", "referring_clinician"]}>
              <NewReferralPage />
            </RequireRole>
          }
        />
        <Route path="referrals" element={<ReferralsListPage />} />
        <Route path="referrals/:id" element={<ReferralWorkspacePage />} />
        <Route path="work-queue" element={<WorkQueuePage />} />
        <Route path="tracking" element={<TrackingPage />} />
        <Route path="directory" element={<DirectoryPage />} />
        <Route path="about" element={<AboutPage />} />
      </Route>
      <Route path="*" element={<Navigate to={status === "authenticated" && user ? "/app" : "/"} replace />} />
    </Routes>
  );
}

function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <AppRoutes />
      </BrowserRouter>
    </AuthProvider>
  );
}

export default App;
