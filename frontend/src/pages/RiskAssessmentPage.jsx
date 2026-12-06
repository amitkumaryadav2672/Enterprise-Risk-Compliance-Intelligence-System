import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Check, X, Sparkles, AlertCircle, CheckCircle2, Save, ShieldCheck } from "lucide-react";
import {
  analyzeDocumentRisks,
  listDocuments,
  listRisks,
  reviewRiskAssessment,
} from "../services/api";
import RiskBadge from "../components/RiskBadge";

const CATEGORIES = [
  "All",
  "Operational",
  "Financial",
  "Compliance",
  "Data Security",
  "Technology",
  "AI and Model",
  "Third-Party",
];
const LEVELS = ["All", "Critical", "High", "Medium", "Low"];
const STATUSES = ["All", "pending_review", "approved", "modified", "rejected"];
const EFFECTIVENESS_OPTIONS = [
  { value: "not_evaluated", label: "Not Evaluated" },
  { value: "ineffective", label: "Ineffective (Controls Missing/Failing)" },
  { value: "partially_effective", label: "Partially Effective" },
  { value: "effective", label: "Effective (Controls Verified)" },
];

export default function RiskAssessmentPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const initialDoc = searchParams.get("doc") || "";
  const [documents, setDocuments] = useState([]);
  const [selectedDocId, setSelectedDocId] = useState(initialDoc);
  const [filterDocId, setFilterDocId] = useState(initialDoc || "All");
  const [processName, setProcessName] = useState("");
  const [assessments, setAssessments] = useState([]);
  const [categoryFilter, setCategoryFilter] = useState("All");
  const [levelFilter, setLevelFilter] = useState("All");
  const [statusFilter, setStatusFilter] = useState("All");
  const [notesDraft, setNotesDraft] = useState({});
  const [loading, setLoading] = useState(true);
  const [analyzing, setAnalyzing] = useState(false);
  const [savingId, setSavingId] = useState(null);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const loadAll = async () => {
    setLoading(true);
    try {
      const [docs, risks] = await Promise.all([
        listDocuments(),
        listRisks({
          documentId: filterDocId !== "All" ? Number(filterDocId) : null,
          riskCategory: categoryFilter,
          riskLevel: levelFilter,
          status: statusFilter,
        }),
      ]);
      setDocuments(docs);
      setAssessments(risks);
      if (!selectedDocId && docs.length > 0) {
        setSelectedDocId(String(docs[0].id));
      }
      const initialNotes = {};
      risks.forEach((r) => {
        initialNotes[r.id] = r.reviewer_notes || "";
      });
      setNotesDraft(initialNotes);
      setError("");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAll();
  }, [categoryFilter, levelFilter, statusFilter, filterDocId]);

  const handleAnalyze = async () => {
    if (!selectedDocId) {
      setError("Upload or select a document first.");
      return;
    }
    setError("");
    setSuccess("");
    setAnalyzing(true);
    try {
      const res = await analyzeDocumentRisks(Number(selectedDocId), processName.trim());
      setFilterDocId(String(selectedDocId));
      setSearchParams({ doc: String(selectedDocId) });
      setSuccess(
        `${res.document_name}: ${res.findings_created} inherent risk assessment(s) generated. ${res.summary}`
      );
      await loadAll();
    } catch (err) {
      setError(err.message);
    } finally {
      setAnalyzing(false);
    }
  };

  const handleReviewUpdate = async (id, patch) => {
    setError("");
    setSuccess("");
    setSavingId(id);
    try {
      const updated = await reviewRiskAssessment(id, patch);
      setAssessments((prev) => prev.map((item) => (item.id === id ? updated : item)));
      setSuccess(
        `Saved review for #${id}: Active ${updated.risk_level} (${updated.risk_score}/25), Controls=${updated.control_effectiveness.replace("_", " ")}.`
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setSavingId(null);
    }
  };

  const toggleGapConfirmed = (item, gapId) => {
    const currentConfirmed = item.control_gaps.filter((g) => g.is_confirmed).map((g) => g.id);
    const next = currentConfirmed.includes(gapId)
      ? currentConfirmed.filter((id) => id !== gapId)
      : [...currentConfirmed, gapId];
    handleReviewUpdate(item.id, { confirmed_gap_ids: next });
  };

  const toggleRecAccepted = (item, recId) => {
    const currentAccepted = item.recommendations.filter((r) => r.is_accepted).map((r) => r.id);
    const next = currentAccepted.includes(recId)
      ? currentAccepted.filter((id) => id !== recId)
      : [...currentAccepted, recId];
    handleReviewUpdate(item.id, { accepted_recommendation_ids: next });
  };

  return (
    <div>
      {error && (
        <div className="banner banner-error">
          <AlertCircle size={17} style={{ flexShrink: 0, marginTop: 1 }} />
          <span>{error}</span>
        </div>
      )}

      {success && (
        <div className="banner banner-success">
          <CheckCircle2 size={17} style={{ flexShrink: 0, marginTop: 1 }} />
          <span>{success}</span>
        </div>
      )}

      <div className="card" style={{ marginBottom: 18 }}>
        <div className="card-header">
          <h2 className="card-title">Run Inherent Risk &amp; Internal Control Assessment</h2>
          <span className="badge badge-info">Gemini Structured Output + Pydantic</span>
        </div>

        <div style={{ display: "flex", flexWrap: "wrap", gap: 12, alignItems: "flex-end" }}>
          <div style={{ flex: "2 1 260px" }}>
            <label
              htmlFor="risk-doc-select"
              style={{ display: "block", fontSize: 12, fontWeight: 600, marginBottom: 6 }}
            >
              Target Document
            </label>
            <select
              id="risk-doc-select"
              className="select"
              value={selectedDocId}
              onChange={(e) => setSelectedDocId(e.target.value)}
            >
              {documents.length === 0 ? (
                <option value="">No uploaded documents available</option>
              ) : (
                documents.map((doc) => (
                  <option key={doc.id} value={doc.id}>
                    #{doc.id} — {doc.original_filename}
                  </option>
                ))
              )}
            </select>
          </div>

          <div style={{ flex: "1 1 200px" }}>
            <label
              htmlFor="process-name"
              style={{ display: "block", fontSize: 12, fontWeight: 600, marginBottom: 6 }}
            >
              Business Process (Optional)
            </label>
            <input
              id="process-name"
              className="input"
              placeholder="e.g. Employee Access Management"
              value={processName}
              onChange={(e) => setProcessName(e.target.value)}
            />
          </div>

          <button
            type="button"
            className="btn btn-primary"
            onClick={handleAnalyze}
            disabled={analyzing || !selectedDocId}
          >
            <Sparkles size={15} /> {analyzing ? "Analyzing PDF..." : "Analyze Risks with Gemini"}
          </button>
        </div>
      </div>

      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          gap: 10,
          marginBottom: 18,
          alignItems: "center",
          justifyContent: "space-between",
        }}
      >
        <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
          {CATEGORIES.map((cat) => (
            <button
              key={cat}
              type="button"
              className={`btn btn-sm ${
                categoryFilter === cat ? "btn-primary" : "btn-secondary"
              }`}
              onClick={() => setCategoryFilter(cat)}
            >
              {cat}
            </button>
          ))}
        </div>

        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <select
            aria-label="Filter by severity"
            className="select"
            style={{ width: 150 }}
            value={levelFilter}
            onChange={(e) => setLevelFilter(e.target.value)}
          >
            {LEVELS.map((lvl) => (
              <option key={lvl} value={lvl}>
                {lvl === "All" ? "All Severities" : `${lvl} Risk`}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by status"
            className="select"
            style={{ width: 165 }}
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            {STATUSES.map((st) => (
              <option key={st} value={st}>
                {st === "All" ? "All Statuses" : st.replaceAll("_", " ")}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter findings by document"
            className="select"
            style={{ minWidth: 220 }}
            value={filterDocId}
            onChange={(e) => {
              const val = e.target.value;
              setFilterDocId(val);
              if (val === "All") {
                setSearchParams({});
              } else {
                setSearchParams({ doc: val });
              }
            }}
          >
            <option value="All">All Documents ({documents.length})</option>
            {documents.map((doc) => (
              <option key={doc.id} value={String(doc.id)}>
                Filter: #{doc.id} — {doc.original_filename}
              </option>
            ))}
          </select>
        </div>
      </div>

      {loading ? (
        <div className="card">Loading risk assessments...</div>
      ) : assessments.length === 0 ? (
        <div className="card" style={{ color: "var(--text-muted)", fontSize: 13 }}>
          No risk assessments match your filters. Choose a document above and click{" "}
          <strong>Analyze Risks with Gemini</strong>.
        </div>
      ) : (
        <div style={{ display: "grid", gap: 18 }}>
          {assessments.map((item) => {
            const isSaving = savingId === item.id;
            const controlsEvaluated = item.control_effectiveness !== "not_evaluated";
            const inherentL = item.inherent_likelihood ?? item.likelihood;
            const inherentI = item.inherent_impact ?? item.impact;
            const inherentS = item.inherent_score ?? item.risk_score;
            const inherentLvl = item.inherent_level ?? item.risk_level;

            return (
              <div key={item.id} className="card">
                <div className="card-header">
                  <div>
                    <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                      <span className="badge badge-neutral">{item.risk_category}</span>
                      <RiskBadge level={`Inherent: ${inherentLvl} (${inherentS}/25)`} />
                      {item.residual_score != null ? (
                        <RiskBadge level={`Residual: ${item.residual_level} (${item.residual_score}/25)`} />
                      ) : (
                        <span className="badge badge-neutral">Residual: Pending Control Review</span>
                      )}
                      <span
                        className={`badge ${
                          item.status === "approved"
                            ? "badge-low"
                            : item.status === "rejected"
                            ? "badge-critical"
                            : "badge-info"
                        }`}
                      >
                        {item.status.replace("_", " ")}
                      </span>
                      {item.process_name && (
                        <span className="badge badge-neutral">Process: {item.process_name}</span>
                      )}
                    </div>
                    <h3 style={{ margin: "8px 0 0", fontSize: 16 }}>{item.document_name}</h3>
                  </div>

                  <div style={{ display: "flex", gap: 8 }}>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      disabled={isSaving}
                      onClick={() =>
                        handleReviewUpdate(item.id, {
                          status: "approved",
                          reviewer_notes: notesDraft[item.id] ?? item.reviewer_notes,
                        })
                      }
                    >
                      <Check size={14} /> Approve
                    </button>
                    <button
                      type="button"
                      className="btn btn-danger btn-sm"
                      disabled={isSaving}
                      onClick={() =>
                        handleReviewUpdate(item.id, {
                          status: "rejected",
                          reviewer_notes: notesDraft[item.id] ?? item.reviewer_notes,
                        })
                      }
                    >
                      <X size={14} /> Reject
                    </button>
                  </div>
                </div>

                <p style={{ margin: "0 0 12px", fontSize: 14, lineHeight: 1.5 }}>
                  <strong>Identified Risk:</strong> {item.risk_description}
                </p>

                {item.control_gaps.length > 0 && (
                  <div
                    style={{
                      background: "var(--surface-muted)",
                      borderLeft: "3px solid var(--primary)",
                      padding: "10px 12px",
                      borderRadius: 6,
                      fontSize: 13,
                      marginBottom: 14,
                    }}
                  >
                    <strong>Document Evidence:</strong> {item.control_gaps[0].evidence}
                  </div>
                )}

                <div className="grid-2" style={{ marginBottom: 14 }}>
                  <div>
                    <div style={{ fontSize: 12, fontWeight: 700, marginBottom: 6 }}>
                      Control Gaps (click badge to confirm/unconfirm)
                    </div>
                    <ul style={{ margin: 0, paddingLeft: 18, fontSize: 13, lineHeight: 1.7 }}>
                      {item.control_gaps.map((gap) => (
                        <li key={gap.id}>
                          <button
                            type="button"
                            onClick={() => toggleGapConfirmed(item, gap.id)}
                            disabled={isSaving}
                            className={`badge ${gap.is_confirmed ? "badge-high" : "badge-neutral"}`}
                            style={{ border: "none", cursor: "pointer", marginRight: 6 }}
                          >
                            {gap.is_confirmed ? "Confirmed" : "Potential"}
                          </button>
                          {gap.gap_description}
                        </li>
                      ))}
                    </ul>
                  </div>

                  <div>
                    <div style={{ fontSize: 12, fontWeight: 700, marginBottom: 6 }}>
                      Recommended Corrective Actions (click badge to accept)
                    </div>
                    <ul style={{ margin: 0, paddingLeft: 18, fontSize: 13, lineHeight: 1.7 }}>
                      {item.recommendations.map((rec) => (
                        <li key={rec.id}>
                          <button
                            type="button"
                            onClick={() => toggleRecAccepted(item, rec.id)}
                            disabled={isSaving}
                            className={`badge ${rec.is_accepted ? "badge-low" : "badge-neutral"}`}
                            style={{ border: "none", cursor: "pointer", marginRight: 6 }}
                          >
                            {rec.priority} • {rec.is_accepted ? "Accepted" : "Proposed"}
                          </button>
                          {rec.recommendation}
                        </li>
                      ))}
                    </ul>
                  </div>
                </div>

                {/* Inherent & Residual Scoring + Control Effectiveness */}
                <div
                  style={{
                    background: "var(--surface-muted)",
                    borderRadius: 8,
                    padding: 12,
                    display: "grid",
                    gap: 12,
                    fontSize: 13,
                  }}
                >
                  <div style={{ display: "flex", flexWrap: "wrap", gap: 14, alignItems: "center" }}>
                    <strong>Inherent Risk:</strong>
                    <label style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                      Likelihood:
                      <select
                        className="select"
                        style={{ width: 64 }}
                        value={inherentL}
                        disabled={isSaving}
                        onChange={(e) =>
                          handleReviewUpdate(item.id, { likelihood: Number(e.target.value) })
                        }
                      >
                        {[1, 2, 3, 4, 5].map((n) => (
                          <option key={n} value={n}>
                            {n}
                          </option>
                        ))}
                      </select>
                    </label>

                    <label style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                      Impact:
                      <select
                        className="select"
                        style={{ width: 64 }}
                        value={inherentI}
                        disabled={isSaving}
                        onChange={(e) =>
                          handleReviewUpdate(item.id, { impact: Number(e.target.value) })
                        }
                      >
                        {[1, 2, 3, 4, 5].map((n) => (
                          <option key={n} value={n}>
                            {n}
                          </option>
                        ))}
                      </select>
                    </label>

                    <label style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                      <ShieldCheck size={15} color="var(--primary)" />
                      <strong>Control Effectiveness:</strong>
                      <select
                        className="select"
                        style={{ width: 230 }}
                        value={item.control_effectiveness}
                        disabled={isSaving}
                        onChange={(e) =>
                          handleReviewUpdate(item.id, {
                            control_effectiveness: e.target.value,
                          })
                        }
                      >
                        {EFFECTIVENESS_OPTIONS.map((opt) => (
                          <option key={opt.value} value={opt.value}>
                            {opt.label}
                          </option>
                        ))}
                      </select>
                    </label>
                  </div>

                  <div style={{ display: "flex", flexWrap: "wrap", gap: 14, alignItems: "center" }}>
                    <strong>Residual Risk:</strong>
                    <label style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                      Likelihood:
                      <select
                        className="select"
                        style={{ width: 64 }}
                        value={item.residual_likelihood ?? inherentL}
                        disabled={isSaving || !controlsEvaluated}
                        title={
                          controlsEvaluated
                            ? "Adjust residual likelihood"
                            : "Evaluate control effectiveness first"
                        }
                        onChange={(e) =>
                          handleReviewUpdate(item.id, {
                            residual_likelihood: Number(e.target.value),
                            residual_impact: item.residual_impact ?? inherentI,
                          })
                        }
                      >
                        {[1, 2, 3, 4, 5].map((n) => (
                          <option key={n} value={n}>
                            {n}
                          </option>
                        ))}
                      </select>
                    </label>

                    <label style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                      Impact:
                      <select
                        className="select"
                        style={{ width: 64 }}
                        value={item.residual_impact ?? inherentI}
                        disabled={isSaving || !controlsEvaluated}
                        title={
                          controlsEvaluated
                            ? "Adjust residual impact"
                            : "Evaluate control effectiveness first"
                        }
                        onChange={(e) =>
                          handleReviewUpdate(item.id, {
                            residual_likelihood: item.residual_likelihood ?? inherentL,
                            residual_impact: Number(e.target.value),
                          })
                        }
                      >
                        {[1, 2, 3, 4, 5].map((n) => (
                          <option key={n} value={n}>
                            {n}
                          </option>
                        ))}
                      </select>
                    </label>

                    {!controlsEvaluated && (
                      <span style={{ fontSize: 12, color: "var(--text-muted)" }}>
                        (Select Control Effectiveness first to unlock Residual Risk scoring)
                      </span>
                    )}

                    <span style={{ color: "var(--text-muted)", marginLeft: "auto" }}>
                      AI Confidence: <strong>{item.confidence}</strong>
                    </span>
                  </div>

                  <div style={{ display: "flex", gap: 8 }}>
                    <input
                      className="input"
                      placeholder="Consultant review comments / control justification..."
                      value={notesDraft[item.id] ?? ""}
                      onChange={(e) =>
                        setNotesDraft((prev) => ({ ...prev, [item.id]: e.target.value }))
                      }
                    />
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      disabled={isSaving}
                      onClick={() =>
                        handleReviewUpdate(item.id, {
                          reviewer_notes: notesDraft[item.id] ?? "",
                        })
                      }
                    >
                      <Save size={13} /> Save Comment
                    </button>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
