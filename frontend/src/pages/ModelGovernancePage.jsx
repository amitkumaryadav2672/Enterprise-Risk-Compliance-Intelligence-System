import { useEffect, useState } from "react";
import {
  AlertCircle,
  BrainCircuit,
  CheckCircle2,
  Download,
  Scale,
  UploadCloud,
} from "lucide-react";
import {
  downloadSampleGovernanceCsv,
  evaluateModelDataset,
  listModelEvaluations,
  updateGovernanceChecklist,
} from "../services/api";
import RiskBadge from "../components/RiskBadge";
import SimpleMarkdown from "../components/SimpleMarkdown";

function pct(val) {
  if (val === null || val === undefined) return "N/A";
  return `${(Number(val) * 100).toFixed(1)}%`;
}

export default function ModelGovernancePage() {
  const [evaluations, setEvaluations] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [file, setFile] = useState(null);
  const [modelName, setModelName] = useState("Credit Risk Classifier");
  const [modelVersion, setModelVersion] = useState("1.0");
  const [targetColumn, setTargetColumn] = useState("y_true");
  const [predictionColumn, setPredictionColumn] = useState("y_pred");
  const [protectedColumn, setProtectedColumn] = useState("gender");
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [savingItemId, setSavingItemId] = useState(null);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const loadEvaluations = () => {
    setLoading(true);
    listModelEvaluations()
      .then((rows) => {
        setEvaluations(rows);
        if (rows.length > 0 && !selectedId) {
          setSelectedId(rows[0].id);
        }
        setError("");
      })
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadEvaluations();
  }, []);

  const handleEvaluate = async (event) => {
    event.preventDefault();
    if (!file) {
      setError("Please select a CSV evaluation dataset first.");
      return;
    }
    setError("");
    setSuccess("");
    setSubmitting(true);
    try {
      const created = await evaluateModelDataset({
        file,
        modelName,
        modelVersion,
        targetColumn,
        predictionColumn,
        protectedColumn,
      });
      setEvaluations((prev) => [created, ...prev]);
      setSelectedId(created.id);
      setFile(null);
      setSuccess(
        `Evaluated '${created.model_name}' v${created.model_version} on ${created.row_count} dataset rows.`
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  };

  const handleChecklistToggle = async (item, nextStatus) => {
    setSavingItemId(item.id);
    setError("");
    try {
      const updated = await updateGovernanceChecklist(item.id, { status: nextStatus });
      setEvaluations((prev) =>
        prev.map((ev) =>
          ev.id === item.evaluation_id
            ? {
                ...ev,
                checklist_items: ev.checklist_items.map((ci) =>
                  ci.id === item.id ? updated : ci
                ),
              }
            : ev
        )
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setSavingItemId(null);
    }
  };

  const active = evaluations.find((ev) => ev.id === selectedId) || evaluations[0] || null;
  const cm = active?.confusion_matrix_data;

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
        <div className="card-header" style={{ flexWrap: "wrap" }}>
          <div>
            <h2 className="card-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <BrainCircuit size={18} /> AI Model Risk &amp; Governance Evaluation
            </h2>
            <p style={{ margin: "4px 0 0", fontSize: 12, color: "var(--text-muted)" }}>
              Upload a CSV dataset to compute measured Scikit-learn metrics, data quality,
              fairness (when protected groups exist), and explainability.
            </p>
          </div>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={downloadSampleGovernanceCsv}
          >
            <Download size={14} /> Download Sample CSV
          </button>
        </div>

        <form onSubmit={handleEvaluate} style={{ display: "grid", gap: 12 }}>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: 12 }}>
            <div>
              <label style={{ display: "block", fontSize: 12, fontWeight: 600, marginBottom: 5 }}>
                Model Name
              </label>
              <input
                className="input"
                value={modelName}
                onChange={(e) => setModelName(e.target.value)}
                required
              />
            </div>
            <div>
              <label style={{ display: "block", fontSize: 12, fontWeight: 600, marginBottom: 5 }}>
                Model Version
              </label>
              <input
                className="input"
                value={modelVersion}
                onChange={(e) => setModelVersion(e.target.value)}
              />
            </div>
            <div>
              <label style={{ display: "block", fontSize: 12, fontWeight: 600, marginBottom: 5 }}>
                Target Column (y_true)
              </label>
              <input
                className="input"
                value={targetColumn}
                onChange={(e) => setTargetColumn(e.target.value)}
                required
              />
            </div>
            <div>
              <label style={{ display: "block", fontSize: 12, fontWeight: 600, marginBottom: 5 }}>
                Prediction Column (y_pred)
              </label>
              <input
                className="input"
                value={predictionColumn}
                onChange={(e) => setPredictionColumn(e.target.value)}
                required
              />
            </div>
            <div>
              <label style={{ display: "block", fontSize: 12, fontWeight: 600, marginBottom: 5 }}>
                Protected Column (Optional)
              </label>
              <input
                className="input"
                placeholder="e.g. gender"
                value={protectedColumn}
                onChange={(e) => setProtectedColumn(e.target.value)}
              />
            </div>
          </div>

          <div style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
            <input
              type="file"
              accept=".csv,text/csv"
              onChange={(e) => setFile(e.target.files?.[0] || null)}
            />
            <button type="submit" className="btn btn-primary" disabled={submitting}>
              <UploadCloud size={15} />
              {submitting ? "Evaluating Dataset..." : "Run Measured ML Evaluation"}
            </button>
          </div>
        </form>
      </div>

      {loading ? (
        <div className="card">Loading AI model evaluations...</div>
      ) : !active ? (
        <div className="card">
          <p style={{ margin: 0, fontSize: 13, color: "var(--text-muted)" }}>
            No model evaluations yet. Download the sample CSV above or upload your own CSV dataset.
          </p>
        </div>
      ) : (
        <>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 16 }}>
            {evaluations.map((ev) => (
              <button
                key={ev.id}
                type="button"
                className={`btn btn-sm ${ev.id === active.id ? "btn-primary" : "btn-secondary"}`}
                onClick={() => setSelectedId(ev.id)}
              >
                #{ev.id} {ev.model_name} (v{ev.model_version})
              </button>
            ))}
          </div>

          <div className="grid-4" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))" }}>
            <div className="card">
              <div className="stat-label">Measured Accuracy</div>
              <div className="stat-value">{pct(active.measured_metrics?.accuracy)}</div>
              <div className="stat-note">{active.measured_metrics?.evaluated_rows} valid rows</div>
            </div>
            <div className="card">
              <div className="stat-label">Precision (Weighted)</div>
              <div className="stat-value">{pct(active.measured_metrics?.precision_weighted)}</div>
              <div className="stat-note">Scikit-learn measured</div>
            </div>
            <div className="card">
              <div className="stat-label">Recall (Weighted)</div>
              <div className="stat-value">{pct(active.measured_metrics?.recall_weighted)}</div>
              <div className="stat-note">Scikit-learn measured</div>
            </div>
            <div className="card">
              <div className="stat-label">F1-Score (Weighted)</div>
              <div className="stat-value">{pct(active.measured_metrics?.f1_weighted)}</div>
              <div className="stat-note">
                Model Risk: <RiskBadge level={active.model_risk_level} />
              </div>
            </div>
          </div>

          <div className="grid-2">
            <div className="card">
              <h3 className="card-title" style={{ marginBottom: 12 }}>
                Measured Confusion Matrix
              </h3>
              {cm?.labels?.length ? (
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Actual \ Pred</th>
                        {cm.labels.map((lbl) => (
                          <th key={lbl}>{lbl}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {cm.matrix.map((row, rIdx) => (
                        <tr key={rIdx}>
                          <td>
                            <strong>{cm.labels[rIdx]}</strong>
                          </td>
                          {row.map((val, cIdx) => (
                            <td key={cIdx}>
                              <strong>{val}</strong>
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p style={{ fontSize: 13 }}>No confusion matrix data.</p>
              )}
            </div>

            <div className="card">
              <h3 className="card-title" style={{ marginBottom: 12 }}>
                Data Quality &amp; Missing-Value Report (Pandas)
              </h3>
              <p style={{ fontSize: 13, margin: "0 0 10px" }}>
                Rows: <strong>{active.data_quality_report?.total_rows}</strong> • Columns:{" "}
                <strong>{active.data_quality_report?.total_columns}</strong> • Missing Cells:{" "}
                <strong>
                  {active.data_quality_report?.total_missing_cells} (
                  {active.data_quality_report?.missing_percentage}%)
                </strong>{" "}
                • Duplicate Rows: <strong>{active.data_quality_report?.duplicate_rows}</strong>
              </p>
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                {Object.entries(active.data_quality_report?.missing_by_column || {}).map(
                  ([col, cnt]) => (
                    <span
                      key={col}
                      className={`badge ${cnt > 0 ? "badge-high" : "badge-low"}`}
                    >
                      {col}: {cnt} missing
                    </span>
                  )
                )}
              </div>
            </div>
          </div>

          <div className="grid-2">
            <div className="card">
              <h3 className="card-title" style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 10 }}>
                <Scale size={16} /> Bias &amp; Fairness Evaluation
              </h3>
              {active.fairness_status !== "evaluated" ? (
                <div className="banner banner-warn" style={{ marginBottom: 0 }}>
                  <span>{active.fairness_report?.reason}</span>
                </div>
              ) : (
                <>
                  <p style={{ fontSize: 13, margin: "0 0 10px" }}>
                    Protected Column: <strong>{active.fairness_report.protected_column}</strong> •
                    Accuracy Gap: <strong>{active.fairness_report.accuracy_disparity_gap}</strong> •
                    Disparity Flagged:{" "}
                    <strong>{active.fairness_report.disparity_flagged ? "Yes" : "No"}</strong>
                  </p>
                  <div className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th>Subgroup</th>
                          <th>Samples</th>
                          <th>Accuracy</th>
                          <th>Positive Rate</th>
                        </tr>
                      </thead>
                      <tbody>
                        {(active.fairness_report.subgroups || []).map((sg) => (
                          <tr key={sg.group}>
                            <td>{sg.group}</td>
                            <td>{sg.sample_count}</td>
                            <td>{pct(sg.accuracy)}</td>
                            <td>
                              {sg.positive_prediction_rate !== undefined
                                ? pct(sg.positive_prediction_rate)
                                : "—"}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </>
              )}
            </div>

            <div className="card">
              <h3 className="card-title" style={{ marginBottom: 10 }}>
                Model Explainability (Permutation Importance)
              </h3>
              {active.explainability_status !== "evaluated" ? (
                <div className="banner banner-warn" style={{ marginBottom: 0 }}>
                  <span>{active.explainability_report?.reason}</span>
                </div>
              ) : (
                <div>
                  {(active.explainability_report.top_features || []).map((feat) => (
                    <div key={feat.feature} style={{ marginBottom: 8 }}>
                      <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12.5 }}>
                        <span>{feat.feature}</span>
                        <strong>{feat.importance.toFixed(4)}</strong>
                      </div>
                      <div style={{ height: 7, background: "var(--border)", borderRadius: 999 }}>
                        <div
                          style={{
                            width: `${Math.min(100, Math.round(feat.importance * 300))}%`,
                            height: "100%",
                            borderRadius: 999,
                            background: "var(--primary)",
                          }}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>

          <div className="grid-2">
            <div className="card">
              <h3 className="card-title" style={{ marginBottom: 10 }}>
                AI Governance Interpretation (Separate from Measured Metrics)
              </h3>
              <SimpleMarkdown content={active.ai_business_explanation} />
            </div>

            <div className="card">
              <h3 className="card-title" style={{ marginBottom: 10 }}>
                10-Point Model Governance Checklist
              </h3>
              <div style={{ display: "grid", gap: 8 }}>
                {(active.checklist_items || []).map((item) => (
                  <div
                    key={item.id}
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      gap: 10,
                      borderBottom: "1px solid var(--border)",
                      paddingBottom: 6,
                    }}
                  >
                    <span style={{ fontSize: 12.5 }}>{item.item_label}</span>
                    <select
                      className="select"
                      style={{ width: 155 }}
                      value={item.status}
                      disabled={savingItemId === item.id}
                      onChange={(e) => handleChecklistToggle(item, e.target.value)}
                    >
                      <option value="passed">Passed</option>
                      <option value="attention_needed">Attention Needed</option>
                      <option value="not_evaluated">Not Evaluated</option>
                    </select>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
