# Small Business Security Hub — MVP

> "Small Business Security Hub" is a working name. Screen the business name, domain and trademark before any public launch.

A lightweight security management workspace for small businesses (5–50 people). It records **assets**, **security-control assessments**, **risks** and **remediation**, so an owner or their IT consultant can see the gaps and what to do next.

It is a documentation and workflow tool. It is **not** a vulnerability scanner or a compliance certification, and it does not guarantee security. See [docs/PRODUCT-BRIEF.md](docs/PRODUCT-BRIEF.md) for the problem, target user and non-goals.

## Features

| Area | Backend API | Frontend UI |
|---|---|---|
| Dashboard summary (record counts) | ✅ `GET /dashboard` | ✅ Overview page |
| Asset inventory (search, filter, paginate) | ✅ full CRUD | ✅ list, create, edit, delete |
| Security-control assessments + evidence status | ✅ create, list | 🚧 placeholder page |
| Risk register | ✅ full CRUD | ✅ Risk Register page |
| Remediation tracking | 🚧 via the risk `action` field | 🚧 placeholder page |
| Exportable report | ❌ planned | 🚧 placeholder page |

## Tech stack

**Backend** ([backend/](backend/)): Python 3.11+, FastAPI, SQLAlchemy 2.x, Pydantic 2, SQLite (local dev), pytest.

**Frontend** ([frontend/](frontend/)): React 19, TypeScript, Vite, Tailwind CSS 4, Axios, Recharts, lucide-react icons.

## Project layout

```
.
├── backend/
│   ├── app/
│   │   ├── main.py            # FastAPI app, routes, CORS
│   │   ├── models.py          # SQLAlchemy models (Asset, ControlAssessment, Risk)
│   │   ├── schemas.py         # Pydantic request/response schemas
│   │   ├── database.py        # Engine and session; reads DATABASE_URL
│   │   └── migrate_assets.py  # One-off migration that adds new asset columns
│   ├── tests/test_api.py
│   └── requirements.txt
├── frontend/
│   └── src/
│       ├── App.tsx                    # Layout, navigation, Overview and Asset pages
│       ├── components/RiskRegister.tsx
│       └── services/api.ts            # Axios client and API types
└── docs/PRODUCT-BRIEF.md
```

## Getting started

You need **Python 3.11+** and **Node.js 20+**. Run the backend and frontend in two terminals.

### 1. Backend (API on port 8000)

```bash
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload
```

- Health check: http://127.0.0.1:8000/health
- Interactive API docs: http://127.0.0.1:8000/docs

On first start the API creates the tables in `backend/security_hub.db` (SQLite). To use a different database, set `DATABASE_URL`, for example:

```bash
export DATABASE_URL="postgresql+psycopg://user:pass@localhost/security_hub"
```

(PostgreSQL also needs a driver such as `psycopg` installed.)

### 2. Frontend (UI on port 5173)

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. The frontend calls the API at `http://127.0.0.1:8000` (set in [frontend/src/services/api.ts](frontend/src/services/api.ts)). The backend allows CORS from `localhost:5173` and `127.0.0.1:5173` only.

### Upgrading an older local database

`create_all` does not add columns to tables that already exist. If your `security_hub.db` predates the newer asset fields (manufacturer, model, OS, criticality, status, `updated_at`), run once from `backend/`:

```bash
python -m app.migrate_assets
```

Alternatively, delete `security_hub.db` and restart the API to recreate it. You will lose any data in it.

## API overview

| Method | Path | Purpose |
|---|---|---|
| GET | `/`, `/health` | Service info and health check |
| GET | `/dashboard` | Counts of assets, high-criticality assets, assessments, controls needing attention, and open risks |
| GET | `/assets` | List assets. Query: `search`, `asset_type`, `status`, `criticality`, `skip`, `limit` (≤100). Returns `{items, total, skip, limit}` |
| POST | `/assets` | Create an asset |
| GET / PATCH / DELETE | `/assets/{id}` | Read, update or delete one asset |
| GET / POST | `/assessments` | List or record control assessments |
| GET / POST | `/risks` | List or create risks |
| PATCH / DELETE | `/risks/{id}` | Update or delete a risk |

Full request and response schemas are at `/docs` while the API is running.

**Allowed values used by the UI**
- Asset `criticality`: `low`, `medium`, `high`
- Asset `status`: `active`, `inactive`, `maintenance`, `retired`, `lost`
- Risk `likelihood` / `impact`: `low`, `medium`, `high`
- Risk `status`: `open`, `in_progress`, `mitigated`, `accepted`
- Assessment `status` values counted as needing attention: `needs_improvement`, `not_in_place`

## Development

```bash
# Backend tests (from backend/, with the venv active).
# tests/conftest.py points DATABASE_URL at a temporary SQLite file,
# so tests never touch security_hub.db.
pytest

# Frontend
npm run lint      # ESLint
npm run build     # Type-check and production build
npm run preview   # Serve the production build locally
```

## Known issues

- **No real migrations.** Schema changes need a manual script such as `migrate_assets.py`. Adopt Alembic before the schema grows further.

## Roadmap

1. Finish the assessments UI: control questionnaire by category, with evidence status.
2. Remediation tracking: owners, due dates and progress per risk.
3. Report export: a findings summary and "next three actions" for the business owner.
4. Authentication, tenant isolation, role-based authorization and audit logging. **These are required before any real customer data is stored.**
5. PostgreSQL plus Alembic migrations, and a configurable API base URL and CORS origins for deployment.

## Security and privacy guardrails

- Use synthetic data only during development.
- Do not store passwords, secrets, access tokens or sensitive client evidence in this prototype.
- Do not connect to or scan customer systems without explicit written authorization and a defined scope.
- Do not expose the development servers to the public internet.
- Before production, add authentication, role-based access, tenant isolation, encryption, backups, audit logs, secure secret management, vulnerability management, privacy terms, and an independent security review.
