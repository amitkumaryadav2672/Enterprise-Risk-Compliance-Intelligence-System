# GenAI-Powered Enterprise Risk, Compliance & AI Governance Platform

An easy-to-use AI web application that helps teams **upload corporate policy or project PDFs, understand them in plain English, ask questions with exact page citations, identify enterprise & AI risks, run internal control gap analyses, evaluate ML models, manage human-in-the-loop approvals, and export executive PDF/Markdown/JSON audit reports**.

It is designed around real **Enterprise Risk Consulting** workflows (such as those used in PwC Risk Consulting).

---

## What Problem Does It Solve?

Company policy PDFs, compliance manuals, and project proposals are often long, dense, and hard to review manually. Finding hidden risks, missing security controls, or specific rules across multiple documents takes hours.

This application solves that by letting you:
1. **Upload any PDF** (up to 10 MB) — or test instantly with 5 built-in sample enterprise policies.
2. **Simplify complex PDFs into plain English** — get an executive summary, key rules, plain-language breakdown, and action items.
3. **Chat with your documents (AI Assistant)** — ask questions and get answers backed by exact **`[Document Name, Page Number]`** citations.
4. **Run AI Risk Assessments & 5×5 Heatmap** — automatically identify risks across 7 domains (`Operational`, `Financial`, `Compliance`, `Data Security`, `Technology`, `Third-Party`, `AI and Model`), map them to business processes, track **Inherent Risk** vs **Residual Risk**, and visualize findings on a **5×5 Risk Heatmap**.
5. **Analyze Internal Controls** — evaluate corporate policies against 5 core control elements (owner, frequency, approver, evidence, exception handling), clearly separating documented gaps, unmentioned controls, and human-verified effective controls.
6. **Evaluate AI & ML Models** — upload evaluation CSVs to compute real `scikit-learn` / `pandas` performance, data quality, strict evidence-gated fairness, and feature-importance explainability metrics alongside a 10-point governance checklist.
7. **Human-in-the-Loop Approvals & Audit Trail** — enforce RBAC (`risk_analyst`, `reviewer`, `admin`), record approval decisions (`approved`, `rejected`, `changes_requested`), view live audit logs, and export **PDF**, **Markdown**, or **JSON** executive reports.

---

## Key Features

- **Private User Accounts:** Sign up and log in securely. Every user only sees their own uploaded PDFs, risk assessments, and reports.
- **PDF Upload & Text Extraction:** Uses **PyMuPDF** to read text page-by-page, detect scanned/image-only PDFs safely (without making up text), and store PDF binaries in **PostgreSQL** (`BYTEA`).
- **Plain-English PDF Simplifier:** Breaks down technical or legal PDFs into clear bullet points anyone can understand.
- **Citation-Grounded RAG Search:** Splits documents into page-aware chunks, creates `768`-dimensional **Gemini** embeddings, finds the most relevant sections using cosine similarity, and answers strictly from your uploaded evidence.
- **Human-in-the-Loop Risk Scoring:**
  - **Risk Score Formula:** `Likelihood (1–5) × Impact (1–5)`
  - **Severity Levels:** `1–4` Low | `5–9` Medium | `10–16` High | `17–25` Critical
  - **Inherent vs. Residual Risk:** AI suggests the initial (Inherent) risk, and **Residual Risk** is only calculated after a consultant evaluates whether internal controls are `ineffective`, `partially_effective`, or `effective`.
- **Audit Trail & Executive Exports:** Logs key actions (`audit_logs`) with a dedicated Audit Logs view and exports reports in **PDF (PyMuPDF)**, **Markdown**, or **JSON**.
- **Versioned Additive Migrations:** Safely evolves PostgreSQL schema via `schema_migrations` (`v001`–`v006`) without deleting existing data.

---

## How It Works (In Simple Steps)

```text
1. You upload a PDF in the browser (React + Vite)
        │
        ▼
2. FastAPI Backend extracts text (PyMuPDF) & saves the PDF in PostgreSQL
        │
        ▼
3. Custom Python RAG splits text into chunks & creates Gemini 768-d embeddings
        │
        ├──► Ask AI Assistant ──► Finds top matching pages ──► Answers with [Doc, Page] citations
        ├──► Simplify PDF     ──► Turns dense policy text into plain-English takeaways
        └──► Analyze Risks    ──► Flags gaps across 5 risk domains & tracks Inherent vs Residual risk
```

---

## Technology Stack

| Layer | Technologies Used |
| --- | --- |
| **Frontend** | React `18.3.1`, Vite `6.0.5`, React Router DOM `6.28.0`, Lucide React `0.468.0` |
| **Backend** | Python `3.12.10`, FastAPI `0.115.6`, Uvicorn `0.34.0`, Pydantic `2.10.4`, SQLAlchemy `2.0.36`, PyMuPDF `1.25.1`, `numpy`, `pandas`, `scikit-learn` |
| **Database** | PostgreSQL (`pgvector 0.3.6` with automatic `JSONB` + NumPy cosine similarity fallback) |
| **AI & RAG** | Google Gemini REST API (`gemini-embedding-001` for embeddings, `gemini-3-flash-preview` with fallback) + custom Python RAG |
| **Security** | `PBKDF2-HMAC-SHA256` (`310,000` iterations), `HttpOnly` session cookies, `X-CSRF-Token` protection, DB-backed login rate limiting, token revocation on logout |
| **Testing** | Pytest `8.3.4` (backend) + Node test runner & Vite build (frontend) |

---

## Project Structure

```text
GenAI-Powered Project/
├── backend/                  # FastAPI API, database models, PDF/RAG/Risk services, Pytest suite
│   ├── api/index.py          # Vercel serverless entry point
│   ├── app/
│   │   ├── routes/           # Auth, Documents, RAG, Risks, Controls, Governance, Reports, Audit, Health endpoints
│   │   ├── services/         # Gemini, PyMuPDF, RAG, Risk & Scoring, Controls, Governance (ML), PDF Reports, Auth
│   │   ├── models/           # 15 PostgreSQL tables (users, documents, chunks, risks, controls, ML evals, approvals, audit_logs, migrations)
│   │   └── schemas/          # Pydantic request/response validation schemas
│   ├── tests/                # Automated backend tests
│   └── vercel.json           # Backend Vercel deployment config
├── frontend/                 # React + Vite web app (13 routes / 10 navigation sections)
│   ├── src/pages/            # Login, Signup, Dashboard, Documents, AI Assistant, Risk Assessment, Risk Heatmap, Controls, AI Governance, Approvals, Reports, Audit Logs, Profile
│   ├── src/services/api.js   # API client with cookie + CSRF handling
│   └── vercel.json           # Frontend SPA routing config for Vercel
├── sample_documents/         # 5 ready-to-use sample enterprise policy PDFs
└── docker-compose.yml        # Optional local PostgreSQL + pgvector container setup
```

---

## How to Run Locally (Windows)

### 1. Prerequisites
- **Python 3.12+**
- **Node.js 20+ (LTS)**
- **PostgreSQL 16+** (or Docker with `docker compose up -d`)
- A **Google Gemini API key**

### 2. Configure Environment Files
Copy the example environment files (never commit real `.env` files):

```powershell
copy backend\.env.example backend\.env
copy frontend\.env.example frontend\.env
```

Open `backend/.env` and fill in your real values:
- `DATABASE_URL` — your PostgreSQL connection string (for example, `genai_db`)
- `GEMINI_API_KEY` — your Google Gemini API key
- `SECRET_KEY` — a long random secret string for signing auth sessions

### 3. Start the Backend (Terminal 1)
```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```
- Backend API Docs: `http://127.0.0.1:8000/docs`
- Health Check: `http://127.0.0.1:8000/health/db`

### 4. Start the Frontend (Terminal 2)
```powershell
cd frontend
npm.cmd install
npm.cmd run dev -- --host 127.0.0.1 --port 5173
```
- Open **`http://127.0.0.1:5173/`** in your browser.
- Create your own account on the **Sign Up** page, or in local development mode use the demo consultant account: `consultant@enterprise-risk.local` / `Demo@1234`.

---

## Running Tests

**Backend tests (Pytest):**
```powershell
cd backend
.\venv\Scripts\python.exe -m pytest -v
```

**Frontend tests & production build:**
```powershell
cd frontend
npm.cmd test
npm.cmd run build
```

---

## Deploying to Vercel

This project is set up to deploy the **Frontend** and **Backend** as two separate Vercel projects connected to a hosted PostgreSQL database (such as Neon or Supabase):

1. **PostgreSQL Database:** Create a hosted PostgreSQL database with SSL (`?sslmode=require`). Tables initialize automatically on startup (`init_db()`).
2. **Backend Project (`Root Directory: backend`):** Set `ENVIRONMENT=production`, `DATABASE_URL`, `GEMINI_API_KEY`, `SECRET_KEY`, and `FRONTEND_URL` in Vercel environment variables.
3. **Frontend Project (`Root Directory: frontend`, Preset: `Vite`):** Set `VITE_API_BASE_URL` to your deployed backend URL.

---

## Current Limitations

- **Image-Only / Scanned PDFs:** Automatically detected and flagged (`scanned_or_empty`) rather than guessing text; OCR is not enabled.
- **Upload Size:** PDFs are capped at `10 MB` and stored in PostgreSQL (`BYTEA`) so uploads persist across serverless deployments.
- **Database Schema Updates:** Startup handles safe versioned additive migrations automatically via `schema_migrations` (`v001`–`v006`); destructive schema changes in production should use Alembic.
