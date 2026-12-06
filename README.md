# GenAI-Powered Enterprise Risk & Compliance Intelligence System

An enterprise full-stack GenAI platform built for **Risk Consulting** workflows (aligned with PwC Risk Consulting Specialist competencies). It ingests corporate policy and project PDFs, performs evidence-grounded **RAG** question answering, identifies **Inherent** and **Residual** risks across five enterprise domains, detects internal control gaps, enforces human-in-the-loop review, and records immutable audit trails.

---

## 1. Technology Stack

- **Backend:** Python `3.12.10`, FastAPI `0.115.6`, Uvicorn `0.34.0`, Pydantic `2.10.4`, Pydantic Settings `2.7.1`, SQLAlchemy `2.0.36`, `psycopg2-binary 2.9.10`, PyMuPDF (`fitz`) `1.25.1`, `httpx 0.28.1`, Pytest `8.3.4`
- **Database:** PostgreSQL (`pgvector 0.3.6` when available, with automatic `JSONB` + NumPy cosine similarity fallback), storing all 8 tables (`users`, `documents`, `document_chunks`, `business_processes`, `risk_assessments`, `control_gaps`, `recommendations`, `audit_logs`) and persistent PDF binary storage (`documents.file_data`)
- **GenAI & Custom Python RAG:** Google Gemini REST API (`gemini-embedding-001` 768-d embeddings, `gemini-3-flash-preview` with `gemini-3.1-flash-lite` fallback) — custom Python chunking, cosine similarity retrieval, prompt-injection delimiters, and citation enforcement
- **Frontend:** React `18.3.1`, React DOM `18.3.1`, React Router DOM `6.28.0`, Lucide React `0.468.0`, Vite `6.0.5`
- **Security:** `PBKDF2-HMAC-SHA256` (`310,000` iterations, unique salt), `HttpOnly` session cookies (`Secure` + `SameSite=None` in production), double-submit CSRF protection (`X-CSRF-Token`), brute-force rate limiting, route-level authorization, and per-user document ownership isolation

---

## 2. Features & Architecture

```text
React + Vite Frontend (8 Pages: Login, Signup, Dashboard, Documents, AI Assistant, Risk Assessments, Reports, Profile)
   │  (HttpOnly Cookie + X-CSRF-Token | same-origin /api proxy in dev or VITE_API_BASE_URL in prod)
   ▼
FastAPI Backend (backend/app/main.py | Vercel entry: backend/api/index.py)
   ├── Auth & RBAC       ──► /api/v1/auth/* (register, login, logout, me, profile, change-password)
   ├── Document Pipeline ──► PyMuPDF text extraction, scanned PDF detection, SHA-256 hash, PostgreSQL BYTEA storage
   ├── Custom RAG Engine ──► 850-char page-aware chunks, Gemini 768-d embeddings, top-K cosine retrieval, [Doc, Page] citations
   ├── Risk Engine       ──► 5 categories, control checklist, Inherent Risk (AI) vs Residual Risk (post-consultant control review)
   └── Reporting         ──► Live PostgreSQL executive metrics, Markdown export, JSON export, audit logs
   ▼
PostgreSQL (8 relational tables + pgvector / JSONB fallback)
```

### Risk Scoring Methodology
$$\text{Risk Score} = \text{Likelihood (1–5)} \times \text{Impact (1–5)}$$
- **1–4:** Low | **5–9:** Medium | **10–16:** High | **17–25:** Critical
- **Inherent Risk** reflects exposure before controls.
- **Residual Risk** is unlocked and calculated **only** after a consultant evaluates **Control Effectiveness** (`ineffective`, `partially_effective`, `effective`).

---

## 3. Local Installation & Startup (Windows 11)

### Prerequisites
- Python `3.12+`
- Node.js LTS (`20+`)
- PostgreSQL `16+` (or `docker compose up -d` using `docker-compose.yml`)

### Database & Environment Setup
1. Create a PostgreSQL database (e.g. `genai_db`).
2. Copy environment templates and fill in real values (never commit `.env`):
   ```powershell
   copy backend\.env.example backend\.env
   copy frontend\.env.example frontend\.env
   ```
3. Set `DATABASE_URL`, `GEMINI_API_KEY`, and a strong random `SECRET_KEY` in `backend/.env`.

### Backend Startup
```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```
- Swagger API Docs: `http://127.0.0.1:8000/docs`
- DB Health: `http://127.0.0.1:8000/health/db`

### Frontend Startup
```powershell
cd frontend
npm.cmd install
npm.cmd run dev -- --host 127.0.0.1 --port 5173
```
- Open `http://127.0.0.1:5173/` (register an account at `/signup`, or in local development use the demo consultant account `consultant@enterprise-risk.local` / `Demo@1234`).

---

## 4. Testing

### Backend Automated Tests (Auth, Security, PDFs, RAG Evaluation, Risk Scoring, Reports)
```powershell
cd backend
.\venv\Scripts\python.exe -m pytest -v
```

### Frontend Production Build Verification
```powershell
cd frontend
npm.cmd run build
```

---

## 5. Vercel Deployment Guide

This repository is configured for **separate Frontend and Backend Vercel deployments** (recommended so React static assets and Python serverless functions scale cleanly):

### Step A — Hosted PostgreSQL Database
Provision a hosted PostgreSQL database (e.g., Neon, Supabase, or Vercel Postgres) with SSL enabled (`?sslmode=require`). Tables and safe column migrations initialize automatically on app startup (`init_db()`), and `NullPool` is automatically enabled when `VERCEL=1`. Uploaded PDF binaries are persisted in PostgreSQL (`documents.file_data`) because Vercel's filesystem is ephemeral.

### Step B — Deploy Backend (`backend/`)
1. Create a Vercel project with **Root Directory** set to `backend`.
2. Vercel uses [backend/vercel.json](backend/vercel.json) and [backend/api/index.py](backend/api/index.py) (`@vercel/python`).
3. Set these **Environment Variables** in Vercel:
   - `ENVIRONMENT=production`
   - `DATABASE_URL=postgresql+psycopg2://USER:PASSWORD@HOST:5432/DBNAME?sslmode=require`
   - `GEMINI_API_KEY=<your_gemini_api_key>`
   - `SECRET_KEY=<long_random_64_char_secret>`
   - `FRONTEND_URL=https://your-frontend-app.vercel.app`
4. Deploy and verify `https://your-backend-app.vercel.app/health/db`.

### Step C — Deploy Frontend (`frontend/`)
1. Create a second Vercel project with **Root Directory** set to `frontend` (Framework Preset: **Vite**).
2. Vercel uses [frontend/vercel.json](frontend/vercel.json) for SPA client-side route rewrites (`/(.*) -> /index.html`).
3. Set **Environment Variable**:
   - `VITE_API_BASE_URL=https://your-backend-app.vercel.app`
4. Deploy and open `https://your-frontend-app.vercel.app`.

---

## 6. Known Limitations

- **Scanned / Image-Only PDFs:** Detected automatically (`status: "scanned_or_empty"`) without fabricating OCR output; OCR is not enabled.
- **In-Memory Rate Limiter:** Brute-force login throttling uses per-instance memory, which resets across cold starts in multi-instance serverless deployments.
- **Large PDF Binary Storage in PostgreSQL:** Storing PDFs in `documents.file_data` (`BYTEA`) works reliably up to the configured `10 MB` upload cap on Vercel; larger enterprise file volumes should migrate to object storage (e.g., S3 / Vercel Blob).
- **Schema Migrations:** Startup runs idempotent additive column migrations (`_apply_safe_column_migrations`); destructive schema refactors in production should adopt Alembic.
