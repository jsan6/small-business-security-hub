# Status

What's built, what isn't, and what to finish before launch. Checked against the code (not notes) on 2026-12-28, at main `5c94f2e`. Tick items off as they're done.

## Pending before launch

- [x] Manual test of sign-up links locally with `SIGNUP_MODE=invite`. Done on a throwaway test copy on 2026-12-28. All six steps passed: a new link makes a separate workspace; reused and cancelled links are refused; download, then delete; the deleted account can't sign in; the audit log shows the link events.
- [ ] Legal review of the privacy page and [privacy.md](privacy.md) before a wider launch. They describe what the code does, and aren't legal advice.
- [ ] Set `PRIVACY_CONTACT_EMAIL`, and decide retention limits for the data that has none yet (see [Kept with no time limit](#kept-with-no-time-limit)).
- [ ] Run the app on PostgreSQL at least once before hosting. Every test uses SQLite, and the PostgreSQL driver isn't in `requirements.txt` (see [deploy.md](deploy.md)).

## Features

### The original seven

| Feature | Asked for | Built | Missing | Tests |
|---|---|---|---|---|
| Domain check | Check a domain's email and website security | Yes. Basic check for any domain: SPF, DMARC, DKIM, HTTPS, redirect, certificate expiry, security headers, DNSSEC (information only). Full check for domains verified by DNS: a fixed list of exposed paths such as `/.env`, `/.git/HEAD` and `/wp-admin`. A domain score and a history of results | Never run against a real domain; every test uses a fake network | Yes, 126 |
| Offboarding checklist | A checklist for when someone leaves | Partly. Owners can deactivate, remove or reset a person, which signs them out at once. The business checklist asks whether "a documented offboarding step" exists | A guided checklist when someone leaves: accounts to revoke, devices to recover, shared passwords to change, their phones and computers to reassign | For deactivating and removing only |
| Two-step sign-in and passkeys | A code or passkey as well as the password | No. Sign-in is a password only. Deleting a workspace, leaving, and changing a password ask for the password only (`deletion.py` marks where a code should go) | All of it: authenticator codes, recovery codes, passkeys, and asking for them on sensitive actions | None |
| Tamper-evident audit log | An audit log that shows if it's been changed | No. The audit log is a plain table. The app can only read it and export it to CSV, with no route to edit or delete entries, but anyone with the database file could change it unnoticed | Hash-chaining or signing entries, and a check that the chain is intact | 8 tests for logging; none for tamper evidence |
| Leaked-password check | Refuse passwords known from data breaches | No. Passwords need 12 to 256 characters and can't be only spaces or your email address | A check against known-breached passwords (e.g. Have I Been Pwned's anonymous range lookup, which would be an outside service and needs a line on the privacy page) | For length rules only |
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
| Privacy page | A plain-English public page matching the code | Yes, at `/privacy`, with numbers read from the server's settings | The contact email (`PRIVACY_CONTACT_EMAIL`), legal review, and a line about failed sign-ins with unknown emails (see bugs) | Yes, 2 |
| Deleting and leaving | Owners delete the workspace; members leave | Yes. Shows what will go, a JSON download, the name and password to confirm; everyone signed out; only a minimal record kept. Command line for the server's runner. Tested by hand 2026-12-28 | Two-step code on confirm (no two-step sign-in yet); a notice period for other members (see follow-ups) | Yes, 20 (mutation-checked) |
| Encryption of device data (step 7) | Device data encrypted in the database | No, not started | All of it | None |

## Known bugs and follow-ups

| Problem | Where | Since |
|---|---|---|
| The Overview is 147px wider than a 390px phone screen, so it scrolls sideways. A table with a "Status" column overflows | Overview | Re-checked 2026-12-28 |
| On a hosted server, the Account page asks for `/backups` and gets 404 (in-app backups are off when hosted) | `Account.tsx` shows Backups to every owner | Re-checked 2026-12-28 |
| Opening a phone check is counted twice on the development site, because React runs effects twice there. The built app counts once | `Phones.tsx` | Known |
| Adding a phone or tablet starts its self-check straight away. It should just add it, with the check as its own button where "Check again" is | `Phones.tsx` | Found 2026-12-28 |
| "Download my data" is one long line, hard to read | `deletion.py` | Found 2026-12-28 |
| No way to recover a forgotten password except asking the owner, or the server's runner using the command line. Wanted: a "Forgot your password?" page that emails a one-time code. Needs email set up first | Sign-in screen | Found 2026-12-28 |
| A failed sign-in with an email that has no account keeps the typed email in the audit log forever (in no workspace, shown to no one). Its IP and browser are cleared after 90 days. The privacy page doesn't mention it | `auth.py` | Found 2026-12-28 |
| The weekly email summary has never been sent for real: no email provider is set up | Email | Known |
| The phone how-to steps were written from memory; check them on a real iPhone and Android | Phones | Known |
| Backend tests take about 6.5 minutes in CI, mostly waiting for the process to exit | CI | Seen 2026-12-27 |

## Agreed order before friends and family

Decided 2026-12-28. Each step is planned and agreed before it starts.

1. Quick-fix batch: failed sign-ins don't keep the typed email, the Overview phone width, the hosted backups message, adding a phone without starting its check, readable downloads
2. Leaked-password check
3. Two-step sign-in with recovery codes (also asked for on delete, leave and password change)
4. PostgreSQL: run the app and the tests on it in CI
5. Step 7: encrypt device data
6. Email sending, and "Forgot your password?" with an emailed code
7. Time limits for the data in [Kept with no time limit](#kept-with-no-time-limit)
8. A short "Welcome to Security Hub!" walkthrough on first sign-in: secure your account, add your devices, see your first score
9. Deploy, following [deploy.md](deploy.md)

Later: passkeys, a tamper-evident audit log, an offboarding checklist, an incident guide, policy templates, and the notice period below.

### To build later (recorded, not started)

- **A notice period before deleting a shared workspace.** When an owner deletes a workspace with other members: tell the members (in the app, and by email once email works), give them a few days (e.g. 7) to download their own data, and let the owner cancel during that time. Then delete as now. Needs a scheduled deletion (a small migration) and a notice.
- **Time limits** for the data in the next section.

## Kept with no time limit

Everything below stays until the workspace (or the person) is deleted. Suggested defaults, not yet decided:

| Data | Today | Suggested |
|---|---|---|
| Audit log entries | Forever. Sign-in entries lose their IP and browser after 90 days; other entries keep them | 1 year, with IP and browser cleared from **all** entries after 90 days |
| Failed sign-ins with an unknown email (audit) | Forever, with the typed email | 30 days |
| Domain check results | Every result, until the domain is removed | The newest 20 per domain (like phone checks) |
| Score history | Forever | 2 years (Wrapped and the score chart use months, not years) |
| Usage numbers | Forever | 13 months (enough for a year-on-year comparison) |
| Used, expired and cancelled invites, sign-up links and pairing codes | Forever | 30 days after they stop working (pairing codes: 1 day) |
| Expired sessions | Removed only if someone tries to use them | Removed by the hourly job |
| Feedback | Until the admin deletes it | 1 year after it's marked resolved |
| Deleted-workspace records | Forever, on purpose (no names or details) | Keep |

What already has a limit: sign-in records (90 days), sessions (14 days), computer reports (newest 90 per computer), phone checks (newest 20 per phone), and built-in backups (7 daily, up to 20 manual, 5 before upgrades, 5 before restores).
