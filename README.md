# Small Business Security Hub — MVP

> "Small Business Security Hub" is a working name. Screen the business name, domain and trademark before any public launch.

A lightweight security management workspace for small businesses (5–50 people), and for individuals looking after their own devices and accounts. It records **assets**, **security-control assessments**, **risks** and **remediation**, so an owner or their IT consultant can see the gaps and what to do next.

It is a documentation and workflow tool. It is **not** a vulnerability scanner or a compliance certification, and it does not guarantee security. See [docs/PRODUCT-BRIEF.md](docs/PRODUCT-BRIEF.md) for the problem, target user and non-goals.

## Features

| Area | Backend API | Frontend UI |
|---|---|---|
| Overview: security score, score over time, my tasks, what to do next, risk matrix, risk aging, overdue actions | ✅ `GET /overview`, `GET /dashboard` | ✅ Overview page |
| The Fortress: the security score drawn as a castle | — (uses `GET /overview`) | ✅ Overview page: switch between Fortress and Chart; hover or tab to a part to see what it means, select it to go and fix it |
| Security Wrapped: a month in review | ✅ `GET /wrapped` (summary figures only, any member) | ✅ **Your month in security** on the Overview, and a reminder in the first week of each month: swipeable cards, save a card as an image, print or save as PDF |
| Asset inventory (search, filter, paginate) | ✅ full CRUD | ✅ list, create, edit, delete |
| Security-control assessments + evidence status | ✅ full CRUD | ✅ Security Assessments page: a personal checklist (19 controls) or a business one (21), plus custom controls |
| Personal or business setup | ✅ `GET / PATCH /workspace` | ✅ Chosen at first run, changeable on the Account page; picks the checklist, score and wording. Getting started guide on the Overview |
| Risk register | ✅ full CRUD | ✅ Risk Register page |
| Remediation tracking | ✅ full CRUD, linked to risks and controls | ✅ Remediation page: owners, due dates, overdue tracking, "needs a plan" suggestions |
| Audit log | ✅ `GET /audit`, CSV export (owners only) | ✅ Audit Log page (owners only): filters, field-by-field changes, CSV export |
| Backups and restore | ✅ `/backups` (owners only), daily automatic backups, CLI | ✅ Account page: back up and download, restore; Overview reminder |
| Devices | ✅ `/devices`: pairing codes, device tokens, report upload (checked against the checker's format), rename, remove | ✅ Devices page: add a device with a one-time code, latest results and fixes per device, a warning when a device goes quiet. Any Mac or Windows PC can be added with one pasted command, which downloads the read-only checker from your Security Hub, checks it, pairs it and can schedule a daily report. Devices on an older checker are flagged, with a one-command update that keeps their pairing. The checker is in [`agent/`](agent/README.md) for Macs and [`agent/windows/`](agent/windows/README.md) for Windows PCs |
| Reminders | ✅ `GET /reminders`, dismiss, snooze, restore (per person) | ✅ Header bell: count badge and a panel with links, Snooze a week, Dismiss, Undo |
| Findings report | — (built in the browser from the API data) | ✅ Reports page: summary, next three actions, gaps, risks, plan, assets; print / save PDF, Markdown download |

## Tech stack

**Backend** ([backend/](backend/)): Python 3.11+, FastAPI, SQLAlchemy 2.x, Alembic (migrations), Pydantic 2, Argon2 (password hashing), SQLite (local dev), pytest.

**Frontend** ([frontend/](frontend/)): React 19, TypeScript, Vite, Tailwind CSS 4, Axios, Recharts, lucide-react icons.

## Project layout

```
.
├── start.py                   # One command: install, build and run
├── backend/
│   ├── app/
│   │   ├── main.py            # FastAPI app, routes, CORS, CSRF check
│   │   ├── serve.py           # Runs the whole app on one port (python -m app.serve)
│   │   ├── web.py             # Built frontend + API under /api, security headers
│   │   ├── backup.py          # Backups, restores, start-up migrations
│   │   ├── backup_api.py      # Owner-only backup routes
│   │   ├── workspace.py       # Who this copy is for: personal or business
│   │   ├── reminders.py       # Reminders for the header bell, and dismiss/snooze routes
│   │   ├── wrapped.py         # Security Wrapped: a month's figures, from stored data
│   │   ├── devices.py         # Device pairing, report upload, and the Devices page's routes
│   │   ├── score.py           # Security score and its history
│   │   ├── tenancy.py         # Workspace isolation: filters every query by workspace
│   │   ├── auth.py            # Sign-in, sessions and user management routes
│   │   ├── security.py        # Password hashing, sessions, sign-in rate limit
│   │   ├── audit.py           # Records audit events (who, what, when, before/after)
│   │   ├── audit_api.py       # Owner-only audit log routes and CSV export
│   │   ├── manage.py          # CLI: users, password reset, backups
│   │   ├── models.py          # SQLAlchemy models (Asset, ControlAssessment, Risk, RemediationAction, User, AuditEvent)
│   │   ├── schemas.py         # Pydantic request/response schemas
│   │   ├── database.py        # Engine and session; reads DATABASE_URL
│   │   └── migrate_assets.py  # Legacy one-off script, only for pre-Alembic databases
│   ├── alembic/
│   │   ├── env.py             # Uses app.database's DATABASE_URL and the app's models
│   │   └── versions/          # Migration scripts, applied in order
│   ├── alembic.ini
│   ├── tests/                 # API tests and migration checks
│   ├── requirements.txt       # What the app needs to run
│   └── requirements-dev.txt   # Plus the test tools
├── frontend/
│   └── src/
│       ├── App.tsx                    # Layout, navigation, Overview and Asset pages
│       ├── components/RiskRegister.tsx
│       ├── components/SecurityAssessments.tsx
│       ├── components/Remediation.tsx
│       ├── components/Reports.tsx
│       ├── components/Account.tsx
│       ├── components/WorkspaceSettings.tsx  # Personal or business, and display name
│       ├── components/ReminderBell.tsx  # Header bell and reminders panel
│       ├── components/Devices.tsx     # Devices page: pairing and each device's results
│       ├── components/AuditLog.tsx
│       ├── components/Backups.tsx     # Backups section and Overview reminder
│       ├── components/OverviewInsights.tsx  # Score, score over time, next steps, overdue
│       ├── components/Fortress.tsx    # The score drawn as a castle (SVG)
│       ├── components/Wrapped.tsx     # Security Wrapped: a month in review, as cards
│       ├── components/MyTasks.tsx     # Overview: open actions you own, or nobody does
│       ├── components/RiskCharts.tsx  # Overview: risk matrix and risk aging
│       ├── components/auth/           # Setup, sign-in and password screens
│       ├── utils/assessments.ts       # Shared assessment helpers
│       ├── utils/risks.ts             # Risk score, level and colours (likelihood × impact)
│       ├── utils/report.ts            # Builds the findings report and its Markdown export
│       ├── utils/score.ts             # Score bands and daily score series for the chart
│       ├── utils/fortress.ts          # What the Fortress shows, worked out from the score
│       ├── utils/svgImage.ts          # Saves an on-screen SVG as a PNG (Wrapped cards)
│       ├── utils/dates.ts             # Local dates (YYYY-MM-DD)
│       ├── data/controls.ts          # Business and personal checklists, by category
│       ├── workspace.ts               # Workspace context and personal/business wording
│       └── services/api.ts            # Axios client and API types
└── docs/PRODUCT-BRIEF.md
```

## Getting started

### Install and run (one command)

You need **Python 3.11 or newer** ([python.org](https://www.python.org/downloads/)) and, for the first run, **Node.js 20.19 or newer** ([nodejs.org](https://nodejs.org), the LTS version). Download or clone this project, open a terminal in its folder, and run:

```bash
python3 start.py        # Windows: py start.py
```

The first run takes a minute or two. It:

1. sets up a private Python environment in `backend/.venv` and installs what the app needs,
2. builds the web interface into `frontend/dist`,
3. creates the database (`backend/security_hub.db`), or updates an existing one after backing it up,
4. starts Security Hub at **http://localhost:8000** and opens it in your browser.

The first time, you'll be asked to create your account (see [Accounts and sign-in](#accounts-and-sign-in)). Press **Ctrl+C** in the terminal to stop. Run the same command to start it again; steps that are already done are skipped. After you download a newer version, the same command rebuilds what changed and updates the database.

Useful options (`python3 start.py --help` lists them all):

| Option | What it does |
|---|---|
| `--port 8080` | Use another port |
| `--no-browser` | Don't open a browser window |
| `--host 0.0.0.0` | Let other devices on your network connect. Add `--certfile` and `--keyfile` so passwords don't cross the network unencrypted. |
| `--certfile cert.pem --keyfile key.pem` | Serve over HTTPS. Session cookies are then sent only over HTTPS. |
| `--forwarded-allow-ips 10.0.0.5` | Only behind a reverse proxy: trust `X-Forwarded-For` from that proxy. Without it, the header is ignored, so nobody can fake their address. |
| `--no-auto-backup` | Turn off daily backups |
| `--api-docs` | Serve the interactive API docs at `/api/docs` (off by default) |

If you'd rather not use `start.py`, build the frontend (`npm ci && npm run build` in `frontend/`) and run `python -m app.serve` from `backend/` with its venv active. It accepts the same options.

### Backups

A backup is a complete copy of the database: every record, account and audit entry.

- **Automatic:** while Security Hub runs, it saves a backup once a day and keeps the last 7 (set `BACKUP_KEEP` to change that). It also saves one before updating the database to a new version, and before a restore replaces your data.
- **By hand:** owners can use **Back up now and download** on the **Account** page. That page also lists saved backups for download. Or, from `backend/`, run `python -m app.manage backup`.
- **Where:** `backend/backups/` (set `BACKUP_DIR` to change it). Backups stored on the same computer don't protect you if that computer fails or is lost, so **keep a downloaded copy somewhere else**, such as a USB drive or cloud storage. The Overview page warns owners when the last backup is more than two days old.
- **Restoring:** on the Account page, choose a backup file under **Restore from a backup**, or run `python -m app.manage restore <file>`. Security Hub checks the file first, updates backups from older versions, and refuses files that are damaged, from a newer version, or have no active owner. Your current data is saved as a "before a restore" backup, so a restore can be undone. Everyone is signed out afterwards, because accounts may differ in the backup.
- Backups contain password hashes and all your data, so they are created readable only by the account that runs Security Hub. Store copies as carefully as the data itself. Making, downloading and restoring backups are all recorded in the audit log.
- Built-in backups work with the default SQLite database. If you set `DATABASE_URL` to a database server, use that server's own backup tools.

### Development setup (two servers, live reload)

For working on the code, run the API and the Vite dev server separately.

**Backend (API on port 8000)**

```bash
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
alembic upgrade head               # create or update the database schema
uvicorn app.main:app --reload
```

- Health check: http://127.0.0.1:8000/health
- Interactive API docs: http://127.0.0.1:8000/docs

In this mode the API doesn't create or update tables on its own, and doesn't make automatic backups. `alembic upgrade head` creates `backend/security_hub.db` (SQLite) on first run and applies any new migrations after that. Run it again whenever you pull changes that add a migration.

To use a different database, set `DATABASE_URL` for both Alembic and the API, for example:

```bash
export DATABASE_URL="postgresql+psycopg://user:pass@localhost/security_hub"
```

(PostgreSQL also needs a driver such as `psycopg` installed.)

**Frontend (UI on port 5173)**

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173.

The frontend calls the API at `/api` on its own origin, and Vite forwards those requests to `http://127.0.0.1:8000` ([frontend/vite.config.ts](frontend/vite.config.ts)). Keeping one origin makes the session cookie first-party, which is also how `app.serve` works. To point elsewhere:

- `API_PROXY_TARGET=http://host:port npm run dev` changes where Vite forwards `/api`.
- `VITE_API_URL=https://api.example.com` (at build time) makes the frontend call that URL directly. The API must then allow that origin in its CORS settings and use `COOKIE_SECURE=true`.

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

## Personal or business

Security Hub works for one person or a household as well as for a business or team. When the first account is created, the owner picks one:

- **Just me, or my household:** a 19-item checklist about your own accounts and devices. It covers two-step verification on email and banking, a password manager, recovery details, automatic updates, screen locks, encryption, finding lost devices, backups (including a tested, separate copy), scams and bank alerts, social media, home Wi-Fi and the router, and what to do if an account is taken over.
- **A business or team:** the original 21-item checklist (staff accounts and MFA, offboarding, admin rights, company devices, email security, remote access, incident plans and vendors).

The choice also sets the wording across the app, for example "Personal security" and "Devices on your list" instead of business terms. Owners can change it, and give the workspace a name such as "Rivera household" or "Acme Ltd", in **Who Security Hub is for** on the Account page. Switching keeps every answer already given: the other checklist's answers are hidden and come back if you switch back. Assets, risks and remediation actions don't change. The score immediately follows the new checklist, and the switch is recorded in the audit log.

Installs from before this setting existed are treated as **business**, so nothing changes for them until an owner switches.

Until the basics are done, the Overview shows **Getting started**, three steps with progress: list your devices, go through the checklist, and plan fixes for any gaps. It disappears once all three are done.

## Reminders

The bell in the header shows how many things need a look, and opens a list of them. Reminders only appear inside Security Hub; nothing is emailed or sent anywhere.

| Reminder | When | Who sees it |
|---|---|---|
| Overdue task | An open remediation action is past its due date | Its owner (matched by name or email, ignoring case), or everyone if it has no owner |
| Task due soon | Due today or in the next 7 days | Same as above |
| Stale risk | An open or in-progress risk hasn't changed in over 90 days. Critical and high risks are marked urgent | Everyone |
| Checklist review | Answers on your checklist are more than a year old (one reminder for all of them) | Everyone |
| Backup | No backup yet, or none in the last 2 days | Owners |
| Quiet device | A paired device hasn't sent a report in 3 days | Owners |
| Device to fix | A device's latest report has failing checks, e.g. "MacBook Neo: 2 things to fix (Firewall, Time Machine backups)". Urgent when disk encryption, a supported macOS, System Integrity Protection or Gatekeeper fails. Comes back after a dismiss if a different set of checks fails | Owners |
| Security Wrapped | Days 1–7 of a month: last month's look back is ready. Only once the workspace had a score or activity before this month | Everyone |

Each reminder links to the page that deals with it. **Snooze a week** hides it for 7 days, **Dismiss** hides it for good, and **Undo** or **Show them again** bring reminders back. These choices are saved per person, so they follow you to other browsers and don't affect anyone else. A reminder comes back by itself when the situation changes, for example when a task gets a new due date or a risk is updated and later goes stale again.

Reminders are worked out from your data each time, using your browser's date so due dates match your own calendar. They are checked again when you open the bell, every 10 minutes, and when you come back to the tab.

## Accounts and sign-in

Everything except `/`, `/health` and the sign-in routes requires a signed-in user.

- **First run:** with no accounts in the database, the app shows **Create your account**. That person becomes the **owner**, and chooses who Security Hub is for (see below). There is no public sign-up unless the server is shared (see Workspaces below).
- **Adding people (optional):** an owner adds someone on the **Account** page with a temporary password (one is generated for you) and shares it with them. They must choose their own password at first sign-in. **Members** can use every page; **owners** can also add, deactivate, reset or remove people. There must always be at least one active owner.
- **Forgotten passwords:** there is no email reset, because many installs have no mail server. An owner can reset another person's password from the Account page. Anyone with access to the server can reset any account, including the only owner's, from `backend/`:

  ```bash
  python -m app.manage list-users
  python -m app.manage reset-password you@example.com
  ```

**How it is protected**

- Passwords are hashed with Argon2id and must be at least 12 characters. They're never stored or logged in plain text.
- Sessions use a random token in an `HttpOnly`, `SameSite=Lax` cookie. Page JavaScript can't read it, and the database stores only its SHA-256 hash. Sessions last 14 days.
- Signing out, changing your password, or an owner deactivating or resetting someone ends the relevant sessions. Changing your own password keeps your current session.
- Every state-changing request must send `X-Requested-With: SecurityHub`, which blocks cross-site request forgery (CSRF).
- After 5 failed sign-ins for one email (or 20 from one address) within 15 minutes, further attempts get `429 Too Many Requests`. The counters are kept in memory and reset when the API restarts.
- Set `COOKIE_SECURE=true` whenever the app is served over HTTPS, so the cookie is only sent over encrypted connections.

## Workspaces

Every record belongs to a **workspace**: one person, household, business or team. People only ever see their own workspace's data. That includes assets, assessments, risks, remediation, devices and their reports, pairing codes, people, the audit log, the score and its history, reminders, and settings. A copy you install for yourself has a single workspace, and works as it always has.

**Running a shared server.** Set `SECURITY_HUB_HOSTED=1` to let anyone sign up. It's off by default.
- **Sign-up:** the sign-in screen offers **Create an account**. Each sign-up gets a new workspace with that person as its owner. Emails are unique across the server. Sign-ups are limited to 5 an hour from one address.
- **Backups:** backups and restores are hidden from customers, because a backup is the whole database. Whoever runs the server backs it up with `python -m app.manage backup`.
- **Several workspaces without sign-up:** in-app backups are refused whenever a database holds more than one workspace, even without `SECURITY_HUB_HOSTED`.

**How isolation works.** It is enforced in one place, [backend/app/tenancy.py](backend/app/tenancy.py), not by each route remembering to filter.
- **Which workspace:** a request's workspace comes from the signed-in user, or for a device's checker from its token. Never from anything in the request.
- **Reads:** every database query on workspace data, including lookups by id, joins, subqueries and bulk changes, only sees that workspace's rows. Another workspace's record isn't found, so the API answers `404`, exactly as for an id that doesn't exist.
- **Writes:** new rows are stamped with the workspace. Saving a row from another workspace, or moving one between workspaces, is refused.
- **Fail closed:** code that queries workspace data without a workspace fails with an error instead of seeing everything. The few lookups that must search every workspace are marked `with unscoped(db):`: sign-in by email, session and device tokens, pairing codes, the hourly score job, and the command line.
- **Tests:** [backend/tests/test_isolation.py](backend/tests/test_isolation.py) creates two workspaces with data in every feature and checks that neither can list, read, change or delete the other's records.

## Audit log

Security Hub keeps a record of who did what, and when. Owners can review it on the **Audit Log** page and filter it by type of activity, person, date range or text. Each entry can be expanded to show exactly which fields changed, with their before and after values. Members don't see the page, and the API refuses them with `403`.

**What is recorded**

- **Sign-in and passwords:** account setup, sign-ins, failed sign-ins (with the email that was tried), sign-outs and password changes. Attempts already blocked by the rate limit aren't recorded, so a flood of guesses can't fill the log.
- **People:** adding, changing, resetting the password of, and removing a person. This includes resets done with `python -m app.manage reset-password`, which are recorded as coming from the command line.
- **Records:** every create, update and delete of assets, assessments, risks and remediation actions, with field-level before and after values. Updates that change nothing aren't recorded.
- **Exports and backups:** downloading the audit log as CSV is itself recorded, along with the filters used, as are making, downloading and restoring backups. A restore is recorded in the restored data.

Each entry also stores the time (UTC, shown in your local time), the person's email, their IP address and their browser's user agent. Passwords, password hashes and session tokens are never recorded.

**How it behaves**

- An entry is saved in the same database transaction as the change it describes, so a change can't be saved without its entry.
- The API has no way to edit or delete entries. They are not tamper-proof, though: anyone with direct access to the database file can still change them. Back up the database, and for stronger guarantees, copy exports somewhere the server can't write to.
- When a person is removed, their entries are kept with their email, and the page marks them "(account removed)".
- **CSV export** (`Export … (CSV)`) downloads up to 50,000 entries matching the current filters. Text that a spreadsheet would treat as a formula (starting with `=`, `+`, `-` or `@`) is prefixed with `'`, so opening the file can't run anything.
- Entries are kept indefinitely. There is no automatic clean-up yet.
- **IP addresses:** `app.serve` (and `start.py`) records the address each request comes from and ignores `X-Forwarded-For` unless you pass `--forwarded-allow-ips`. In development, the Vite proxy passes the browser's address in `X-Forwarded-For`, and uvicorn trusts that header only from the same machine. Either way, sign-in rate limits and the log see each person's real address.

## API overview

| Method | Path | Purpose |
|---|---|---|
| GET | `/`, `/health` | Service info and health check (public) |
| GET | `/auth/status` | Whether setup is needed, and the signed-in user, if any (public) |
| POST | `/auth/signup` | Only with `SECURITY_HUB_HOSTED=1`: create a new workspace with this person as owner (same fields as setup). Limited to 5 an hour per address |
| POST | `/auth/setup` | Create the first account (owner) and choose `profile` (`personal` or `business`, default `business`); only works while there are no accounts |
| POST | `/auth/login`, `/auth/logout` | Sign in (sets the session cookie) or sign out |
| GET | `/auth/me` | The signed-in user |
| POST | `/auth/change-password` | Change your password; ends your other sessions |
| GET | `/devices` | Paired devices, each with its latest report |
| POST | `/devices/pairing-codes` | A one-time pairing code, valid for 15 minutes (owners only) |
| PATCH / DELETE | `/devices/{id}` | Rename, or remove a device and its reports, which stops its token (owners only) |
| GET | `/devices/install-command?platform=&code=&server=&schedule=` | The one command that installs the checker on a new device, pairs it and (optionally) schedules it (owners only). The server address and code are checked strictly, because the command is pasted into a terminal |
| GET | `/devices/{id}/update-command?server=&schedule=` | The command that updates a device's checker and sends a fresh report with its existing pairing (owners only). Devices whose last report came from an older checker have `checker_update` set, and owners get a reminder |
| GET | `/checker/macos.zip`, `/checker/windows.zip` | The device checker, built from this copy's `agent/` folder (the same bytes, and so the same SHA-256, every time). No sign-in needed: it's only the checker's code |
| POST | `/devices/pair` | For the checker: trade a code and the first report for a device token. Failed attempts are rate-limited |
| POST | `/devices/reports` | For the checker: send a report, with `Authorization: Bearer <device token>`. Fields outside the checker's format are rejected |
| GET | `/reminders?today=YYYY-MM-DD` | Reminders for the signed-in person, most urgent first, plus how many are hidden. `today` is the browser's date (within 2 days of the server's) |
| POST | `/reminders/dismiss`, `/reminders/snooze`, `/reminders/restore`, `/reminders/restore-all` | Hide a reminder (`{key}`), hide it until a date (`{key, until}`, 1–90 days), or show it again. Saved per person |
| GET | `/wrapped?month=YYYY-MM&utc_offset_minutes=N` | Security Wrapped: one month's summary figures for the current workspace (any member). `utc_offset_minutes` is how far the browser's clock is ahead of UTC, so months follow your own calendar. A month that hasn't started is rejected |
| GET / PATCH | `/workspace` | Who this copy is for (`profile`: `personal` or `business`) and its display `name`. Anyone signed in can read it; only owners can change it |
| GET / POST | `/users` | List or add people (owners only) |
| PATCH / DELETE | `/users/{id}` | Change name, role or active status, or remove (owners only) |
| POST | `/users/{id}/reset-password` | Set a temporary password and end their sessions (owners only) |
| GET | `/overview` | Security score with its parts, and its history (`days`, default 365). Also records the score if it has changed |
| GET | `/dashboard` | Counts of assets, high-criticality assets, assessments, controls needing attention, and open risks |
| GET | `/assets` | List assets. Query: `search`, `asset_type`, `status`, `criticality`, `skip`, `limit` (≤100). Returns `{items, total, skip, limit}` |
| POST | `/assets` | Create an asset |
| GET / PATCH / DELETE | `/assets/{id}` | Read, update or delete one asset |
| GET / POST | `/assessments` | List or record control assessments |
| PATCH / DELETE | `/assessments/{id}` | Update (re-stamps `assessed_at`) or delete an assessment |
| GET / POST | `/risks` | List or create risks (each includes `updated_at`, when it last changed) |
| PATCH / DELETE | `/risks/{id}` | Update or delete a risk (linked remediation actions are kept and unlinked) |
| GET / POST | `/remediation` | List (filter by `status`, `risk_id`, `control_key`) or create remediation actions |
| PATCH / DELETE | `/remediation/{id}` | Update or delete an action; `completed_at` is set when status becomes `done` |
| GET | `/audit` | Audit log, newest first (owners only). Query: `category` (`auth`, `user`, `asset`, `assessment`, `risk`, `remediation`, `backup`, `audit`), `actor_user_id`, `entity_type`, `entity_id`, `q`, `since`, `until`, `limit` (≤200), `before_id`. Returns `{items, next_before_id}`; pass `next_before_id` as `before_id` for the next page |
| GET / POST | `/backups` | Backup status and saved backups, or make a backup now (owners only) |
| GET | `/backups/{name}` | Download a saved backup (owners only) |
| POST | `/backups/restore` | Replace all data with the uploaded backup file (request body; owners only). Signs everyone out |
| GET | `/audit/export.csv` | The filtered audit log as CSV, up to 50,000 rows (owners only; the export is itself logged) |

All timestamps are UTC, in ISO 8601 format with a `Z` suffix. Full request and response schemas are at `/docs` while the API is running. Every route not marked public needs a session cookie, and every POST, PATCH or DELETE needs the `X-Requested-With: SecurityHub` header.

**Allowed values used by the UI**
- Asset `criticality`: `low`, `medium`, `high`
- Asset `status`: `active`, `inactive`, `maintenance`, `retired`, `lost`
- Risk `likelihood` / `impact`: `low`, `medium`, `high`
- Risk `status`: `open`, `in_progress`, `mitigated`, `accepted`
- Assessment `status` values counted as needing attention: `needs_improvement`, `not_in_place`
- Remediation `status`: `todo`, `in_progress`, `blocked`, `done`; `priority`: `low`, `medium`, `high`; `due_date`: `YYYY-MM-DD`

## How the security score works

The Overview page shows a score from 0 to 100 that gives a rough sense of how well the basics are covered, and whether that's improving. It isn't a certification and doesn't guarantee security.

| Part | Points | How it's worked out |
|---|---|---|
| Controls | up to 60 | Each control on the workspace's checklist (19 personal or 21 business), plus any custom control that has been assessed. In place earns full credit, needs improvement earns half, and not in place or not assessed earns nothing. Not applicable controls aren't counted. |
| Open risks | up to 25 | Each open or in-progress risk costs points by level (likelihood × impact, as in the Risk Register): critical or high 10, medium 5, low 2. Mitigated and accepted risks cost nothing. Never below 0. |
| Follow-through | up to 15 | Each overdue remediation action (not done, due date in the past) costs 5. Never below 0. |

Once a paired device has reported at least one pass or fail, its checks become a fourth part, and the others make room for it:

| Part | Points | How it's worked out |
|---|---|---|
| Controls | up to 45 | As above. |
| Devices | up to 20 | The share of checks that pass across each device's latest report. "Couldn't check" counts neither way. |
| Open risks | up to 20 | As above, same costs. |
| Follow-through | up to 15 | As above. |

Pairing the first device therefore shows as one step in the score history. Removing every device goes back to three parts.

- There's no score until at least one control has been assessed, so an empty workspace isn't shown a misleading number.
- Bands: 90+ Strong, 75–89 Good, 50–74 Fair, below 50 Needs work.
- **History:** the server records the score whenever it changes, in the same transaction as the change to an assessment, risk or action. Overdue actions also change with the date, so the score is checked again whenever the Overview loads and every hour while `app.serve` runs. The chart shows the last 30 days, 90 days or 12 months, and each day uses the last score recorded by the end of it. The same changes are available as a table.
- The Overview's **What to do next** uses the same ranking as the Reports page (below), and **Overdue actions** lists actions past their due date in your time zone.
- **My tasks** lists open remediation actions whose owner is your name or email (ignoring case), then any with no owner, and lets you mark them done.
- **Risk matrix** places open and in-progress risks in a 3×3 grid of likelihood by impact. Select a cell to list its risks.
- **Risk aging** groups open risks by days since they were last changed (0–30, 31–60, 61–90, over 90), coloured by level, with the average risk score (out of 9) and the average days since an update. A table view lists each risk.

### The Fortress

The Overview can show the score as a castle instead of a chart (use **Fortress / Chart** above it; your choice is remembered). It's a raised, 3D view: a ring of wall round a courtyard with the keep in the middle, and a moat round the whole thing. It's drawn only from the score's own figures, so every part can be explained. It shows what's recorded, not a guarantee.

| What you see | What it means | Select it to open |
|---|---|---|
| A section of the ring wall | One control on your checklist (not applicable ones aren't drawn). The ring is always closed, so fewer controls make longer sections, and problems are placed towards the front where you can see them. Solid stone: in place. Scaffolding: needs improvement. A broken gap: not in place. A dashed outline: not assessed yet | Security Assessments |
| Watchtowers and lanterns | Only once a device's checks count. One tower on the ring per device; along the front wall, a lit lantern for each passing check and a dark one for each failing check | Devices |
| Camps outside the walls | One per open or in-progress risk, bigger for higher levels; critical ones have a storm cloud | Risk Register |
| Vines on the wall | One per overdue remediation action | Remediation |
| The sky and the moat | The score's band: a storm with a little water in the moat (Needs work), overcast with the moat about half full (Fair), a clear night with the moat mostly full (Good), or a sunset with a full moat, the drawbridge down and banners (Strong) | — |

- With no score yet, it's an empty hill with a **Lay your first stone** button.
- Very large numbers are drawn to scale (at most 40 wall sections, 20 lanterns, 4 towers, 8 camps and 8 vines), and the text gives the true counts.
- When your score has gone up since your last visit (remembered in this browser), the new wall rises and the lanterns light. With **reduce motion** turned on in your system settings, nothing moves, and the same information is shown.
- Every part can be reached with the keyboard, and a text description of the whole castle is available to screen readers. The mapping lives in [frontend/src/utils/fortress.ts](frontend/src/utils/fortress.ts).

### Security Wrapped

**Your month in security** on the Overview (and a reminder in the first week of each month) opens a look back at one month as a few cards: the headline, what you fixed, your biggest win, steady habits, top closers (business workspaces only), your fortress at the end of the month, and a quest for the next month (the top item from *What to do next*). Pick any month from the first one with activity; the current month shows "so far". A quiet month gets a gentle card ("A calm month. Your fortress held at 62.") rather than a page of zeros.

Move between cards with **Back / Next**, the arrow keys, the dots, or by swiping. **Save this card as an image** downloads a PNG (made in the browser, no upload); **Print or save as PDF** prints just the current card. With reduce motion on, cards don't animate.

Nothing new is stored for it; every figure is worked out on the server from what's already kept ([backend/app/wrapped.py](backend/app/wrapped.py)):

| Figure | Worked out from |
|---|---|
| Score at the start and end | The score snapshot in force at each moment |
| Devices joined your score | The first snapshot with device points after one without. The parts' maximums change then, so the card says so, and that jump doesn't count as a win |
| Actions completed | Each action's completion date |
| Risks mitigated | Audit log updates that changed a risk's status to mitigated |
| Controls put in place | Audit log entries that set an assessment to in place, once per control |
| Biggest win | The largest rise between two snapshots, and the part that rose most; otherwise the most serious risk mitigated |
| Days with nothing overdue | Days whose end-of-day score had full follow-through points, out of the days there was a score |
| Devices that reported every day | A report on every day the device was paired that month. Only the newest 90 reports per device are kept, so older months may say there isn't enough history |
| Top closers | Who marked the most actions done (from the audit log), by name, at most 3, current members only |
| Your fortress | The end-of-month snapshot's parts: past months keep only points, so the castle is built to each part's share (the wall to the share of control points, lanterns to device points, a camp per 5 risk points lost, a vine per overdue action) |

Any member can see it, not only owners, but it only ever returns these totals: never audit entries, emails or IP addresses. Like everything else it belongs to one workspace.

### Risk levels

A risk's score is likelihood × impact, with low = 1, medium = 2 and high = 3:

| Score | Level |
|---|---|
| 9 (high × high) | Critical |
| 6 | High |
| 3–4 | Medium |
| 1–2 | Low |

A risk's **last updated** time changes whenever any of its fields changes. Risks from before this was tracked start with the time of their latest audit log entry, or when they were created.
- The checklists live in both [frontend/src/data/controls.ts](frontend/src/data/controls.ts) and [backend/app/score.py](backend/app/score.py). A test fails if they differ.

## How the report picks the next three actions

The Reports page (and the Overview's "What to do next") ranks open remediation actions together with gaps that have no action yet. A lower rank is more urgent, and ties keep their order (actions by due date, risks by score):

| Rank | Item |
|---|---|
| 0 | Overdue action |
| 1 | High-priority action |
| 2 | Critical or high risk, or a control that is not in place, with no action yet |
| 3 | Medium-priority action |
| 4 | Medium risk, or a control that needs improvement, with no action yet |
| 5 | Low-priority action |
| 6 | Low risk with no action yet |

"Prepared for" and "Prepared by" are saved in the browser (localStorage), not on the server.

## Development

```bash
# Backend tests (from backend/, with the venv active and requirements-dev.txt installed).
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

1. Inviting someone into an existing workspace with a link they accept themselves, and letting one person belong to several workspaces.
2. Audit log retention settings, and shipping entries to append-only storage outside the server.
3. Downloadable releases with the web interface already built, so installing doesn't need Node.js, and an option to send automatic backups to a second location.
4. PostgreSQL for deployment (migrations already run through Alembic), configurable CORS origins, and a shared store for sign-in rate limits if the API runs as more than one process.

## Security and privacy guardrails

- Use synthetic data only during development.
- Do not store passwords, secrets, access tokens or sensitive client evidence in this prototype.
- Do not connect to or scan customer systems without explicit written authorization and a defined scope.
- Do not expose the development servers to the public internet.
- Before production, add encryption at rest, off-site copies of backups and the audit log, secure secret management, vulnerability management, privacy terms, and an independent security review. Serve it over HTTPS with `COOKIE_SECURE=true`.
