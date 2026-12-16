# Small Business Security Hub — MVP Starter

Working product name only; complete business-name, domain, and trademark screening before public launch.

## Product goal
A lightweight security management workspace for small businesses. The MVP records assets, security-control assessments, risks, and remediation actions. It is a documentation and workflow tool—not an automated scanner, compliance certification, or guarantee of security.

## MVP scope
- Dashboard summary
- Asset inventory
- Security-control assessment records with evidence status
- Risk register
- Remediation tracking
- Exportable report (planned next milestone)

## Stack
- Python 3.11+
- FastAPI
- SQLAlchemy 2.x
- SQLite for local development; PostgreSQL before production
- pytest

## Run locally
```bash
cd backend
python -m venv .venv
# macOS/Linux
source .venv/bin/activate
# Windows PowerShell: .venv\\Scripts\\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload
```
Open http://127.0.0.1:8000/docs for the API explorer.

## Run tests
```bash
pytest
```

## First development milestones
1. Run the API and verify `/health`.
2. Create and list assets.
3. Record a control assessment and evidence status.
4. Create a risk and remediation action.
5. Add authentication, tenant isolation, audit logging, and authorization before any real customer data is used.
6. Add a React frontend and report export.

## Security and privacy guardrails
- Use synthetic data only during development.
- Do not store passwords, secrets, access tokens, or sensitive client evidence in this prototype.
- Do not connect to or scan customer systems without explicit written authorization and a defined scope.
- Do not expose this development server to the public internet.
- Before production: implement authentication, role-based access, tenant isolation, encryption, backups, audit logs, secure secret management, vulnerability management, privacy terms, and independent security review.
