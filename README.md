# Small Business Security Hub — MVP

> "Small Business Security Hub" is a working name. Screen the business name, domain and trademark before any public launch.

A lightweight security management workspace for small businesses (5–50 people). It records **assets**, **security-control assessments**, **risks** and **remediation**, so an owner or their IT consultant can see the gaps and what to do next.

It is a documentation and workflow tool. It is **not** a vulnerability scanner or a compliance certification, and it does not guarantee security. See [docs/PRODUCT-BRIEF.md](docs/PRODUCT-BRIEF.md) for the problem, target user and non-goals.

## Features

| Area | Backend API | Frontend UI |
|---|---|---|
| Dashboard summary (record counts) | ✅ `GET /dashboard` | ✅ Overview page |
| Asset inventory (search, filter, paginate) | ✅ full CRUD | ✅ list, create, edit, delete |
| Security-control assessments + evidence status | ✅ full CRUD | ✅ Security Assessments page: 21-control baseline questionnaire, custom controls |
| Risk register | ✅ full CRUD | ✅ Risk Register page |
| Remediation tracking | ✅ full CRUD, linked to risks and controls | ✅ Remediation page: owners, due dates, overdue tracking, "needs a plan" suggestions |
| Findings report | — (built in the browser from the API data) | ✅ Reports page: summary, next three actions, gaps, risks, plan, assets; print / save PDF, Markdown download |

## Tech stack

**Backend** ([backend/](backend/)): Python 3.11+, FastAPI, SQLAlchemy 2.x, Alembic (migrations), Pydantic 2, SQLite (local dev), pytest.

**Frontend** ([frontend/](frontend/)): React 19, TypeScript, Vite, Tailwind CSS 4, Axios, Recharts, lucide-react icons.

## Project layout

```
.
├── backend/
│   ├── app/
│   │   ├── main.py            # FastAPI app, routes, CORS
│   │   ├── models.py          # SQLAlchemy models (Asset, ControlAssessment, Risk, RemediationAction)
│   │   ├── schemas.py         # Pydantic request/response schemas
│   │   ├── database.py        # Engine and session; reads DATABASE_URL
│   │   └── migrate_assets.py  # Legacy one-off script, only for pre-Alembic databases
│   ├── alembic/
│   │   ├── env.py             # Uses app.database's DATABASE_URL and the app's models
│   │   └── versions/          # Migration scripts, applied in order
│   ├── alembic.ini
│   ├── tests/                 # API tests and migration checks
│   └── requirements.txt
├── frontend/
│   └── src/
│       ├── App.tsx                    # Layout, navigation, Overview and Asset pages
│       ├── components/RiskRegister.tsx
│       ├── components/SecurityAssessments.tsx
│       ├── components/Remediation.tsx
│       ├── components/Reports.tsx
│       ├── utils/assessments.ts       # Shared assessment helpers
│       ├── utils/risks.ts             # Risk score and level (likelihood × impact)
│       ├── utils/report.ts            # Builds the findings report and its Markdown export
│       ├── data/controls.ts          # Baseline control catalog, by category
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
alembic upgrade head               # create or update the database schema
uvicorn app.main:app --reload
```

- Health check: http://127.0.0.1:8000/health
- Interactive API docs: http://127.0.0.1:8000/docs

The API does not create tables on its own. `alembic upgrade head` creates `backend/security_hub.db` (SQLite) on first run and applies any new migrations after that. Run it again whenever you pull changes that add a migration.

To use a different database, set `DATABASE_URL` for both Alembic and the API, for example:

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

### Upgrading a database created before Alembic

A `security_hub.db` made by an older version of the app has tables but no Alembic version record, so `alembic upgrade head` would try to create the tables again and fail. Bring it under Alembic once, from `backend/`:

```bash
cp security_hub.db security_hub.db.bak   # keep a backup
python -m app.migrate_assets             # only if assets lacks manufacturer/model/OS/criticality/status/updated_at
alembic stamp aa1032941b31               # mark it as matching the baseline migration
alembic upgrade head                     # apply everything after the baseline
alembic check                            # should print "No new upgrade operations detected."
```

Alternatively, delete `security_hub.db` and run `alembic upgrade head` to start fresh. You will lose any data in it.

## API overview

| Method | Path | Purpose |
|---|---|---|
| GET | `/`, `/health` | Service info and health check |
| GET | `/dashboard` | Counts of assets, high-criticality assets, assessments, controls needing attention, and open risks |
| GET | `/assets` | List assets. Query: `search`, `asset_type`, `status`, `criticality`, `skip`, `limit` (≤100). Returns `{items, total, skip, limit}` |
| POST | `/assets` | Create an asset |
| GET / PATCH / DELETE | `/assets/{id}` | Read, update or delete one asset |
| GET / POST | `/assessments` | List or record control assessments |
| PATCH / DELETE | `/assessments/{id}` | Update (re-stamps `assessed_at`) or delete an assessment |
| GET / POST | `/risks` | List or create risks |
| PATCH / DELETE | `/risks/{id}` | Update or delete a risk (linked remediation actions are kept and unlinked) |
| GET / POST | `/remediation` | List (filter by `status`, `risk_id`, `control_key`) or create remediation actions |
| PATCH / DELETE | `/remediation/{id}` | Update or delete an action; `completed_at` is set when status becomes `done` |

Full request and response schemas are at `/docs` while the API is running.

**Allowed values used by the UI**
- Asset `criticality`: `low`, `medium`, `high`
- Asset `status`: `active`, `inactive`, `maintenance`, `retired`, `lost`
- Risk `likelihood` / `impact`: `low`, `medium`, `high`
- Risk `status`: `open`, `in_progress`, `mitigated`, `accepted`
- Assessment `status` values counted as needing attention: `needs_improvement`, `not_in_place`
- Remediation `status`: `todo`, `in_progress`, `blocked`, `done`; `priority`: `low`, `medium`, `high`; `due_date`: `YYYY-MM-DD`

## How the report picks the next three actions

The Reports page ranks open remediation actions together with gaps that have no action yet. A lower rank is more urgent, and ties keep their order (actions by due date, risks by score):

| Rank | Item |
|---|---|
| 0 | Overdue action |
| 1 | High-priority action |
| 2 | High risk, or a control that is not in place, with no action yet |
| 3 | Medium-priority action |
| 4 | Medium risk, or a control that needs improvement, with no action yet |
| 5 | Low-priority action |
| 6 | Low risk with no action yet |

"Prepared for" and "Prepared by" are saved in the browser (localStorage), not on the server.

## Development

```bash
# Backend tests (from backend/, with the venv active).
# tests/conftest.py points DATABASE_URL at a temporary SQLite file and builds
# it with `alembic upgrade head`, so tests never touch security_hub.db.
pytest

# Frontend
npm run lint      # ESLint
npm run build     # Type-check and production build
npm run preview   # Serve the production build locally
```

### Changing the database schema

1. Edit the models in [backend/app/models.py](backend/app/models.py).
2. From `backend/`, generate a migration: `alembic revision --autogenerate -m "add asset location"`.
3. Read the generated file in `alembic/versions/` and fix anything autogenerate missed. For example, it can't detect renames, and it doesn't backfill data for new NOT NULL columns.
4. Apply it with `alembic upgrade head`, then run `pytest`.

`tests/test_migrations.py` fails if the models and migrations disagree, and checks that every migration can be downgraded and re-applied. On SQLite, migrations run in Alembic's batch mode, which rebuilds a table to change a column.

## Known issues

- None currently tracked. See the roadmap below.

## Roadmap

1. Authentication, tenant isolation, role-based authorization and audit logging. **These are required before any real customer data is stored.**
2. PostgreSQL for deployment (migrations already run through Alembic), plus a configurable API base URL and CORS origins.

## Security and privacy guardrails

- Use synthetic data only during development.
- Do not store passwords, secrets, access tokens or sensitive client evidence in this prototype.
- Do not connect to or scan customer systems without explicit written authorization and a defined scope.
- Do not expose the development servers to the public internet.
- Before production, add authentication, role-based access, tenant isolation, encryption, backups, audit logs, secure secret management, vulnerability management, privacy terms, and an independent security review.
