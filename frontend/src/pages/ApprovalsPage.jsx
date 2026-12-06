import { useEffect, useState } from "react";
import { AlertCircle, Check, CheckCircle2, History, MessageSquareWarning, X } from "lucide-react";
import { listApprovalQueue, submitApprovalDecision } from "../services/api";
import RiskBadge from "../components/RiskBadge";

const STATUS_TABS = ["All", "pending_review", "changes_requested", "modified", "approved", "rejected"];

export default function ApprovalsPage({ user }) {
  const [findings, setFindings] = useState([]);
  const [statusFilter, setStatusFilter] = useState("All");
  const [commentsDraft, setCommentsDraft] = useState({});
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState(null);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const role = (user?.role || "risk_analyst").toLowerCase();
  const canDecide = role === "admin" || role === "reviewer";

  const loadQueue = () => {
    setLoading(true);
    listApprovalQueue(statusFilter)
      .then((rows) => {
        setFindings(rows);
        const draft = {};
        rows.forEach((r) => {
          draft[r.id] = r.reviewer_notes || "";
        });
        setCommentsDraft(draft);
        setError("");
      })
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadQueue();
  }, [statusFilter]);

  const handleDecision = async (findingId, decision) => {
    setError("");
    setSuccess("");
    setBusyId(findingId);
    try {
      const updated = await submitApprovalDecision(findingId, {
        decision,
        reviewComments: commentsDraft[findingId] || "",
      });
      setFindings((prev) => prev.map((f) => (f.id === findingId ? updated : f)));
      setSuccess(`Finding #${findingId} marked as '${decision.replaceAll("_", " ")}'.`);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div>
      {!canDecide && (
        <div className="banner banner-info">
          <span>
            Signed in as <strong>{user?.role}</strong>. Final approval/rejection decisions require{" "}
            <strong>Reviewer</strong> or <strong>Administrator</strong> role (view-only queue).
          </span>
        </div>
      )}
      {error && (
        <div className="banner banner-error">
          <AlertCircle size={16} style={{ flexShrink: 0, marginTop: 1 }} />
          <span>{error}</span>
        </div>
      )}
      {success && (
        <div className="banner banner-success">
          <CheckCircle2 size={16} style={{ flexShrink: 0, marginTop: 1 }} />
          <span>{success}</span>
        </div>
      )}

      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 18 }}>
        {STATUS_TABS.map((tab) => (
          <button
            key={tab}
            type="button"
            className={`btn btn-sm ${statusFilter === tab ? "btn-primary" : "btn-secondary"}`}
            onClick={() => setStatusFilter(tab)}
          >
            {tab === "All" ? "All Findings" : tab.replaceAll("_", " ")}
          </button>
        ))}
      </div>

      {loading ? (
        <div className="card">Loading approval queue...</div>
      ) : findings.length === 0 ? (
        <div className="card">
          <p style={{ margin: 0, fontSize: 13, color: "var(--text-muted)" }}>
            No risk findings match this approval status.
          </p>
        </div>
      ) : (
        <div style={{ display: "grid", gap: 16 }}>
          {findings.map((item) => (
            <div key={item.id} className="card">
              <div className="card-header" style={{ flexWrap: "wrap" }}>
                <div>
                  <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                    <RiskBadge level={item.risk_level} />
                    <span className="badge badge-neutral">{item.risk_category}</span>
                    <span className="badge badge-info">
                      Status: {item.status.replaceAll("_", " ")}
                    </span>
                  </div>
                  <h3 style={{ margin: "8px 0 2px", fontSize: 16 }}>
                    #{item.id} — {item.risk_title || item.risk_description.slice(0, 70)}
                  </h3>
                  <p style={{ margin: 0, fontSize: 12, color: "var(--text-muted)" }}>
                    {item.document_name}
                    {item.supporting_page_number ? ` • Page ${item.supporting_page_number}` : ""} •
                    Inherent: {item.inherent_score}/25 • Residual:{" "}
                    {item.residual_score ? `${item.residual_score}/25` : "Pending controls"}
                  </p>
                </div>
              </div>

              <p style={{ fontSize: 13.5, margin: "0 0 10px" }}>{item.risk_description}</p>
              {item.control_gaps?.[0]?.evidence && (
                <div
                  style={{
                    background: "var(--surface-muted)",
                    border: "1px solid var(--border)",
                    borderRadius: 8,
                    padding: 10,
                    fontSize: 12.5,
                    marginBottom: 12,
                  }}
                >
                  <strong>Evidence:</strong> {item.control_gaps[0].evidence}
                </div>
              )}

              <div style={{ display: "grid", gap: 10, marginBottom: 12 }}>
                <textarea
                  rows={2}
                  className="textarea"
                  placeholder="Reviewer decision comments..."
                  disabled={!canDecide || busyId === item.id}
                  value={commentsDraft[item.id] ?? ""}
                  onChange={(e) =>
                    setCommentsDraft((prev) => ({ ...prev, [item.id]: e.target.value }))
                  }
                />
                <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    disabled={!canDecide || busyId === item.id}
                    onClick={() => handleDecision(item.id, "approved")}
                  >
                    <Check size={14} /> Approve Risk Decision
                  </button>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    disabled={!canDecide || busyId === item.id}
                    onClick={() => handleDecision(item.id, "changes_requested")}
                  >
                    <MessageSquareWarning size={14} /> Request Changes
                  </button>
                  <button
                    type="button"
                    className="btn btn-danger btn-sm"
                    disabled={!canDecide || busyId === item.id}
                    onClick={() => handleDecision(item.id, "rejected")}
                  >
                    <X size={14} /> Reject Finding
                  </button>
                </div>
              </div>

              {item.approvals?.length > 0 && (
                <div style={{ borderTop: "1px solid var(--border)", paddingTop: 10 }}>
                  <div
                    style={{
                      fontSize: 12,
                      fontWeight: 600,
                      color: "var(--text-muted)",
                      display: "flex",
                      alignItems: "center",
                      gap: 6,
                      marginBottom: 6,
                    }}
                  >
                    <History size={13} /> Approval Decision History ({item.approvals.length})
                  </div>
                  <div style={{ display: "grid", gap: 4, fontSize: 12 }}>
                    {item.approvals.map((ap) => (
                      <div key={ap.id}>
                        <code>{new Date(ap.decision_timestamp).toLocaleString()}</code> —{" "}
                        <strong>{ap.reviewer_name || `User #${ap.reviewer_id}`}</strong>:{" "}
                        {ap.previous_status} → <strong>{ap.new_status}</strong>
                        {ap.review_comments ? ` — "${ap.review_comments}"` : ""}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
