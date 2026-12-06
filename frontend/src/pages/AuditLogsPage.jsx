import { useEffect, useState } from "react";
import { AlertCircle, History, Search } from "lucide-react";
import { listAuditLogs } from "../services/api";

const RESOURCE_TYPES = [
  "All",
  "user",
  "document",
  "risk_assessment",
  "control_assessment",
  "ai_model_evaluation",
  "model_governance_checklist",
  "auth",
];

export default function AuditLogsPage() {
  const [logs, setLogs] = useState([]);
  const [resourceFilter, setResourceFilter] = useState("All");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    setLoading(true);
    listAuditLogs({ resourceType: resourceFilter, limit: 200 })
      .then((rows) => {
        setLogs(rows);
        setError("");
      })
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  }, [resourceFilter]);

  const q = search.trim().toLowerCase();
  const filtered = logs.filter(
    (row) =>
      !q ||
      row.action.toLowerCase().includes(q) ||
      row.resource_type.toLowerCase().includes(q) ||
      (row.details || "").toLowerCase().includes(q)
  );

  return (
    <div>
      {error && (
        <div className="banner banner-error">
          <AlertCircle size={16} style={{ flexShrink: 0, marginTop: 1 }} />
          <span>{error}</span>
        </div>
      )}

      <div className="card">
        <div className="card-header" style={{ flexWrap: "wrap" }}>
          <h2 className="card-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <History size={18} /> Immutable Audit Trail ({filtered.length})
          </h2>
          <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
            <div style={{ position: "relative" }}>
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
                style={{ paddingLeft: 30, width: 230 }}
                placeholder="Search actions or details..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>
            <select
              className="select"
              style={{ width: 200 }}
              value={resourceFilter}
              onChange={(e) => setResourceFilter(e.target.value)}
            >
              {RESOURCE_TYPES.map((rt) => (
                <option key={rt} value={rt}>
                  Resource: {rt}
                </option>
              ))}
            </select>
          </div>
        </div>

        {loading ? (
          <p style={{ fontSize: 13, color: "var(--text-muted)" }}>Loading audit history...</p>
        ) : filtered.length === 0 ? (
          <p style={{ fontSize: 13, color: "var(--text-muted)", margin: 0 }}>
            No audit log entries match your filter.
          </p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Timestamp</th>
                  <th>Action</th>
                  <th>Resource</th>
                  <th>Details</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((row) => (
                  <tr key={row.id}>
                    <td style={{ whiteSpace: "nowrap", fontSize: 12 }}>
                      {new Date(row.created_at).toLocaleString()}
                    </td>
                    <td>
                      <span className="badge badge-info">{row.action}</span>
                    </td>
                    <td style={{ fontSize: 12 }}>
                      {row.resource_type}
                      {row.resource_id ? ` #${row.resource_id}` : ""}
                    </td>
                    <td style={{ fontSize: 12.5 }}>{row.details || "—"}</td>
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
