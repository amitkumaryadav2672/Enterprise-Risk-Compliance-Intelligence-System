# Enterprise Risk Intelligence — React Frontend

Built with **React 18 + Vite + React Router**.

## Pages Implemented

1. **Login (`/login`)** — Demo consultant sign-in (JWT auth wired in Phase 9)
2. **Dashboard (`/dashboard`)** — Live document count from FastAPI + priority risk overview
3. **Documents (`/documents`)** — **Live** PDF upload, PyMuPDF text inspection modal, and delete connected to FastAPI
4. **AI Assistant (`/assistant`)** — Policy Q&A UI (local text excerpt preview in Phase 2; Gemini + pgvector RAG in Phases 3–5)
5. **Risk Assessment (`/assessments`)** — Likelihood × Impact scoring matrix, evidence, control gaps, and Approve/Reject review controls
6. **Reports (`/reports`)** — Summary table, print/save PDF, and JSON export

## Run Locally

```powershell
npm install
npm run dev
```

Open `http://localhost:5173`. Ensure the FastAPI backend is running on `http://127.0.0.1:8000` for live document management.
