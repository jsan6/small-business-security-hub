# Status

What's built, what isn't, and what to finish before launch. Checked against the code (not notes) on 2026-12-28, at main `5c94f2e`, and updated on 2027-01-01 with PRs #70 to #175. Tick items off as they're done.

## What changed from 2026-12-31 to 2027-01-01 (PRs #101 to #175)

| Part | What | PRs |
|---|---|---|
| Sign-in and copies of your data | Tries are counted first, backups and exports ask for the password, exact versions of every package | #102 to #104, #127, #128 |
| **Network** | Scanning your own Wi-Fi from a Mac, who knows which device, next steps, open doors, known weaknesses, a map, and help with what you don't recognize | #106 to #125, #129 to #134, #156, #159 |
| **Online accounts** | The list, its part of the score, phone company locks, breach alerts (switched off) | #136 to #138, #140, #141 |
| **Guides** | Credit freeze, harder to find, emergency kit, calendar, someone leaving, answers for a client | #144 to #147, #149, #151 |
| People | A helper from outside, and a page that says who sees what | #142, #162 |
| Devices | Setting up something new safely, known weaknesses in apps, folded when all is well, one place to find them | #135, #148, #153, #161 |
| Messages and certificates | Paste a message to check it, and a warning before a certificate runs out | #143, #150 |
| **One thing at a time** | One next step on the Overview, groups in the menu, what the score means, the first five minutes in half the presses | #158, #160, #163, #169 |
| Words and speed | Households read their own page names everywhere. Every page answers in under 300 ms with ten times the data | #152, #154, #172 |
| Security review | [Threat model](threat-model.md), and what it found fixed. An address has to be confirmed before it's used | #166, #168 |
| Easier to use | Bigger buttons on phones, and the keyboard never loses its place | #170 |
| Backup drill | A damaged, empty or missing database can be restored, and a power cut is survived | #171 |
| A second walk through everything | Who really did it in the audit log, household words on the checklist, each number once | #174, #175 |
| Help | A help page for everything in the menu, and the [launch plan](launch-plan.md) | #173 |

These bring 15 migrations. Apply them with `test-migration`, then `apply-migrations` ([guide](GUIDE.md)).

## What changed on 2026-12-30 (PRs #70 to #99)

| Part | What | PRs |
|---|---|---|
| Honest answers | Nothing is chosen in advance on the checklist. Empty pages say "start here" instead of "nothing urgent" | #70 |
| Phones and small screens | Lists fit a phone | #71 |
| Right dates, right lists | The person's own date everywhere. More than 50 devices. Links that say what's really wrong | #72, #73 |
| Corrections | Edit a risk, change names, and ways out of dead ends | #75, #76 |
| "Was this you?" | The bell asks about a sign-in from a new device, and the new device can't answer | #77 |
| Help on each item | "Show me how", with official links | #78 |
| Household words, one list | "Things you own", "To do", "Checklist" | #79 |
| **I think I got hacked** | A public page, the same inside the app, saved progress (**migration `a4d9e6b17c35`**), who is told, a scam check and a sheet to print | #80 to #83, #85 |
| Smaller ideas | A calmer start, "copied somewhere else?", ask someone, what changed since the last report, a 10-minute check-up, adding from a spreadsheet, two shortcuts | #84, #86 to #89, #98, #99 |
| Security review of our own site | Limits on what strangers can send, safer errors, more headers | #90 |
| Accessibility and speed | Keyboard, screen reader names, contrast. Pages load one by one | #91, #92 |
| Tests | 70 more for paths that had none, and one that failed now and then is fixed | #93, #94 |
| Mac checker 0.3.0 | Automatic login, guest account, sharing, Find My Mac, XProtect | #95 |
| Before deploying | The command that makes a shared server's key | #74 |
| Plans and README | iPhone app, first deploy, time limits, welcome walkthrough | #96, #97 |

## Pending before launch

- [x] Manual test of sign-up links locally with `SIGNUP_MODE=invite`. Done on a throwaway test copy on 2026-12-28. All six steps passed: a new link makes a separate workspace; reused and cancelled links are refused; download, then delete; the deleted account can't sign in; the audit log shows the link events.
- [ ] Legal review of the privacy page and [privacy.md](privacy.md) before a wider launch. They describe what the code does, and aren't legal advice.
- [ ] Set `PRIVACY_CONTACT_EMAIL`, and decide retention limits for the data that has none yet ([the plan](plans/retention.md) has a table of decisions).
- [x] Run the app itself on PostgreSQL at least once before hosting. Done 2026-12-29 on a throwaway PostgreSQL 17 database: set-up, saving, searching and the main pages. CI runs the tests on SQLite and PostgreSQL 17, and they pass on both. Do it again on the hosting provider's own database.

## Features

### The original seven

| Feature | Asked for | Built | Missing | Tests |
|---|---|---|---|---|
| Domain check | Check a domain's email and website security | Yes. Basic check for any domain: SPF, DMARC, DKIM, HTTPS, redirect, certificate expiry, security headers, DNSSEC (information only). Full check for domains verified by DNS: a fixed list of exposed paths such as `/.env`, `/.git/HEAD` and `/wp-admin`. A domain score and a history of results | Never run against a real domain; every test uses a fake network | Yes, 126 |
| Offboarding checklist | A checklist for when someone leaves | Yes, as **Someone is leaving** under Guides (PR #149): what to take back from them, and deactivating their account | Nothing known | Yes |
| Two-step sign-in and passkeys | A code or passkey as well as the password | Two-step sign-in: **done** (PR #42), tested by hand on an iPhone with Apple Passwords 2026-12-29, including setting up on the phone itself, coming back after a reload, copying over plain http, Download and Print. Passkeys: not built. Two-step uses an authenticator app (TOTP) and 10 one-time recovery codes; optional, with a bell reminder. Asked for on sign-in, password change, deleting, leaving, turning it off and new codes. Owners can turn it off for a member; `manage disable-two-step` for the server's runner. A bell alert when the password is right but the code isn't | **Passkeys: still to do.** **The secret is stored encrypted.** The halfway ticket and code limits are in memory (one process) | Yes, 35 (mutation-checked), plus 5 frontend tests for copying |
| Tamper-evident audit log | An audit log that shows if it's been changed | No. The audit log is a plain table. The app can only read it and export it to CSV, with no route to edit or delete entries, but anyone with the database file could change it unnoticed | Hash-chaining or signing entries, and a check that the chain is intact | 8 tests for logging; none for tamper evidence |
| Leaked-password check | Refuse passwords known from data breaches | Yes. Every place a password is set checks Have I Been Pwned's range API (only a 5-character hash prefix is sent). An outage lets the password through with a logged warning. After sign-in, a banner asks people with a leaked existing password to change it | The banner's answer is in memory (one process only). Tried by hand against the real service 2026-12-28 | Yes, 32 (mutation-checked) |
| Incident guide | What to do when something goes wrong | Yes, as **I think I got hacked** (PRs #80 to #83, #85): eight kinds of trouble, one step at a time, most urgent first, with official links. Works without signing in | Links for countries other than the US. Someone who isn't good with computers trying it | Yes, on the server and in a real browser |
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
| Deleting and leaving | Owners delete the workspace; members leave | Yes. Shows what will go, a JSON download, the name and password to confirm; everyone signed out; only a minimal record kept. Command line for the server's runner. Tested by hand 2026-12-28 | A notice period for other members (see follow-ups) | Yes, 20 (mutation-checked) |
| Encryption of sensitive data (step 7) | Sign-in secrets and check results encrypted in the database | Yes, once `apply-migrations` has been run. Two-step secrets, computer reports, phone answers (and their audit log copies) and domain results are encrypted; new databases are from their first start. The site refuses to start if the data isn't encrypted or its key isn't here. Commands to save, check, change, lose and find the key, to undo encryption, and to rehearse switching it on (`rehearse-encryption`). Backups from before are encrypted as they're restored, and marked on the Account page | Clearing out the old readable backups and copies, then setting up two-step again (both below) | Yes: the whole backend suite runs on encrypted databases, on SQLite and PostgreSQL, and again after a change of key. One test goes from the rehearsal to a lost key and back |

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
| Nobody who uses a screen reader every day has tried the site. The tests check names, contrast, sizes and the keyboard | Every page | Known |
| The iPhone and Android steps, and the "Show me how" ones, say when they were last checked. Someone has to check them again about every 6 months | `howTo.ts`, `badDay.ts` | Known |

## Fix before deploy

The order is in [the first deploy plan](plans/first-deploy.md), and what has to be true before strangers can sign up is in [the launch plan](launch-plan.md).

**Still to do:**

- [ ] **The visitor's real address.** Some hosts send it in a header the app doesn't read, and then everyone shares one limit on wrong passwords
- [ ] **A recipe for building the server.** The exact versions of the Python packages are fixed (PR #104)
- [x] **Many wrong passwords at the same instant.** They're counted after they're checked, so a burst gets more tries than the limit. Fixed in PR #102, merged on 2026-12-31
- [ ] **On a new server, whoever comes first can make the first account.** For now: make yours straight away, and check that it's the only one
- [ ] **Someone can be kept out** by 5 wrong passwords typed for their email. Kept as it is for now (Josh, 2026-12-31). Look at it again before deploying
- [ ] **Creating an account says when an email is taken.** It no longer says so in words (PR #128), but being refused is still a hint. [The plan](plans/sign-up-with-a-code.md) closes it

Found 2026-12-29 and fixed 2026-12-30: the next three.

### ~~Local dates compared with UTC dates~~ Fixed (PR #72)

A hosted server runs in UTC, so in the evening in the Americas its date is already tomorrow. On a Mac at home the server and the person share a time zone, so most of these don't show. Line numbers are as of PR #44.

| Where | What a user would see |
|---|---|
| `backend/app/score.py:221` (used at line 271) | **A task due today counts as overdue in the score from the evening**, so the score drops 5 points per task a few hours early. The Remediation page still says it's due today |
| `backend/app/reminders.py:527` | Nothing yet: the bell always snoozes for 7 days. But snoozing until tomorrow would be refused in the evening ("Snooze for between 1 and 90 days"), because tomorrow is already the server's today. Fix it before offering shorter snoozes |
| `backend/app/reminders.py:293` | The "Your month in security is ready" reminder starts the month at midnight UTC. Someone whose only activity was on the last evening of the month doesn't get it |
| `backend/app/reminders.py:456` | Nothing: it allows 2 days either way. Listed so it isn't "found" again |
| `frontend/src/services/api.ts:1406`, `backend/app/audit_api.py:167` | A file downloaded in the evening has tomorrow's date in its name |

### ~~The Asset Inventory page stops at 50 assets~~ Fixed (PR #73)

The page loads only the first 50 assets, so with more, the rest don't show, can't be found with the page's search, and "Total Assets" says 50. Reports and the score use all of them. Wanted: load every asset (`getAssets()` in `frontend/src/App.tsx`; `getAllAssets()` already exists). Found by reading the code, not yet seen on screen.

### ~~Invite and sign-up links look broken when the server can't be reached~~ Fixed (PR #73)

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
| An owner without two-step sign-in can turn it off for someone else, so getting into that owner's email could lead to other accounts | `disable_for_member` in `two_step_api.py` | Done: they must have used their own for 3 days first |
| Anyone can keep a person from signing in, by typing 5 wrong passwords for their email every 15 minutes | `login_limiter` in `security.py` | **Not yet.** In this step, a password reset clears it once |
| Limits count every IPv6 address separately, and one person can have billions of them. They should count each /64 as one | `_client_id` in `auth.py`, and its copies | **Fixed:** every limit counts a /64 as one place |
| Rate limits never forget an email or address they've seen, so a flood of made-up ones slowly uses up memory until a restart | `LoginLimiter` in `security.py` | **Fixed:** what has run out is forgotten, at least every 15 minutes while there are failed tries |
| Creating an account says when an email is already taken | `refuse_if_taken` in `auth.py` | **Partly:** it no longer says so, and there are only a few tries. Being refused is still a hint. Before open sign-up, a code must go to the address first: [the plan](plans/sign-up-with-a-code.md) |
| `manage reset-password` also reactivates a deactivated account. Its help says so, but it doesn't when it runs | `reset_password` in `manage.py` | **Fixed:** it says so before it asks for the password, and afterwards |

### Clear out the old database copies and backups

After encryption is switched on, the old database copies in `backend/` and the backups made before it still hold unencrypted data. Clear them out then, but **ask Josh first**.

### Set up two-step again after the clean-up

Set up two-step again after the old backups are cleaned up (decision 8). Backups from before encryption hold today's two-step secret, and a new one makes it useless for signing in.

### ~~Is the GitHub repo meant to stay public?~~ Yes

Josh decided on 2026-12-31: it stays public. This file lists gaps that matter on a hosted server, so close them before there is one.

## Agreed order before friends and family

Decided 2026-12-28. Each step is planned and agreed before it starts.

1. ~~Quick-fix batch: failed sign-ins don't keep the typed email, the Overview phone width, the hosted backups message, adding a phone without starting its check, readable downloads~~ Done (PR #39)
2. ~~Leaked-password check~~ Done (PR #41), tested by hand against the real service
3. ~~Two-step sign-in with recovery codes (also asked for on delete, leave and password change)~~ Done (PR #42), tested by hand on an iPhone
   - ~~Before step 4: safe migration commands, evening date bugs, friendlier connection message~~ Done (PR #44), tested by hand
4. ~~PostgreSQL: run the app and the tests on it in CI, and make SQLite and PostgreSQL behave the same~~ Done (PRs #45 to #51)
5. ~~Step 7: encrypt sensitive data~~ Built: the key (PR #52), encrypting and reading, changing a key and recovering from a lost one, and switching it on. After it's applied: [clear out the old copies](#clear-out-the-old-database-copies-and-backups), then [set up two-step again](#set-up-two-step-again-after-the-clean-up)
6. ~~Email sending, and "Forgot your password?" with an emailed code~~ Built (PRs #63 to #66), tested by hand. Left: a domain and the email provider, with the first deploy
7. Time limits for the data in [Kept with no time limit](#kept-with-no-time-limit): [planned](plans/retention.md), waiting for decisions
8. ~~A short welcome on first sign-in~~ Done another way: one next step on the Overview, and a shorter start (PRs #158 and #169)
9. Everything in [Fix before deploy](#fix-before-deploy), then deploy, following [the plan](plans/first-deploy.md) and [deploy.md](deploy.md)
10. The [iPhone app](plans/iphone-app.md), the next platform after the Mac

Later: passkeys, a tamper-evident audit log, policy templates, and the notice period below.

### To build later (recorded, not started)

**Agreed by Josh on 2026-12-31. The first three are hand tested and merged:**

- Count a password or code try before checking it, so a burst can't get past the limit (PR #102)
- Ask for the password, and the two-step code if it's on, before downloading or restoring a backup (PR #103)
- Lock files with the exact version of every Python package (PR #104)
- Undo after deleting a device, a risk or a task: kept for 30 days, with a "Delete now" button. Not started: it waits for #82

**Found in Josh's hand tests on 2026-12-31, both fixed in PR #101, merged the same day:**

- After creating an account or changing page, the new page can open partway down. It should always start at the top, with a test
- On the form for a new account, the box about a forgotten password shows a command. Make it a link, "What if I forget this password?"

**Tests that leave something running:** make sure every test that starts a server or a browser always stops it, even when the test fails, without changing what any test checks. Seen on 2026-12-30: a site from `test_the_site_ends_with_the_program_that_started_it` and two test Chromes. The site came from a check that broke the rehearsal on purpose, not from the app or the normal test: with the code as it is, it ended by itself 20 times out of 20. The real site must never get that check, or closing Terminal would stop it.

**Later:** a "view only" role, a list of who has access to shared accounts, and linking the records in the two device lists.

- **A notice period before deleting a shared workspace.** When an owner deletes a workspace with other members: tell the members (in the app, and by email once email works), give them a few days (e.g. 7) to download their own data, and let the owner cancel during that time. Then delete as now. Needs a scheduled deletion (a small migration) and a notice.
- **Time limits** for the data in the next section.
- **From the security review (PR #90), not started:** a "view only" role, because any member can delete shared records; end a sign-in that hasn't been used for a while. Each is in the PR or waits for a decision.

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
