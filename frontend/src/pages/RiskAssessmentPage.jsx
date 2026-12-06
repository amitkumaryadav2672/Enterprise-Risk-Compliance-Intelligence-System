import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Check, X, Sparkles, AlertCircle, CheckCircle2, Save, ShieldCheck, Link2, Plus } from "lucide-react";
import {
  analyzeDocumentRisks,
  assignRiskToProcess,
  createProcess,
  createRiskControlMapping,
  deleteRiskControlMapping,
  listControlAssessments,
  listDocuments,
  listProcesses,
  listRiskControlMappings,
  listRisks,
  reviewRiskAssessment,
} from "../services/api";
import RiskBadge from "../components/RiskBadge";
import {
  CONTROL_EFFECTIVENESS_OPTIONS,
  REVIEW_STATUSES_FILTER,
  RISK_CATEGORIES_FILTER,
  RISK_DOMAIN_OPTIONS,
  RISK_SEVERITIES_FILTER,
  TREATMENT_STATUS_OPTIONS,
} from "../constants/platform";

const CATEGORIES = RISK_CATEGORIES_FILTER;
const LEVELS = RISK_SEVERITIES_FILTER;
const STATUSES = REVIEW_STATUSES_FILTER;
const EFFECTIVENESS_OPTIONS = CONTROL_EFFECTIVENESS_OPTIONS;

export default function RiskAssessmentPage({ user }) {
  const isReviewer = ["admin", "reviewer"].includes((user?.role || "").toLowerCase());
  const [searchParams, setSearchParams] = useSearchParams();
  const initialDoc = searchParams.get("doc") || "";
  const [documents, setDocuments] = useState([]);
  const [processes, setProcesses] = useState([]);
  const [controls, setControls] = useState([]);
  const [mappings, setMappings] = useState([]);
  const [selectedDocId, setSelectedDocId] = useState(initialDoc);
  const [filterDocId, setFilterDocId] = useState(initialDoc || "All");
  const [processName, setProcessName] = useState("");
  const [assessments, setAssessments] = useState([]);
  const [categoryFilter, setCategoryFilter] = useState("All");
  const [levelFilter, setLevelFilter] = useState("All");
  const [statusFilter, setStatusFilter] = useState("All");
  const [processFilter, setProcessFilter] = useState("All");
  const [treatmentFilter, setTreatmentFilter] = useState("All");
  const [newProcessName, setNewProcessName] = useState("");
  const [newProcessDomain, setNewProcessDomain] = useState("Operational");
  const [creatingProcess, setCreatingProcess] = useState(false);
  const [linkRiskId, setLinkRiskId] = useState("");
  const [linkControlId, setLinkControlId] = useState("");
  const [notesDraft, setNotesDraft] = useState({});
  const [loading, setLoading] = useState(true);
  const [analyzing, setAnalyzing] = useState(false);
  const [savingId, setSavingId] = useState(null);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const loadAll = async () => {
    setLoading(true);
    try {
      const [docs, risks, procs, ctrls, maps] = await Promise.all([
        listDocuments(),
        listRisks({
          documentId: filterDocId !== "All" ? Number(filterDocId) : null,
          processId: processFilter,
          riskCategory: categoryFilter,
          riskLevel: levelFilter,
          status: statusFilter,
          treatmentStatus: treatmentFilter,
        }),
        listProcesses(),
        listControlAssessments(),
        listRiskControlMappings(),
      ]);
      setDocuments(docs);
      setAssessments(risks);
      setProcesses(procs || []);
      setControls(ctrls || []);
      setMappings(maps || []);
      if (!selectedDocId && docs.length > 0) {
        setSelectedDocId(String(docs[0].id));
      }
      if (!linkRiskId && risks.length > 0) {
        setLinkRiskId(String(risks[0].id));
      }
      if (!linkControlId && ctrls?.length > 0) {
        setLinkControlId(String(ctrls[0].id));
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
  }, [categoryFilter, levelFilter, statusFilter, processFilter, treatmentFilter, filterDocId]);

  const handleCreateProcess = async (e) => {
    e.preventDefault();
    if (!newProcessName.trim()) return;
    setError("");
    setSuccess("");
    setCreatingProcess(true);
    try {
      const created = await createProcess({
        processName: newProcessName.trim(),
        riskDomain: newProcessDomain,
      });
      setNewProcessName("");
      setSuccess(`Created business process '${created.process_name}'.`);
      await loadAll();
    } catch (err) {
      setError(err.message);
    } finally {
      setCreatingProcess(false);
    }
  };

  const handleAssignProcess = async (riskId, nextProcessId) => {
    if (!nextProcessId) return;
    setError("");
    setSuccess("");
    setSavingId(riskId);
    try {
      const res = await assignRiskToProcess(Number(nextProcessId), riskId);
      setSuccess(`Mapped finding #${riskId} to process '${res.process_name}'.`);
      await loadAll();
    } catch (err) {
      setError(err.message);
    } finally {
      setSavingId(null);
    }
  };

  const handleCreateMapping = async () => {
    if (!linkRiskId || !linkControlId) {
      setError("Select both a risk finding and an internal control to link.");
      return;
    }
    setError("");
    setSuccess("");
    try {
      await createRiskControlMapping({
        riskId: Number(linkRiskId),
        controlAssessmentId: Number(linkControlId),
      });
      setSuccess(`Linked risk #${linkRiskId} with control #${linkControlId}.`);
      await loadAll();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleRemoveMapping = async (mappingId) => {
    setError("");
    setSuccess("");
    try {
      await deleteRiskControlMapping(mappingId);
      setSuccess("Removed risk-control association.");
      await loadAll();
    } catch (err) {
      setError(err.message);
    }
  };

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

      <div className="card" style={{ marginBottom: 18 }}>
        <div className="card-header" style={{ flexWrap: "wrap" }}>
          <h2 className="card-title">Business Process &amp; Risk-Control Mapping</h2>
          <span className="badge badge-neutral">
            {processes.length} Processes • {mappings.length} Linked Controls
          </span>
        </div>

        <div className="grid-2" style={{ gap: 14 }}>
          <form onSubmit={handleCreateProcess} style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <input
              className="input"
              style={{ flex: "2 1 160px" }}
              placeholder="New business process (e.g. Employee Onboarding)"
              value={newProcessName}
              onChange={(e) => setNewProcessName(e.target.value)}
            />
            <select
              className="select"
              style={{ flex: "1 1 130px" }}
              value={newProcessDomain}
              onChange={(e) => setNewProcessDomain(e.target.value)}
            >
              {RISK_DOMAIN_OPTIONS.map((d) => (
                <option key={d} value={d}>
                  {d}
                </option>
              ))}
            </select>
            <button type="submit" className="btn btn-secondary btn-sm" disabled={creatingProcess}>
              <Plus size={14} /> {creatingProcess ? "Adding..." : "Add Process"}
            </button>
          </form>

          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
            <select
              aria-label="Select risk to link"
              className="select"
              style={{ flex: "1 1 150px" }}
              value={linkRiskId}
              onChange={(e) => setLinkRiskId(e.target.value)}
            >
              <option value="">Select risk...</option>
              {assessments.map((a) => (
                <option key={a.id} value={String(a.id)}>
                  #{a.id} {a.risk_title || a.risk_category}
                </option>
              ))}
            </select>
            <select
              aria-label="Select control to link"
              className="select"
              style={{ flex: "1 1 150px" }}
              value={linkControlId}
              onChange={(e) => setLinkControlId(e.target.value)}
            >
              <option value="">Select internal control...</option>
              {controls.map((c) => (
                <option key={c.id} value={String(c.id)}>
                  #{c.id} {c.control_name}
                </option>
              ))}
            </select>
            <button type="button" className="btn btn-secondary btn-sm" onClick={handleCreateMapping}>
              <Link2 size={14} /> Link Control
            </button>
          </div>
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
            aria-label="Filter by process"
            className="select"
            style={{ width: 175 }}
            value={processFilter}
            onChange={(e) => setProcessFilter(e.target.value)}
          >
            <option value="All">All Processes</option>
            {processes.map((p) => (
              <option key={p.id} value={String(p.id)}>
                {p.process_name} ({p.risk_count})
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
                {st === "All" ? "All Review Status" : st.replaceAll("_", " ")}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by treatment status"
            className="select"
            style={{ width: 165 }}
            value={treatmentFilter}
            onChange={(e) => setTreatmentFilter(e.target.value)}
          >
            <option value="All">All Treatments</option>
            {TREATMENT_STATUS_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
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
                      <span className="badge badge-neutral">
                        Treatment: {(item.treatment_status || "not_started").replaceAll("_", " ")}
                      </span>
                    </div>
                    <h3 style={{ margin: "8px 0 0", fontSize: 16 }}>
                      {item.risk_title ? `${item.risk_title} — ` : ""}
                      {item.document_name}
                      {item.supporting_page_number ? ` (Page ${item.supporting_page_number})` : ""}
                    </h3>
                  </div>

                  {isReviewer && (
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
                  )}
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

                  <div style={{ display: "flex", flexWrap: "wrap", gap: 12, alignItems: "center" }}>
                    <label style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                      <strong>Business Process:</strong>
                      <select
                        className="select"
                        style={{ width: 210 }}
                        value={item.process_id ? String(item.process_id) : ""}
                        disabled={isSaving}
                        onChange={(e) => handleAssignProcess(item.id, e.target.value)}
                      >
                        <option value="">Unassigned</option>
                        {processes.map((p) => (
                          <option key={p.id} value={String(p.id)}>
                            {p.process_name}
                          </option>
                        ))}
                      </select>
                    </label>

                    <label style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                      <strong>Treatment Status:</strong>
                      <select
                        className="select"
                        style={{ width: 155 }}
                        value={item.treatment_status || "not_started"}
                        disabled={isSaving}
                        onChange={(e) =>
                          handleReviewUpdate(item.id, { treatment_status: e.target.value })
                        }
                      >
                        {TREATMENT_STATUS_OPTIONS.map((opt) => (
                          <option key={opt.value} value={opt.value}>
                            {opt.label}
                          </option>
                        ))}
                      </select>
                    </label>

                    {mappings.filter((m) => m.risk_id === item.id).length > 0 && (
                      <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
                        <strong>Linked Controls:</strong>
                        {mappings
                          .filter((m) => m.risk_id === item.id)
                          .map((m) => (
                            <span
                              key={m.id}
                              className="badge badge-info"
                              style={{ display: "inline-flex", alignItems: "center", gap: 4 }}
                            >
                              {m.control_name}
                              <button
                                type="button"
                                onClick={() => handleRemoveMapping(m.id)}
                                title="Unlink control"
                                style={{
                                  border: "none",
                                  background: "transparent",
                                  cursor: "pointer",
                                  padding: 0,
                                  color: "inherit",
                                  fontWeight: 700,
                                }}
                              >
                                ×
                              </button>
                            </span>
                          ))}
                      </div>
                    )}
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
