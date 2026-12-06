import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import {
  ShieldCheck,
  LayoutDashboard,
  FileText,
  MessageSquareText,
  AlertTriangle,
  FileBarChart2,
  UserCog,
  LogOut,
  RefreshCw,
} from "lucide-react";
import { checkApiHealth, checkDbHealth } from "../services/api";

const PAGE_META = {
  "/dashboard": {
    title: "Risk & Compliance Dashboard",
    subtitle: "Live PostgreSQL metrics across uploaded policies, risks, and audit logs",
  },
  "/documents": {
    title: "Policy & Document Management",
    subtitle: "Upload any PDF, extract text via PyMuPDF, and persist in PostgreSQL",
  },
  "/assistant": {
    title: "GenAI Risk Assistant",
    subtitle: "Evidence-grounded RAG Q&A with verifiable document and page citations",
  },
  "/assessments": {
    title: "Risk & Internal Control Assessment",
    subtitle: "Inherent vs Residual Risk scoring, control validation, and consultant review",
  },
  "/reports": {
    title: "Compliance & Audit Reports",
    subtitle: "Executive risk intelligence reports with Markdown, JSON, and print export",
  },
  "/profile": {
    title: "Profile & Account Settings",
    subtitle: "Manage your consultant profile, password security, and active session",
  },
};

export default function Layout({ user, onLogout }) {
  const location = useLocation();
  const meta = PAGE_META[location.pathname] || PAGE_META["/dashboard"];

  const [apiStatus, setApiStatus] = useState("checking");
  const [dbStatus, setDbStatus] = useState("checking");
  const [dbDetail, setDbDetail] = useState("");

  const refreshHealth = async () => {
    setApiStatus("checking");
    setDbStatus("checking");
    try {
      await checkApiHealth();
      setApiStatus("ok");
    } catch {
      setApiStatus("error");
    }

    try {
      const db = await checkDbHealth();
      setDbStatus("ok");
      setDbDetail(
        db.pgvector_enabled === true
          ? `${db.database_dialect} + pgvector`
          : db.database_dialect
      );
    } catch {
      setDbStatus("error");
      setDbDetail("DB offline");
    }
  };

  useEffect(() => {
    refreshHealth();
  }, []);

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-icon">
            <ShieldCheck size={20} />
          </div>
          <div>
            <div className="brand-title">ERIS Intelligence</div>
            <div className="brand-sub">Enterprise Risk &amp; Compliance</div>
          </div>
        </div>

        <nav className="nav-list">
          <NavLink to="/dashboard" className="nav-link">
            <LayoutDashboard size={17} /> Dashboard
          </NavLink>
          <NavLink to="/documents" className="nav-link">
            <FileText size={17} /> Documents
          </NavLink>
          <NavLink to="/assistant" className="nav-link">
            <MessageSquareText size={17} /> AI Assistant
          </NavLink>
          <NavLink to="/assessments" className="nav-link">
            <AlertTriangle size={17} /> Risk Assessment
          </NavLink>
          <NavLink to="/reports" className="nav-link">
            <FileBarChart2 size={17} /> Reports
          </NavLink>
          <NavLink to="/profile" className="nav-link">
            <UserCog size={17} /> Account Settings
          </NavLink>
        </nav>

        <div className="sidebar-footer">
          <div className="status-pill" title="FastAPI Backend Status">
            <span
              className={`dot ${
                apiStatus === "ok"
                  ? "dot-ok"
                  : apiStatus === "checking"
                  ? "dot-warn"
                  : "dot-err"
              }`}
            />
            <span>
              API:{" "}
              {apiStatus === "ok"
                ? "Connected"
                : apiStatus === "checking"
                ? "Checking..."
                : "Offline"}
            </span>
          </div>

          <div className="status-pill" title="PostgreSQL + pgvector Status">
            <span
              className={`dot ${
                dbStatus === "ok"
                  ? "dot-ok"
                  : dbStatus === "checking"
                  ? "dot-warn"
                  : "dot-err"
              }`}
            />
            <span>
              DB:{" "}
              {dbStatus === "ok"
                ? dbDetail
                : dbStatus === "checking"
                ? "Checking..."
                : "Offline"}
            </span>
          </div>

          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={refreshHealth}
            style={{ width: "100%", justifyContent: "center" }}
          >
            <RefreshCw size={13} /> Refresh Connection
          </button>

          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              paddingTop: 6,
              fontSize: 12,
              color: "#9ca3af",
              gap: 8,
            }}
          >
            <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
              {user?.name || "Consultant"}
            </span>
            <button
              type="button"
              onClick={onLogout}
              title="Sign Out"
              style={{
                background: "transparent",
                border: "none",
                color: "#d1d5db",
                cursor: "pointer",
                display: "inline-flex",
                alignItems: "center",
                gap: 4,
                fontSize: 12,
                flexShrink: 0,
              }}
            >
              <LogOut size={14} /> Logout
            </button>
          </div>
        </div>
      </aside>

      <div className="main-area">
        <header className="topbar">
          <div>
            <h1 className="topbar-title">{meta.title}</h1>
            <p className="topbar-subtitle">{meta.subtitle}</p>
          </div>
          <span className="badge badge-low">Secured Session • Gemini RAG Live</span>
        </header>

        <main className="page-content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
