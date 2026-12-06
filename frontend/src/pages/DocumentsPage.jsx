import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  UploadCloud,
  Eye,
  Trash2,
  FileText,
  X,
  AlertCircle,
  CheckCircle2,
  Sparkles,
  RefreshCw,
  ShieldAlert,
  Download,
  Search,
  BookOpen,
} from "lucide-react";
import {
  analyzeDocumentRisks,
  checkApiHealth,
  deleteDocument,
  downloadDocumentPdf,
  getDocument,
  listDocuments,
  reindexDocument,
  seedSampleDocuments,
  simplifyDocument,
  uploadDocument,
} from "../services/api";
import SimpleMarkdown from "../components/SimpleMarkdown";

function formatBytes(bytes) {
  if (!bytes) return "0 B";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export default function DocumentsPage() {
  const navigate = useNavigate();
  const fileInputRef = useRef(null);
  const [documents, setDocuments] = useState([]);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [seeding, setSeeding] = useState(false);
  const [busyDocId, setBusyDocId] = useState(null);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState("");
  const [warning, setWarning] = useState("");
  const [success, setSuccess] = useState("");
  const [maxUploadMb, setMaxUploadMb] = useState(10);
  const [lastUploaded, setLastUploaded] = useState(null);
  const [selectedDoc, setSelectedDoc] = useState(null);
  const [simplifiedDoc, setSimplifiedDoc] = useState(null);
  const [simplifying, setSimplifying] = useState(false);

  const loadDocuments = async () => {
    setLoading(true);
    try {
      const data = await listDocuments();
      setDocuments(data);
      setError("");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadDocuments();
    checkApiHealth()
      .then((h) => {
        if (h?.max_upload_size_mb) setMaxUploadMb(h.max_upload_size_mb);
      })
      .catch(() => {});
  }, []);

  const handleFileUpload = async (file) => {
    if (!file) return;
    setError("");
    setWarning("");
    setSuccess("");
    setLastUploaded(null);

    if (!file.name.toLowerCase().endsWith(".pdf")) {
      setError("Only PDF files (.pdf) are supported.");
      return;
    }
    if (file.size === 0) {
      setError("Selected PDF file is empty.");
      return;
    }
    if (file.size > maxUploadMb * 1024 * 1024) {
      setError(`File exceeds maximum allowed upload size of ${maxUploadMb} MB.`);
      return;
    }

    setUploading(true);
    try {
      const created = await uploadDocument(file);
      setLastUploaded(created);
      if (created.status === "scanned_or_empty") {
        setWarning(
          `Uploaded "${created.original_filename}" (${created.page_count} page(s)), but no selectable text was found. This PDF may be scanned/image-only (OCR is not enabled).`
        );
      } else if (created.processing_warning) {
        setWarning(created.processing_warning);
      } else {
        const summaryText = created.analysis_summary ? ` ${created.analysis_summary}` : "";
        setSuccess(
          `Uploaded & analyzed "${created.original_filename}" (${created.page_count} page${
            created.page_count === 1 ? "" : "s"
          }, ${created.chunk_count} RAG chunk${
            created.chunk_count === 1 ? "" : "s"
          }, ${created.risk_findings_count} risk finding${
            created.risk_findings_count === 1 ? "" : "s"
          }).${summaryText}`
        );
      }
      await loadDocuments();
    } catch (err) {
      setError(err.message);
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const handleSeedSamples = async () => {
    setError("");
    setSuccess("");
    setSeeding(true);
    try {
      const res = await seedSampleDocuments();
      setSuccess(
        `Loaded ${res.seeded_count} sample policy PDF(s) (${res.skipped_count} already present).`
      );
      await loadDocuments();
    } catch (err) {
      setError(err.message);
    } finally {
      setSeeding(false);
    }
  };

  const handleSimplify = async (docId, force = false) => {
    setError("");
    setSimplifying(true);
    setBusyDocId(docId);
    try {
      const res = await simplifyDocument(docId, force);
      setSimplifiedDoc(res);
    } catch (err) {
      setError(err.message);
    } finally {
      setSimplifying(false);
      setBusyDocId(null);
    }
  };

  const handleReindex = async (doc) => {
    setError("");
    setSuccess("");
    setBusyDocId(doc.id);
    try {
      const res = await reindexDocument(doc.id, true);
      setSuccess(`Indexed ${res.chunk_count} chunk(s) for "${res.original_filename}".`);
      await loadDocuments();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusyDocId(null);
    }
  };

  const handleAnalyzeRisks = async (doc) => {
    setError("");
    setSuccess("");
    setBusyDocId(doc.id);
    try {
      const res = await analyzeDocumentRisks(doc.id);
      setSuccess(
        `Risk analysis completed for "${res.document_name}": ${res.findings_created} finding(s) saved.`
      );
      navigate(`/assessments?doc=${doc.id}`);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusyDocId(null);
    }
  };

  const handleInspect = async (docId) => {
    setError("");
    try {
      const detail = await getDocument(docId);
      setSelectedDoc(detail);
    } catch (err) {
      setError(err.message);
    }
  };

  const handleDownload = async (doc) => {
    setError("");
    try {
      await downloadDocumentPdf(doc.id, doc.original_filename);
    } catch (err) {
      setError(err.message);
    }
  };

  const handleDelete = async (doc) => {
    if (!window.confirm(`Delete "${doc.original_filename}" and all associated chunks/assessments?`))
      return;
    setError("");
    setSuccess("");
    try {
      await deleteDocument(doc.id);
      setSuccess(`Deleted "${doc.original_filename}".`);
      if (selectedDoc?.id === doc.id) setSelectedDoc(null);
      if (simplifiedDoc?.id === doc.id) setSimplifiedDoc(null);
      await loadDocuments();
    } catch (err) {
      setError(err.message);
    }
  };

  const filteredDocs = documents.filter(
    (d) => !search.trim() || d.original_filename.toLowerCase().includes(search.trim().toLowerCase())
  );

  return (
    <div>
      {error && (
        <div className="banner banner-error">
          <AlertCircle size={17} style={{ flexShrink: 0, marginTop: 1 }} />
          <span>{error}</span>
        </div>
      )}

      {warning && (
        <div className="banner banner-warn">
          <AlertCircle size={17} style={{ flexShrink: 0, marginTop: 1 }} />
          <span>{warning}</span>
        </div>
      )}

      {success && (
        <div
          className="banner banner-success"
          style={{ justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}
        >
          <div style={{ display: "flex", alignItems: "flex-start", gap: 10, flex: "1 1 320px" }}>
            <CheckCircle2 size={17} style={{ flexShrink: 0, marginTop: 1 }} />
            <span>{success}</span>
          </div>
          {lastUploaded && lastUploaded.status !== "scanned_or_empty" && (
            <div style={{ display: "flex", gap: 8, flexShrink: 0, flexWrap: "wrap" }}>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => handleSimplify(lastUploaded.id)}
                disabled={simplifying}
              >
                <BookOpen size={13} /> {simplifying ? "Simplifying..." : "Simplify PDF"}
              </button>
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={() => navigate(`/assessments?doc=${lastUploaded.id}`)}
              >
                View Findings
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => navigate(`/assistant?doc=${lastUploaded.id}`)}
              >
                Ask AI
              </button>
            </div>
          )}
        </div>
      )}

      <div className="card" style={{ marginBottom: 22 }}>
        <div className="card-header">
          <h2 className="card-title">Upload PDF Document</h2>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={handleSeedSamples}
            disabled={seeding || uploading}
          >
            <Sparkles size={14} /> {seeding ? "Loading Samples..." : "Load 5 Sample Policies"}
          </button>
        </div>

        <div
          className={`dropzone ${dragging ? "dragging" : ""}`}
          onClick={() => fileInputRef.current?.click()}
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragging(false);
            const droppedFile = e.dataTransfer.files?.[0];
            handleFileUpload(droppedFile);
          }}
        >
          <UploadCloud size={32} color="var(--primary)" style={{ marginBottom: 8 }} />
          <div style={{ fontWeight: 600, fontSize: 14 }}>
            {uploading
              ? "Uploading, extracting text, indexing RAG chunks & analyzing risks with Gemini..."
              : "Click to select any PDF (Policy or Project) or drag and drop here"}
          </div>
          <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 4 }}>
            Max {maxUploadMb} MB • Persisted in PostgreSQL • Extracts text via PyMuPDF • Ready to Simplify, Ask AI, and Analyze Risks
          </div>
          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,application/pdf"
            style={{ display: "none" }}
            onChange={(e) => handleFileUpload(e.target.files?.[0])}
            disabled={uploading}
          />
        </div>
      </div>

      <div className="card">
        <div className="card-header" style={{ flexWrap: "wrap" }}>
          <h2 className="card-title">Your Stored Documents ({filteredDocs.length})</h2>
          <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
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
                style={{ paddingLeft: 30, width: 210 }}
                placeholder="Search filenames..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>
            <button type="button" className="btn btn-secondary btn-sm" onClick={loadDocuments}>
              Refresh
            </button>
          </div>
        </div>

        {loading ? (
          <p style={{ fontSize: 13, color: "var(--text-muted)" }}>Loading documents...</p>
        ) : filteredDocs.length === 0 ? (
          <p style={{ fontSize: 13, color: "var(--text-muted)" }}>
            No documents found. Upload a PDF above or click{" "}
            <strong>Load 5 Sample Policies</strong>.
          </p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Filename</th>
                  <th>Size</th>
                  <th>Pages</th>
                  <th>Chunks</th>
                  <th>Status</th>
                  <th style={{ textAlign: "right" }}>Actions</th>
                </tr>
              </thead>
              <tbody>
                {filteredDocs.map((doc) => {
                  const isBusy = busyDocId === doc.id;
                  const isScanned = doc.status === "scanned_or_empty";
                  return (
                    <tr key={doc.id}>
                      <td>#{doc.id}</td>
                      <td style={{ fontWeight: 600 }}>
                        <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                          <FileText size={15} color="var(--primary)" />
                          {doc.original_filename}
                        </span>
                      </td>
                      <td>{formatBytes(doc.file_size_bytes)}</td>
                      <td>{doc.page_count}</td>
                      <td>{doc.chunk_count}</td>
                      <td>
                        <span
                          className={`badge ${
                            isScanned
                              ? "badge-high"
                              : doc.status === "analyzed" || doc.chunk_count > 0
                              ? "badge-low"
                              : "badge-medium"
                          }`}
                        >
                          {doc.status}
                        </span>
                      </td>
                      <td style={{ textAlign: "right" }}>
                        <div style={{ display: "inline-flex", gap: 6, flexWrap: "wrap" }}>
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            onClick={() => handleSimplify(doc.id)}
                            disabled={isBusy || isScanned}
                            title="Simplify & explain PDF in plain English"
                          >
                            <BookOpen size={13} /> {isBusy && simplifying ? "Simplifying..." : "Simplify"}
                          </button>
                          <button
                            type="button"
                            className="btn btn-primary btn-sm"
                            onClick={() => handleAnalyzeRisks(doc)}
                            disabled={isBusy || isScanned}
                            title={isScanned ? "No selectable text found for analysis" : ""}
                          >
                            <ShieldAlert size={13} /> Analyze
                          </button>
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            onClick={() => handleReindex(doc)}
                            disabled={isBusy || isScanned}
                            title="Re-chunk and embed for RAG"
                          >
                            <RefreshCw size={13} /> Index
                          </button>
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            onClick={() => handleInspect(doc.id)}
                          >
                            <Eye size={13} /> Text
                          </button>
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            onClick={() => handleDownload(doc)}
                            title="Download original PDF"
                          >
                            <Download size={13} />
                          </button>
                          <button
                            type="button"
                            className="btn btn-danger btn-sm"
                            onClick={() => handleDelete(doc)}
                            disabled={isBusy}
                          >
                            <Trash2 size={13} />
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {selectedDoc && (
        <div className="modal-backdrop" onClick={() => setSelectedDoc(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <div>
                <h3 style={{ margin: 0, fontSize: 16 }}>{selectedDoc.original_filename}</h3>
                <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 2 }}>
                  {selectedDoc.page_count} pages • {selectedDoc.chunk_count} chunks •{" "}
                  {formatBytes(selectedDoc.file_size_bytes)}
                </div>
              </div>
              <div style={{ display: "flex", gap: 8 }}>
                {selectedDoc.status !== "scanned_or_empty" && (
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    onClick={() => {
                      const docId = selectedDoc.id;
                      setSelectedDoc(null);
                      handleSimplify(docId);
                    }}
                  >
                    <BookOpen size={14} /> Simplify PDF
                  </button>
                )}
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => setSelectedDoc(null)}
                >
                  <X size={15} /> Close
                </button>
              </div>
            </div>
            <div className="modal-body">
              {selectedDoc.analysis_summary && (
                <div className="banner banner-info">
                  <span>
                    <strong>Analysis Summary:</strong> {selectedDoc.analysis_summary}
                  </span>
                </div>
              )}
              <div className="code-block">
                {selectedDoc.extracted_text ||
                  "(No selectable text found in PDF. This file may be scanned or image-only; OCR is not enabled.)"}
              </div>
            </div>
          </div>
        </div>
      )}

      {simplifiedDoc && (
        <div className="modal-backdrop" onClick={() => setSimplifiedDoc(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <div>
                <h3 style={{ margin: 0, fontSize: 16, display: "flex", alignItems: "center", gap: 8 }}>
                  <BookOpen size={17} color="var(--primary)" /> Simplified Explanation:{" "}
                  {simplifiedDoc.original_filename}
                </h3>
                <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 2 }}>
                  Plain-English breakdown grounded strictly in the uploaded PDF •{" "}
                  {simplifiedDoc.model} {simplifiedDoc.cached ? "(cached)" : "(freshly generated)"}
                </div>
              </div>
              <div style={{ display: "flex", gap: 8 }}>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  disabled={simplifying}
                  onClick={() => handleSimplify(simplifiedDoc.id, true)}
                >
                  <RefreshCw size={13} /> {simplifying ? "Refreshing..." : "Regenerate"}
                </button>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => setSimplifiedDoc(null)}
                >
                  <X size={15} /> Close
                </button>
              </div>
            </div>
            <div className="modal-body">
              <SimpleMarkdown content={simplifiedDoc.simplified_explanation} />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
