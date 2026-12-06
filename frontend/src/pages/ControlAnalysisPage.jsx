import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  AlertCircle,
  CheckCircle2,
  ClipboardCheck,
  ShieldCheck,
  Sparkles,
  XCircle,
} from "lucide-react";
import {
  analyzeDocumentControls,
  listControlAssessments,
  listDocuments,
  verifyControlAssessment,
} from "../services/api";
import { RISK_CATEGORIES_FILTER } from "../constants/platform";

const CATEGORIES = RISK_CATEGORIES_FILTER;

const CLASSIFICATION_LABELS = {
  not_mentioned_in_policy: { text: "Undocumented", cls: "badge-critical" },
  incomplete_control_documentation: { text: "Incomplete Docs", cls: "badge-high" },
  incomplete_control: { text: "Incomplete Docs", cls: "badge-high" },
  documented_gap: { text: "Documented Gap", cls: "badge-medium" },
  documented_sufficiently: { text: "Documented (Unverified)", cls: "badge-info" },
  verified_effective: { text: "Verified Effective", cls: "badge-low" },
};

const EFFECTIVENESS_OPTIONS = [
  { value: "undocumented", label: "Undocumented" },
  { value: "incomplete", label: "Incomplete" },
  { value: "documented", label: "Documented (Paper Only)" },
  { value: "ineffective", label: "Ineffective" },
  { value: "partially_effective", label: "Partially Effective" },
  { value: "verified_effective", label: "Verified Effective (Operating)" },
];

export default function ControlAnalysisPage({ user }) {
  const isReviewer = ["admin", "reviewer"].includes((user?.role || "").toLowerCase());
  const [searchParams, setSearchParams] = useSearchParams();
  const initialDoc = searchParams.get("doc") || "";
  const [documents, setDocuments] = useState([]);
  const [selectedDocId, setSelectedDocId] = useState(initialDoc);
  const [filterDocId, setFilterDocId] = useState(initialDoc || "All");
  const [categoryFilter, setCategoryFilter] = useState("All");
  const [controls, setControls] = useState([]);
  const [notesDraft, setNotesDraft] = useState({});
  const [loading, setLoading] = useState(true);
  const [analyzing, setAnalyzing] = useState(false);
  const [savingId, setSavingId] = useState(null);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const loadData = async () => {
    setLoading(true);
    try {
      const [docs, items] = await Promise.all([
        listDocuments(),
        listControlAssessments({
          documentId: filterDocId !== "All" ? Number(filterDocId) : null,
          controlCategory: categoryFilter,
        }),
      ]);
      setDocuments(docs);
      setControls(items);
      if (!selectedDocId && docs.length > 0) {
        setSelectedDocId(String(docs[0].id));
      }
      const nextNotes = {};
      items.forEach((c) => {
        nextNotes[c.id] = c.reviewer_notes || "";
      });
      setNotesDraft(nextNotes);
      setError("");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, [filterDocId, categoryFilter]);

  const handleAnalyze = async () => {
    if (!selectedDocId) {
      setError("Upload or select a PDF document first.");
      return;
    }
    setError("");
    setSuccess("");
    setAnalyzing(true);
    try {
      const res = await analyzeDocumentControls(
        Number(selectedDocId),
        categoryFilter !== "All" ? categoryFilter : ""
      );
      setFilterDocId(String(selectedDocId));
      setSearchParams({ doc: String(selectedDocId) });
      setSuccess(
        `${res.document_name}: ${res.controls_assessed} internal control(s) evaluated. ${res.summary}`
      );
      await loadData();
    } catch (err) {
      setError(err.message);
    } finally {
      setAnalyzing(false);
    }
  };

  const handleVerify = async (item, nextStatus) => {
    setError("");
    setSuccess("");
    setSavingId(item.id);
    try {
      const updated = await verifyControlAssessment(item.id, {
        effectiveness_status: nextStatus,
        reviewer_notes: notesDraft[item.id] ?? item.reviewer_notes ?? "",
      });
      setControls((prev) => prev.map((c) => (c.id === item.id ? updated : c)));
      setSuccess(`Updated '${item.control_name}' to ${updated.effectiveness_status}.`);
    } catch (err) {
      setError(err.message);
    } finally {
      setSavingId(null);
    }
  };

  const renderElementPill = (label, ok) => (
    <span
      key={label}
      className={`badge ${ok ? "badge-low" : "badge-critical"}`}
      style={{ display: "inline-flex", alignItems: "center", gap: 4 }}
    >
      {ok ? <CheckCircle2 size={12} /> : <XCircle size={12} />}
      {label}
    </span>
  );

  return (
    <div>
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

      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-header">
          <div>
            <h2 className="card-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <ClipboardCheck size={18} /> 5-Element Internal Control Gap Analysis
            </h2>
            <p style={{ margin: "4px 0 0", fontSize: 12, color: "var(--text-muted)" }}>
              Evaluates Owner/Reviewer, Frequency, Approver, Audit Evidence Retention, and
              Unauthorized-Access Escalation.
            </p>
          </div>
          <span className="badge badge-info">Python Rules + Gemini Policy Review</span>
        </div>

        <div
          style={{
            display: "grid",
            gridTemplateColumns: "2fr 1fr auto",
            gap: 12,
            alignItems: "end",
          }}
        >
          <div>
            <label style={{ display: "block", fontSize: 12, fontWeight: 600, marginBottom: 6 }}>
              Target Policy PDF
            </label>
            <select
              className="select"
              value={selectedDocId}
              onChange={(e) => setSelectedDocId(e.target.value)}
            >
              {documents.length === 0 && <option value="">No uploaded PDFs available</option>}
              {documents.map((doc) => (
                <option key={doc.id} value={String(doc.id)}>
                  #{doc.id} — {doc.original_filename} ({doc.page_count}p)
                </option>
              ))}
            </select>
          </div>

          <div>
            <label style={{ display: "block", fontSize: 12, fontWeight: 600, marginBottom: 6 }}>
              Filter by Document
            </label>
            <select
              className="select"
              value={filterDocId}
              onChange={(e) => setFilterDocId(e.target.value)}
            >
              <option value="All">All Documents ({documents.length})</option>
              {documents.map((doc) => (
                <option key={doc.id} value={String(doc.id)}>
                  {doc.original_filename}
                </option>
              ))}
            </select>
          </div>

          <button
            type="button"
            className="btn btn-primary"
            onClick={handleAnalyze}
            disabled={analyzing || !selectedDocId}
          >
            <Sparkles size={15} />
            {analyzing ? "Evaluating Controls..." : "Analyze Internal Controls"}
          </button>
        </div>
      </div>

      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 18 }}>
        {CATEGORIES.map((cat) => (
          <button
            key={cat}
            type="button"
            className={`btn btn-sm ${categoryFilter === cat ? "btn-primary" : "btn-secondary"}`}
            onClick={() => setCategoryFilter(cat)}
          >
            {cat}
          </button>
        ))}
      </div>

      {loading ? (
        <div className="card">Loading control assessments...</div>
      ) : controls.length === 0 ? (
        <div className="card">
          <p style={{ margin: 0, fontSize: 13, color: "var(--text-muted)" }}>
            No internal control assessments yet. Select a PDF above and click{" "}
            <strong>Analyze Internal Controls</strong>.
          </p>
        </div>
      ) : (
        <div style={{ display: "grid", gap: 16 }}>
          {controls.map((item) => {
            const clsBadge =
              CLASSIFICATION_LABELS[item.control_classification] ||
              CLASSIFICATION_LABELS.incomplete_control;
            return (
              <div key={item.id} className="card">
                <div className="card-header" style={{ flexWrap: "wrap" }}>
                  <div>
                    <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                      <span className="badge badge-neutral">{item.control_category}</span>
                      <span className={`badge ${clsBadge.cls}`}>{clsBadge.text}</span>
                      <span className="badge badge-info">
                        Status: {item.effectiveness_status.replaceAll("_", " ")}
                      </span>
                      <span className="badge badge-neutral">
                        Completeness: {item.completeness_score}/5
                      </span>
                    </div>
                    <h3 style={{ margin: "8px 0 2px", fontSize: 16 }}>{item.control_name}</h3>
                    <p style={{ margin: 0, fontSize: 12, color: "var(--text-muted)" }}>
                      Document: <strong>{item.document_name}</strong>
                      {item.supporting_page_number ? ` • Page ${item.supporting_page_number}` : ""}
                      {item.process_name ? ` • Process: ${item.process_name}` : ""}
                      {item.control_owner ? ` • Owner: ${item.control_owner}` : ""}
                      {item.review_frequency ? ` • Frequency: ${item.review_frequency}` : ""}
                      {` • AI Confidence: ${item.ai_confidence || "medium"}`}
                    </p>
                  </div>
                </div>

                <p style={{ fontSize: 13.5, margin: "0 0 12px" }}>{item.control_description}</p>

                <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 14 }}>
                  {renderElementPill("1. Owner / Reviewer", item.has_owner_reviewer)}
                  {renderElementPill("2. Frequency", item.has_review_frequency)}
                  {renderElementPill("3. Approver", item.has_approver)}
                  {renderElementPill("4. Evidence Retained", item.has_evidence_maintained)}
                  {renderElementPill("5. Unauthorized Action", item.has_unauthorized_action)}
                </div>

                <div
                  style={{
                    background: "var(--surface-muted)",
                    border: "1px solid var(--border)",
                    borderRadius: 8,
                    padding: 12,
                    fontSize: 12.5,
                    marginBottom: 12,
                  }}
                >
                  <strong>Supporting Policy Evidence:</strong> {item.policy_evidence}
                </div>

                {item.identified_gaps?.length > 0 && (
                  <div style={{ marginBottom: 12 }}>
                    <strong style={{ fontSize: 12.5 }}>Identified Control Gaps:</strong>
                    <ul style={{ margin: "6px 0 0", paddingLeft: 20, fontSize: 13 }}>
                      {item.identified_gaps.map((gap, idx) => (
                        <li key={idx} style={{ marginBottom: 4 }}>
                          {gap}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                <div style={{ fontSize: 13, marginBottom: 14 }}>
                  <strong>Recommended Corrective Action:</strong> {item.recommended_action}
                </div>

                <div
                  style={{
                    borderTop: "1px solid var(--border)",
                    paddingTop: 12,
                    display: "grid",
                    gridTemplateColumns: "1fr 220px auto",
                    gap: 10,
                    alignItems: "center",
                  }}
                >
                  <input
                    className="input"
                    placeholder="Consultant verification notes (evidence reviewed, testing result...)"
                    value={notesDraft[item.id] ?? ""}
                    onChange={(e) =>
                      setNotesDraft((prev) => ({ ...prev, [item.id]: e.target.value }))
                    }
                  />
                  <select
                    className="select"
                    value={item.effectiveness_status}
                    disabled={savingId === item.id}
                    onChange={(e) => handleVerify(item, e.target.value)}
                  >
                    {EFFECTIVENESS_OPTIONS.filter(
                      (opt) => isReviewer || opt.value !== "verified_effective"
                    ).map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    disabled={savingId === item.id || !isReviewer}
                    title={
                      isReviewer
                        ? "Requires operational evidence notes"
                        : "Requires Reviewer or Administrator role"
                    }
                    onClick={() => handleVerify(item, "verified_effective")}
                  >
                    <ShieldCheck size={14} /> Verify Effective
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
