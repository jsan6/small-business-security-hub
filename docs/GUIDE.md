# Security Hub guide

The full guide to running, using and developing Security Hub. For a short introduction, see the [README](../README.md); for the HTTP API, see [API.md](API.md).

**Contents:** [Features](#features) · [Project layout](#project-layout) · [Getting started](#getting-started) · [Personal or business](#personal-or-business) · [Reminders](#reminders) · [Phones and tablets](#phones-and-tablets) · [Domain check](#domain-check) · [Accounts and sign-in](#accounts-and-sign-in) · [Workspaces](#workspaces) · [Audit log](#audit-log) · [How the security score works](#how-the-security-score-works) · [How the report picks the next three actions](#how-the-report-picks-the-next-three-actions) · [Development](#development)

## Features

| Area | Backend API | Frontend UI |
|---|---|---|
| Overview: one next step, with the rest folded below | ✅ `GET /next-step`, in [a written order](next-step-order.md) | ✅ Overview page: what to do, why it comes first, what comes after. **Show everything** opens the score, tasks, charts and lists |
| Overview: security score, score over time, my tasks, what to do next, risk matrix, risk aging, overdue actions | ✅ `GET /overview`, `GET /dashboard` | ✅ Overview page |
| The Fortress: the security score drawn as a castle | — (uses `GET /overview`) | ✅ Overview page: switch between Fortress and Chart; hover or tab to a part to see what it means, select it to go and fix it |
| Security Wrapped: a month in review | ✅ `GET /wrapped` (summary figures only, any member) | ✅ **Your month in security** on the Overview, and a reminder in the first week of each month: swipeable cards, save a card as an image, print or save as PDF |
| Asset inventory (search, filter, paginate) | ✅ full CRUD | ✅ list, create, edit, delete, add from a CSV file |
| Security-control assessments + evidence status | ✅ full CRUD | ✅ Checklist page: a personal checklist (19 controls) or a business one (21), plus custom controls |
| Personal or business setup | ✅ `GET / PATCH /workspace` | ✅ Chosen at first run, changeable on the Account page; picks the checklist, score and wording. Getting started guide on the Overview |
| Risk register | ✅ full CRUD | ✅ Risks page |
| Remediation tracking | ✅ full CRUD, linked to risks and controls | ✅ To do page: owners, due dates, overdue tracking, "needs a plan" suggestions |
| Audit log | ✅ `GET /audit`, CSV export (owners only) | ✅ Audit Log page (owners only): filters, field-by-field changes, CSV export |
| Backups and restore | ✅ `/backups` (owners only), daily automatic backups, CLI | ✅ Account page: back up and download, restore; Overview reminder |
| Devices | ✅ `/devices`: pairing codes, device tokens, report upload (checked against the checker's format), rename, remove | ✅ Devices page: add a device with a one-time code, what it found as soon as it's paired, latest results and fixes per device, a warning when a device goes quiet. Any Mac or Windows PC can be added with one pasted command, which downloads the read-only checker from your Security Hub, checks it, pairs it and can schedule a daily report. Devices on an older checker are flagged, with a one-command update that keeps their pairing. The checker is in [`agent/`](../agent/README.md) for Macs and [`agent/windows/`](../agent/windows/README.md) for Windows PCs |
| Phones and tablets (self-checked) | ✅ `/mobile-devices`: add, rename, reassign, remove, save a self-check | ✅ Devices page: a guided check for iPhone, iPad and Android, one setting at a time with the steps for each, labelled "Self-checked". See [Phones and tablets](#phones-and-tablets) |
| Domain check: email spoofing protection, HTTPS, security headers and exposed files, scored 0–100 | ✅ `/domains`: add, verify with a DNS TXT record, basic and full checks, history (any member can read; owners act), and open doors on a server you proved is yours (owners only) | ✅ Domain check page: results grouped by severity with the fix for each, a verification panel, score over time as a chart and a table, and a certificate expiry warning. See [Domain check](#domain-check) |
| Online accounts: which ones matter, and one next step for each | ✅ `/online-accounts`: add, change, remove (your own; owners everyone's) | ✅ Online accounts page |
| Network: what's connected, whether you recognize it, and one next step for each device | ✅ `/network`: turn on and off, scans, devices, people, answers, score, door checks (owners only) | ✅ Network page, right under Overview: a first scan from your Mac, "Do you recognize this device?", steps for what isn't yours, checklists by type, a score and door checks. See [Network](#network) |
| Menu | — | ✅ Overview, then three groups that are always open: **What you have** (Network, Things you own, Online accounts, Device checks, Domain check), **What to do** (Checklist, Risks, To do, Guides) and **Your workspace** (Reports, Audit log, Account). Households see the same groups with their own page names |
| Help | — (public, at `/help`) | ✅ **Help with this page** in the menu opens the right one in a new tab. The words are in [docs/help](help/start.md), one short file per feature, and are built into the app. A test checks that every button they name is really there |
| Reminders | ✅ `GET /reminders`, dismiss, snooze, restore (per person) | ✅ Header bell: count badge and a panel with links, Snooze a week, Dismiss, Undo |
| Weekly email summary (opt-in, per person) | ✅ `/email`: settings, preview, test send, unsubscribe; sent by the server's hourly job | ✅ Account page: on/off, time zone, preview, send a test. See [Weekly email summary](#weekly-email-summary) |
| Findings report | — (built in the browser from the API data) | ✅ Reports page: summary, next three actions, gaps, risks, plan, assets; print / save PDF, Markdown download |

## If you think you've been hacked

On the sign-in page, choose **Start here**, or open `/hacked`. It asks what happened, then shows what to do, one step at a time, with links to official pages. It works without signing in, and keeps nothing.

Signed in, **I think I got hacked** is at the bottom of the menu, and at the top of the Overview on a phone. There it also shows what Security Hub noticed in your last 30 days, and some steps can be done right on the page, such as **Sign out everywhere else** (also on the Account page).

**Is this a scam?** is on that page too. Answer five questions, or paste the message or link. It then says what looks wrong, which website a link really opens, and what to do. It's checked in your browser with fixed rules: nothing is sent or saved, and no link is opened. It can miss a scam, so it never says that a message is safe.

Progress is saved as you go, encrypted, so you can carry on later or on another device. **What I did and when** can be printed for a bank or the police. Only you can see it in the app; it isn't in the audit log or in the workspace's download. It's deleted 30 days after your last change, or when you choose **Delete my progress**.

**Who is told:** at work, the other owners see in the bell that you started, when, and whether it's finished. At home it asks you first, with nothing chosen. Owners never see your answers.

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
│   │   ├── migration_tools.py # test-migration and apply-migrations
│   │   ├── migration_guard.py # Refuses bare alembic upgrades and downgrades of the real database
│   │   ├── db_lock.py         # One running site per database, and none during a migration
│   │   ├── ages.py            # How old something is, for reminders, the score and Devices
│   │   ├── workspace.py       # Who this copy is for: personal or business
│   │   ├── reminders.py       # Reminders for the header bell, and dismiss/snooze routes
│   │   ├── wrapped.py         # Security Wrapped: a month's figures, from stored data
│   │   ├── devices.py         # Device pairing, report upload, and the Devices page's routes
│   │   ├── mobile_api.py      # Phones and tablets: add, self-check, rename, remove
│   │   ├── mobile_checks.py   # What a phone or tablet self-check asks, with steps to check and fix
│   │   ├── checker_download.py # The device checker as a download, and its install and update commands
│   │   ├── score.py           # Security score and its history
│   │   ├── tenancy.py         # Workspace isolation: filters every query by workspace
│   │   ├── auth.py            # Sign-in, sessions and user management routes
│   │   ├── invites.py         # Invite links: create, cancel, check and accept
│   │   ├── domains_api.py     # Domain check routes: add, verify, run checks, results
│   │   ├── domain_checks.py   # The domain checks themselves, the fixed path list, and the score
│   │   ├── certificate_watch.py # Looks at a verified domain's certificate by itself, if asked
│   │   ├── domain_network.py  # DNS and HTTP for domain checks, with SSRF protection
│   │   ├── server_doors.py    # Open doors on a server that's proved to be yours
│   │   ├── network_api.py     # Network page routes, and what the Mac that scans sends
│   │   ├── network.py         # Scans, and matching what they find with devices already known
│   │   ├── network_types.py   # What type a device probably is, and why
│   │   ├── network_steps.py   # The next step for each device, and its checklist
│   │   ├── network_score.py   # The network score and what would raise it
│   │   ├── network_doors.py   # Which doors are open on a device that's yours
│   │   ├── makers.py          # Who made a device, from a list kept on this server
│   │   ├── questionnaire.py   # Ready answers for a client's security questions
│   │   ├── leaving.py         # Leaving checklists, for businesses
│   │   ├── app_watch.py       # Which apps on a Mac may need an update
│   │   ├── weaknesses.py      # Known weaknesses by model, from a list kept on this server
│   │   ├── public_lists.py    # Downloads those lists, only when switched on
│   │   ├── login_events.py    # Sign-in history: recording, new devices, 90-day clean-up
│   │   ├── login_events_api.py # Your recent sign-ins, and the owners' view
│   │   ├── email_sender.py    # Email settings, and sending one email to one address
│   │   ├── email_login.py     # The email login at home, in a private file
│   │   ├── outbox.py          # Sends email in the background, and tries again
│   │   ├── caught_emails.py   # Emails kept on this computer instead of being sent
│   │   ├── security.py        # Password hashing, sessions, sign-in rate limit
│   │   ├── audit.py           # Records audit events (who, what, when, before/after)
│   │   ├── audit_api.py       # Owner-only audit log routes and CSV export
│   │   ├── manage.py          # CLI: users, password reset, backups, migrations, email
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
│   ├── requirements-dev.txt   # Plus the test tools
│   └── requirements*.lock     # The exact version of each package, as tested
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
│       ├── components/DomainCheck.tsx # Domain check page: results, verification, score over time
│       ├── components/ServerDoors.tsx # Domain check page: open doors on your server
│       ├── components/Network.tsx     # Network page; its parts are in components/network/
│       ├── components/Phones.tsx      # Devices page: phones and tablets, and the step-by-step self-check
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
├── agent/                     # The read-only device checkers
│   ├── check.py, checker/     # Mac: standard-library Python 3.9+ (checker/network_*.py: network scans)
│   ├── try_network.py         # Tries the Network page without touching an installed checker
│   └── windows/               # Windows: PowerShell 5.1 and 7
├── .github/workflows/         # CI: tests on Linux, and the Windows checker on real Windows
└── docs/
    ├── GUIDE.md               # This guide
    ├── API.md                 # The HTTP API
    ├── PRODUCT-BRIEF.md       # Problem, target user, non-goals
    └── images/                # Screenshots (synthetic data)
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

- **Automatic:** while Security Hub runs, it saves a backup once a day and keeps the last 7 (set `BACKUP_KEEP` to change that). It also saves one before a restore replaces your data, and `apply-migrations` saves one before updating the database.
- **By hand:** owners can use **Back up now and download** on the **Account** page. That page also lists saved backups for download. Downloading asks for your password, and your two-step code if that's on. Or, from `backend/`, run `python -m app.manage backup`.
- **Where:** `backend/backups/` (set `BACKUP_DIR` to change it). Backups stored on the same computer don't protect you if that computer fails or is lost, so **keep a downloaded copy somewhere else**, such as a USB drive or cloud storage. The Overview page warns owners when the last backup is more than two days old.
- **Restoring:** on the Account page, choose a backup file under **Restore from a backup** and enter your password (and your two-step code if that's on), or run `python -m app.manage restore <file>`. Security Hub checks the file first, updates backups from older versions, and refuses files that are damaged, from a newer version, or have no active owner. Your current data is saved as a "before a restore" backup, so a restore can be undone. Everyone is signed out afterwards, because accounts may differ in the backup.
- **Is the database file damaged or gone?** Security Hub won't start, and says which backup to put back, with the whole command. Run it from `backend/` while Security Hub is stopped. A damaged file is kept in the backups folder as `damaged-….db`, in case someone can still get something out of it; delete it when you don't need it. Security Hub never starts empty while there are backups, because its own new ones would push out the good ones.
- **Lost your phone?** A recovery code works instead of the two-step code. The commands on the server's own computer ask for neither.
- Backups contain password hashes and all your data, so they are created readable only by the account that runs Security Hub. Store copies as carefully as the data itself. Making, downloading and restoring backups are all recorded in the audit log.
- Built-in backups work with the default SQLite database. If you set `DATABASE_URL` to a database server, use that server's own backup tools.

### The data key

Two-step sign-in secrets and check results are encrypted in the database: device reports, phone check answers (and their copies in the audit log) and domain check results. **Save a copy of the key. Without it, encrypted data can't be read again.** It's made the first time the site starts, before the database. The Account page shows that encryption is on, and the key's fingerprint.

On a Mac it's in `~/Library/Application Support/Security Hub/data.key`, which only your account can read and Time Machine skips. Elsewhere it's `%LOCALAPPDATA%\Security Hub\data.key` (Windows) or `~/.local/share/security-hub/data.key` (Linux). From `backend/`, with its environment active:

```bash
python -m app.manage key copy    # puts it on the clipboard; save it in your password manager
python -m app.manage key check   # paste it back from the password manager to check your copy
```

**The key is one long line starting with `SHKEY-`. The fingerprint, such as `7F3A-91C2-04DE-B815`, is not your key**: it only identifies it, and it's safe to share. Neither command shows the key. The key goes from the clipboard straight into your password manager, so don't copy anything from the terminal. Anything pasted into the terminal while they wait is hidden and thrown away.

How it works is in `app/sealing.py`. The `encryption_keys` table names the key in use (never the key itself). If it names none, or the key isn't here, the site won't start. The tests run on encrypted databases. To run them on ones whose key has been changed: `TEST_ENCRYPTED=1 python -m pytest -q -n 4 --dist loadfile`.

On Windows and Linux, `key copy` shows where the file is instead. Keep the key in your password manager, not in the same folder as your backups, and never paste it into a chat or an email.

#### Changing the key, losing it, and finding it

Stop Security Hub first (`Ctrl+C` in its window); they refuse to run beside it.

```bash
python -m app.manage key rotate   # change the key, for example if someone may have seen it
python -m app.manage key lost     # the key is gone for good: go on without it
python -m app.manage key found    # paste a saved key to put it back
```

- **Changing it** takes two runs. The first makes a new key and explains how to save and check it (`key copy --new`, `key check --new`). The second makes a backup, then encrypts everything again with the new key. If it's interrupted, nothing is lost and the site still starts: run it again. Older keys stay next to the new one, because backups from before the change need them. Keep them in your password manager too. Reminders about failing checks that you dismissed show once more after a change of key.
- **A missing key** stops the site from starting, and nothing is changed. If you have a saved copy, `key found` puts it back. That's all it needs.
- **`key lost`** is for when there's no copy anywhere. It says what can't be read any more, asks you to type `LOST`, makes a backup, and starts a new key. It deletes nothing. Two-step sign-in stays on: sign in with a recovery code and set it up again, or use `disable-two-step`. Computers stay paired, and their next check shows as usual. If the key turns up later, `key found` makes everything readable again.
- **Restoring a backup** checks first that its key is here. If it isn't, nothing is changed, and it says which key it needs. A backup from before encryption is encrypted as it's restored. The file itself stays as it was.
- **Before the update that encrypts,** `key found` and `key lost` still work, so you can put a missing key back or make a new one first. They only touch the key's file then.
- **On a shared server** the keys come from its settings. To make one, run `key for-server` on your Mac: it goes to your password manager and is never shown. To change the key: make one with a higher `--version`, put the new one in `SECURITY_HUB_DATA_KEY` and the one it replaces in `SECURITY_HUB_OLD_DATA_KEYS`, restart, then run `key rotate`. The site can keep running. Keep the old key there while you have backups that need it.

For a throwaway copy of the site, set `SECURITY_HUB_DATA_KEY_FILE` to a new file, so it gets a key of its own.

#### Updating to the version that encrypts

`apply-migrations` does it, like any update, but it asks for more. The site must be stopped. The key must be here, and your saved copy of it checked (`key check`). On battery power it asks first. Then you type the last 4 characters of the key's fingerprint, which `key check` shows. `--yes` can't skip any of that.

It works on a copy. Before that copy replaces your database, it reads every value back and compares it, checks that nothing else changed, and searches the file's bytes for any of the old readable values. It first runs that search on the copy from before encryption, where it must find them. If anything is wrong, your database isn't changed.

**Rehearse it first.** From `backend/`, with its environment active:

```bash
python -m app.manage rehearse-encryption
```

It copies your database into a private temporary folder and does the whole update there: encrypt, check, undo, compare, encrypt again. Then it starts a temporary site on that copy, signs in with a temporary password and a real two-step code, opens the pages, and searches the copy's files for readable values. Only this computer can reach that site (`127.0.0.1`), email goes to a catcher inside the command, and nothing contacts the internet. At the end it deletes the copy and checks that your real database's checksum is the same.

- **You can leave Security Hub running.** The copy is made with SQLite's own backup feature, which gives a complete copy of a database in use, and your real one is only read. If the site saves something during the rehearsal, the checksum differs, and it says so and ends with `FAIL`. Close Security Hub's pages and run it again.
- **It uses your real key**, because that's the one that has to work. It only reads it, and shows only its fingerprint. The key's saved copy must have been checked first (`key check`).
- **The last line is `PASS` or `FAIL`.** After `FAIL`, don't run `apply-migrations`. The line above says what went wrong. Your real database wasn't changed by it.
- If it's killed halfway, the temporary site stops by itself, and the next run deletes the leftover copy.

**What this can't do:** the backup made just before still holds readable values, and so do older ones. An SSD can also keep old blocks for a while after a file is replaced. FileVault protects those.

#### Going back to before encryption

Only if something goes badly wrong. Code from before encryption (`254ec08` or older) can't read an encrypted database, and refuses to open it. Both ways start from `backend/` with its environment active, and with Security Hub stopped. **The order matters.**

**Option A: keep everything.** Undo first, then switch the code. It needs your key.

```bash
python -m app.manage undo-encryption
cd ..
git switch --detach 254ec08
cd frontend && npm run build && cd ../backend
python -m app.serve
```

`undo-encryption` asks you to type `UNDO`, makes a backup, and stores everything readable again on a copy that's then swapped in. If any value can't be read, it changes nothing. It takes away two things the older code doesn't know about: who has confirmed their email address, and everything on the Network page.

**Option B: go back to the backup.** Switch the code first, then restore. It doesn't need your key, and **you lose everything saved since the update**. If you restore first, the newer code encrypts the backup again.

```bash
cd ..
git switch --detach 254ec08
cd frontend && npm run build && cd ../backend
python -m app.manage list-backups
python -m app.manage restore backups/security-hub-pre-upgrade-YYYYMMDD-HHMMSS.db
python -m app.serve
```

Use the `pre-upgrade` name that `apply-migrations` printed. The backup limits never remove it, or the newest one before it.

To come forward again later: `git switch main`, build the web interface, then `apply-migrations`.

### Development setup (two servers, live reload)

For working on the code, run the API and the Vite dev server separately.

**Backend (API on port 8000)**

```bash
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
alembic upgrade head               # first time only: create the database
uvicorn app.main:app --reload
```

- Health check: http://127.0.0.1:8000/health
- Interactive API docs: http://127.0.0.1:8000/docs

In this mode the API doesn't create or update tables on its own, and doesn't make automatic backups. It refuses to start until the database matches the code. The first time, start `python -m app.serve` once: it makes the data key and `backend/security_hub.db` (SQLite). (`alembic upgrade head` can also create the database, but needs the key to be there already.) After that, use the commands in [Testing and applying migrations](#testing-and-applying-migrations) whenever you pull or write a migration.

Only one copy of the site can use a SQLite database at a time: a second `app.serve` or `uvicorn` on the same database says so and stops. The lock is on `security_hub.db.lock`. The system releases it when the site ends, even after a crash, so that file can stay where it is.

To use a different database, set `DATABASE_URL` for both Alembic and the API, for example:

```bash
export DATABASE_URL="postgresql+psycopg://user:pass@localhost/security_hub"
```

(PostgreSQL also needs `requirements-postgres.txt` installed, and the site won't start until you've set the database up: see [Upgrading the database](deploy.md#upgrading-the-database).)

**Frontend (UI on port 5173)**

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173.

The frontend calls the API at `/api` on its own origin, and Vite forwards those requests to `http://127.0.0.1:8000` ([frontend/vite.config.ts](../frontend/vite.config.ts)). Keeping one origin makes the session cookie first-party, which is also how `app.serve` works. To point elsewhere:

- `API_PROXY_TARGET=http://host:port npm run dev` changes where Vite forwards `/api`.
- `VITE_API_URL=https://api.example.com` (at build time) makes the frontend call that URL directly. The API must then allow that origin in its CORS settings and use `COOKIE_SECURE=true`.

### Testing and applying migrations

Use only these two commands on your real database, from `backend/` with its venv active:

```bash
python -m app.manage test-migration     # try the newest migration on a temporary copy
python -m app.manage apply-migrations   # stop the site first; backs up, asks, then upgrades
```

- **`test-migration`** copies the database, then goes up, down one step and up again on the copy only. It compares record counts and table structure after each step and prints PASS or FAIL. The real file is only read, and its checksum is compared before and after. If someone uses the site during the test, the checksum changes and the test fails, so stop the site and run it again. It doesn't compare the contents of each record.
- **`apply-migrations`** refuses while the site is running, or while anything is on port 8000. It makes a backup, checks it, asks `Apply to the real database? (yes/no)`, upgrades, and shows the record counts before and after. `--yes` skips the question. The update that switches encryption on asks for more: see [Updating to the version that encrypts](#updating-to-the-version-that-encrypts).
- **It upgrades a copy, not your database** ([app/swap.py](../backend/app/swap.py)). The finished copy is rebuilt (so nothing deleted is left in it), checked, and swapped in with one rename. If it fails or the computer stops at any point, the database is either exactly as it was or fully upgraded. Then run it again: it tidies up a half-made copy, which is called `.security_hub.db.changing-` and 8 letters and digits. It needs free space for about three times the database's size.
- **The way back is never pruned.** The backup made for the last upgrade, and the newest one before it, are kept whatever the backup limits say.
- **Starting the site never applies a migration.** If the database is older than the code, `start.py`, `app.serve` and `uvicorn` all refuse, change nothing, and say to run `apply-migrations`. Only a brand-new database is created on the first start.
- **A database that's newer than the code is refused too**, for example after going back to an old branch. Old code could misread newer data. Go back to the newer code, or restore a backup made with the older one.
- **`manage` commands check the same thing.** These work on any version, because they're how you save, put back or upgrade the data: `backup`, `list-backups`, `restore`, `test-migration`, `apply-migrations`, `rehearse-encryption`, `key copy`, `key check`, `key found` and `key lost`. The last two then only touch the key's file. A backup made while the versions differ isn't written to the audit log.
- **Bare Alembic commands are refused on the real database** (the default `security_hub.db`, once it has tables). An upgrade is always refused. A downgrade needs `alembic -x i-have-a-backup=yes downgrade ...`. Any other database, named with `DATABASE_URL`, isn't affected.
- Both commands work only with SQLite files. For PostgreSQL, follow [Upgrading the database](deploy.md#upgrading-the-database). There, `alembic upgrade` and `downgrade` are refused without `-x i-have-a-snapshot=yes`.

### A throwaway test copy

To try something by hand without touching your real data, run a second copy with its own database:

1. **Backend:** set `DATABASE_URL` to a new file outside the project's database, run `alembic upgrade head` with it, then start uvicorn on another port, such as 8001. Commands that don't get `DATABASE_URL` use your real `security_hub.db`.
2. **Frontend:** build with `VITE_TEST_COPY=1` into a separate folder, and serve it with `API_PROXY_TARGET=http://127.0.0.1:8001 npx vite preview --host 127.0.0.1 --port 5174 --outDir <that folder>`. Only one Vite dev server can run per project, which is why this uses a build.
3. **Open it at `127.0.0.1`, not `localhost`.** Browsers share cookies between ports on the same host, so `localhost:5173` and `localhost:5174` would sign each other out.

`VITE_TEST_COPY=1` shows a yellow "TEST COPY" bar on every page and in the tab title. It's off unless set, and a normal build contains no trace of it.

### Upgrading a database created before Alembic

A `security_hub.db` made by an older version of the app has tables but no Alembic version record, so `alembic upgrade head` would try to create the tables again and fail. Bring it under Alembic once, from `backend/`:

```bash
cp security_hub.db security_hub.db.bak   # keep a backup
python -m app.migrate_assets             # only if assets lacks manufacturer/model/OS/criticality/status/updated_at
alembic stamp aa1032941b31               # mark it as matching the baseline migration
python -m app.manage apply-migrations    # back up, then apply everything after the baseline
alembic check                            # should print "No new upgrade operations detected."
```

Alternatively, delete `security_hub.db` and run `alembic upgrade head` to start fresh. You will lose any data in it.

## Personal or business

Security Hub works for one person or a household as well as for a business or team. When the first account is created, the owner picks one:

- **Just me, or my household:** a 19-item checklist about your own accounts and devices. It covers two-step verification on email and banking, a password manager, recovery details, automatic updates, screen locks, encryption, finding lost devices, backups (including a tested, separate copy), scams and bank alerts, social media, home Wi-Fi and the router, and what to do if an account is taken over.
- **A business or team:** the original 21-item checklist (staff accounts and MFA, offboarding, admin rights, company devices, email security, remote access, incident plans and vendors).

Each item has **Show me how**: short steps, usually for iPhone, Android, Mac and Windows, and links to official help pages (Apple, Google, Microsoft, and the UK's and US's cyber security agencies). The page says when the steps were last checked. They're in `frontend/src/data/howTo.ts`.

Both read the same words everywhere ([docs/voice.md](voice.md)); the choice sets the checklist and its examples. A household's Things you own page also lists the computers and phones from Device checks, so everything is in one place. Owners can change the choice, and give the workspace a name such as "Rivera household" or "Acme Ltd", in **Who Security Hub is for** on the Account page. Switching keeps every answer already given: the other checklist's answers are hidden and come back if you switch back. Devices, risks and tasks don't change. The score immediately follows the new checklist, and the switch is recorded in the audit log.

Installs from before this setting existed are treated as **business**, so nothing changes for them until an owner switches.

The Overview starts with **Your next step**: the single most useful thing to do now, and why it comes first. **Not now** puts it away for a week. What may be happening right now, or stands wide open, can't be put off. How it's picked is written down in [next-step-order.md](next-step-order.md). With no device checked yet, it offers to check the one you're holding: **Check this iPhone** starts the questions, **Check this Mac** shows the command to paste (owners only). When either is done, what to fix first is on the screen. Everything else is one press away, under **Show everything**, and stays open on that browser once opened.

There, until the basics are done, **Getting started** shows, three steps with progress: list your devices, go through the checklist, and plan fixes for any gaps. It disappears once all three are done.

## Reminders

The bell in the header shows how many things need a look, and opens a list of them. Reminders appear inside Security Hub. If you turn on the [weekly email summary](#weekly-email-summary), it also counts them for you once a week, without their details.

| Reminder | When | Who sees it |
|---|---|---|
| Overdue task | An open remediation action is past its due date | Its owner (matched by name or email, ignoring case), or everyone if it has no owner |
| Task due soon | Due today or in the next 7 days | Same as above |
| Stale risk | An open or in-progress risk hasn't changed in over 90 days. Critical and high risks are marked urgent | Everyone |
| Checklist review | Answers on your checklist are more than a year old (one reminder for all of them) | Everyone |
| Backup | No backup yet, or none in the last 2 days | Owners |
| Backup copied somewhere else | Once a month from the 8th, once backups are a week old: is a copy somewhere other than this computer? **Yes, I copied it** puts it away until next month | Owners (not on a shared service) |
| Quiet device | A paired device hasn't sent a report in 3 days | Owners |
| Phone to fix | A self-checked phone or tablet has items not done, e.g. "Sam's Pixel: 2 things to fix". Urgent when its screen lock or updates are missing | The phone's owner, and owners |
| Re-check a phone | A phone or tablet has never been checked, or was last checked over 90 days ago | The phone's owner, and owners |
| Device to fix | A device's latest report has failing checks, e.g. "MacBook Neo: 2 things to fix (Firewall, Time Machine backups)". Urgent when disk encryption, a supported macOS, System Integrity Protection or Gatekeeper fails. Comes back after a dismiss if a different set of checks fails | Owners |
| New device on your Wi-Fi | A network scan found a device after the first day, and nobody has answered for it yet. One reminder per device: once answered or dismissed, it never comes back. A device behind an extender that gives no name is left out, because only its address is known and that moves from device to device; the Network page still lists it | Owners |
| Known weakness | A device of yours is a model on the public list of [known weaknesses](#known-weaknesses). Goes away once you say you updated it; a newer weakness for the same device brings it back once | Owners |
| App to update | An app on a Mac may be affected by a weakness that was listed at least 3 days ago, after its version was first seen ([App versions](#app-versions)). Goes away when its version changes | Owners |
| Security Wrapped | Days 1–7 of a month: last month's look back is ready. Only once the workspace had a score or activity before this month | Everyone |
| New sign-in | Your account was signed in to from a browser, system or country it hadn't been used from before, in the last 7 days. "Was this you?" The new device can't see this or answer it, so someone who has your password can't say it was you | You, on your other devices |
| Confirm your email | Your address isn't confirmed yet, and this Security Hub can send email | You |
| Certificate | A checked domain's HTTPS certificate expires within 21 days, from its latest check. Urgent within 7 days or once expired | Owners |

Each reminder links to the page that deals with it. **Snooze a week** hides it for 7 days, **Dismiss** hides it for good, and **Undo** or **Show them again** bring reminders back. These choices are saved per person, so they follow you to other browsers and don't affect anyone else. A reminder comes back by itself when the situation changes, for example when a task gets a new due date or a risk is updated and later goes stale again.

Reminders are worked out from your data each time, using your browser's date so due dates match your own calendar. They are checked again when you open the bell, every 10 minutes, and when you come back to the tab.

## Weekly email summary

A short email on Monday mornings: your security score, how it moved since last week, the [network score](#the-network-score) if there is one (owners only), and how many reminders of each kind you have, such as "2 overdue tasks". It's **off unless you turn it on**, on the **Account** page, and it goes only to the address you sign in with. Nobody can turn it on for someone else.

**What it says, and what it never says.** Only counts by kind of reminder, grouped as *Needs attention now*, *Coming up* and *When you have a moment*. Never titles, names, devices, domains or check results: an email can be forwarded, read on a shared screen or kept for years, so the details stay in Security Hub. Reminders you've dismissed or snoozed are left out, exactly as in the bell. **Preview this week's email** on the Account page shows exactly what would be sent.

**When it's sent.** From 8:00 on Monday in the time zone you choose (your browser's is suggested). If the server was off then, it goes out at the next hourly check that week, and never twice in one week. A quiet week, with nothing to report, sends nothing, except a short "All clear" in the first week of each month so you know it's still working. While checklist items have no answer, that note says so instead of "All clear". If sending fails, it's tried again every hour and the Account page shows the reason.

**Your address first.** Nothing is sent until you've confirmed your email address, higher on the Account page. Otherwise a typing mistake would send your score to a stranger every week. If the summary was already on, it waits and goes out once you've confirmed.

**Unsubscribing.** Every email has an **Unsubscribe** link. It opens a page in Security Hub with a **Stop weekly emails** button, which works without signing in. Nothing changes until the button is pressed, because some mail systems open every link in an email to scan it. Each email has its own link; only its SHA-256 hash is stored, and links from the last 8 emails keep working. You can also turn it off on the Account page.

**Recorded in the audit log** under *Email summaries*: turning it on or off, unsubscribing from a link, each email sent (with how many items, not what they were), and the first failure in a week.

### Setting up email (whoever runs the server)

Security Hub doesn't send email until it's set up. Until then, a copy at home [catches emails](#emails-that-were-caught) instead. It never stores mail settings or passwords in its database. On a shared server, they come from environment variables (the table below). At home, use this instead, from `backend/` with its environment active:

```bash
python -m app.manage set-email-login      # asks for each setting, then the password, which doesn't show
python -m app.manage test-email you@example.com
python -m app.manage forget-email-login   # delete it: emails are caught on this computer again
```

It saves them in `email.login`, next to your [data key](#the-data-key), with the same protections: only your account can read it, it's left out of Time Machine and Security Hub's backups, and the password is never shown. If `EMAIL_MODE` is set, only the environment variables are used. The two are never mixed.

The environment variables:

| Variable | What it is |
|---|---|
| `EMAIL_MODE` | `catch` (the default at home: emails are kept on this computer, see below), `off` (the default on a shared server), or `smtp` |
| `SECURITY_HUB_URL` | The address people open Security Hub at, such as `https://hub.example.com`. Emails link back to it. Required for `smtp` |
| `SMTP_HOST`, `SMTP_PORT` | Your mail provider's SMTP server. The port defaults to 587, or 465 with `ssl` |
| `SMTP_SECURITY` | `starttls` (the default) or `ssl`. `none` is refused unless the mail server is on the same machine (`localhost`) |
| `SMTP_USERNAME`, `SMTP_PASSWORD` | The SMTP sign-in. The password is never logged or shown |
| `SMTP_FROM` | Who the email is from, such as `Security Hub <hub@example.com>`. Your provider must allow this address |

Connections time out after 10 seconds. If something is missing, the Account page says what (to owners) and the switch can't be turned on.

Examples (check your provider's current documentation, as these change):

- **Gmail or Google Workspace:** `SMTP_HOST=smtp.gmail.com`, `SMTP_PORT=587`, `SMTP_USERNAME` = the full Gmail address, `SMTP_PASSWORD` = an [app password](https://support.google.com/accounts/answer/185833) (needs 2-Step Verification), `SMTP_FROM` = that same address. Fine for a household or small team; Gmail limits how much it sends a day.
- **Postmark:** `SMTP_HOST=smtp.postmarkapp.com`, `SMTP_PORT=587`, `SMTP_USERNAME` and `SMTP_PASSWORD` both = a Server API token, `SMTP_FROM` = a verified sender signature or domain.
- **Resend:** `SMTP_HOST=smtp.resend.com`, `SMTP_PORT=465`, `SMTP_SECURITY=ssl`, `SMTP_USERNAME=resend`, `SMTP_PASSWORD` = an API key, `SMTP_FROM` = an address on a domain you verified with Resend.

On a Mac or Linux, for example (`read -s` keeps the password out of your shell history):

```bash
export EMAIL_MODE=smtp SECURITY_HUB_URL=https://hub.example.com
export SMTP_HOST=smtp.postmarkapp.com SMTP_FROM="Security Hub <hub@example.com>"
read -s -p "SMTP token: " SMTP_PASSWORD && export SMTP_PASSWORD SMTP_USERNAME="$SMTP_PASSWORD"
python start.py
```

Then, on the Account page, **Send me a test email** (3 an hour). From `backend/`, with the same variables set:

```bash
python -m app.manage test-email you@example.com     # a test to one account's own address
python -m app.manage send-summaries --dry-run       # who would get one now, without sending
python -m app.manage send-summaries                 # send the ones that are due now
```

Summaries are sent by the hourly job in `app.serve` (`start.py`). The development API server (`uvicorn --reload`) doesn't run that job; use `send-summaries` there.

#### Emails that were caught

At home, until email is set up, nothing is sent. Each email is kept in a private folder on this computer instead, and nothing leaves it. To see the ones from the last hour, from `backend/` with its environment active:

```bash
python -m app.manage show-emails
```

- They're files in `caught-emails`, next to your [data key](#the-data-key), which only your account can read. They're left out of Time Machine and of Security Hub's backups.
- After an hour, they're no longer shown. The files are deleted then, or at the site's next hourly clean-up.
- There's no web page for them, because emails can hold codes and the site may be open to others on your Wi-Fi.
- Weekly summaries aren't caught. They wait until email is set up, so none is marked as sent.
- A shared server never catches emails. Email is off there until it's set up.

#### How emails are sent

- **In the background.** `app/outbox.py` sends one email at a time, so no page waits for a mail server. A code is tried again for up to 5 minutes, and a notice for up to a day. Waiting emails are only in memory, because they can hold codes, so stopping the site drops them. Stopping never waits for them. (The test email and the weekly summaries don't use this yet: their pages and hourly job wait for the answer.)
- **To one plain address.** An address with a comma, bracket, quote, space or line break is refused, because a mail program could read it as a second address. An older account with such an address can still sign in, but gets no email.
- **Nothing an email says is logged**, nor who it was for, nor the mail login.

## Network

The **Network** page shows what's connected to your home or office network, asks "Do you recognize this device?", and gives one next step at a time. Only owners see it.

**What you need:** a Mac on that network with the checker (Devices page). The Network page gives you one command to paste on it. Windows PCs can't scan yet.

1. **Say it's yours.** Only scan a network you own or are allowed to scan. The Mac remembers this network and never scans another one.
2. **First scan.** It takes about half a minute once the Mac picks it up, which can take 2 minutes. If macOS asks whether **Python** may find devices on your local network, click **Allow**: that's the checker. Missed it? System Settings > Privacy & Security > Local Network > Python.
3. **Five short questions while you wait.** Your router's brand, an extender or mesh, a guest network, about how many devices, and which kinds. Skip any or all of them, and change them later. The page then says things like "Found 18 of about 25" or "You said you have a game console, but we didn't see one", with what to try.
4. **Answer for each device.** *Yes, mine* offers to add it to Things you own. *No* walks you through blocking it, changing the Wi-Fi password and reconnecting your own devices. *Not sure* asks again in a week. Cameras and doorbells are asked about first. Don't know what one is? **Find out which is which, step by step**: turn one thing off, scan again, and the page says what went away. If several did, turn it on again, and the one that comes back is it. Scans are at least 5 minutes apart, and phones and computers that went quiet are only counted. Until you're done, the browser tab remembers device numbers only, never names.
5. **Protect it.** Each device that's yours has one next step. A computer: install the checker on it. A phone or tablet: run the phone check. A camera, TV, speaker, plug or printer: a short checklist, such as updating it and giving its account a password of its own. Security Hub shows the way; you do the steps on the device or in its app, and mark them as done.
6. **Whose is it?** Optional. Under **Yours**, choose **By person** and give devices to someone who signs in here, or to a simple name like "Kids" or "Guests". You can also look **By type** or **By connection** (what's behind an extender).
7. **What changed.** After the second scan, a card says what's new, what's gone quiet and what you newly recognized. It compares the last two scans and nothing older: a longer history would be a diary of who was home. For the same reason, phones, computers and devices it can't name are only counted when they're gone, never named.
8. **Map of your network.** Near the bottom: the internet, your router, any extenders, and what's behind each, by type or by person. Choose a device to go to its row. Some extenders and mesh systems don't show what's behind them, so the map can't either.
9. **Device passport.** In a device's **Details**: everything known about it on one page, with its next step, to read or print. Its addresses are only printed if you tick the box, because a printed page gets read by visitors.
10. **Just bought something?** A new device that's yours offers **Set it up safely** for its first 30 days: five steps, about five minutes. There are guides for TVs, cameras, speakers, routers, phones, computers, printers, game consoles and smart plugs. They're also offered when you add something to Things you own, and behind **Just bought something?** there.

| | |
|---|---|
| How often | When you choose **Scan now** (at most every 5 minutes), and every 6 hours while the Mac is awake and there. On the first day every 2 hours, if it found fewer than you said you have |
| What it sends to your devices | One empty message to each address, twice, and questions like "are you a printer?". No passwords, no sign-ins, and it doesn't read traffic |
| What it can miss | Devices that are asleep, or on a guest network. Your router's own list is the best second opinion |
| Many devices | From 15 devices on, **Find a device** searches by name, type, maker, person or address. That's also the quickest way to compare with your router's own list |
| Listed twice | Phones change their address now and then. Open Details and choose **Same device as…** |
| What's kept | Addresses, names, and whose they are, encrypted (which member a device belongs to is stored as their number). A device not seen for 90 days is removed. **Turn off network scanning** deletes everything |

### The network score

From 0 to 100, on the Network page. A tenth of it counts in the [security score](#how-the-security-score-works). It's a guide to what to do next, not a promise that nothing can happen.

| Part | Points | What counts |
|---|---|---|
| Network setup | 30 | Your answers about the router: admin password changed (8), updates (7), WPA2 or WPA3 (5), a guest network (3), and turned off: UPnP (3), WPS or its PIN (2), file sharing you don't use (2) |
| Check results | 30 | The share of the devices you had checked that have no [risky door open](#open-doors). One that didn't answer isn't counted |
| What you've done here | 20 | Devices you looked at (8), steps finished for what isn't yours (5), checklists of your devices (7) |
| Known weaknesses | 20 | The share of your devices that aren't on a public list of [known weaknesses](#known-weaknesses), or that you updated since. A model that *may* be affected costs half its share, because yours may be fixed already |

- **What isn't checked yet is left out** and the rest is scaled up, so it counts neither for nor against you. "I don't know" is the same as not checked. The page says "Based on 5 of 11 checks", and shows no number until 3 are checked.
- **What helps most** shows up to three fixes. "+24" is exactly what the score would go up by.
- **Up 6 since last week** compares with the score a week ago, and says so if a different number of things was checked then.
- A new router starts over: your answers about the old one are dropped.

### Known weaknesses

Security Hub can compare the models of your devices with CISA's public list of weaknesses that attackers have used.

- **It only ever says "may be affected".** The list names models, not versions, so an update may have fixed yours already.
- **Not being named isn't a clean bill of health.** Some entries only say "multiple routers" by a maker, and new ones are added every week.
- **Most devices can't be compared,** because they don't tell the network their exact model. Computers, phones, tablets and anything by Apple, Google or Microsoft aren't compared either: the list names their system, not their model. That counts as "not checked", never as "fine".
- **I've updated it** settles a device until something newer is listed for it.
- **Nothing about your devices is sent out.** The server downloads the whole list and compares here. Opening a weakness in the public database is an ordinary link, and only asks for that weakness's number.
- **At most once a day,** and only once someone here uses the Network page. The list is kept next to the data key (`lists/`), not in the folder with the code. Whoever runs the server can turn it off with `SECURITY_HUB_WEAKNESS_LIST=off`.
- **The list is free for any use** ([CC0 1.0](https://www.cisa.gov/sites/default/files/licenses/kev/license.txt)). CISA has nothing to do with Security Hub, and doesn't endorse it.

### Open doors

A "door" (a port) is where a device waits for others to connect. Under **Details** of a device that's yours, **Check which doors are open** lets your Mac try a short list of 21 doors on that one device.

- **It asks every time,** because some cheap devices can freeze or restart when checked. The audit log keeps who agreed and when, without the device's name.
- **Only a device you said is yours,** only while your Mac is on your home network, one device at a time, and at most once an hour for each. It can't check a device behind an extender, the extender itself, or the Mac that does the checking.
- **It never signs in and sends nothing through a door.** It starts a connection and closes it again.
- **Better closed:** old remote sign-in (Telnet), FTP, file sharing, databases, remote control of the screen, and a video stream on something that isn't a camera. These count in the score, and show up once in the bell, until they're closed or you say **It's open on purpose**.
- **Often normal:** settings pages, SSH and UPnP. Shown with what to look at, never counted. File sharing on storage and video on a camera are normal for that type of device.
- **"It didn't answer at all"** isn't the same as closed: many phones and computers stay silent on purpose. It counts as not checked.
- **What it can't tell you:** doors that aren't on the list, and whether a door can be reached from the internet. It looks from inside your network.

It needs checker 0.5.0 on the Mac that scans.

To try the page without touching your installed checker: `python3 agent/try_network.py` against a throwaway test copy (its first lines explain how).

## App versions

On the Devices page, a Mac with checker 0.6.0 or newer shows the versions of up to 16 well-known apps, such as Chrome, Firefox, Word and Acrobat Reader. When a weakness that attackers have used is added to [CISA's public list](#known-weaknesses) after your version was first seen, the app is shown as one that **may** be affected, with how to update it.

- **It never says "up to date".** The list names the app, not the version that fixes it. So we can only notice what's listed after your version arrived, and that it's settled once the version changes. Weaknesses that were already years old when they were listed are left out.
- **Only those 16 apps are looked at,** and only in the Applications folders. Nothing about any other app is read or sent.
- **Nothing is sent on.** The server downloads the whole list and compares here.
- Windows PCs don't send app versions yet.

## Phones and tablets

Phones and tablets can't run the checker (iOS doesn't let an app read these settings, and Android only does with device-management permissions), so they're **self-checked**: on the Devices page, **Add a phone or tablet**, then **Check now** walks through one setting at a time with the steps for that platform, and each is answered **Done**, **Not yet** or **Not sure**. One press answers and goes to the next one (**Back** puts a slip right), and nothing is saved before the end. Nothing is read from the device. Results are always labelled "Self-checked" with the date and who answered, never as verified.

| iPhone and iPad | Android |
|---|---|
| A passcode is on (6+ digits, or letters) | A screen lock is on (PIN or password, not swipe) |
| Software Update says it's up to date | Up to date, with a security update from the last 3 months |
| Automatic updates are on | Google Play Protect is on |
| Find My is on | Find Hub (formerly Find My Device) is on |
| iCloud Backup (or a computer backup) is on | Backup by Google is on |
| Auto-Lock is 5 minutes or less | No app may install unknown apps |
| Notification previews show only when unlocked | Lock-screen notifications hide sensitive content |
| Stolen Device Protection is on (iPhone only) | Theft Detection Lock is on |

- **"Not sure" counts as not done**; the steps show how to find out. The checks and their steps are defined once, in `backend/app/mobile_checks.py`. Settings menus move between versions (and, on Android, between makers), so the steps name the setting to search for.
- **Who can do what:** everyone in the workspace can see the list. Anyone can add their own phone and check phones that are theirs. Owners can add, check, rename, remove and reassign any phone, including shared ones that belong to nobody in particular. If a person is deleted, their phones stay listed as shared.
- **Score:** self-checked answers count in the Devices part at half the weight of a checker's result, and only while the latest check is under 180 days old (see [How the security score works](#how-the-security-score-works)).
- **Reminders:** "Phone to fix" when the latest check has items not done (urgent when the screen lock or updates are missing), and "Re-check a phone" when it's never been checked or the last check is over 90 days old. Both go to the phone's owner and to workspace owners.
- The newest 20 checks are kept per phone. Adding, checking, renaming and removing are recorded in the audit log under Devices.

## Online accounts

A list of the online accounts that matter (email, bank, phone company and so on), with one next step for each. It starts with the three that open the others.

- **What you say about one:** its kind, your name for it, optionally the email address it uses and whose it is, how much it would hurt to lose it, whether two-step sign-in is on and which kind, and whether its recovery details work and its recovery codes are saved.
- **Never a password, PIN, recovery code or security answer.** There's no box for one, and the server refuses any field it doesn't know. Someone could still type one as an account's name, which is why the form says not to.
- **What comes first:** accounts without two-step sign-in, then those not checked yet, the most important on top. "Not checked yet" is never shown as "off".
- **Who sees it:** everyone sees their own. Owners see the whole list, and the page tells everyone so. If someone leaves, their accounts stay on the owners' list as nobody's.
- **How it's kept:** everything that says something about an account is encrypted. The audit log says that one was added, changed or removed, never which.
- **Phone companies:** one more question, whether every number is locked against being moved ("SIM swapping"). Steps for Verizon, AT&T, T-Mobile and any other company are in `frontend/src/data/phoneCompanies.ts`, from their own help pages. Until every phone company on the list says yes, each phone (not iPads) on the Devices page shows it as a to-do. It doesn't change the score.
- **On a bad day:** signed in, "I think I got hacked" shows your accounts' names under "Which account?", and lists them, money first, at the steps about other accounts. Only your own and nobody's, also for an owner. If the list can't be loaded, the steps are the same without it.
- **What it can't do:** Security Hub never signs in to an account and can't check your answers. After a year it asks you to look again.

**Emergency kit** (Guides page): one page to print that says where things are and who to call. What you type is only used to print it: nothing is saved or sent. Something that looks like a password or code is left off the page. It can miss one, so read the page before you print it.

**Answers for a client** (Guides page, owners of a business): 21 questions that clients often ask, answered from what Security Hub knows. An answer says what it's based on: checked by software (with the count, such as "4 of 5 computers"), our own assessment (with its date), or not known yet. Computers that haven't reported in 30 days, domain checks older than 90 days and phone checks older than 180 days aren't counted. No person, device or domain is named. Copy, download or print them; nothing is saved or sent.

**Someone is leaving** (Guides page, owners of a business): a list of what to take back from a person who leaves, such as work email, shared passwords, the bank and keys. It can turn off their sign-in to Security Hub; everything else is done by hand, and ticked there. It can only be finished once nothing is open. Everyone may read the audit log, so the log says what was done but not for whom.

**Security calendar** (Guides page, owners): four things worth doing again. Check your backup every month, update your router and the devices that don't update themselves every three months, and go through who has access every year. It's off until you turn it on. The bell and the weekly email remind you, you can snooze, and after a month the bell stops by itself.

**Guides** are longer things worth doing once. Each is folded until you open it. **New phone** and **We moved** are ten steps each, in the order that matters, with no links that could go stale. **Freeze your credit** (US) links to the official page of each of the three credit companies, keeps your ticks, and can remind you when to lift the freeze. Security Hub never contacts them for you, and there's no place to type your Social Security number or a password. **Make yourself harder to find** (US) is a checklist for getting off people-search sites, with a reminder to look again. It links only to pages we've read: the FTC, Google, California and the Do Not Call Registry. Only you see your ticks.

**Who can see what** (Account page, for everyone): a small table of what an owner, a member, a viewer and, in a home on a shared server, a family helper can see and change. It can't drift from the app: a test signs in as each of them, tries to see and change what someone else added, and the table must say the same (`backend/tests/test_who_sees_what.py`). A new page fails that test until someone decides which row it belongs to.

**Let someone you trust help** (Account page; only for homes on a shared server). You make a code and give it to them yourself. They type it in their own account, and the bell asks you if it's really them. Only after your yes do they see your score and your open to-dos, and they can't change anything. Each look is in your Audit Log, and you can stop it at any time. In a copy of your own it isn't there: everyone you add already sees the score and to-dos.

**Breach alerts** ("your email appeared in a new data breach") are built but **switched off**, and nothing about them shows until whoever runs the server sets `BREACH_ALERTS=on` and a paid `HIBP_API_KEY`. What it costs and what's sent: [the plan](plans/breach-alerts.md). An address is only looked up after you showed that it's yours: your own confirmed one, or another after a code that's emailed there. So nobody can look up someone else.

Up to 300 accounts for each workspace. The steps are in `frontend/src/data/onlineAccounts.ts`; they link only to Apple's, Google's and Microsoft's own help pages.

## Domain check

The **Domain check** page grades a domain's public security from 0 to 100 and explains every problem in plain English, with the exact fix. Everyone in the workspace can read the results; owners add domains, verify them and run checks. Results are kept per workspace, and the page shows the score over time (as a chart and a table).

### What's checked

**Basic check** (any domain, public information only): DNS lookups and one normal request to the homepage, over https:// and over http://. Nothing else is requested: no other paths, no other doors, no crawling.

| Check | Severity | Passes when |
|---|---|---|
| SPF | High | One SPF record, ending in `-all` or `~all` (`?all`, or more than one record, is a medium failure; `+all` is high) |
| DMARC | High | The policy is `quarantine` or `reject` (`p=none` is a medium failure) |
| DKIM | Low | A key is found at a common selector (`default`, `google`, `selector1`, `selector2`, `k1`, `s1`, `s2`, `dkim`, `mail`, `smtp`). Your provider may use another, so this is only low |
| HTTPS | High | The homepage loads over HTTPS with a valid certificate |
| HTTP redirects to HTTPS | Medium | http:// ends up on https:// (or plain HTTP isn't served at all) |
| Certificate expiry | High | More than 21 days left (under 21 days: medium failure; under 7: high) |
| HSTS, Content Security Policy, clickjacking protection (X-Frame-Options or `frame-ancestors`) | Medium each | The header is set |
| X-Content-Type-Options, Referrer-Policy | Low each | The header is set (`nosniff`; any referrer policy except `unsafe-url`) |
| DNSSEC | Information only | Not scored |

**Full check** (only domains this workspace has verified, at most once an hour per domain): the basic check, plus one request each for a fixed list of paths. The list is in the code (`PATHS` in `backend/app/domain_checks.py`); it can't be changed from the app or the API.

| Path | Severity | Fails when |
|---|---|---|
| `/.env` | Critical | It answers 200 with `NAME=value` lines |
| `/.git/HEAD` | Critical | It answers 200 with a Git reference |
| `/backup.zip` | High | It answers 200 with a zip file |
| `/phpmyadmin`, `/admin`, `/wp-admin` | High | It opens without a sign-in. A public sign-in page is only a low failure ("login page is public") |
| `/server-status` | Medium | It shows Apache's status page |
| `/wp-login.php`, `/.DS_Store` | Low | The sign-in page is public; the folder index can be downloaded |

401, 403, 404, 410 and redirects pass, and redirects aren't followed. Some sites answer "200 OK" for every address, so the full check also requests one random path (`/securityhub-check-<random>`); on such a site a page only fails if its content matches what it should be. At most 4 KB of each answer is read, in memory, to recognise it. Only the status and a short reason are kept, never the content.

**Open doors on its server** (owners, verified domains, at most once an hour): tries 16 common doors (ports) on the server the domain points to, and flags any that you didn't say should be open (80 and 443 until you say otherwise). "This server: only 443" is one tick away.

- **The DNS record isn't enough,** because a name can point at anyone's server. The server also has to serve a file, `/.well-known/security-hub.txt`, holding just the line from the record. Before every check both are read again, the file from the exact address that's about to be checked.
- **An address that many websites share is refused** (Cloudflare, Shopify, Netlify and others), because the machine isn't yours. Security Hub recognizes the well-known ones, not every shared host, so it also asks you to say the server is yours. That's kept in the audit log.
- **It never signs in and sends nothing through a door.** It starts a connection and closes it again.
- **One address:** if the domain has several, only the one that was proved is checked. IPv6-only servers can't be checked yet.
- It looks from where Security Hub runs. A firewall that lets only you in shows a door as open to you.

### How the domain score works

Each scored check is weighted by severity: critical 10, high 5, medium 3, low 1. The score is the weight that passed as a share of all the weight scored, times 100. Any critical failure caps the score at 40, and any high failure at 70, so a high percentage can't hide a serious problem. Checks that couldn't run ("Couldn't check") and information-only results don't count either way.

### Verifying a domain

Each domain gets a random code for this workspace. Add it as a DNS TXT record at the domain, `securityhub-verify=<code>`, then select **Check the record**. Another workspace adding the same domain gets a different code, so verification never carries across workspaces. Before every full check the record is looked up again; if it's gone, verification is removed (and recorded in the audit log) and the full check stops until it's verified again. A DNS lookup that doesn't answer never removes verification.

### Watching a certificate

An owner can switch on **Watch the certificate** for a verified domain. It's off at first. Security Hub then looks at the certificate once a week, and every day in its last month, while it's running. It looks for your TXT record first each time; if that's gone, it stops, and the domain isn't verified any more. It only makes a secure connection and hangs up: no page is asked for.

### Safety rules

- **Strict input.** Only a domain name is accepted (a pasted URL is reduced to its hostname). IP addresses in any form, ports, user names, single-label names and private or reserved endings (`localhost`, `.local`, `.internal`, `.lan`, `.home.arpa`, `.test`, `.example`, `.onion` and others) are refused.
- **No private addresses (SSRF protection).** Every address a name resolves to must be public; one private, loopback, link-local or reserved address refuses the whole check. Requests go to the exact address that was checked, so a name can't switch to an internal address in between. Redirects are followed by hand, at most 3, http or https on the standard port only, and each hop is checked the same way. Proxy settings are ignored.
- **Short timeouts.** DNS 3 seconds, connecting 5, reading 5, and 25 seconds for the whole check.
- **Rate limits.** Basic checks: 10 an hour per person and 30 per workspace. Verification attempts: 20 an hour per workspace. Full checks: once an hour per domain.
- **A clear name.** Requests identify themselves as `SecurityHub-Check/1.0 (+https://github.com/jsan6/small-business-security-hub)`, so site owners can recognise the traffic.
- **Audit log.** Adding and removing a domain, each check (and each refused one), verifying, and losing verification are recorded under the Domain checks category.

Owners also get a reminder in the bell when a checked domain's certificate expires within 21 days (urgent within 7), based on its latest check or, if it's [watched](#watching-a-certificate), its latest look. A watched certificate that isn't valid is urgent at once.

## Accounts and sign-in

Everything except `/`, `/health` and the sign-in routes requires a signed-in user.

- **First run:** with no accounts in the database, the app shows **Create your account**. That person becomes the **owner**, and chooses who Security Hub is for (see below). There is no public sign-up unless the server is shared (see Workspaces below).
- **Changing a name:** on the **Account** page, choose **Change** next to your own name. Owners can also choose **Rename** next to anyone in People. Tasks that had the old name get the new one, unless two people share it. The audit log keeps the old name.
- **Adding people (optional):** on the **Account** page, an owner chooses **Invite with a link**, picks Member or Owner, and sends the link however they like (nothing is emailed). The person opens it, chooses their own name, email and password, and is signed straight in to that workspace. See [Invite links](#invite-links). Or, with **Add with a temporary password**, the owner creates the account with a temporary password (one is generated for you) and shares it; that person must choose their own password at first sign-in. **Members** can use every page; **owners** can also add, deactivate, reset or remove people. There must always be at least one active owner.
- **Forgotten passwords:** see [Forgot your password?](#forgot-your-password) below. An owner can also reset another person's password from the Account page. Anyone with access to the server can reset any account, including the only owner's, from `backend/`:

  ```bash
  python -m app.manage list-users
  python -m app.manage reset-password you@example.com
  python -m app.manage set-email old@example.com new@example.com
  ```

**How it is protected**

- Passwords are hashed with Argon2id and must be at least 12 characters. They're never stored or logged in plain text.
- **Leaked passwords are refused.** Wherever a password is set (setup, sign-up, accepting an invite, changing it, an owner's temporary password, and `manage reset-password`), it's checked against [Have I Been Pwned](https://haveibeenpwned.com/Passwords)'s list of leaked passwords. Only the first 5 characters of the password's SHA-1 hash are sent; the match is done on the server. If the service can't answer within 2 seconds, the password is allowed and a warning is logged, so an outage never blocks anyone. After each sign-in the same check runs in the background, and if an existing password is on the list, a banner asks the person to change it (never forced). Set `PASSWORD_BREACH_CHECK=off` to turn it off, for example when developing offline. The tests turn it off and use a fake service. If Python can't make secure connections, the server says so when it starts. On a Mac with Python from python.org, open **Install Certificates.command** in the Applications › Python folder once.
- Sessions use a random token in an `HttpOnly`, `SameSite=Lax` cookie. Page JavaScript can't read it, and the database stores only its SHA-256 hash. Sessions last 14 days.
- Signing out, changing your password, or an owner deactivating or resetting someone ends the relevant sessions. Changing your own password keeps your current session. After 5 wrong guesses of the current password, that form waits 15 minutes.
- Every state-changing request must send `X-Requested-With: SecurityHub`, which blocks cross-site request forgery (CSRF).
- After 5 failed sign-ins for one email (or 20 from one address) within 15 minutes, further attempts get `429 Too Many Requests`. All of one person's IPv6 addresses (a /64) count as one address. The counters are kept in memory and reset when the API restarts.
- Set `COOKIE_SECURE=true` whenever the app is served over HTTPS, so the cookie is only sent over encrypted connections.

### Confirming your email address

Whoever signs up, accepts an invite or makes the first account gets an email with an 8-digit code. Typing it on the Account page, under **Your email address**, confirms that the address is theirs. Nothing waits for it: everything works before it's confirmed.

- A code works once, for 15 minutes, with 5 tries. A new one replaces it. An account gets at most 4 of these emails an hour and 8 a day.
- The page and the email both show a short reference, such as `K7`, to tell a new email from an older one.
- The database never holds the code, only a hash of it made with the [data key](#the-data-key).
- **Before email is set up**, codes are [caught on this computer](#emails-that-were-caught) instead of sent. Confirming with one works, but stops counting once email is set up: it doesn't show that an email reaches you.
- After a restore, waiting codes stop working.

### Changing your email address

On the Account page, under **Your email address**, choose **Change email address**. It asks for the new address, your password, and your two-step code if you use one. Then we email a code to the new address, and nothing changes until you type it in.

- **Afterwards** you sign in with the new address, it counts as confirmed, and you're signed out everywhere else. Older codes stop working.
- **The old address gets an email** saying that it was changed, but not to what.
- **If the new address already has an account**, the page doesn't say so. Only that mailbox gets an email about it.
- **If it wasn't you:** ask whoever runs the server to put your address back with `manage set-email`, and then to run `manage reset-password`, because the other person knew your password. `set-email` signs the account out everywhere, leaves two-step sign-in on, and sends no email. The new address then has to be confirmed.
- **Before email is set up**, the code is [caught on this computer](#emails-that-were-caught) instead of sent.

### Forgot your password?

On the sign-in page, choose **Forgot your password?**, type your email, then the 8-digit code from the email, then a new password. Then you sign in with it, with your two-step code if you use one.

**It changes the password and nothing else.** It never signs anyone in, and two-step sign-in stays on. So someone who can read your email still can't get into your account if you use two-step. If you don't, they could: turn it on.

- **Only confirmed addresses get a code** (see [above](#confirming-your-email-address)). The page never says whether an account exists. It says and does the same for every email.
- **A code works only in the browser that asked for it.** Anywhere else, it says to finish in the first one. It works once, for 15 minutes, with 5 tries. After the right code there are 15 minutes to choose a password.
- **Afterwards** you're signed out everywhere, any other codes stop working, a sign-in lock from too many wrong passwords is cleared, and your address gets an email saying that the password changed. So does changing it on the Account page, or an owner resetting it.
- **Limits:** 10 requests and 30 typed codes an hour from one network address; 4 emails an hour and 8 a day for one account. A browser that has signed in to that account before gets 3 more an hour and 6 a day, so a stranger can't use up your limit and shut you out. It's remembered in a signed cookie for 180 days, which allows nothing else. After the data key changes, it counts again once you've signed in.
- **Before email is set up**, the code is [caught on this computer](#emails-that-were-caught) instead of sent.

**What you can do when you've lost something**

| You've lost | What to do |
|---|---|
| Your password | Forgot your password? |
| Your phone | Sign in with a recovery code, then set up two-step again |
| Your password and your phone | Forgot your password?, then sign in with a recovery code |
| Your phone and your recovery codes | An owner who has used two-step for 3 days can turn yours off. The only owner needs whoever runs the server: `manage disable-two-step` |
| Your password and your email | An owner can reset your password. The only owner needs whoever runs the server: `manage reset-password`. Then change your address on the Account page, or `manage set-email` does it |
| Everything | Whoever runs the server can do both. On a shared server, they must be sure it's really you first |

### Two-step sign-in

Optional for everyone; the bell reminds people who haven't turned it on.

- **Turning it on:** Account → Two-step sign-in → Turn on. Enter your password, then add Security Hub to an authenticator app: on a phone, tap "Open in authenticator app" or copy the key (they come first on small screens); on a computer, scan the QR code. Then type the 6-digit code. It's only switched on once a code works. You then get **10 recovery codes**, shown once: save them (Copy all, Download or Print) and tick "I've saved these". Other devices are signed out.
- **Coming back from the app:** if the page reloaded while you were in your authenticator app, the Account page says "Setup in progress". Choose Continue and enter your password: for 15 minutes you get the **same key**, so the entry you added still works. After that a new key is made, and the hourly job clears unfinished setups (never touching accounts with two-step on).
- **Copy buttons on a phone:** on a plain `http://` address (a phone on home Wi-Fi), browsers don't offer the normal clipboard, so Copy falls back to another way of copying. If that fails too, it says so and selects the text for you to copy by hand. It never fails silently. Print shows only the recovery codes, your email and the date.
- **Signing in:** password first, then a code from the app or a recovery code (`7kq4 m2xd 9wph` works as well as `7KQ4-M2XD-9WPH`). Each recovery code works once. You have 5 minutes and 5 tries per sign-in, and at most 10 wrong codes an hour per account.
- **Also asked for** when changing your password, deleting the workspace, leaving, turning two-step off and making new recovery codes. Changing your password keeps two-step on.
- **Someone knows your password:** a right password with a wrong code is recorded in sign-in history ("Right password, wrong two-step code") and the audit log, and the bell shows an urgent alert, at most once an hour.
- **Lost your phone and your recovery codes:** an owner who uses two-step can choose **Turn off two-step** for you in People, with their own code. An owner who doesn't use it has to turn it on first, and then wait 3 days: otherwise, getting into that owner's email would lead to your account too. For the only owner, whoever runs the server can run `python -m app.manage disable-two-step you@example.com` from `backend/`.
- **How it works:** standard time-based codes (TOTP, RFC 6238: 6 digits, 30 seconds, one step of clock drift allowed, no code used twice). The QR code is drawn on the server with [segno](https://pypi.org/project/segno/). The secret is stored encrypted (see [The data key](#the-data-key)); recovery codes are stored only as SHA-256 hashes.

### Invite links

- **One use, seven days:** each link works once and expires after 7 days. Open invites are listed on the Account page with who they're for, and **Cancel invite** stops a link at once. A workspace can have up to 20 open invites.
- **Tied to an owner:** a link only works while the owner who made it is still an active owner, so demoting, deactivating or removing someone also stops the links they shared.
- **Kept out of logs:** the token comes after `#` in the link (`https://your-hub/#invite=…`), and browsers never send that part to a server. The app sends it in a request body instead. Only the token's SHA-256 hash is stored, and the audit log never contains it.
- **Can't be guessed or shared twice:** wrong, used or expired links get one message, whatever the reason, and count towards a rate limit (10 per address per 15 minutes). Accepting claims the invite in a single database update, so if two people open the same link at the same moment, only one gets in.
- **Opened while signed in:** the page offers to sign out first, because an invite always creates a new account.
- The new person joins the workspace the link came from, and nothing else. [backend/tests/test_isolation.py](../backend/tests/test_isolation.py) checks that too.

### Sign-in history and new devices

Every sign-in attempt is recorded, successful or not, so people can spot sign-ins that weren't them and owners can spot password guessing.

- **What's kept:** when, the result (signed in, wrong password, account deactivated, blocked by the rate limit, or no such account), the IP address, the browser and operating system, the device type (phone, tablet or computer) and an approximate city and country. Only what a browser normally sends is used: its address and its User-Agent header, which is read with [ua-parser](https://github.com/ua-parser/uap-python) and stored as those parts. There's no fingerprinting.
- **What's never kept:** passwords, including wrong ones, and the email typed for an account that doesn't exist (people sometimes type their password into the email box). Attempts on emails with no account belong to no workspace and are never shown.
- **Blocked attempts** are recorded once per account and address per 15-minute lock-out, so a flood of guesses can't fill the table.
- **Recent sign-ins** on the **Account** page shows your own last 20, like "Chrome on Windows, Austin, US · 2 hours ago". Nobody else's appear there, owners included.
- **New device:** a successful sign-in from a browser-and-system pair, or a country, that account hasn't signed in from in the records kept is marked **New device**, and recorded in the audit log ("Signed in from a new device: Firefox on Linux", without the location). Only names are compared, not versions, so a browser update isn't new. An account's first recorded sign-in is never new. Your other devices also ask about it in the [bell](#reminders).
- **Owners** get a **Sign-ins** tab on the **Audit Log** page: everyone's sign-ins in the workspace, filterable, with **Repeated failed attempts in the last 24 hours** at the top (3 or more on one account, how many addresses they came from, and whether the account is locked right now).
- **Kept for 90 days.** Older records are deleted every hour while `app.serve` runs, and after sign-ins otherwise. The same clean-up clears the IP address and browser from sign-in audit entries (`auth.*`, and joining with an invite) more than 90 days old: who signed in and when stays in the audit log. Removing a person also removes their sign-in history.

**Approximate location (optional).** Location comes from MaxMind's free GeoLite2 City database, read from a file on the server with [maxminddb](https://github.com/maxmind/MaxMind-DB-Reader-python), which has no network code. IP addresses are never sent to any outside service. To turn it on:

1. Create a free account at [maxmind.com](https://www.maxmind.com/en/geolite2/signup) and download **GeoLite2 City** (the `.mmdb` file).
2. Put it at `backend/geoip/GeoLite2-City.mmdb`, or set `GEOIP_DATABASE` to its path. A replaced file is picked up without a restart.
3. MaxMind's licence asks you to keep it up to date (their `geoipupdate` tool can do that) and not to share the file, so `backend/geoip/` is ignored by git.

Without the file, sign-ins are recorded without a location and the server logs one warning. Addresses on the same machine or a private network never have a location. When the file is installed, this product includes GeoLite2 data created by MaxMind, available from [maxmind.com](https://www.maxmind.com).

## Workspaces

Every record belongs to a **workspace**: one person, household, business or team. People only ever see their own workspace's data. That includes assets, assessments, risks, remediation, devices and their reports, pairing codes, people, the audit log, the score and its history, reminders, and settings. A copy you install for yourself has a single workspace, and works as it always has.

**Running a shared server.** Set `SECURITY_HUB_HOSTED=1` to run one server for many workspaces. It's off by default. Who may sign up is then set by `SIGNUP_MODE`:

| `SIGNUP_MODE` | Who can create an account |
|---|---|
| `invite` | Only people with a **sign-up link** from the server's admin. Use this for a private beta |
| `open` | Anyone. The sign-in screen offers **Create an account** |
| `closed` | Nobody. Also what happens when `SIGNUP_MODE` is missing or misspelled, so a mistake never opens sign-up to everyone. The server prints a warning at startup |

- **Sign-up:** each sign-up gets a new workspace with that person as its owner. Emails are unique across the server. New accounts are limited to 5 an hour from one address. An email that already has an account is refused without saying why, and after 3 of those with one link (5 from one address) there's an hour's wait.
- **Sign-up links** (`invite`): the [admin](#the-servers-admin) creates them on the **Admin** page, optionally with a label such as "Mum". Each link is shown once, works once, for 14 days, and starts a new workspace. Only a hash of it is stored, and it never appears in the audit log or the server log. The Admin page lists every link as unused, used, expired or cancelled (without the link itself), and unused ones can be cancelled. Wrong, used, expired and cancelled links are refused, and too many attempts from one address are blocked for a while. Creating, using, cancelling and expiry are recorded in the admin's own audit log, by label only. The new workspace records its own sign-up as usual.
- **Sign-up links and invites are different:** a sign-up link creates an account in a *new* workspace. A [workspace invite](#invite-links) adds an account to the owner's *existing* workspace, whatever `SIGNUP_MODE` says, because an owner is vouching for that person. Neither kind of link works in the other's place.
- **A demo for visitors:** set `SECURITY_HUB_DEMO=1`, and the sign-in page links to `/demo`: the whole app with a made-up household or bakery. It runs in the visitor's browser on recorded answers, without asking the server anything, and starts over each time. It's off unless set. The recording is made by `python -m tests.demo_data` (in `backend/`), on a database of its own. A test says when it has to be made again.
- **Trying sign-up links on your own computer:** `SIGNUP_MODE` works the same without `SECURITY_HUB_HOSTED`, so you can test links before deploying. Use a separate test database, because each sign-up adds a workspace, and a database with more than one turns off in-app backups (see below). Leave `SIGNUP_MODE` unset on a personal copy: sign-up is then closed, as it has always been.
- **Backups:** backups and restores are hidden from customers, because a backup is the whole database. Whoever runs the server backs it up with `python -m app.manage backup`.
- **Several workspaces on a personal copy:** in-app backups are refused whenever a database holds more than one workspace, even without `SECURITY_HUB_HOSTED`.

**How isolation works.** It is enforced in one place, [backend/app/tenancy.py](../backend/app/tenancy.py), not by each route remembering to filter.
- **Which workspace:** a request's workspace comes from the signed-in user, or for a device's checker from its token. Never from anything in the request.
- **Reads:** every database query on workspace data, including lookups by id, joins, subqueries and bulk changes, only sees that workspace's rows. Another workspace's record isn't found, so the API answers `404`, exactly as for an id that doesn't exist.
- **Writes:** new rows are stamped with the workspace. Saving a row from another workspace, or moving one between workspaces, is refused.
- **Fail closed:** code that queries workspace data without a workspace fails with an error instead of seeing everything. The few lookups that must search every workspace are marked `with unscoped(db):`: sign-in by email, session and device tokens, pairing codes, invite links, unsubscribe links, the hourly jobs, the admin page's counts, and the command line.
- **Tests:** [backend/tests/test_isolation.py](../backend/tests/test_isolation.py) creates two workspaces with data in every feature and checks that neither can list, read, change or delete the other's records.

### The server's admin

Whoever runs the server can make their own account the **admin**, which is separate from being a workspace owner. It can only be granted on the command line, from `backend/`:

```bash
python -m app.manage make-admin you@example.com
python -m app.manage remove-admin you@example.com
```

An admin sees an **Admin** page with the [sign-up links](#workspaces) and totals across the whole server, such as how many workspaces (personal and business) and accounts there are and how many joined recently. It shows counts only: never another workspace's people, devices, domains, risks or answers. Being admin doesn't open any other workspace's pages either: everywhere else, the admin sees only their own workspace, like anyone else. Other people get `404` from the admin pages, as if they didn't exist. Whether an account is the admin appears only in that person's own account details, never in the People list, and granting or removing it is recorded in the audit log of the admin's own workspace. `list-users` marks the admin.

**Feedback.** Everyone signed in has a **Feedback** button at the top of every page. It saves the message with the page it was sent from (its name only, without anything after `?` or `#`, so the tokens in invite and sign-up links are never saved), the workspace's account type, the workspace, the sender and the time. The form asks people not to include passwords or other private information, and says their name and email are saved so they can get a reply. Messages are at most 2,000 characters, and each person can send 10 an hour. The admin reads them on the **Feedback** page under Server, shown as plain text, never as HTML, and can mark each one read or resolved, or delete it. Feedback is the one place the admin sees people's names and emails from other workspaces, because they chose to send it. It's deleted along with the account that sent it.

**Usage counts.** The Admin page also shows how Security Hub is being used, counted in its own database with no outside trackers: the Getting started guide started and finished (once per workspace), phone checks opened and finished, assets added, computers paired, phones and tablets added, remediation tasks done, and controls moved to in place. For each, it shows the last 7 and 30 days, all time, how many workspaces did it, and a weekly trend for the last 8 weeks. Each count is stored as only what happened, in which workspace, and when: never who did it, device names or anything typed. The admin sees totals only. Counts belong to their workspace and go with it.

### Downloading and deleting

On the **Account** page, at the bottom:

- **Owners: Delete workspace.** First **See what would be deleted** lists every account in the workspace and counts of its records, and offers **Download my data** (the whole workspace as JSON, without password or key hashes). To delete, type the workspace's name and your password. Everything goes: every account in it (other members are warned by name, because an account belongs to one workspace and has nowhere else to go), devices and their keys, reports, sign-in records, invites, the audit log, the sign-up links its people created, its feedback and every session. Everyone in it is signed out immediately. Only a record that a workspace was deleted, and when, is kept. Backups still hold it until they're replaced.
- **Members: Leave workspace.** Download your own data, then enter your password. Your account, sign-in records, feedback and email settings are deleted. The workspace and its audit log stay.
- **From the command line**, whoever runs the server: `python -m app.manage delete-workspace owner@example.com`. It shows what will be deleted and asks for the workspace's name.

The admin can't delete other people's workspaces from the app. See [privacy.md](privacy.md) for what's stored and for how long.

## Audit log

Security Hub keeps a record of who did what, and when. Owners can review it on the **Audit Log** page and filter it by type of activity, person, date range or text. Each entry can be expanded to show exactly which fields changed, with their before and after values. Members don't see the page, and the API refuses them with `403`.

**What is recorded**

- **Sign-in and passwords:** account setup, sign-ins, failed sign-ins (with the email that was tried), sign-outs and password changes. Attempts already blocked by the rate limit aren't recorded, so a flood of guesses can't fill the log.
- **People:** adding, changing, resetting the password of, and removing a person; creating and cancelling invite links, and joining with one; granting or removing the server admin on the command line. This includes resets done with `python -m app.manage reset-password`, which are recorded as coming from the command line.
- **Records:** every create, update and delete of assets, assessments, risks and remediation actions, with field-level before and after values. Updates that change nothing aren't recorded.
- **Email summaries:** turning the weekly email on or off, unsubscribing from an email link, each summary or test sent, and failures (see [Weekly email summary](#weekly-email-summary)).
- **Exports and backups:** downloading the audit log as CSV is itself recorded, along with the filters used, as are making, downloading and restoring backups. A restore is recorded in the restored data.

Each entry also stores the time (UTC, shown in your local time), the person's email, their IP address and their browser's user agent. Passwords, password hashes and session tokens are never recorded.

**How it behaves**

- An entry is saved in the same database transaction as the change it describes, so a change can't be saved without its entry.
- The API has no way to edit or delete entries. The one exception is automatic: sign-in entries lose their IP address and browser after 90 days (see [Sign-in history](#sign-in-history-and-new-devices)). Entries are not tamper-proof, though: anyone with direct access to the database file can still change them. Back up the database, and for stronger guarantees, copy exports somewhere the server can't write to.
- When a person is removed, their entries are kept with their email, and the page marks them "(account removed)".
- **CSV export** (`Export … (CSV)`) downloads up to 50,000 entries matching the current filters. Text that a spreadsheet would treat as a formula (starting with `=`, `+`, `-` or `@`) is prefixed with `'`, so opening the file can't run anything.
- Entries are kept indefinitely, apart from the sign-in details above. There is no other automatic clean-up yet, so entries about other changes keep their IP address and browser.
- **IP addresses:** `app.serve` (and `start.py`) records the address each request comes from and ignores `X-Forwarded-For` unless you pass `--forwarded-allow-ips`. In development, the Vite proxy passes the browser's address in `X-Forwarded-For`, and uvicorn trusts that header only from the same machine. Either way, sign-in rate limits and the log see each person's real address.

## How the security score works

The Overview page shows a score from 0 to 100 that gives a rough sense of how well the basics are covered, and whether that's improving. It isn't a certification and doesn't guarantee security.

| Part | Points | How it's worked out |
|---|---|---|
| Controls | up to 60 | Each control on the workspace's checklist (19 personal or 21 business), plus any custom control that has been assessed. In place earns full credit, needs improvement earns half, and not in place or not assessed earns nothing. Not applicable controls aren't counted. |
| Open risks | up to 25 | Each open or in-progress risk costs points by level (likelihood × impact, as on the Risks page): critical or high 10, medium 5, low 2. Risks you dealt with or accepted cost nothing. Never below 0. |
| Follow-through | up to 15 | Each overdue remediation action (not done, due date in the past) costs 5. Never below 0. |

Once a paired device has reported at least one pass or fail, or a phone or tablet has been self-checked, devices become a fourth part, and the others make room for it:

| Part | Points | How it's worked out |
|---|---|---|
| Controls | up to 45 | As above. |
| Devices | up to 20 | The share of checks that pass across each device's latest report. "Couldn't check" counts neither way. Self-checked phones and tablets count too, each answer at half the weight of a checker's result, and only while their latest check is under 180 days old. |
| Open risks | up to 20 | As above, same costs. |
| Follow-through | up to 15 | As above. |

Pairing the first device therefore shows as one step in the score history. Removing every device goes back to three parts.

**What would raise it.** Under the score are up to three things that would add most, and the score they'd bring: "These things would bring it from 37 to 47". The number comes from the real scoring: it's worked out again as if those things were done (`backend/app/score_up.py`), and a test really does them and compares. People only get suggestions about what's theirs, so a member never learns that someone else's account has no two-step sign-in. It's about this score only, not a promise. The [network score](#the-network-score) says the same under "What helps most", with "about" when new devices still have to be looked at, because those can bring steps of their own.

Once the Network page has a [score of its own](#the-network-score), it becomes a part too, worth up to 10: a tenth of the network score. Controls makes room for it (up to 35 with devices, 50 without) and the other parts stay as they are. This also shows as one step in the history, and turning network scanning off takes it out again. Everyone in the workspace sees these points; only owners see the Network page. The Fortress doesn't draw this part yet.

[Online accounts](#online-accounts) work the same way: once two-step sign-in is answered for three of them, they're a part worth up to 10, and Controls makes room again (up to 25 with devices, network and accounts). Each account can earn 3 points for two-step sign-in (an app, key or passkey earns all of it, a text message or "on, not sure which kind" 60%, a code by email half), 1 for recovery details that work and 1 for saved recovery codes. Very important accounts weigh three times as much as less important ones, the others twice as much. "I don't know yet" is left out, so it never costs points; an honest "no" does. Everyone in the workspace sees the points, but no counts or names. The Fortress doesn't draw this part either.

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
| A section of the ring wall | One control on your checklist (not applicable ones aren't drawn). The ring is always closed, so fewer controls make longer sections, and problems are placed towards the front where you can see them. Solid stone: in place. Scaffolding: needs improvement. A broken gap: not in place. A dashed outline: not assessed yet | Checklist |
| Watchtowers and lanterns | Only once a device's checks count. One tower on the ring per device; along the front wall, a lit lantern for each passing check and a dark one for each failing check. Self-checked phones and tablets add hollow lanterns (a glowing ring for an item done, a dark ring for one not done), so they never look verified | Devices |
| Camps outside the walls | One per open or in-progress risk, bigger for higher levels; critical ones have a storm cloud | Risks |
| Vines on the wall | One per overdue task | To do |
| The sky and the moat | The score's band: a storm with a little water in the moat (Needs work), overcast with the moat about half full (Fair), a clear night with the moat mostly full (Good), or a sunset with a full moat, the drawbridge down and banners (Strong) | — |

- With no score yet, it's an empty hill with a **Lay your first stone** button.
- Very large numbers are drawn to scale (at most 40 wall sections, 20 lanterns, 4 towers, 8 camps and 8 vines), and the text gives the true counts.
- When your score has gone up since your last visit (remembered in this browser), the new wall rises and the lanterns light. With **reduce motion** turned on in your system settings, nothing moves, and the same information is shown.
- Every part can be reached with the keyboard, and a text description of the whole castle is available to screen readers. The mapping lives in [frontend/src/utils/fortress.ts](../frontend/src/utils/fortress.ts).

### Security Wrapped

**Your month in security** on the Overview (and a reminder in the first week of each month) opens a look back at one month as a few cards: the headline, what you fixed, your biggest win, steady habits, top closers (business workspaces only), your fortress at the end of the month, and a quest for the next month (the top item from *What to do next*). Pick any month from the first one with activity; the current month shows "so far". A quiet month gets a gentle card ("A calm month. Your fortress held at 62.") rather than a page of zeros.

Move between cards with **Back / Next**, the arrow keys, the dots, or by swiping. **Save this card as an image** downloads a PNG (made in the browser, no upload); **Print or save as PDF** prints just the current card. With reduce motion on, cards don't animate.

Nothing new is stored for it; every figure is worked out on the server from what's already kept ([backend/app/wrapped.py](../backend/app/wrapped.py)):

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
- The checklists live in both [frontend/src/data/controls.ts](../frontend/src/data/controls.ts) and [backend/app/score.py](../backend/app/score.py). A test fails if they differ.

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
# tests/databases.py makes temporary databases and builds them by running every
# migration, so tests never touch security_hub.db.
pytest -n 4 --dist loadfile   # the full suite, 4 files at a time
pytest tests/test_score.py    # one file

# The same tests on PostgreSQL (needs requirements-postgres.txt and a server on
# this computer, for tests only). The address is set for this one command. The
# user needs CREATEDB, and the database name must contain "test".
TEST_DATABASE_URL=postgresql+psycopg://security_hub_test@localhost/security_hub_test pytest -n 4 --dist loadfile

# Frontend
npm run lint      # ESLint
npm run test      # Frontend tests (Node's built-in test runner, no extra packages)
npm run build && npm run test:pages   # The built pages in a hidden Chrome, with made-up data (needs Google Chrome)
npm run build     # Type-check and production build
npm run check-links   # By hand, now and then: opens each outside link in the app and the help pages once
npm run preview   # Serve the production build locally
```

### Changing a package

`requirements*.txt` say which versions are allowed. `requirements*.lock` say which one is used: every package, with its exact version and the fingerprint of each file, so an altered download is refused. CI installs from the lock files. `start.py` and Windows still use the ranges, because the lock files are made on a Mac and leave out what only Windows needs.

After changing a `requirements*.txt` file, make the lock files again (from `backend/`, with the venv active). It needs [pip-tools](https://pip-tools.readthedocs.io/): `pip install pip-tools`.

```bash
for name in requirements requirements-dev requirements-postgres; do
  pip-compile --strip-extras --generate-hashes --no-emit-index-url -o $name.lock $name.txt
done
```

- **Nothing else moves:** versions already in a lock file stay as they are. To take a newer one, add `--upgrade-package name` to the command.
- **See what changed before committing:** `git diff --stat`, then `git diff | grep '^[+-][a-z].*=='` lists just the versions.
- **Then install them:** `pip install --require-hashes -r requirements-dev.lock`, and run the tests.

### Changing the database schema

1. Edit the models in [backend/app/models.py](../backend/app/models.py).
2. From `backend/`, generate a migration: `alembic revision --autogenerate -m "add asset location"`.
3. Read the generated file in `alembic/versions/` and fix anything autogenerate missed. For example, it can't detect renames, and it doesn't backfill data for new NOT NULL columns.
4. Run `pytest` (CI also runs it on PostgreSQL), then test and apply it with the two commands in [Testing and applying migrations](#testing-and-applying-migrations).

`tests/test_migrations.py` fails if the models and migrations disagree, and checks that every migration can be downgraded and re-applied. On SQLite, migrations run in Alembic's batch mode, which rebuilds a table to change a column. SQLite enforces links between records (foreign keys) like PostgreSQL does, except while a migration runs, because dropping the old table would also delete what belongs to it.
