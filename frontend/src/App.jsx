import { useEffect, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import LoginPage from "./pages/LoginPage";
import SignupPage from "./pages/SignupPage";
import DashboardPage from "./pages/DashboardPage";
import DocumentsPage from "./pages/DocumentsPage";
import AssistantPage from "./pages/AssistantPage";
import RiskAssessmentPage from "./pages/RiskAssessmentPage";
import ControlAnalysisPage from "./pages/ControlAnalysisPage";
import RiskHeatmapPage from "./pages/RiskHeatmapPage";
import ModelGovernancePage from "./pages/ModelGovernancePage";
import ApprovalsPage from "./pages/ApprovalsPage";
import ReportsPage from "./pages/ReportsPage";
import AuditLogsPage from "./pages/AuditLogsPage";
import ProfilePage from "./pages/ProfilePage";
import { getCurrentUser, logoutUser } from "./services/api";

export default function App() {
  const [user, setUser] = useState(null);
  const [checkingSession, setCheckingSession] = useState(true);

  useEffect(() => {
    // Clean any legacy storage keys from earlier dev prototypes.
    localStorage.removeItem("eris_demo_user");
    localStorage.removeItem("eris_access_token");

    let active = true;
    getCurrentUser()
      .then((profile) => {
        if (active) setUser(profile);
      })
      .catch(() => {
        if (active) setUser(null);
      })
      .finally(() => {
        if (active) setCheckingSession(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const handleLogin = (profile) => {
    setUser(profile);
  };

  const handleLogout = async () => {
    await logoutUser();
    setUser(null);
  };

  if (checkingSession) {
    return (
      <div className="login-page">
        <div className="login-card" style={{ textAlign: "center" }}>
          <p style={{ margin: 0, fontSize: 14, color: "var(--text-muted)" }}>
            Verifying secure session...
          </p>
        </div>
      </div>
    );
  }

  return (
    <BrowserRouter>
      <Routes>
        <Route
          path="/login"
          element={
            user ? <Navigate to="/dashboard" replace /> : <LoginPage onLogin={handleLogin} />
          }
        />
        <Route
          path="/signup"
          element={
            user ? <Navigate to="/dashboard" replace /> : <SignupPage onLogin={handleLogin} />
          }
        />

        <Route
          element={
            user ? (
              <Layout user={user} onLogout={handleLogout} />
            ) : (
              <Navigate to="/login" replace />
            )
          }
        >
          <Route path="/dashboard" element={<DashboardPage />} />
          <Route path="/documents" element={<DocumentsPage />} />
          <Route path="/assistant" element={<AssistantPage />} />
          <Route path="/assessments" element={<RiskAssessmentPage user={user} />} />
          <Route path="/controls" element={<ControlAnalysisPage user={user} />} />
          <Route path="/heatmap" element={<RiskHeatmapPage />} />
          <Route path="/governance" element={<ModelGovernancePage />} />
          <Route path="/approvals" element={<ApprovalsPage user={user} />} />
          <Route path="/reports" element={<ReportsPage />} />
          <Route path="/audit-logs" element={<AuditLogsPage />} />
          <Route
            path="/profile"
            element={
              <ProfilePage
                user={user}
                onUserUpdated={setUser}
                onLogout={handleLogout}
              />
            }
          />
        </Route>

        <Route path="*" element={<Navigate to={user ? "/dashboard" : "/login"} replace />} />
      </Routes>
    </BrowserRouter>
  );
}
