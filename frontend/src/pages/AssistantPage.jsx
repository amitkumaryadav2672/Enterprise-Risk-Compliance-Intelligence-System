import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  Send,
  Sparkles,
  FileSearch,
  Bot,
  RotateCcw,
  AlertCircle,
  BookOpen,
  FileText,
  X,
} from "lucide-react";
import { askAssistant, listDocuments, simplifyDocument } from "../services/api";
import SimpleMarkdown from "../components/SimpleMarkdown";

const SAMPLE_PROMPTS = [
  "Explain this document in simple English.",
  "What are the main risks or missing controls in this PDF?",
  "What is the data retention or access review policy stated here?",
];

function welcomeMessage(doc) {
  return {
    role: "assistant",
    text: doc
      ? `Ready to answer questions strictly from **${doc.original_filename}**. Ask anything about its content, or ask follow-up questions—I will cite page numbers and never use outside information.`
      : "Select one of your uploaded PDFs above to ask grounded questions.",
    sources: [],
  };
}

export default function AssistantPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [documents, setDocuments] = useState([]);
  const [loadingDocs, setLoadingDocs] = useState(true);
  const [selectedDocId, setSelectedDocId] = useState(searchParams.get("doc") || "");
  const [question, setQuestion] = useState("");
  const [messages, setMessages] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [simplifiedDoc, setSimplifiedDoc] = useState(null);
  const [simplifying, setSimplifying] = useState(false);

  useEffect(() => {
    setLoadingDocs(true);
    listDocuments()
      .then((docs) => {
        setDocuments(docs);
        const paramDoc = searchParams.get("doc");
        const chosen =
          docs.find((d) => String(d.id) === paramDoc) || (docs.length > 0 ? docs[0] : null);
        if (chosen) {
          setSelectedDocId(String(chosen.id));
          setMessages([welcomeMessage(chosen)]);
        } else {
          setSelectedDocId("");
          setMessages([]);
        }
        setError("");
      })
      .catch((err) => setError(err.message))
      .finally(() => setLoadingDocs(false));
  }, []);

  const selectedDoc = documents.find((d) => String(d.id) === selectedDocId) || null;
  const isScanned = selectedDoc?.status === "scanned_or_empty";

  const handleSelectDoc = (newId) => {
    setSelectedDocId(newId);
    setError("");
    if (newId) {
      setSearchParams({ doc: newId });
    } else {
      setSearchParams({});
    }
    const nextDoc = documents.find((d) => String(d.id) === newId) || null;
    setMessages([welcomeMessage(nextDoc)]);
  };

  const handleClearChat = () => {
    setError("");
    setMessages([welcomeMessage(selectedDoc)]);
  };

  const handleSimplifyCurrent = async () => {
    if (!selectedDoc || isScanned) return;
    setError("");
    setSimplifying(true);
    try {
      const res = await simplifyDocument(selectedDoc.id);
      setSimplifiedDoc(res);
    } catch (err) {
      setError(err.message);
    } finally {
      setSimplifying(false);
    }
  };

  const handleAsk = async (promptText) => {
    const query = (promptText ?? question).trim();
    if (!query || loading || !selectedDoc || isScanned) return;

    setError("");
    // Send prior real conversation turns (excluding the initial greeting) for follow-up support
    const historyPayload = messages
      .slice(1)
      .filter((m) => !m.isError)
      .slice(-8)
      .map((m) => ({ role: m.role, content: m.text }));

    setMessages((prev) => [...prev, { role: "user", text: query }]);
    if (!promptText) setQuestion("");
    setLoading(true);

    try {
      const result = await askAssistant({
        question: query,
        documentId: Number(selectedDoc.id),
        history: historyPayload,
        topK: 5,
      });

      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          text: result.answer,
          model: result.model,
          sources: result.sources || [],
        },
      ]);
    } catch (err) {
      setError(err.message);
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          isError: true,
          text: `Unable to answer right now: ${err.message}`,
          sources: [],
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  if (!loadingDocs && documents.length === 0) {
    return (
      <div className="card" style={{ textAlign: "center", padding: "40px 24px" }}>
        <FileText size={36} color="var(--primary)" style={{ marginBottom: 10 }} />
        <h2 style={{ margin: "0 0 8px", fontSize: 18 }}>No PDFs Uploaded Yet</h2>
        <p style={{ margin: "0 0 18px", fontSize: 13, color: "var(--text-muted)" }}>
          Upload your own PDF or load the 5 sample policies first. The AI Assistant answers
          strictly from the selected PDF.
        </p>
        <Link to="/documents" className="btn btn-primary" style={{ textDecoration: "none" }}>
          Go to Documents
        </Link>
      </div>
    );
  }

  return (
    <div>
      {error && (
        <div className="banner banner-error">
          <AlertCircle size={17} style={{ flexShrink: 0, marginTop: 1 }} />
          <span>{error}</span>
        </div>
      )}

      {isScanned && (
        <div className="banner banner-warn">
          <AlertCircle size={17} style={{ flexShrink: 0, marginTop: 1 }} />
          <span>
            <strong>{selectedDoc.original_filename}</strong> has no selectable text (it may be a
            scanned/image-only PDF, and OCR is not enabled). Select another PDF to ask questions.
          </span>
        </div>
      )}

      <div className="card" style={{ marginBottom: 18 }}>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 12, alignItems: "flex-end" }}>
          <div style={{ flex: "1 1 280px" }}>
            <label
              htmlFor="policy-select"
              style={{ display: "block", fontSize: 12, fontWeight: 600, marginBottom: 6 }}
            >
              Selected PDF Document (PDF-Only Grounded Mode)
            </label>
            <select
              id="policy-select"
              className="select"
              value={selectedDocId}
              onChange={(e) => handleSelectDoc(e.target.value)}
            >
              {documents.map((d) => (
                <option key={d.id} value={String(d.id)}>
                  #{d.id} — {d.original_filename} ({d.page_count}p, {d.chunk_count} chunks)
                </option>
              ))}
            </select>
          </div>

          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={handleSimplifyCurrent}
              disabled={!selectedDoc || isScanned || simplifying}
            >
              <BookOpen size={14} /> {simplifying ? "Simplifying..." : "Simplify PDF"}
            </button>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={handleClearChat}
              disabled={loading}
            >
              <RotateCcw size={14} /> Clear Conversation
            </button>
          </div>
        </div>

        <div style={{ marginTop: 12 }}>
          <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 6 }}>
            Suggested Questions
          </div>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
            {SAMPLE_PROMPTS.map((sample) => (
              <button
                key={sample}
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => handleAsk(sample)}
                disabled={loading || !selectedDoc || isScanned}
              >
                <Sparkles size={13} /> {sample}
              </button>
            ))}
          </div>
        </div>
      </div>

      <div className="card">
        <div
          style={{
            display: "flex",
            flexDirection: "column",
            gap: 14,
            minHeight: 340,
            maxHeight: 520,
            overflowY: "auto",
            marginBottom: 16,
            paddingRight: 4,
          }}
        >
          {messages.map((msg, idx) => (
            <div
              key={idx}
              style={{
                alignSelf: msg.role === "user" ? "flex-end" : "flex-start",
                maxWidth: "86%",
                background: msg.role === "user" ? "var(--navy)" : "var(--surface-muted)",
                color: msg.role === "user" ? "#fff" : "var(--text)",
                border: msg.role === "user" ? "none" : "1px solid var(--border)",
                borderRadius: 10,
                padding: "12px 14px",
                fontSize: 13,
                lineHeight: 1.55,
              }}
            >
              {msg.role === "assistant" && msg.model && (
                <div
                  style={{
                    display: "inline-flex",
                    alignItems: "center",
                    gap: 5,
                    fontSize: 11,
                    fontWeight: 600,
                    color: "var(--primary)",
                    marginBottom: 6,
                  }}
                >
                  <Bot size={13} /> {msg.model} (Selected PDF Only)
                </div>
              )}

              {msg.role === "user" ? (
                <div style={{ whiteSpace: "pre-wrap" }}>{msg.text}</div>
              ) : (
                <SimpleMarkdown content={msg.text} />
              )}

              {msg.sources && msg.sources.length > 0 && (
                <div style={{ marginTop: 10, display: "grid", gap: 8 }}>
                  {msg.sources.map((src) => (
                    <div
                      key={src.chunk_id}
                      style={{
                        padding: "8px 10px",
                        borderLeft: "3px solid var(--primary)",
                        background: "#fff",
                        borderRadius: 6,
                        fontSize: 12,
                        color: "#374151",
                      }}
                    >
                      <div
                        style={{
                          display: "flex",
                          justifyContent: "space-between",
                          fontWeight: 600,
                          marginBottom: 4,
                        }}
                      >
                        <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
                          <FileSearch size={13} /> {src.document_name}
                          {src.page_number ? ` (Page ${src.page_number})` : ""}
                        </span>
                        <span className="badge badge-neutral">
                          Match {(src.similarity * 100).toFixed(0)}%
                        </span>
                      </div>
                      <div style={{ color: "#4b5563" }}>
                        {src.excerpt.slice(0, 300)}
                        {src.excerpt.length > 300 ? "..." : ""}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ))}

          {loading && (
            <div
              style={{
                alignSelf: "flex-start",
                background: "var(--surface-muted)",
                border: "1px solid var(--border)",
                borderRadius: 10,
                padding: "10px 14px",
                fontSize: 13,
                color: "var(--text-muted)",
              }}
            >
              Searching selected PDF &amp; generating grounded answer with Gemini...
            </div>
          )}
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            handleAsk();
          }}
          style={{ display: "flex", gap: 10 }}
        >
          <input
            className="input"
            placeholder={
              selectedDoc
                ? `Ask a question about ${selectedDoc.original_filename}...`
                : "Select a PDF above..."
            }
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            disabled={loading || !selectedDoc || isScanned}
          />
          <button
            type="submit"
            className="btn btn-primary"
            disabled={loading || !selectedDoc || isScanned || !question.trim()}
          >
            <Send size={15} /> {loading ? "Answering..." : "Send"}
          </button>
        </form>
      </div>

      {simplifiedDoc && (
        <div className="modal-backdrop" onClick={() => setSimplifiedDoc(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <div>
                <h3 style={{ margin: 0, fontSize: 16 }}>
                  Simplified Explanation: {simplifiedDoc.original_filename}
                </h3>
                <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 2 }}>
                  Plain-English summary grounded strictly in the PDF • {simplifiedDoc.model}
                </div>
              </div>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setSimplifiedDoc(null)}
              >
                <X size={15} /> Close
              </button>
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
