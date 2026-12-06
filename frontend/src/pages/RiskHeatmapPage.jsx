import { useEffect, useState } from "react";
import { AlertCircle, Grid3x3, History } from "lucide-react";
import { getRiskHeatmap, listProcesses } from "../services/api";
import RiskBadge from "../components/RiskBadge";
import {
  REVIEW_STATUSES_FILTER,
  RISK_CATEGORIES_FILTER,
  RISK_SEVERITIES_FILTER,
} from "../constants/platform";

const CATEGORIES = RISK_CATEGORIES_FILTER;
const SEVERITIES = RISK_SEVERITIES_FILTER;
const STATUSES = REVIEW_STATUSES_FILTER;

function cellColor(severity, activeCount) {
  const colors = {
    Critical: { bg: "#fee2e2", border: "#fca5a5", text: "#991b1b" },
    High: { bg: "#ffedd5", border: "#fdba74", text: "#9a3412" },
    Medium: { bg: "#fef3c7", border: "#fcd34d", text: "#92400e" },
    Low: { bg: "#dcfce7", border: "#86efac", text: "#166534" },
  };
  const palette = colors[severity] || colors.Medium;
  return {
    background: palette.bg,
    border: `2px solid ${activeCount > 0 ? palette.text : palette.border}`,
    color: palette.text,
  };
}

export default function RiskHeatmapPage() {
  const [data, setData] = useState(null);
  const [processes, setProcesses] = useState([]);
  const [processFilter, setProcessFilter] = useState("All");
  const [categoryFilter, setCategoryFilter] = useState("All");
  const [severityFilter, setSeverityFilter] = useState("All");
  const [statusFilter, setStatusFilter] = useState("All");
  const [selectedCell, setSelectedCell] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    listProcesses()
      .then((rows) => setProcesses(rows || []))
      .catch(() => {});
  }, []);

  useEffect(() => {
    setLoading(true);
    getRiskHeatmap({
      processId: processFilter,
      riskCategory: categoryFilter,
      riskLevel: severityFilter,
      status: statusFilter,
    })
      .then((res) => {
        setData(res);
        setSelectedCell(null);
        setError("");
      })
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  }, [processFilter, categoryFilter, severityFilter, statusFilter]);

  const bySeverity = data?.by_severity || {};
  const byCategory = Object.entries(data?.by_category || {});
  const totalRisks = data?.total_risks || 0;

  const displayedAssessments = (data?.assessments || []).filter((item) =>
    selectedCell
      ? item.likelihood === selectedCell.likelihood && item.impact === selectedCell.impact
      : true
  );

  return (
    <div>
      {error && (
        <div className="banner banner-error">
          <AlertCircle size={16} style={{ flexShrink: 0, marginTop: 1 }} />
          <span>{error}</span>
        </div>
      )}

      <div className="grid-4" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))" }}>
        <div className="card">
          <div className="stat-label">Total Identified Risks</div>
          <div className="stat-value">{loading ? "..." : totalRisks}</div>
          <div className="stat-note">Filtered Risk Register</div>
        </div>
        <div className="card">
          <div className="stat-label">Critical (17–25)</div>
          <div className="stat-value" style={{ color: "var(--danger)" }}>
            {bySeverity.Critical ?? 0}
          </div>
          <div className="stat-note">Immediate escalation</div>
        </div>
        <div className="card">
          <div className="stat-label">High (10–16)</div>
          <div className="stat-value" style={{ color: "var(--high)" }}>
            {bySeverity.High ?? 0}
          </div>
          <div className="stat-note">Priority remediation</div>
        </div>
        <div className="card">
          <div className="stat-label">Medium (5–9)</div>
          <div className="stat-value" style={{ color: "var(--warning)" }}>
            {bySeverity.Medium ?? 0}
          </div>
          <div className="stat-note">Monitor &amp; treat</div>
        </div>
        <div className="card">
          <div className="stat-label">Low (1–4)</div>
          <div className="stat-value" style={{ color: "var(--success)" }}>
            {bySeverity.Low ?? 0}
          </div>
          <div className="stat-note">Acceptable / routine</div>
        </div>
      </div>

      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-header" style={{ flexWrap: "wrap" }}>
          <h2 className="card-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <Grid3x3 size={18} /> Interactive 5×5 Risk Heatmap (Likelihood × Impact)
          </h2>
          <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
            <select
              className="select"
              style={{ width: "auto" }}
              value={processFilter}
              onChange={(e) => setProcessFilter(e.target.value)}
            >
              <option value="All">Process: All</option>
              {processes.map((p) => (
                <option key={p.id} value={String(p.id)}>
                  Process: {p.process_name}
                </option>
              ))}
            </select>
            <select
              className="select"
              style={{ width: "auto" }}
              value={categoryFilter}
              onChange={(e) => setCategoryFilter(e.target.value)}
            >
              {CATEGORIES.map((c) => (
                <option key={c} value={c}>
                  Category: {c}
                </option>
              ))}
            </select>
            <select
              className="select"
              style={{ width: "auto" }}
              value={severityFilter}
              onChange={(e) => setSeverityFilter(e.target.value)}
            >
              {SEVERITIES.map((s) => (
                <option key={s} value={s}>
                  Severity: {s}
                </option>
              ))}
            </select>
            <select
              className="select"
              style={{ width: "auto" }}
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
            >
              {STATUSES.map((st) => (
                <option key={st} value={st}>
                  Status: {st === "All" ? "All" : st.replaceAll("_", " ")}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div style={{ overflowX: "auto" }}>
          <div
            style={{
              display: "grid",
              gridTemplateColumns: "90px repeat(5, minmax(95px, 1fr))",
              gap: 8,
              minWidth: 580,
              alignItems: "center",
            }}
          >
            <div />
            {[1, 2, 3, 4, 5].map((imp) => (
              <div
                key={`hdr-${imp}`}
                style={{ textAlign: "center", fontSize: 12, fontWeight: 700, color: "var(--text-muted)" }}
              >
                Impact {imp}
              </div>
            ))}

            {[5, 4, 3, 2, 1].map((lik) => (
              <div key={`row-${lik}`} style={{ display: "contents" }}>
                <div style={{ fontSize: 12, fontWeight: 700, color: "var(--text-muted)" }}>
                  Likelihood {lik}
                </div>
                {[1, 2, 3, 4, 5].map((imp) => {
                  const cell = (data?.matrix || []).find(
                    (c) => c.likelihood === lik && c.impact === imp
                  ) || {
                    likelihood: lik,
                    impact: imp,
                    score: lik * imp,
                    severity: "Medium",
                    count: 0,
                  };
                  const isSelected =
                    selectedCell?.likelihood === lik && selectedCell?.impact === imp;
                  const style = cellColor(cell.severity, cell.count);
                  return (
                    <button
                      key={`cell-${lik}-${imp}`}
                      type="button"
                      onClick={() =>
                        setSelectedCell(isSelected ? null : { likelihood: lik, impact: imp })
                      }
                      style={{
                        ...style,
                        borderRadius: 8,
                        padding: "10px 8px",
                        cursor: "pointer",
                        textAlign: "center",
                        outline: isSelected ? "3px solid var(--navy)" : "none",
                      }}
                    >
                      <div style={{ fontSize: 18, fontWeight: 800 }}>{cell.count}</div>
                      <div style={{ fontSize: 11, fontWeight: 600 }}>
                        {cell.score} ({cell.severity})
                      </div>
                    </button>
                  );
                })}
              </div>
            ))}
          </div>
        </div>
        {selectedCell && (
          <div style={{ marginTop: 12, fontSize: 12.5 }}>
            Filtering risks at <strong>Likelihood {selectedCell.likelihood}</strong> ×{" "}
            <strong>Impact {selectedCell.impact}</strong>.{" "}
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => setSelectedCell(null)}
            >
              Show All Cells
            </button>
          </div>
        )}
      </div>

      <div className="grid-2">
        <div className="card">
          <h3 className="card-title" style={{ marginBottom: 12 }}>
            Severity Distribution
          </h3>
          {["Critical", "High", "Medium", "Low"].map((sev) => {
            const count = bySeverity[sev] || 0;
            const pct = totalRisks ? Math.round((count / totalRisks) * 100) : 0;
            return (
              <div key={sev} style={{ marginBottom: 10 }}>
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12.5, marginBottom: 4 }}>
                  <span>{sev}</span>
                  <strong>
                    {count} ({pct}%)
                  </strong>
                </div>
                <div style={{ height: 8, background: "var(--border)", borderRadius: 999 }}>
                  <div
                    style={{
                      width: `${pct}%`,
                      height: "100%",
                      borderRadius: 999,
                      background:
                        sev === "Critical"
                          ? "var(--danger)"
                          : sev === "High"
                          ? "var(--high)"
                          : sev === "Medium"
                          ? "var(--warning)"
                          : "var(--success)",
                    }}
                  />
                </div>
              </div>
            );
          })}
        </div>

        <div className="card">
          <h3 className="card-title" style={{ marginBottom: 12 }}>
            Category Distribution
          </h3>
          {byCategory.length === 0 ? (
            <p style={{ fontSize: 13, color: "var(--text-muted)" }}>No risks scored yet.</p>
          ) : (
            byCategory.map(([cat, count]) => {
              const pct = totalRisks ? Math.round((count / totalRisks) * 100) : 0;
              return (
                <div key={cat} style={{ marginBottom: 10 }}>
                  <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12.5, marginBottom: 4 }}>
                    <span>{cat}</span>
                    <strong>
                      {count} ({pct}%)
                    </strong>
                  </div>
                  <div style={{ height: 8, background: "var(--border)", borderRadius: 999 }}>
                    <div
                      style={{
                        width: `${pct}%`,
                        height: "100%",
                        borderRadius: 999,
                        background: "var(--navy)",
                      }}
                    />
                  </div>
                </div>
              );
            })
          )}
        </div>
      </div>

      <div className="card">
        <div className="card-header">
          <h3 className="card-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <History size={16} /> Risk Assessment History ({displayedAssessments.length})
          </h3>
        </div>
        {displayedAssessments.length === 0 ? (
          <p style={{ fontSize: 13, color: "var(--text-muted)", margin: 0 }}>
            No risk assessments match the selected filters.
          </p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Risk Title &amp; Category</th>
                  <th>Process</th>
                  <th>Inherent</th>
                  <th>Controls</th>
                  <th>Residual</th>
                  <th>Active Score</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {displayedAssessments.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <strong>{item.risk_title || item.risk_description.slice(0, 60)}</strong>
                      <div style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
                        {item.risk_category} • {item.document_name}
                      </div>
                    </td>
                    <td style={{ fontSize: 12 }}>{item.process_name || "—"}</td>
                    <td>
                      {item.inherent_level} ({item.inherent_score})
                    </td>
                    <td style={{ fontSize: 12 }}>{item.control_effectiveness.replaceAll("_", " ")}</td>
                    <td>
                      {item.residual_score ? `${item.residual_level} (${item.residual_score})` : "Pending"}
                    </td>
                    <td>
                      <RiskBadge level={item.risk_level} />{" "}
                      <span style={{ fontSize: 12 }}>({item.risk_score}/25)</span>
                    </td>
                    <td>
                      <span className="badge badge-neutral">{item.status.replaceAll("_", " ")}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
