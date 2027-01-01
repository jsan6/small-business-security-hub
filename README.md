# Small Business Security Hub

[![CI](https://github.com/jsan6/small-business-security-hub/actions/workflows/ci.yml/badge.svg)](https://github.com/jsan6/small-business-security-hub/actions/workflows/ci.yml)
[![Windows checker](https://github.com/jsan6/small-business-security-hub/actions/workflows/windows-checker.yml/badge.svg)](https://github.com/jsan6/small-business-security-hub/actions/workflows/windows-checker.yml)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React_19-20232A?logo=react&logoColor=61DAFB)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white)

A security workspace for small businesses (5–50 people) and for individuals looking after their own devices and accounts. It records **assets**, **security-control assessments**, **risks** and **remediation**, checks real Macs and Windows PCs with a small read-only checker, and turns all of it into a score, a plan and a short list of what to do next.

![The Security Hub Overview: a security score of 100 and the workspace drawn as a fortress](docs/images/overview.png)

It is a documentation and workflow tool. It is **not** a full vulnerability scanner or a compliance certification, and it doesn't claim to guarantee security: every number on screen is worked out from what's been recorded, and the app says so. See [docs/PRODUCT-BRIEF.md](docs/PRODUCT-BRIEF.md) for the problem, the target user and the non-goals.

## What it does

- **Security score and plan.** A 0–100 score built from a 19- or 21-item checklist (personal or business), open risks, overdue actions and device checks. The Overview ranks what to do next, and the Reports page produces a findings report you can print or download as Markdown.
- **Device checks on Mac and Windows.** Add a device by pasting one command. It downloads the checker from your own Security Hub, verifies it, pairs it with a one-time code and can schedule a daily report. The checker only reads settings such as disk encryption, firewall, updates, antivirus and screen lock. It never changes anything. Phones and tablets get a guided self-check (screen lock, updates, Find My, backups, theft protection and more), clearly labelled as self-reported and counted at half weight.
- **Domain check.** Grades a domain's email spoofing protection (SPF, DMARC, DKIM), HTTPS, certificate and security headers from 0 to 100, with the exact fix for each problem. Once you prove the domain is yours with a DNS record, it also checks a fixed list of paths such as `/.env` and `/.git`. Private addresses are never contacted, and every redirect is checked.
  You can also ask which doors (ports) on a server are open. That needs a small file on the server as well as the DNS record, so nobody can point it at someone else's machine.
- **Network.** Shows what's connected to your home or office network and asks "Do you recognize this device?". Your own Mac does the looking, without administrator rights, only on the one network you said is yours. Each device gets a type with the reason for the guess, and one next step: what to do about a stranger, or how to protect a camera, TV or printer. A network score shows what would help most. It never reads traffic and never signs in to anything. Names and addresses are stored encrypted, and nothing about your devices is sent to an outside service. It can miss devices that are asleep or on a guest network, and says so.
- **Risk register and remediation.** Likelihood × impact scoring, a risk matrix, risk aging, owners and due dates, and reminders for overdue tasks, stale risks, quiet devices and missing backups.
- **Weekly email summary.** Opt-in, per person: the score, its change since last week and how many things need attention, on Monday morning in your own time zone. It carries counts only, never titles or names. Quiet weeks send nothing except a monthly all-clear. Mail settings come from environment variables, never the database.
- **The Fortress.** The score drawn as a castle. Each wall section is a control, each camp outside the walls is an open risk, and each lantern is a device check. Every part can be reached with the keyboard and opens the page that fixes it.
- **Security Wrapped.** A month in review as shareable cards, worked out on the server from data already stored, without exposing a single audit entry.
- **Teams.** Owners and members, one-time invite links so no password passes between people, sign-in history with new-device alerts, a field-level audit log with CSV export, backups and restore, and an optional hosted mode where each sign-up gets its own isolated workspace, with invite-only sign-up links for a private beta a Feedback button whose messages only the server's admin can read, and usage counts kept in its own database with no outside trackers.

| | |
|---|---|
| ![The Fortress: wall sections, risk camps, device lanterns and a half-full moat for a Fair score](docs/images/fortress.png) | ![Risk matrix and risk aging charts](docs/images/risks.png) |
| ![The Devices page: two paired Macs, their failing checks and an update prompt](docs/images/devices.png) | ![A Security Wrapped card: the score went from 52 to 82 in November](docs/images/wrapped.png) |

*All screenshots use synthetic data.*

## Engineering highlights

- **Workspace isolation that fails closed.** Tenancy is enforced in one place, [tenancy.py](backend/app/tenancy.py), through SQLAlchemy session hooks, not by each route remembering to filter. Every query on workspace data, including lookups by id, joins and bulk updates, is scoped automatically. Code that queries without a workspace raises an error instead of seeing everything. [test_isolation.py](backend/tests/test_isolation.py) builds two workspaces with data in every feature and proves neither can reach the other.
- **Read-only device checkers in two languages.** The Mac checker uses only the Python standard library and runs on Python 3.9 and later, with no installs. The Windows checker is PowerShell that runs on both 5.1 and 7. Each check is split into a part that reads facts and a pure function that decides, so a missing fact becomes "couldn't check", never a pass. The checker zips are built byte-for-byte reproducibly, and a fingerprint test stops a release that changes the checker without changing its version.
- **Tested on real Windows in CI.** A GitHub Actions job runs the Windows checker's tests in PowerShell 5.1 and 7, checks the runner machine for real, then installs, pairs, reports and schedules against a throwaway Security Hub.
- **Careful authentication.** Argon2id password hashing, HttpOnly session cookies stored only as SHA-256 hashes, a CSRF header on every state-changing request, sign-in rate limits, and device tokens kept separate from user sessions.
- **An audit log that can't drift from the data.** Each entry is written in the same transaction as the change it describes, with field-level before and after values. The CSV export neutralises spreadsheet formulas.
- **Schema changes that are checked.** Alembic migrations, with a test that fails if the models and migrations disagree and checks that every migration can be downgraded and applied again.
- **Accessible by design.** Keyboard-reachable charts and Fortress parts, a table view for every chart, text descriptions for screen readers, `prefers-reduced-motion` support, and status that is never shown by colour alone. Checked with axe-core.

## Architecture

```mermaid
flowchart LR
    browser["React 19 + TypeScript<br/>(Vite, Tailwind, Recharts)"]
    mac["Mac checker<br/>Python stdlib, read-only"]
    win["Windows checker<br/>PowerShell 5.1 / 7, read-only"]
    api["FastAPI<br/>auth · CSRF · rate limits"]
    tenancy["tenancy.py<br/>every query scoped to one workspace"]
    db[("SQLite or PostgreSQL<br/>SQLAlchemy 2 + Alembic")]

    browser -- "/api with session cookie" --> api
    mac -- "report with device token" --> api
    win -- "report with device token" --> api
    api --> tenancy --> db
```

The whole app runs on one port: [app.serve](backend/app/serve.py) serves the built frontend and the API under `/api`, so the session cookie is always first-party.

| Layer | Tools |
|---|---|
| Backend | Python 3.11+, FastAPI, SQLAlchemy 2, Alembic, Pydantic 2, Argon2, SQLite (PostgreSQL supported via `DATABASE_URL`) |
| Frontend | React 19, TypeScript, Vite, Tailwind CSS 4, Recharts, lucide-react |
| Device checkers | Python 3.9+ standard library (macOS), PowerShell 5.1 and 7 (Windows) |
| Testing | pytest (225 API and migration tests, 115 Mac checker tests), a PowerShell test suite (about 100 checks), ESLint, `tsc` |

## Quick start

You need Python 3.11 or newer and, for the first run, Node.js 20.19 or newer.

```bash
python3 start.py        # Windows: py start.py
```

This sets up a private Python environment, builds the web interface, creates the database and opens Security Hub at http://localhost:8000. The first time, it asks you to create the owner account. See the [guide](docs/GUIDE.md#getting-started) for options, backups and the two-server development setup.

## Running the tests

From the project folder, after the [development setup](docs/GUIDE.md#development-setup-two-servers-live-reload):

```bash
(cd backend && .venv/bin/python -m pytest -n 4 --dist loadfile)  # API, isolation and migration tests
backend/.venv/bin/python -m pytest agent/tests          # Mac checker
pwsh agent/windows/tests/run-tests.ps1                  # Windows checker
(cd frontend && npm run lint && npm run build)          # lint, type-check and build
```

The tests build their own temporary databases and never touch `security_hub.db`.

## Documentation

- [Guide](docs/GUIDE.md): installing, backups, development setup, accounts, workspaces, reminders, the audit log, and how the score, the Fortress and Wrapped are worked out
- [API overview](docs/API.md): every route, with its parameters and who can use it
- [Mac checker](agent/README.md) and [Windows checker](agent/windows/README.md): what each check reads, and how to run the checker by hand
- [Product brief](docs/PRODUCT-BRIEF.md): the problem, the target user and the non-goals
- [Decisions](docs/decisions.md): the choices that shape the product, why they were made, and which are built
- [Privacy](docs/privacy.md): what's stored, why and for how long, deleting a workspace, and what still needs a decision (the public page is at `/privacy`)
- [Deploying online](docs/deploy.md): a checklist for hosting a copy safely (HTTPS, managed PostgreSQL, secrets, the encryption key, error reporting)

## Status and roadmap

An MVP in active development. "Small Business Security Hub" is a working name; the name, domain and trademark will be screened before any public launch.

Next up:

1. Letting one person belong to several workspaces.
2. Audit log retention settings, and shipping entries to append-only storage outside the server.
3. Downloadable releases with the web interface already built, so installing doesn't need Node.js.
4. PostgreSQL deployment, configurable CORS origins, and a shared store for sign-in rate limits.

Before any production use, it still needs off-site copies of backups and the audit log, secret management, privacy terms and an independent security review. During development, use synthetic data only, and don't expose the development servers to the internet.

## License

Copyright © 2026 Joshua Sanfilippo. All rights reserved. The source is public so it can be read and evaluated. It is not licensed for copying, modification or redistribution. See [LICENSE](LICENSE).
