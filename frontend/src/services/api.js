const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

let inMemoryCsrfToken = "";

function getCookie(name) {
  const prefix = `${name}=`;
  const parts = document.cookie ? document.cookie.split("; ") : [];
  for (const part of parts) {
    if (part.startsWith(prefix)) {
      return decodeURIComponent(part.slice(prefix.length));
    }
  }
  return "";
}

export function setCsrfToken(token) {
  inMemoryCsrfToken = token || "";
}

async function request(path, options = {}) {
  const method = (options.method || "GET").toUpperCase();
  const headers = new Headers(options.headers || {});

  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    const csrf = getCookie("eris_csrf") || inMemoryCsrfToken;
    if (csrf && !headers.has("X-CSRF-Token")) {
      headers.set("X-CSRF-Token", csrf);
    }
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
    credentials: "include",
  });

  if (options.rawResponse) {
    if (!response.ok) {
      const errText = await response.text();
      throw new Error(errText || `Request failed with status ${response.status}`);
    }
    return response;
  }

  const contentType = response.headers.get("content-type") || "";
  const payload = contentType.includes("application/json")
    ? await response.json()
    : await response.text();

  if (!response.ok) {
    let message = `Request failed with status ${response.status}`;
    if (typeof payload === "object" && payload?.detail) {
      if (typeof payload.detail === "string") {
        message = payload.detail;
      } else if (Array.isArray(payload.detail)) {
        message = payload.detail.map((d) => d.msg || JSON.stringify(d)).join("; ");
      } else {
        message = JSON.stringify(payload.detail);
      }
    }
    const err = new Error(message);
    err.status = response.status;
    throw err;
  }
  return payload;
}

export function checkApiHealth() {
  return request("/health");
}

export function checkDbHealth() {
  return request("/health/db");
}

export async function loginUser({ email, password, rememberMe = false }) {
  const res = await request("/api/v1/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password, remember_me: rememberMe }),
  });
  setCsrfToken(res.csrf_token);
  return res;
}

export async function registerUser({
  name,
  email,
  password,
  confirmPassword,
  rememberMe = false,
}) {
  const res = await request("/api/v1/auth/register", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      name,
      email,
      password,
      confirm_password: confirmPassword,
      remember_me: rememberMe,
    }),
  });
  setCsrfToken(res.csrf_token);
  return res;
}

export async function logoutUser() {
  try {
    return await request("/api/v1/auth/logout", { method: "POST" });
  } finally {
    setCsrfToken("");
  }
}

export async function getCurrentUser() {
  const res = await request("/api/v1/auth/me");
  if (res?.csrf_token) {
    setCsrfToken(res.csrf_token);
  }
  return res;
}

export function updateProfile(name) {
  return request("/api/v1/auth/me", {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
}

export async function changePassword({
  currentPassword,
  newPassword,
  confirmNewPassword,
}) {
  const res = await request("/api/v1/auth/change-password", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      current_password: currentPassword,
      new_password: newPassword,
      confirm_new_password: confirmNewPassword,
    }),
  });
  setCsrfToken(res.csrf_token);
  return res;
}

export function listDocuments() {
  return request("/api/v1/documents");
}

export function getDocument(documentId) {
  return request(`/api/v1/documents/${documentId}`);
}

export function uploadDocument(file) {
  const formData = new FormData();
  formData.append("file", file);
  return request("/api/v1/documents/upload", {
    method: "POST",
    body: formData,
  });
}

export async function downloadDocumentPdf(documentId, filename) {
  const res = await request(`/api/v1/documents/${documentId}/download`, {
    rawResponse: true,
  });
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename || `document-${documentId}.pdf`;
  link.click();
  URL.revokeObjectURL(url);
}

export function reindexDocument(documentId, force = false) {
  return request(`/api/v1/documents/${documentId}/reindex?force=${force}`, {
    method: "POST",
  });
}

export function simplifyDocument(documentId, force = false) {
  return request(`/api/v1/documents/${documentId}/simplify?force=${force}`, {
    method: "POST",
  });
}

export function seedSampleDocuments() {
  return request("/api/v1/documents/seed-samples", {
    method: "POST",
  });
}

export function deleteDocument(documentId) {
  return request(`/api/v1/documents/${documentId}`, {
    method: "DELETE",
  });
}

export function askAssistant({ question, documentId, history = [], topK = 5 }) {
  return request("/api/v1/rag/ask", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      question,
      document_id: Number(documentId),
      history,
      top_k: topK,
    }),
  });
}

export function getRiskMetadata() {
  return request("/api/v1/risks/metadata");
}

export function listRisks({
  documentId = null,
  processId = null,
  riskCategory = "",
  riskLevel = "",
  status = "",
  treatmentStatus = "",
} = {}) {
  const params = new URLSearchParams();
  if (documentId) params.set("document_id", String(documentId));
  if (processId && processId !== "All") params.set("process_id", String(processId));
  if (riskCategory && riskCategory !== "All") params.set("risk_category", riskCategory);
  if (riskLevel && riskLevel !== "All") params.set("risk_level", riskLevel);
  if (status && status !== "All") params.set("status", status);
  if (treatmentStatus && treatmentStatus !== "All") {
    params.set("treatment_status", treatmentStatus);
  }
  const qs = params.toString();
  return request(`/api/v1/risks${qs ? `?${qs}` : ""}`);
}

export function getRiskHeatmap({
  processId = null,
  riskCategory = "",
  riskLevel = "",
  status = "",
  treatmentStatus = "",
} = {}) {
  const params = new URLSearchParams();
  if (processId && processId !== "All") params.set("process_id", String(processId));
  if (riskCategory && riskCategory !== "All") params.set("risk_category", riskCategory);
  if (riskLevel && riskLevel !== "All") params.set("risk_level", riskLevel);
  if (status && status !== "All") params.set("status", status);
  if (treatmentStatus && treatmentStatus !== "All") {
    params.set("treatment_status", treatmentStatus);
  }
  const qs = params.toString();
  return request(`/api/v1/risks/heatmap${qs ? `?${qs}` : ""}`);
}

export function analyzeDocumentRisks(documentId, processName = "") {
  return request(`/api/v1/risks/analyze/${documentId}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      process_name: processName || null,
      replace_existing: true,
    }),
  });
}

export function reviewRiskAssessment(assessmentId, payload) {
  return request(`/api/v1/risks/${assessmentId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function listControlAssessments({
  documentId = null,
  processId = null,
  controlCategory = "",
  effectivenessStatus = "",
} = {}) {
  const params = new URLSearchParams();
  if (documentId) params.set("document_id", String(documentId));
  if (processId && processId !== "All") params.set("process_id", String(processId));
  if (controlCategory && controlCategory !== "All") {
    params.set("control_category", controlCategory);
  }
  if (effectivenessStatus && effectivenessStatus !== "All") {
    params.set("effectiveness_status", effectivenessStatus);
  }
  const qs = params.toString();
  return request(`/api/v1/controls${qs ? `?${qs}` : ""}`);
}

export function listProcesses(riskDomain = "") {
  const params = new URLSearchParams();
  if (riskDomain && riskDomain !== "All") params.set("risk_domain", riskDomain);
  const qs = params.toString();
  return request(`/api/v1/processes${qs ? `?${qs}` : ""}`);
}

export function createProcess({ processName, riskDomain, description }) {
  return request("/api/v1/processes", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      process_name: processName,
      risk_domain: riskDomain || null,
      description: description || "",
    }),
  });
}

export function assignRiskToProcess(processId, riskId) {
  return request(`/api/v1/processes/${processId}/risks/${riskId}`, {
    method: "PATCH",
  });
}

export function listRiskControlMappings({ riskId = null, controlAssessmentId = null } = {}) {
  const params = new URLSearchParams();
  if (riskId) params.set("risk_id", String(riskId));
  if (controlAssessmentId) params.set("control_assessment_id", String(controlAssessmentId));
  const qs = params.toString();
  return request(`/api/v1/processes/mappings${qs ? `?${qs}` : ""}`);
}

export function createRiskControlMapping({ riskId, controlAssessmentId, notes = "" }) {
  return request("/api/v1/processes/mappings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      risk_id: Number(riskId),
      control_assessment_id: Number(controlAssessmentId),
      notes: notes || null,
    }),
  });
}

export function deleteRiskControlMapping(mappingId) {
  return request(`/api/v1/processes/mappings/${mappingId}`, {
    method: "DELETE",
  });
}

export function analyzeDocumentControls(documentId, focusCategory = "") {
  return request(`/api/v1/controls/analyze/${documentId}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      focus_category: focusCategory || null,
      replace_existing: true,
    }),
  });
}

export function verifyControlAssessment(assessmentId, payload) {
  return request(`/api/v1/controls/${assessmentId}/verify`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function getReportSummary() {
  return request("/api/v1/reports/summary");
}

export async function downloadMarkdownReport() {
  const res = await request("/api/v1/reports/export/markdown", {
    rawResponse: true,
  });
  const text = await res.text();
  const blob = new Blob([text], { type: "text/markdown" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = "enterprise-risk-report.md";
  link.click();
  URL.revokeObjectURL(url);
}

export function listModelEvaluations() {
  return request("/api/v1/governance/evaluations");
}

export function evaluateModelDataset({
  file,
  modelName,
  modelVersion,
  targetColumn,
  predictionColumn,
  protectedColumn,
}) {
  const formData = new FormData();
  formData.append("file", file);
  formData.append("model_name", modelName);
  formData.append("model_version", modelVersion || "1.0");
  formData.append("target_column", targetColumn || "y_true");
  formData.append("prediction_column", predictionColumn || "y_pred");
  if (protectedColumn && protectedColumn.trim()) {
    formData.append("protected_column", protectedColumn.trim());
  }
  return request("/api/v1/governance/evaluate", {
    method: "POST",
    body: formData,
  });
}

export function updateGovernanceChecklist(itemId, payload) {
  return request(`/api/v1/governance/checklist/${itemId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function downloadSampleGovernanceCsv() {
  return request("/api/v1/governance/sample-csv", { rawResponse: true }).then(async (res) => {
    const text = await res.text();
    const blob = new Blob([text], { type: "text/csv" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "sample_model_eval.csv";
    link.click();
    URL.revokeObjectURL(url);
  });
}

export function listApprovalQueue(status = "") {
  const qs = status && status !== "All" ? `?status=${encodeURIComponent(status)}` : "";
  return request(`/api/v1/risks/approvals${qs}`);
}

export function submitApprovalDecision(assessmentId, { decision, reviewComments }) {
  return request(`/api/v1/risks/${assessmentId}/decision`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      decision,
      review_comments: reviewComments || null,
    }),
  });
}

export async function downloadPdfReport() {
  const res = await request("/api/v1/reports/export/pdf", {
    rawResponse: true,
  });
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = "enterprise-risk-report.pdf";
  link.click();
  URL.revokeObjectURL(url);
}

export function listAuditLogs({ action = "", resourceType = "", limit = 100 } = {}) {
  const params = new URLSearchParams();
  if (action && action !== "All") params.set("action", action);
  if (resourceType && resourceType !== "All") params.set("resource_type", resourceType);
  params.set("limit", String(limit));
  return request(`/api/v1/audit-logs?${params.toString()}`);
}
