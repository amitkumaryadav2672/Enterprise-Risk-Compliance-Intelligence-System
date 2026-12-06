import { useEffect, useState } from "react";
import { Download, Printer, FileText, History } from "lucide-react";
import { downloadMarkdownReport, downloadPdfReport, getReportSummary } from "../services/api";
import RiskBadge from "../components/RiskBadge";

export default function ReportsPage() {
  const [summary, setSummary] = useState(null);
  const [error, setError] = useState("");
  const [exporting, setExporting] = useState(false);
  const [exportingPdf, setExportingPdf] = useState(false);

  useEffect(() => {
    getReportSummary()
      .then(setSummary)
      .catch((err) => setError(err.message));
  }, []);

  const handleDownloadJson = () => {
    if (!summary) return;
    const blob = new Blob([JSON.stringify(summary, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "enterprise-risk-report.json";
    link.click();
    URL.revokeObjectURL(url);
  };

  const handleDownloadMarkdown = async () => {
    setError("");
    setExporting(true);
    try {
      await downloadMarkdownReport();
    } catch (err) {
      setError(err.message);
    } finally {
      setExporting(false);
    }
  };

  const handleDownloadPdf = async () => {
    setError("");
    setExportingPdf(true);
    try {
      await downloadPdfReport();
    } catch (err) {
      setError(err.message);
    } finally {
      setExportingPdf(false);
    }
  };

  return (
    <div>
      {error && <div className="banner banner-error">{error}</div>}

      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-header">
          <div>
            <h2 className="card-title">Enterprise Risk &amp; Compliance Summary Report</h2>
            <p style={{ margin: "4px 0 0", fontSize: 12, color: "var(--text-muted)" }}>
              Live PostgreSQL report across {summary?.total_documents ?? 0} document(s),{" "}
              {summary?.total_assessments ?? 0} risk(s),{" "}
              {summary?.control_assessments?.length ?? 0} control assessment(s), and{" "}
              {summary?.model_evaluations?.length ?? 0} AI model evaluation(s).
            </p>
          </div>
          <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
            <button
              type="button"
              className="btn btn-primary"
              onClick={handleDownloadPdf}
              disabled={exportingPdf}
            >
              <Download size={15} /> {exportingPdf ? "Generating PDF..." : "Download PDF Report"}
            </button>
            <button type="button" className="btn btn-secondary" onClick={() => window.print()}>
              <Printer size={15} /> Print View
            </button>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={handleDownloadMarkdown}
              disabled={exporting}
            >
              <FileText size={15} /> {exporting ? "Exporting..." : "Export Markdown"}
            </button>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={handleDownloadJson}
              disabled={!summary}
            >
              <Download size={15} /> Export JSON
            </button>
          </div>
        </div>

        {!summary?.assessments?.length ? (
          <p style={{ fontSize: 13, color: "var(--text-muted)" }}>
            No risk assessments generated yet. Upload a document or run Gemini risk analysis in{" "}
            <strong>Risk Assessment</strong> to populate this report.
          </p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Policy Document</th>
                  <th>Category</th>
                  <th>Inherent Risk</th>
                  <th>Controls</th>
                  <th>Residual Risk</th>
                  <th>Status</th>
                  <th>Top Control Gap &amp; Evidence</th>
                  <th>Primary Recommendation</th>
                </tr>
              </thead>
              <tbody>
                {summary.assessments.map((f) => (
                  <tr key={f.id}>
                    <td style={{ fontWeight: 600 }}>{f.document_name}</td>
                    <td>{f.risk_category}</td>
                    <td>
                      <RiskBadge
                        level={`${f.inherent_level || f.risk_level} (${
                          f.inherent_score || f.risk_score
                        }/25)`}
                      />
                    </td>
                    <td>{f.control_effectiveness.replace("_", " ")}</td>
                    <td>
                      {f.residual_score != null ? (
                        <RiskBadge level={`${f.residual_level} (${f.residual_score}/25)`} />
                      ) : (
                        <span className="badge badge-neutral">Pending</span>
                      )}
                    </td>
                    <td>{f.status.replace("_", " ")}</td>
                    <td>
                      <div>{f.control_gaps?.[0]?.gap_description || "—"}</div>
                      {f.control_gaps?.[0]?.evidence && (
                        <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 4 }}>
                          Evidence: {f.control_gaps[0].evidence}
                        </div>
                      )}
                    </td>
                    <td>{f.recommendations?.[0]?.recommendation || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="card">
        <div className="card-header">
          <h3 className="card-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <History size={16} /> Recent Audit Trail ({summary?.recent_audit_logs?.length ?? 0})
          </h3>
        </div>

        {!summary?.recent_audit_logs?.length ? (
          <p style={{ fontSize: 13, color: "var(--text-muted)" }}>No audit events recorded yet.</p>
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
                {summary.recent_audit_logs.map((log) => (
                  <tr key={log.id}>
                    <td>{new Date(log.created_at).toLocaleString()}</td>
                    <td>
                      <span className="badge badge-neutral">{log.action}</span>
                    </td>
                    <td>
                      {log.resource_type}
                      {log.resource_id ? ` #${log.resource_id}` : ""}
                    </td>
                    <td>{log.details}</td>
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
