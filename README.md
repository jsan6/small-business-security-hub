# Small Business Security Hub

[![CI](https://github.com/jsan6/small-business-security-hub/actions/workflows/ci.yml/badge.svg)](https://github.com/jsan6/small-business-security-hub/actions/workflows/ci.yml)
[![Windows checker](https://github.com/jsan6/small-business-security-hub/actions/workflows/windows-checker.yml/badge.svg)](https://github.com/jsan6/small-business-security-hub/actions/workflows/windows-checker.yml)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React_19-20232A?logo=react&logoColor=61DAFB)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white)

**A security to-do list for people without an IT department.** It checks real Macs and Windows PCs, asks plain questions about the rest, and turns the answers into a score, a plan, and the one thing to do next. If something goes wrong, it walks you through it.

It's for households and small businesses, and runs on your own computer: one command, and your data is kept there, not in a cloud.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/overview-dark.png">
  <img src="docs/images/overview.png" alt="The Overview: one next step, two things to fix on the delivery phone, with why it comes first and a button. Below it, a score of 69 out of 100 in one line, and what changed this week">
</picture>

**What it isn't:** a virus scanner, a vulnerability scanner or a certificate. It guides and checks. Every number comes from what was recorded, and the app says so.

## Why it exists

Most security advice is written for people with an IT department. Everyone else gets a list of 50 things to do, in words they don't use, with no idea which one matters. This is meant for a family, or for a five-person shop that won't be hiring anyone.

Three rules follow from that:

1. **Honest over impressive.** "Couldn't check" is never shown as a pass. A phone that someone checked by hand counts half as much as a computer the checker looked at.
2. **Look, don't touch.** The checker reads settings. It never changes one. The server can't send it commands: if you turned on network scanning on a Mac, it can ask that Mac for two things, a scan of your own network and a check of which doors (ports) are open on one device of yours. The Mac decides itself where, how and how often.
3. **Plain words.** "Things you own" and "To do", not "assets" and "remediation", at home and at work. [How it talks](docs/voice.md).

## What it does

| | |
|---|---|
| **Checks computers.** A small read-only program looks at disk encryption, firewall, updates, backups, screen lock and more: 14 checks on a Mac, and a version for Windows | ![The Device checks page: a Mac that passes every check is folded to one line. Below it, a phone with two things to fix and a tablet with one](docs/images/devices.png) |
| **Shows you how.** A 19- or 21-item checklist, each with short steps and links to Apple's, Google's or Microsoft's own help pages | ![A checklist item opened to show four short steps and three links to official help](docs/images/show-me-how.png) |
| **Helps on a bad day.** "I think I got hacked" works without signing in. A few questions, then one step at a time, most urgent first | ![Three phone screens: a calm start, "What happened?", and the first step with a link to Google's own recovery page](docs/images/hacked.png) |

**One thing at a time.** The Overview starts with one next step, why it comes first, and a button. Everything else is folded away until you ask for it.

Also:

- **A 2-minute check** anyone can take without an account: eight questions, and the three things to do first
- **A demo** with made-up people, if whoever runs the server switches it on. It runs in the browser and asks the server nothing
- **Your network:** a Mac of yours looks for the devices on your Wi-Fi. You say which ones you know, and get one step at a time for them. There's a walk through the house for the ones you don't recognize
- **Online accounts:** which ones matter most, and the next step for each. There's no place to type a password, on purpose
- **Guides:** freezing your credit, making yourself harder to find, an emergency kit to print, a new phone, moving house, a yearly calendar, someone leaving a business, and answers for a client who asks about your security
- **Phones and tablets** by guided self-check, and **email and website checks** for a domain (SPF, DMARC, HTTPS, and a warning before the certificate runs out)
- **Risks and to-dos** with owners and dates, **reports** to print, **reminders,** and an optional weekly email that contains only counts
- **Other people:** owners, members, viewers who can only look, and invites, a page that says who sees what, and a helper from outside who can look but not touch
- **What we can see:** a page that says plainly what whoever runs the server can and can't read
- **Help** for every page, in the app and in [docs/help](docs/help/start.md)
- An optional shared server, where each sign-up is separate

*Every name and number in these pictures is made up.*

## The security decisions

This app holds a list of someone's weak spots, so it has to be harder to break into than what it checks. The longer versions are in [decisions.md](docs/decisions.md).

| Question | The choice | Why, and what it doesn't do |
|---|---|---|
| **What if the database is stolen?** | Two-step secrets, device results, phone answers, online accounts and what was found on your network are encrypted (AES-GCM). The key is never in the database or its backups | Someone with the file can't see which protections are off. It doesn't help against someone who controls the running server, and names and notes stay readable. [Why](docs/decisions.md) |
| **What if someone typed the wrong email address?** | Until an address is confirmed with a code, that code is the only thing it gets: no weekly email, no leak alerts, no password reset | It's one more step for the owner. The app says what waits for it |
| **What if a password leaks?** | Argon2id, a check against known leaks that never sends the password, and two-step sign-in with one-time recovery codes | A code works once. Changing the password, turning two-step off and deleting data ask again |
| **What if someone gets into your email?** | "Forgot your password?" changes the password **only**. Two-step is still asked for afterwards | Email is the usual way around two-step. Losing your phone and codes takes a person to fix, on purpose |
| **What if one customer could see another's data?** | One place adds the workspace to every database query. A query without one is an error, not "everything" | Nobody has to remember a filter. A test builds two workspaces and tries every way across |
| **What if the server is taken over?** | The checkers accept no commands, and send nothing but a fixed list of results. If you turned on network scanning, the server can ask that Mac for a scan or a door check, and the Mac keeps to its own limits: only the home network, a fixed list of doors, and not too often | It can't reach into a computer through the checker that's there. It could see which devices are on your network if you turned scanning on. It could offer a bad checker at the next install or update, because that's where the checker comes from. A signed one would close that gap |
| **What if an update breaks the data?** | The site never changes its own database. One command rehearses the change on a copy, up, down and up again, and compares every count. Another applies it, after a backup | Slower than updating on start, and it takes a person. That's the point |

## How it's tested

About 4,000 automated tests:

- **2,618** for the server, run three times: on SQLite, on PostgreSQL (without the few that only fit SQLite), and on databases whose encryption key has been changed
- **More than 700** that click through the built site in a real browser, plus 205 smaller ones. They cover failures too: a dead connection, a missing file, a server that never answers
- **488** for the Mac checker and its signed updates (written, not switched on), on the oldest and newest Python it supports, and a PowerShell suite for Windows that installs, pairs and reports on a real Windows machine

**A passing test proves little until you've seen it fail.** So for each protection, the code is broken on purpose to see that a test notices. When one doesn't, the test gets fixed. The pull requests say how many were caught.

Every main page is also checked for contrast, text size, names for screen readers, and use by keyboard, on a computer and a phone. No one who uses a screen reader every day has tried it yet.

## How it's built

```mermaid
flowchart LR
    browser["Browser<br/>React 19, TypeScript"]
    mac["Mac checker<br/>Python, nothing to install"]
    win["Windows checker<br/>PowerShell 5.1 and 7"]
    api["FastAPI<br/>sign-in, limits, audit log"]
    tenancy["tenancy.py<br/>one workspace per query"]
    db[("SQLite at home<br/>PostgreSQL when shared")]

    browser -- "session cookie" --> api
    mac -- "a key that can only send reports" --> api
    win -- "a key that can only send reports" --> api
    api --> tenancy --> db
```

- **Server:** Python 3.11+, FastAPI, SQLAlchemy 2, Alembic, Pydantic 2
- **Website:** React 19, TypeScript, Vite, Tailwind CSS 4, Recharts. Each page loads by itself, which cut the sign-in page from 7 seconds to 4 on a slow connection (1.6 Mbit/s)
- **Checkers:** Python's standard library on the Mac, and PowerShell on Windows. Nothing to install

One process serves the website and the API from one address, so there's no cross-site cookie to get wrong.

**Places to start reading:** [tenancy.py](backend/app/tenancy.py) (keeping workspaces apart), [sealing.py](backend/app/sealing.py) (encryption), [migration_tools.py](backend/app/migration_tools.py) (rehearsing database changes) and [check.py](agent/check.py) (the Mac checker).

## Run it

You need Python 3.11 or newer, and Node.js 20.19 or newer.

```bash
git clone https://github.com/jsan6/small-business-security-hub.git
cd small-business-security-hub
python3 start.py        # Windows: py start.py
```

The first start takes a few minutes. Then it opens http://localhost:8000 and asks you to make an account. Your data is kept on your computer. The [guide](docs/GUIDE.md) has the rest.

<details>
<summary>Run the tests</summary>

After the [development setup](docs/GUIDE.md#development-setup-two-servers-live-reload), from the project folder:

```bash
(cd backend && .venv/bin/python -m pytest -n 4 --dist loadfile)      # server
backend/.venv/bin/python -m pytest agent/tests                       # Mac checker
(cd frontend && npm run lint && npm run build && npm test && npm run test:pages)
pwsh agent/windows/tests/run-tests.ps1                               # Windows checker
```

The browser tests need Google Chrome and Node.js 26. All of them use temporary data, and never your own database.
</details>

## Where it stands

It works, on one computer at home. It isn't online yet, and nobody independent has reviewed its security, so don't put other people's data in it. The [launch plan](docs/launch-plan.md) says what has to be true first, and what it costs.

**Next:** the [first deploy](docs/plans/first-deploy.md), [time limits for old data](docs/plans/retention.md), [signing the checker](docs/plans/sign-the-checker.md), an [iPhone app](docs/plans/iphone-app.md), [watching three people use it](docs/user-testing.md), and [what it could cost](docs/plans/pricing.md). Known problems and what's done are in [status.md](docs/status.md).

**More:** [help pages](docs/help/start.md) · [guide](docs/GUIDE.md) · [API](docs/API.md) · [decisions](docs/decisions.md) · [privacy](docs/privacy.md) · [threat model](docs/threat-model.md) · [launch plan](docs/launch-plan.md) · [deploying](docs/deploy.md) · [Mac checker](agent/README.md) · [Windows checker](agent/windows/README.md) · [product brief](docs/PRODUCT-BRIEF.md)

## License

Copyright © 2026 Joshua Sanfilippo. All rights reserved. The source is public so it can be read and evaluated. It is not licensed for copying, modification or redistribution. See [LICENSE](LICENSE).
