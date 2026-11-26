# Priview — Your Data, Your Rules

**Priview** helps users understand privacy policies and service agreements before accepting them—converting dense legal text into evidence-backed findings, two transparent scores (**Privacy Safety Score** and **Personal Privacy Fit Score**), a data-flow visualizer, and grounded Q&A.

> **Disclaimer:** Priview provides an informational explanation of submitted documents. It is not legal advice, a legal compliance assessment, or a guarantee of a company's actual practices.

---

## Repository Structure

```text
Priview/
├── frontend/                  # React + TypeScript + Vite + Tailwind CSS
│   ├── src/
│   │   ├── app/               # Application shell & root entry
│   │   ├── components/        # Shared layout & UI primitives
│   │   ├── lib/               # Environment config & typed API client
│   │   ├── styles/            # Terracotta & Cream design tokens
│   │   └── tests/             # Vitest + React Testing Library specs
│   └── .env.example
│
├── backend/                   # Python + FastAPI + SQLAlchemy + Alembic
│   ├── alembic/               # Database migration environment
│   ├── app/
│   │   ├── api/v1/            # Versioned API routers (health, ...)
│   │   ├── core/              # Settings & Supabase integration boundary
│   │   ├── db/                # SQLAlchemy Base & session management
│   │   ├── schemas/           # Pydantic v2 request/response schemas
│   │   └── services/ai/       # Provider-independent LLM & Embedding interfaces
│   ├── tests/                 # Pytest test suite
│   ├── alembic.ini
│   ├── pytest.ini
│   ├── requirements.txt
│   └── .env.example
│
└── README.md
```

---

## Tech Stack

* **Frontend:** React, TypeScript, Vite, Tailwind CSS, Vitest
* **Backend:** Python, FastAPI, Pydantic, Pytest
* **Database & Migrations:** Supabase PostgreSQL, SQLAlchemy, Alembic, `pgvector`
* **Auth & Storage:** Supabase Auth, Supabase Storage
* **AI Layer:** Provider-independent `LLMProvider` and `EmbeddingProvider` interfaces

---

## Local Development (Without Supabase Credentials)

Both applications run locally in M0 health-check mode without requiring Supabase credentials or a live PostgreSQL instance.

### 1. Backend Setup

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --reload --port 8000
```

* Health check: `GET http://localhost:8000/api/v1/health` (and `GET http://localhost:8000/health`)
* OpenAPI docs: `http://localhost:8000/docs`
* Run backend tests:

```powershell
cd backend
.\.venv\Scripts\pytest
```

### 2. Frontend Setup

```powershell
cd frontend
npm install
copy .env.example .env
npm run dev
```

* App URL: `http://localhost:5173`
* Run frontend tests & typecheck/build:

```powershell
cd frontend
npm test
npm run build
```

---

## Connecting Supabase & Running Migrations (M1+)

1. Set `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, and `SUPABASE_JWT_SECRET` in `backend/.env`.
2. Set `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY` in `frontend/.env`.
3. Run Alembic migrations from `backend/`:

```powershell
alembic upgrade head
```
