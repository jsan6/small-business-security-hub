# Status

What's built, what isn't, and what to finish before launch. Checked against the code (not notes) on 2026-12-28, at main `5c94f2e`. Tick items off as they're done.

## Pending before launch

- [x] Manual test of sign-up links locally with `SIGNUP_MODE=invite`. Done on a throwaway test copy on 2026-12-28. All six steps passed: a new link makes a separate workspace; reused and cancelled links are refused; download, then delete; the deleted account can't sign in; the audit log shows the link events.
- [ ] Legal review of the privacy page and [privacy.md](privacy.md) before a wider launch. They describe what the code does, and aren't legal advice.
- [ ] Set `PRIVACY_CONTACT_EMAIL`, and decide retention limits for the data that has none yet (see [Kept with no time limit](#kept-with-no-time-limit)).
- [x] Run the app itself on PostgreSQL at least once before hosting. Done 2026-12-29 on a throwaway PostgreSQL 17 database: set-up, saving, searching and the main pages. CI runs the tests on SQLite and PostgreSQL 17, and they pass on both. Do it again on the hosting provider's own database.

## Features

### The original seven

| Feature | Asked for | Built | Missing | Tests |
|---|---|---|---|---|
| Domain check | Check a domain's email and website security | Yes. Basic check for any domain: SPF, DMARC, DKIM, HTTPS, redirect, certificate expiry, security headers, DNSSEC (information only). Full check for domains verified by DNS: a fixed list of exposed paths such as `/.env`, `/.git/HEAD` and `/wp-admin`. A domain score and a history of results | Never run against a real domain; every test uses a fake network | Yes, 126 |
| Offboarding checklist | A checklist for when someone leaves | Partly. Owners can deactivate, remove or reset a person, which signs them out at once. The business checklist asks whether "a documented offboarding step" exists | A guided checklist when someone leaves: accounts to revoke, devices to recover, shared passwords to change, their phones and computers to reassign | For deactivating and removing only |
| Two-step sign-in and passkeys | A code or passkey as well as the password | Two-step sign-in: **done** (PR #42), tested by hand on an iPhone with Apple Passwords 2026-12-29, including setting up on the phone itself, coming back after a reload, copying over plain http, Download and Print. Passkeys: not built. Two-step uses an authenticator app (TOTP) and 10 one-time recovery codes; optional, with a bell reminder. Asked for on sign-in, password change, deleting, leaving, turning it off and new codes. Owners can turn it off for a member; `manage disable-two-step` for the server's runner. A bell alert when the password is right but the code isn't | **Passkeys: still to do.** **The secret is stored encrypted.** The halfway ticket and code limits are in memory (one process) | Yes, 35 (mutation-checked), plus 5 frontend tests for copying |
| Tamper-evident audit log | An audit log that shows if it's been changed | No. The audit log is a plain table. The app can only read it and export it to CSV, with no route to edit or delete entries, but anyone with the database file could change it unnoticed | Hash-chaining or signing entries, and a check that the chain is intact | 8 tests for logging; none for tamper evidence |
| Leaked-password check | Refuse passwords known from data breaches | Yes. Every place a password is set checks Have I Been Pwned's range API (only a 5-character hash prefix is sent). An outage lets the password through with a logged warning. After sign-in, a banner asks people with a leaked existing password to change it | The banner's answer is in memory (one process only). Tried by hand against the real service 2026-12-28 | Yes, 32 (mutation-checked) |
| Incident guide | What to do when something goes wrong | No. The business checklist asks whether incident contacts and a plan exist | A step-by-step guide (e.g. a lost laptop, a hacked email account, a phishing click) | None |
| Policy templates | Ready-made security policies | No | Templates (e.g. acceptable use, passwords, devices, offboarding) to fill in and download | None |

### Beta steps so far

| Feature | Asked for | Built | Missing | Tests |
|---|---|---|---|---|
| Workspace invites | Owners invite people into their workspace | Yes. One-time links, 7 days, cancellable, stored as hashes; work in any `SIGNUP_MODE` | Nothing known | Yes, 11 (plus isolation tests) |
| Sign-in history | See recent sign-ins and spot strangers | Yes. Every attempt with IP, browser, system and device type; a "new device" note; kept 90 days. Recent sign-ins on the Account page | Location needs a GeoLite2 file, which isn't installed. An iPad in desktop mode shows as a Mac | Yes, 30 |
| Admin role | A server admin, separate from owners | Yes. Granted only on the command line; sees totals only | Nothing known | Yes, 7 |
| Invite-only sign-up | Only people with a link can create an account | Yes. `SIGNUP_MODE` closed/invite/open (missing means closed); admin sign-up links, 14 days, one use, cancellable. Tested by hand 2026-12-28 | Nothing known | Yes, 28 |
| Feedback | A Feedback button and an admin page | Yes. Plain text, 2,000 characters, 10 an hour; mark read or resolved, delete | Nothing known | Yes, 28 |
| Usage numbers | Counts of what's used, in our own database | Yes. Event, workspace and time only; the admin sees totals and an 8-week trend | Phone checks count twice on the development site (see bugs) | Yes, 18 |
| Privacy page | A plain-English public page matching the code | Yes, at `/privacy`, with numbers read from the server's settings | The contact email (`PRIVACY_CONTACT_EMAIL`) and legal review | Yes, 2 |
| Deleting and leaving | Owners delete the workspace; members leave | Yes. Shows what will go, a JSON download, the name and password to confirm; everyone signed out; only a minimal record kept. Command line for the server's runner. Tested by hand 2026-12-28 | Two-step code on confirm (no two-step sign-in yet); a notice period for other members (see follow-ups) | Yes, 20 (mutation-checked) |
| Encryption of sensitive data (step 7) | Sign-in secrets and check results encrypted in the database | Yes, once `apply-migrations` has been run. Two-step secrets, computer reports, phone answers (and their audit log copies) and domain results are encrypted; new databases are from their first start. The site refuses to start if the data isn't encrypted or its key isn't here. Commands to save, check, change, lose and find the key, to undo encryption, and to rehearse switching it on (`rehearse-encryption`). Backups from before are encrypted as they're restored, and marked on the Account page | Clearing out the old readable backups and copies, then setting up two-step again (both below). A command to make a shared server's key, before deploying | Yes: the whole backend suite runs on encrypted databases, on SQLite and PostgreSQL, and again after a change of key. One test goes from the rehearsal to a lost key and back |

## Known bugs and follow-ups

| Problem | Where | Since |
|---|---|---|
| Opening a phone check is counted twice on the development site only, because React runs effects twice there in development. Confirmed 2026-12-28: the built test copy recorded one `phone_check_started` for one check. Nothing to fix | `Phones.tsx` | Known |
| ~~No way to recover a forgotten password except asking the owner, or the server's runner using the command line~~ "Forgot your password?" emails a code | Sign-in screen | Done |
| The weekly email summary has never been sent for real: no email provider is set up | Email | Known |
| The phone how-to steps were written from memory; check them on a real iPhone and Android | Phones | Known |
| Backend tests take about 6.5 minutes in CI, mostly waiting for the process to exit | CI | Seen 2026-12-27 |
| "Can't reach the server" shows developer wording to everyone ("Unable to reach the API. Check that the backend is running."). Wanted for users: "Couldn't reach Security Hub. Check your connection and try again."; keep the developer wording only in development | `apiErrorMessage` in `api.ts` | Found 2026-12-29. **Fixed** in PR #44. |
| Two tests fail when run in the evening here, when the local date and the UTC date differ: `test_checks_older_than_180_days_stop_counting` and `test_open_risks_not_updated_in_over_90_days`. They mix the local date with UTC times. They pass in CI (UTC) and under `TZ=UTC` | `tests/test_mobile_devices.py`, `tests/test_reminders.py` | Found 2026-12-29. **Fixed** in PR #44. It was a real bug in the app, not only the tests |
| Retest two-step setup with Google Authenticator, with the Mac plugged in. The one failure seen was the Mac sleeping on low battery, not the app | Two-step sign-in | Found 2026-12-29 |
| When a page's data couldn't be loaded, zeros and empty lists showed under the error, as if the data were gone. The worst: Account could say two-step sign-in was "Off" when it was on. **Fixed**: only the error and a **Try again** button show, on every page that loads data. If the data had loaded before and a refresh fails, it stays, marked as from the last time it loaded. The wording and checklist also wait until it's known whether the workspace is personal or business. 42 tests in a real browser | Every page | Found and fixed 2026-12-29 |
| `%` and `_` in the asset and audit log searches meant "anything", so searching for either found everything, and `web_1` also found `web-1`. **Fixed**: searches look for exactly what was typed, on SQLite and PostgreSQL. Capitals still don't matter, including É and é | `contains` in `database.py` | Found and fixed 2026-12-29 |
| Two people creating an account with the same email at the same instant: only one account was made, but the other person got a server error. **Fixed**: they get the usual "An account with that email already exists. Sign in instead.", and their sign-up link or invite isn't used up. The same for invites and for adding a person | `add_account` in `auth.py` | Found and fixed 2026-12-29 |
| Starting the site applied a pending migration by itself on SQLite, after a backup but without asking. **Fixed**: it refuses and says to run `apply-migrations`. The developer start and the `manage` commands now refuse a database that's older or newer than the code too | `version_problem` in `backup.py` | Found and fixed 2026-12-30 |
| `apply-migrations` changed the real database directly, so a failure partway needed the backup. **Fixed**: it upgrades a copy, checks it, and swaps it in with one rename | `backend/app/swap.py` | Improved 2026-12-30 |
| The `assets` table had leftover defaults on `criticality` ('medium') and `status` ('active') in databases from before Alembic. **Fixed** by migration `c41f7a9e2d63`; run `apply-migrations` once on such a database | `assets` table | Found and fixed 2026-12-29 |

## Fix before deploy

Found 2026-12-29. Recorded, not started.

### Local dates compared with UTC dates

A hosted server runs in UTC, so in the evening in the Americas its date is already tomorrow. On a Mac at home the server and the person share a time zone, so most of these don't show. Line numbers are as of PR #44.

| Where | What a user would see |
|---|---|
| `backend/app/score.py:221` (used at line 271) | **A task due today counts as overdue in the score from the evening**, so the score drops 5 points per task a few hours early. The Remediation page still says it's due today |
| `backend/app/reminders.py:527` | Nothing yet: the bell always snoozes for 7 days. But snoozing until tomorrow would be refused in the evening ("Snooze for between 1 and 90 days"), because tomorrow is already the server's today. Fix it before offering shorter snoozes |
| `backend/app/reminders.py:293` | The "Your month in security is ready" reminder starts the month at midnight UTC. Someone whose only activity was on the last evening of the month doesn't get it |
| `backend/app/reminders.py:456` | Nothing: it allows 2 days either way. Listed so it isn't "found" again |
| `frontend/src/services/api.ts:1406`, `backend/app/audit_api.py:167` | A file downloaded in the evening has tomorrow's date in its name |

### The Asset Inventory page stops at 50 assets

The page loads only the first 50 assets, so with more, the rest don't show, can't be found with the page's search, and "Total Assets" says 50. Reports and the score use all of them. Wanted: load every asset (`getAssets()` in `frontend/src/App.tsx`; `getAllAssets()` already exists). Found by reading the code, not yet seen on screen.

### Invite and sign-up links look broken when the server can't be reached

If the link can't be checked because the connection failed, the screen says "This invite link doesn't work" (or "This sign-up link doesn't work") above the real reason, with no Try again button. The link is fine. Wanted: the reason only, and Try again (`frontend/src/components/auth/AuthScreens.tsx`).

### Found while planning email and password reset

Found 2026-12-30 by reading the code. "This step" is email and "Forgot your password?" (step 6 below).

| Problem | Where | Fixed by |
|---|---|---|
| An address such as `x,victim@example.com` was accepted for an account, and email for it would also have been addressed to `victim@example.com` | `EMAIL_PATTERN` in `security.py` | **Fixed** in this step: only one plain address is accepted, and the sender checks again |
| `EMAIL_MODE=log` wrote whole emails to the server's log, so codes would have ended up there | `email_sender.py` | **Fixed** in this step: they're caught in a private folder instead |
| The mail password was in the text form of the mail settings, so a traceback or error report could have shown it. Nothing printed it | `Settings` in `email_sender.py` | **Fixed** in this step |
| A sign-in that's waiting for its two-step code goes on working for up to 5 minutes after the password was changed. It still needs the code | `finish_two_step` in `auth.py` | Done, in this step |
| **Change password** has no limit on wrong guesses of the current password, so a stolen session could keep guessing | `change_password` in `auth.py` | Done, in this step |
| An owner without two-step sign-in can turn it off for someone else, so getting into that owner's email could lead to other accounts | `disable_for_member` in `two_step_api.py` | Done, in this step: they must turn on their own first |
| Anyone can keep a person from signing in, by typing 5 wrong passwords for their email every 15 minutes | `login_limiter` in `security.py` | **Not yet.** In this step, a password reset clears it once |
| Limits count every IPv6 address separately, and one person can have billions of them. They should count each /64 as one | `_client_id` in `auth.py`, and its copies | **Fixed:** every limit counts a /64 as one place |
| Rate limits never forget an email or address they've seen, so a flood of made-up ones slowly uses up memory until a restart | `LoginLimiter` in `security.py` | **Fixed:** what has run out is forgotten, at least every 15 minutes while there are failed tries |
| Creating an account says when an email is already taken | `refuse_if_taken` in `auth.py` | **Partly:** it no longer says so, and there are only a few tries. Being refused is still a hint. Before open sign-up, a code must go to the address first: [the plan](plans/sign-up-with-a-code.md) |
| `manage reset-password` also reactivates a deactivated account. Its help says so, but it doesn't when it runs | `reset_password` in `manage.py` | **Fixed:** it says so before it asks for the password, and afterwards |

### Clear out the old database copies and backups

After encryption is switched on, the old database copies in `backend/` and the backups made before it still hold unencrypted data. Clear them out then, but **ask Josh first**.

### Set up two-step again after the clean-up

Set up two-step again after the old backups are cleaned up (decision 8). Backups from before encryption hold today's two-step secret, and a new one makes it useless for signing in.

### Is the GitHub repo meant to stay public?

Decide whether the GitHub repo stays public. It's public now, and status.md lists known security gaps. If it goes private, check GitHub Actions minutes against the plan's limit.

## Agreed order before friends and family

> **Deploy blocker:** a shared server needs its own data key, and the command that makes one isn't built yet (see [deploy.md](deploy.md)).

Decided 2026-12-28. Each step is planned and agreed before it starts.

1. ~~Quick-fix batch: failed sign-ins don't keep the typed email, the Overview phone width, the hosted backups message, adding a phone without starting its check, readable downloads~~ Done (PR #39)
2. ~~Leaked-password check~~ Done (PR #41), tested by hand against the real service
3. ~~Two-step sign-in with recovery codes (also asked for on delete, leave and password change)~~ Done (PR #42), tested by hand on an iPhone
   - ~~Before step 4: safe migration commands, evening date bugs, friendlier connection message~~ Done (PR #44), tested by hand
4. ~~PostgreSQL: run the app and the tests on it in CI, and make SQLite and PostgreSQL behave the same~~ Done (PRs #45 to #51)
5. ~~Step 7: encrypt sensitive data~~ Built: the key (PR #52), encrypting and reading, changing a key and recovering from a lost one, and switching it on. After it's applied: [clear out the old copies](#clear-out-the-old-database-copies-and-backups), then [set up two-step again](#set-up-two-step-again-after-the-clean-up)
6. Email sending, and "Forgot your password?" with an emailed code: being built. Left: setting up the email provider
7. Time limits for the data in [Kept with no time limit](#kept-with-no-time-limit)
8. A short "Welcome to Security Hub!" walkthrough on first sign-in: secure your account, add your devices, see your first score
9. Everything in [Fix before deploy](#fix-before-deploy), then deploy, following [deploy.md](deploy.md)

Later: passkeys, a tamper-evident audit log, an offboarding checklist, an incident guide, policy templates, and the notice period below.

### To build later (recorded, not started)

- **A notice period before deleting a shared workspace.** When an owner deletes a workspace with other members: tell the members (in the app, and by email once email works), give them a few days (e.g. 7) to download their own data, and let the owner cancel during that time. Then delete as now. Needs a scheduled deletion (a small migration) and a notice.
- **Time limits** for the data in the next section.

## Kept with no time limit

Everything below stays until the workspace (or the person) is deleted. Suggested defaults, not yet decided:

| Data | Today | Suggested |
|---|---|---|
| Audit log entries | Forever. Sign-in entries lose their IP and browser after 90 days; other entries keep them | 1 year, with IP and browser cleared from **all** entries after 90 days |
| Domain check results | Every result, until the domain is removed | The newest 20 per domain (like phone checks) |
| Score history | Forever | 2 years (Wrapped and the score chart use months, not years) |
| Usage numbers | Forever | 13 months (enough for a year-on-year comparison) |
| Used, expired and cancelled invites, sign-up links and pairing codes | Forever | 30 days after they stop working (pairing codes: 1 day) |
| Expired sessions | Removed only if someone tries to use them | Removed by the hourly job |
| Feedback | Until the admin deletes it | 1 year after it's marked resolved |
| Deleted-workspace records | Forever, on purpose (no names or details) | Keep |

What already has a limit: sign-in records (90 days), failed sign-ins with an email that has no account (30 days, and what was typed is never kept), sessions (14 days), computer reports (newest 90 per computer), phone checks (newest 20 per phone), and built-in backups (7 daily, up to 20 manual, 5 before upgrades, 5 before restores).
