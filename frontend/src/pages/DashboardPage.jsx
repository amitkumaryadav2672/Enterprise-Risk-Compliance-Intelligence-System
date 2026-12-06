import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  FileText,
  AlertTriangle,
  CheckCircle2,
  ArrowUpRight,
  Info,
  Sparkles,
  History,
  Search,
} from "lucide-react";
import { getReportSummary, seedSampleDocuments } from "../services/api";
import RiskBadge from "../components/RiskBadge";

export default function DashboardPage() {
  const [summary, setSummary] = useState(null);
  const [backendError, setBackendError] = useState("");
  const [loading, setLoading] = useState(true);
  const [seeding, setSeeding] = useState(false);
  const [searchTerm, setSearchTerm] = useState("");

  const loadSummary = () => {
    setLoading(true);
    getReportSummary()
      .then((data) => {
        setSummary(data);
        setBackendError("");
      })
      .catch((err) => setBackendError(err.message))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadSummary();
  }, []);

  const handleSeedSamples = async () => {
    setSeeding(true);
    try {
      await seedSampleDocuments();
      loadSummary();
    } catch (err) {
      setBackendError(err.message);
    } finally {
      setSeeding(false);
    }
  };

  const query = searchTerm.trim().toLowerCase();
  const filteredDocs = (summary?.documents || []).filter((d) =>
    !query || d.original_filename.toLowerCase().includes(query)
  );
  const filteredRisks = (summary?.assessments || []).filter(
    (r) =>
      !query ||
      r.document_name.toLowerCase().includes(query) ||
      r.risk_category.toLowerCase().includes(query) ||
      r.risk_description.toLowerCase().includes(query)
  );

  const highOrCritical =
    (summary?.by_risk_level?.High || 0) + (summary?.by_risk_level?.Critical || 0);
  const pendingCount = summary?.by_status?.pending_review || 0;
  const approvedCount = summary?.by_status?.approved || 0;
  const controlCount = summary?.control_assessments?.length ?? 0;
  const verifiedControlsCount = (summary?.control_assessments || []).filter(
    (c) => c.effectiveness_status === "verified_effective"
  ).length;
  const modelEvalCount = summary?.model_evaluations?.length ?? 0;
  const categories = Object.entries(summary?.by_category || {});

  return (
    <div>
      {backendError && (
        <div className="banner banner-warn">
          <Info size={17} style={{ flexShrink: 0, marginTop: 1 }} />
          <span>
            <strong>Unable to load live dashboard metrics:</strong> {backendError}
          </span>
        </div>
      )}

      <div className="grid-4">
        <div className="card">
          <div className="stat-label">Uploaded Documents</div>
          <div className="stat-value">{loading ? "..." : summary?.total_documents ?? 0}</div>
          <div className="stat-note">
            {summary?.total_chunks ?? 0} chunks indexed in PostgreSQL
          </div>
        </div>

        <div className="card">
          <div className="stat-label">Risk Assessments</div>
          <div className="stat-value">{loading ? "..." : summary?.total_assessments ?? 0}</div>
          <div className="stat-note">
            High/Critical: <strong>{highOrCritical}</strong> • Pending review:{" "}
            <strong>{pendingCount}</strong>
          </div>
        </div>

        <div className="card">
          <div className="stat-label">Severity Breakdown</div>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 10 }}>
            <span className="badge badge-critical">
              Critical: {summary?.by_risk_level?.Critical ?? 0}
            </span>
            <span className="badge badge-high">
              High: {summary?.by_risk_level?.High ?? 0}
            </span>
            <span className="badge badge-medium">
              Med: {summary?.by_risk_level?.Medium ?? 0}
            </span>
            <span className="badge badge-low">
              Low: {summary?.by_risk_level?.Low ?? 0}
            </span>
          </div>
        </div>

        <div className="card">
          <div className="stat-label">Consultant Approved</div>
          <div className="stat-value" style={{ color: "var(--success)" }}>
            {loading ? "..." : `${approvedCount}/${summary?.total_assessments ?? 0}`}
          </div>
          <div className="stat-note">
            Controls: <strong>{controlCount}</strong> ({verifiedControlsCount} verified) • AI Models:{" "}
            <strong>{modelEvalCount}</strong>
          </div>
        </div>
      </div>

      <div
        className="card"
        style={{
          marginBottom: 16,
          display: "flex",
          flexWrap: "wrap",
          gap: 10,
          alignItems: "center",
          justifyContent: "space-between",
        }}
      >
        <div style={{ fontSize: 12, fontWeight: 700, color: "var(--text-muted)" }}>
          PLATFORM WORKSPACES:
        </div>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
          <Link to="/controls" className="btn btn-secondary btn-sm">
            Internal Controls ({controlCount}) <ArrowUpRight size={13} />
          </Link>
          <Link to="/heatmap" className="btn btn-secondary btn-sm">
            5×5 Risk Heatmap <ArrowUpRight size={13} />
          </Link>
          <Link to="/governance" className="btn btn-secondary btn-sm">
            AI Model Governance ({modelEvalCount}) <ArrowUpRight size={13} />
          </Link>
          <Link to="/approvals" className="btn btn-secondary btn-sm">
            Approvals ({pendingCount} pending) <ArrowUpRight size={13} />
          </Link>
          <Link to="/audit-logs" className="btn btn-secondary btn-sm">
            Audit Logs <ArrowUpRight size={13} />
          </Link>
        </div>
      </div>

      <div className="card" style={{ marginBottom: 20 }}>
        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            gap: 12,
            alignItems: "center",
            justifyContent: "space-between",
          }}
        >
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
            <span style={{ fontSize: 12, fontWeight: 700, color: "var(--text-muted)" }}>
              RISKS BY CATEGORY:
            </span>
            {categories.length === 0 ? (
              <span style={{ fontSize: 12, color: "var(--text-muted)" }}>No findings yet</span>
            ) : (
              categories.map(([cat, count]) => (
                <span key={cat} className="badge badge-neutral">
                  {cat}: {count}
                </span>
              ))
            )}
          </div>

          <div style={{ position: "relative", minWidth: 240 }}>
            <Search
              size={14}
              style={{
                position: "absolute",
                left: 10,
                top: "50%",
                transform: "translateY(-50%)",
                color: "var(--text-muted)",
              }}
            />
            <input
              className="input"
              style={{ paddingLeft: 32 }}
              placeholder="Filter documents or risks..."
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
            />
          </div>
        </div>
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card-header">
            <h2 className="card-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <FileText size={17} /> Policy Document Inventory
            </h2>
            <div style={{ display: "flex", gap: 8 }}>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={handleSeedSamples}
                disabled={seeding}
              >
                <Sparkles size={13} /> {seeding ? "Loading..." : "Load 5 Sample Policies"}
              </button>
              <Link to="/documents" className="btn btn-secondary btn-sm">
                Manage <ArrowUpRight size={14} />
              </Link>
            </div>
          </div>

          {filteredDocs.length === 0 ? (
            <div style={{ padding: "18px 0", color: "var(--text-muted)", fontSize: 13 }}>
              No matching documents. Click <strong>Load 5 Sample Policies</strong> or upload your
              own PDF in{" "}
              <Link to="/documents" style={{ color: "var(--primary)", fontWeight: 600 }}>
                Documents
              </Link>
              .
            </div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Document</th>
                    <th>Pages</th>
                    <th>Chunks</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredDocs.slice(0, 6).map((doc) => (
                    <tr key={doc.id}>
                      <td style={{ fontWeight: 500 }}>{doc.original_filename}</td>
                      <td>{doc.page_count}</td>
                      <td>{doc.chunk_count}</td>
                      <td>
                        <span
                          className={`badge ${
                            doc.status === "analyzed" || doc.chunk_count > 0
                              ? "badge-low"
                              : doc.status === "scanned_or_empty"
                              ? "badge-high"
                              : "badge-medium"
                          }`}
                        >
                          {doc.status}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-header">
            <h2 className="card-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <AlertTriangle size={17} /> Priority Risk Findings
            </h2>
            <Link to="/assessments" className="btn btn-secondary btn-sm">
              Analyze / Review <ArrowUpRight size={14} />
            </Link>
          </div>

          {filteredRisks.length === 0 ? (
            <div style={{ padding: "18px 0", color: "var(--text-muted)", fontSize: 13 }}>
              No matching risk assessments. Open{" "}
              <Link to="/assessments" style={{ color: "var(--primary)", fontWeight: 600 }}>
                Risk Assessment
              </Link>{" "}
              or upload a PDF to run Gemini analysis.
            </div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Document</th>
                    <th>Category</th>
                    <th>Score</th>
                    <th>Level</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredRisks.slice(0, 6).map((item) => (
                    <tr key={item.id}>
                      <td style={{ fontWeight: 500 }}>{item.document_name}</td>
                      <td>{item.risk_category}</td>
                      <td>{item.risk_score} / 25</td>
                      <td>
                        <RiskBadge level={item.risk_level} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card-header">
            <h2 className="card-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <History size={17} /> Recent Audit Activity
            </h2>
            <Link to="/audit-logs" className="btn btn-secondary btn-sm">
              All Audit Logs <ArrowUpRight size={14} />
            </Link>
          </div>

          {!summary?.recent_audit_logs?.length ? (
            <p style={{ fontSize: 13, color: "var(--text-muted)" }}>No audit events yet.</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Action</th>
                    <th>Details</th>
                    <th>Time</th>
                  </tr>
                </thead>
                <tbody>
                  {summary.recent_audit_logs.slice(0, 6).map((log) => (
                    <tr key={log.id}>
                      <td>
                        <span className="badge badge-neutral">{log.action}</span>
                      </td>
                      <td>{log.details}</td>
                      <td>{new Date(log.created_at).toLocaleString()}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-header">
            <h2 className="card-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <CheckCircle2 size={17} /> Risk Scoring Methodology (Likelihood × Impact)
            </h2>
          </div>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 10, fontSize: 13 }}>
            <div className="badge badge-low">1–4: Low Risk</div>
            <div className="badge badge-medium">5–9: Medium Risk</div>
            <div className="badge badge-high">10–16: High Risk</div>
            <div className="badge badge-critical">17–25: Critical Risk</div>
          </div>
          <p style={{ margin: "12px 0 0", fontSize: 12, color: "var(--text-muted)", lineHeight: 1.5 }}>
            Inherent risk captures exposure before controls. Residual risk is calculated only
            after a consultant evaluates control effectiveness in Risk Assessments.
          </p>
        </div>
      </div>
    </div>
  );
}
