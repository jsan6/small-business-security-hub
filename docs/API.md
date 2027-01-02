# API overview

Security Hub's HTTP API. While the app runs, the interactive docs are at `/docs` in development, or at `/api/docs` with `python start.py --api-docs`. For everything else, see the [guide](GUIDE.md).


| Method | Path | Purpose |
|---|---|---|
| GET | `/`, `/health` | Service info and health check (public) |
| GET | `/auth/status` | Whether setup is needed, and the signed-in user, if any (public) |
| POST | `/auth/signup` | Create a new workspace with this person as owner (same fields as setup, plus `signup_token`). `SIGNUP_MODE=closed` (also when missing or invalid) refuses everyone with 403; `invite` needs a valid `signup_token` (403 without one, 400 if wrong, used, expired or cancelled); `open` needs none. Limited to 5 new accounts an hour per address |
| POST | `/auth/signup-links/check` | For whoever opens a sign-up link: `{token}` → `{expires_at}`, or 400. Changes nothing. Wrong links are rate-limited (10 per address per 15 minutes) |
| POST | `/auth/setup` | Create the first account (owner) and choose `profile` (`personal` or `business`, default `business`); only works while there are no accounts |
| POST | `/auth/login`, `/auth/logout` | Sign in (sets the session cookie) or sign out |
| GET | `/auth/me` | The signed-in user, with `is_admin` (only in your own account details, never in `/users`) |
| PATCH | `/auth/me` | Change your own name: `{name}`, and nothing else. Your tasks follow it, as with `PATCH /users/{id}` |
| POST | `/auth/change-password` | Change your password; ends your other sessions. 5 wrong guesses of the current one per 15 minutes |
| GET | `/devices` | Paired devices, each with its latest report |
| POST | `/devices/pairing-codes` | A one-time pairing code, valid for 15 minutes (owners only) |
| PATCH / DELETE | `/devices/{id}` | Rename, or remove a device and its reports, which stops its token (owners only) |
| GET | `/devices/install-command?platform=&code=&server=&schedule=&network=` | The one command that installs the checker on a new device, pairs it and (optionally) schedules it (owners only). The server address and code are checked strictly, because the command is pasted into a terminal. `network=true` also lets the Mac scan for the Network page (422 on Windows) |
| GET | `/devices/{id}/update-command?server=&schedule=&network=` | The command that updates a device's checker and sends a fresh report with its existing pairing (owners only). Devices whose last report came from an older checker have `checker_update` set, and owners get a reminder |
| GET | `/checker/macos.zip`, `/checker/windows.zip` | The device checker, built from this copy's `agent/` folder (the same bytes, and so the same SHA-256, every time). No sign-in needed: it's only the checker's code |
| POST | `/devices/pair` | For the checker: trade a code and the first report for a device token. Failed attempts are rate-limited |
| GET | `/mobile-devices` | Phones and tablets, each with its latest self-check, whether a re-check is due (90 days) or it's too old to count (180 days), and whether you may change it |
| GET | `/mobile-devices/checks` | What each kind (`iphone`, `ipad`, `android`) is asked, with why it matters and how to check and fix it |
| POST | `/mobile-devices` | Add one: `{name, kind, owner_user_id?}`. Left out, it's yours; only owners may give someone else's id, or null for a shared device. At most 100 |
| PATCH / DELETE | `/mobile-devices/{id}` | Rename or remove (its owner, or a workspace owner); `owner_user_id` changes only by owners |
| POST | `/mobile-devices/{id}/checks` | Save a self-check: `{answers: {check id: "done" \| "not_yet" \| "not_sure"}, os_version?}`, exactly one answer per check for its kind. The newest 20 are kept |
| GET / POST | `/domains` | Domains, each with its latest check, score history (up to 100 checks) and this workspace's verification record; or add one (`{name}`; owners only). At most 20. Names are checked strictly: no IP addresses, ports or private names |
| DELETE | `/domains/{id}` | Remove a domain and its results (owners only) |
| POST | `/domains/{id}/verify` | Look for this workspace's `securityhub-verify=` TXT record at the domain (owners only). 422 with the expected record if it isn't there; removes verification if it was verified before. 20 attempts an hour per workspace |
| POST | `/domains/{id}/scans` | Run a check, `{kind: "basic" \| "verified"}` (owners only). Basic: 10 an hour per person, 30 per workspace. Verified: only for a domain this workspace verified (403 otherwise), once an hour per domain (429 with `Retry-After`), and only while the TXT record is still there (409, and verification is removed). 422 if the domain or a redirect leads to a private address |
| PUT | `/domains/{id}/certificate-watch` | `{on}` (owners only): look at a verified domain's certificate by itself. 403 if it isn't verified |
| GET / PATCH | `/domains/{id}/doors` | Which doors are open on its server (owners only): the last results, what should be open, and where the file with your code goes. PATCH `{should_be_open: [ports]}` |
| POST | `/domains/{id}/doors` | Check them: `{this_server_is_mine: true}`. Looks for the TXT record and the file again first, and checks only that exact address (403 if not verified, 409 if the record is gone, 422 if the server isn't shown to be yours, 429 within the hour) |
| POST | `/devices/reports` | For the checker: send a report, with `Authorization: Bearer <device token>`. Fields outside the checker's format are rejected. `apps` (a list of `{key, version}`) is optional; GET `/devices` shows them with `since` and `may` |
| GET | `/online-accounts` | The Online accounts page: your accounts, or everyone's for an owner, and the people one can belong to |
| POST | `/online-accounts` | `{kind, name}`, and optionally `sign_in` (an email address), `user_id`, `importance`, `two_step`, `recovery`, `codes_saved`, `number_lock`. Anything else, such as a password, is refused. Members add only their own |
| PATCH / DELETE | `/online-accounts/{id}` | Change any of those, or `{reviewed: true}` for "still right"; or take it off the list. Someone else's is "not found" for a member |
| GET / POST | `/breach-watch` | Breach alerts: whether they're on, and your own watched addresses; or watch one, `{address, agreed: true}`. Your own confirmed address at once, any other after its code. 409 when they're switched off, or the address can't be confirmed because email isn't set up |
| POST / DELETE | `/breach-watch/code` | `{code}`: the 8 digits emailed to that other address; or never mind |
| GET | `/questionnaire` | Owners of a business: ready answers for a client's security questions, each with `basis` (`checked`, `told` or `unknown`) and `gap`. 404 in a household |
| GET / POST | `/leaving` | Owners of a business: the leaving checklists. POST `{user_id}` or `{name}` starts one. 404 in a household |
| PATCH / DELETE | `/leaving/{id}` | Owners of a business: `{step, state: "done" \| "not_needed" \| "open"}` or `{finished}`. Finishing needs every step settled and their sign-in here off (409 otherwise) |
| GET / POST / DELETE | `/calendar` | Owners: the security calendar. POST turns it on, DELETE off |
| PATCH | `/calendar/{key}` | Owners: `{done: true}`, or `{next_on}`. Keys: `backup`, `router`, `devices`, `access` |
| GET | `/guides` | Your own progress through the guides |
| PUT / DELETE | `/guides/{guide}` | Save it, `{done: [step], remind_on?}`, or forget it. Guides: `credit_freeze`, `footprint` |
| GET / POST | `/helpers` | Owners of a home on a shared server: who helps; or make a one-time helper code, `{password, code?}`, shown once |
| POST / DELETE | `/helpers/{id}/confirm`, `/helpers/{id}` | Owners: "yes, that's them"; or end it, or take a code back |
| GET / POST | `/helping` | The homes you help; or offer to help with `{code}`. 409 until your own email address is confirmed |
| GET / DELETE | `/helping/{id}` | What a helper sees: name, score and parts, open to-dos (title, date, priority). Every look is in that home's audit log. Or stop helping |
| PATCH / DELETE | `/breach-watch/{id}` | `{seen: true}` stops the reminder; DELETE stops watching and forgets what was found |
| GET | `/network` | Everything the Network page shows (owners only, like every route below except the last three): whether someone agreed, the Macs that can scan, the latest scans, the answers (also whether the router's `admin_password`, `updates`, `wifi_security`, `wps`, `upnp` and `file_sharing` are done, which for the last three means turned off: `"yes" \| "no" \| "unknown"`; and `looking_again`: whether it scans more often because fewer were found than you said), the `score` ([how it's worked out](GUIDE.md#the-network-score)) the devices, and `changes`: what's different between the last two finished scans (`new`, `quiet` and `recognized` as device numbers; what people carry is only counted, in `quiet_carried`). Every change below returns the same page |
| POST | `/network/agree` | `{this_is_mine: true, device_id}`: say this is your network, choose the Mac, and ask for the first scan. Noted in the audit log |
| POST | `/network/scans` | Scan now: `{this_is_home?}`. At most once every 5 minutes (429 with `Retry-After`). 409 if nobody has agreed |
| PATCH / DELETE | `/network` | Change the answers about the network (`answers`: `router`, `extenders`, `guest`, `count`, `types`, all optional, plus `asked` once someone has been through the questions or skipped them) or the Mac that scans (`device_id`); or turn scanning off and delete everything it found |
| POST | `/network/devices/answers` | "Do you recognize this device?": `{ids, answer: "mine" \| "not_mine" \| "not_sure" \| null}` |
| POST | `/network/devices/assets` | `{ids}`: mark several as yours and add them to Things you own. Leaves out any with the same name as something on another page, and any we know nothing about |
| PATCH | `/network/devices/{id}` | `{name?, kind?, asset_id?, computer_id?, phone_id?, steps?}`. `steps` is `{step: true \| false}`; which steps a type of device gets is its `checklist` on the page |
| POST | `/network/devices/{id}/doors` | Check which doors are open on one device of yours: `{check_this_device: true}`, noted in the audit log. At most once an hour for each device (429 with `Retry-After`), one at a time, and 409 with the reason if it can't be checked. Each device's `doors` on the page has the progress and the last results |
| PATCH | `/network/devices/{id}/doors` | `{on_purpose: [kinds]}`: which kinds of door are open on purpose there; the others aren't |
| POST | `/network/devices/people` | "Whose is it?": `{ids, whose: {kind: "member" \| "name", id} \| null}` |
| POST | `/network/people` | A simple name to give devices to: `{name, ids?}`. At most 30, all different (409) |
| PATCH / DELETE | `/network/people/{id}` | Rename it, or take it away; its devices stay |
| POST | `/network/devices/{id}/join` | `{into}`: two entries are the same device. `into` stays |
| POST | `/network/check-in` | For the checker, with its device token: `{checker_version, state}` → `{scan: {id, this_is_home} \| null}`, with `doors: {id, hardware, last_address}` when there's a device to check and no scan, or `{stop: true}` |
| POST | `/network/scans/{id}` | For the checker: what the scan found, `{stage, devices?, problem?}`. Only for a scan this Mac was given that's still running (409). Fields outside the format are rejected |
| POST | `/network/doors/{id}` | For the checker: `{stage: "done", open: [ports], answered}` or `{stage: "problem", problem}`. Only for a check this Mac was given that's still running (409), and only doors on the list |
| GET | `/reminders?today=YYYY-MM-DD` | Reminders for the signed-in person, most urgent first, plus how many are hidden. `today` is the browser's date (within 2 days of the server's), and `utc_offset_minutes` is how far its clock is ahead of UTC |
| GET | `/next-step?today=YYYY-MM-DD` | The one most useful thing for the signed-in person to do now (`step`, or null), up to five more (`more`) and how many after those (`left`). The order is in [next-step-order.md](next-step-order.md). Put one away with `/reminders/snooze` and its `key` |
| POST | `/reminders/dismiss`, `/reminders/snooze`, `/reminders/restore`, `/reminders/restore-all` | Hide a reminder (`{key}`), hide it until a date (`{key, until, today}`, 1–90 days after the browser's `today`), or show it again. Saved per person |
| POST | `/auth/reset` | "Forgot your password?" (public): `{email}` → `{step: "code", reference, expires_at}`, and a private cookie for this browser. The same for every email, whether or not there's an account. 10 an hour per network address; 409 if this server can't send email |
| GET | `/auth/reset` | Where this browser is up to: `step` is `email`, `code` or `password` |
| POST | `/auth/reset/code` | `{code}`: 5 tries per code, 30 an hour per network address. Another browser gets 400, "Finish in the browser where you asked for the code", right or wrong |
| POST | `/auth/reset/password` | `{new_password}`, within 15 minutes of the right code. Ends every session, signs nobody in, and leaves two-step sign-in as it is |
| GET | `/auth/email` | Your own address: `{email, confirmed, delivery, waiting, changing}`. `delivery` is `sent`, `caught` (email isn't set up, so it's kept on this computer) or `unavailable`. `waiting` is the code you can still type in: `{reference, expires_at, tries_left, not_sent}`, never the code. `changing` is the same for a new address, with its `new_email` |
| POST | `/auth/email/send-code` | Email a new code to your own address; the one before it stops working. 4 an hour and 8 a day per account; 409 if it's confirmed already or email can't be sent |
| POST | `/auth/email/confirm` | `{code}`: confirm your address. 5 tries per code, 15 minutes |
| POST | `/auth/email/change` | `{new_email, current_password, code}` (`code` when two-step is on): email a code to the new address. Counts towards the same 4 an hour and 8 a day. The same answer if that address has an account |
| POST | `/auth/email/change/confirm` | `{code}`: use the new address from now on. Ends your other sessions and tells the old address; 409 if the address got an account in the meantime |
| DELETE | `/auth/email/change` | Stop a change that's waiting for its code |
| GET / PUT | `/email/settings` | Your own weekly email summary setting: `{available, problem, confirmed, weekly_summary, time_zone, last_sent_at, last_error}`. PUT `{weekly_summary, time_zone}` (an IANA name such as `Europe/London`); 409 when turning it on while the server can't send email, or before your address is confirmed. There is no way to change anyone else's |
| POST | `/email/preview` | This week's summary for you, as it would be sent: `{subject, text, html, would_send}`. Sends and saves nothing |
| GET | `/email/preview.html` | The same email as a page, with its own strict Content-Security-Policy (no scripts, frameable only by Security Hub), for the Account page's preview |
| POST | `/email/test` | Send your summary now to your own address, marked "Test:". 3 an hour per person; 409 if email isn't set up or your address isn't confirmed, 502 if the mail server refuses |
| POST | `/email/unsubscribe` | For an email's unsubscribe link: `{token}` turns that person's summary off (public). Unknown tokens get 404 and are rate-limited |
| GET | `/wrapped?month=YYYY-MM&utc_offset_minutes=N` | Security Wrapped: one month's summary figures for the current workspace (any member). `utc_offset_minutes` is how far the browser's clock is ahead of UTC, so months follow your own calendar. A month that hasn't started is rejected |
| GET / PATCH | `/workspace` | Who this copy is for (`profile`: `personal` or `business`) its display `name`, `country` (two letters, or nothing) and `count_pages`. Switching that off deletes the counts. Anyone signed in can read it; only owners can change it |
| GET / POST | `/users` | List or add people (owners only) |
| PATCH / DELETE | `/users/{id}` | Change name, role (`owner`, `member` or `viewer`) or active status, or remove (owners only). A new name also goes on the tasks that had the old one, unless someone else has the same name |
| POST | `/users/{id}/reset-password` | Set a temporary password and end their sessions (owners only) |
| GET | `/auth/sign-ins` | Your own last 20 sign-in attempts, newest first: result, IP address, browser, system, device type, approximate city and country, and whether it was a new device. A new one also makes a `sign_in:` reminder on your other devices; hiding that reminder from the browser that signed in gets 403 |
| GET | `/sign-ins` | Everyone's sign-ins in the workspace (owners only), newest first. Query: `user_id`, `outcome`, `failed_only`, `limit` (≤200), `before_id`. Returns `{items, next_before_id, repeated_failures}`: accounts with 3 or more failures in the last 24 hours, and whether each is locked now |
| GET / POST | `/invites` | Open invite links, or create one (`{role, label}`; owners only). A `viewer` gets 403 for every change that isn't about themselves. The token is returned only when it's created. At most 20 open at once |
| DELETE | `/invites/{id}` | Cancel an invite link; it stops working at once (owners only) |
| POST | `/invites/check` | For whoever holds a link: `{token}` → the workspace's name, the role and who sent it (public; changes nothing). Wrong, used or expired links are rate-limited |
| POST | `/invites/accept` | `{token, name, email, password}`: create the account in the link's workspace and sign in (public). A link works once, for 7 days, while its owner is still an active owner |
| GET | `/overview` | Security score with its parts, and its history (`days`, default 365). Also records the score if it has changed |
| GET | `/dashboard` | Counts of assets, high-criticality assets, assessments, controls needing attention, and open risks |
| GET | `/assets` | List assets. Query: `search`, `asset_type`, `status`, `criticality`, `skip`, `limit` (≤100). Returns `{items, total, skip, limit}` |
| POST | `/assets` | Create an asset |
| POST | `/assets/import` | Create up to 200 at once: `{assets: [...]}`. All of them or none |
| GET / PATCH / DELETE | `/assets/{id}` | Read, update or delete one asset |
| GET / POST | `/assessments` | List or record control assessments |
| PATCH / DELETE | `/assessments/{id}` | Update (re-stamps `assessed_at`) or delete an assessment |
| GET / POST | `/risks` | List or create risks (each includes `updated_at`, when it last changed) |
| PATCH / DELETE | `/risks/{id}` | Update or delete a risk (linked remediation actions are kept and unlinked) |
| GET / POST | `/remediation` | List (filter by `status`, `risk_id`, `control_key`) or create remediation actions |
| PATCH / DELETE | `/remediation/{id}` | Update or delete an action; `completed_at` is set when status becomes `done` |
| GET | `/audit` | Audit log, newest first (owners only). Query: `category` (`auth`, `user`, `asset`, `assessment`, `risk`, `remediation`, `device`, `domain`, `backup`, `audit`, `email`, `admin`, `network`), `actor_user_id`, `entity_type`, `entity_id`, `q`, `since`, `until`, `limit` (≤200), `before_id`. Returns `{items, next_before_id}`; pass `next_before_id` as `before_id` for the next page |
| GET | `/admin/overview` | The server's admin only (404 for everyone else): counts across the server, `{workspaces, personal_workspaces, business_workspaces, accounts, active_accounts, new_accounts_7_days, new_accounts_30_days}`. Never any workspace's records. Admin is granted with `python -m app.manage make-admin` |
| GET / POST | `/admin/signup-links` | The admin's sign-up links, newest first, each `unused`, `used`, `expired` or `cancelled`, plus the current `mode`; never the tokens. POST `{label?}` makes a new one, valid for 14 days; its `token` is in that response only. At most 50 unused at once |
| DELETE | `/admin/signup-links/{id}` | Cancel an unused link (409 if it's used, expired or already cancelled) |
| GET | `/admin/feedback` | The admin only: feedback, newest first (at most 500), optionally `?status=new\|read\|resolved`. Each item has the message (plain text), page, account type, status, the sender's name and email, and the workspace's name, plus `counts` per status |
| PATCH | `/admin/feedback/{id}` | `{status}`: mark it `new`, `read` or `resolved` |
| DELETE | `/admin/feedback/{id}` | Delete it. The admin's audit log records `admin.feedback_deleted`, without the message |
| GET | `/admin/usage` | The admin only: usage counts across every workspace. For each event: `total`, `workspaces` (how many did it at least once), `last_7_days`, `last_30_days` and `weekly` (8 weeks, oldest first, matching `week_starts`). Counts only, never a workspace's events |
| POST | `/usage` | Anyone signed in: `{event}`, one of `guide_started`, `guide_finished` (each counted once per workspace) or `phone_check_started`. Everything else is counted by the server itself. 60 an hour per person. Returns 204 |
| POST | `/usage/pages` | Anyone signed in: `{name}`, a page or button from a fixed list (`PAGE_USES` in usage.py). One more this week, unless an owner switched it off. 600 an hour per person. Returns 204 |
| GET | `/usage/pages` | Owners: `{counting, pages: [{name, this_week, last_4_weeks}]}`, the most used first. Never who |
| POST | `/feedback` | Anyone signed in: `{message, page}`. The message is trimmed, must not be empty and is at most 2,000 characters (422 otherwise). The page is kept without anything after `?` or `#`, so link tokens are never saved. 10 messages an hour per person (429 after). Returns `{received: true}` |
| GET | `/privacy` | Public, no sign-in: the facts the privacy page shows. Retention in days (`sign_in_records_days`, `session_days`, `invite_days`, `signup_link_days`), reports and checks kept per device, `backups` (whether built in, and how many of each kind are kept), `email_sending`, `sign_in_location`, `hosted`, and `contact_email` (from `PRIVACY_CONTACT_EMAIL`, or null) |
| GET | `/workspace/deletion` | Owners only: what deleting would remove. `{confirm_name, you_are_admin, members: [{name, email, role}], counts: [{key, label, count}]}` |
| POST | `/workspace/export` | `{password, code}`, owners only: the whole workspace as JSON (`format: "security-hub-export/1"`), without password hashes or token hashes. Recorded in the audit log |
| POST | `/workspace/delete` | Owners only: `{confirm_name, password}`. The name must match exactly (422) and the password must be right (400; 429 after 5 wrong in 15 minutes). Deletes the workspace, every account in it and all its data, signs everyone in it out, and keeps only `{workspace number, time, method}` in `deleted_workspaces`. Returns 204 and clears the cookie. There's no route for deleting someone else's workspace |
| POST | `/account/export` | `{password, code}`, anyone signed in: their own account as JSON (account, sign-in records, feedback, email settings, phones they own) |
| POST | `/account/leave` | Members (not owners, 403): `{password}`. Deletes their account, sign-in records, feedback and sessions; the workspace stays. Returns 204 and clears the cookie |
| GET / POST | `/backups` | Backup status and saved backups, or make a backup now (owners only) |
| POST | `/backups/{name}/download` | Download a saved backup (owners only). Needs `password`, and `code` when two-step sign-in is on |
| POST | `/backups/restore/permission` | Before restoring (owners only): `password`, and `code` when two-step sign-in is on. Returns `{permission}`, good for one restore within 10 minutes |
| POST | `/backups/restore` | Replace all data with the uploaded backup file (request body; owners only). Needs the permission above in an `X-Restore-Permission` header. Signs everyone out |
| POST | `/audit/export.csv` | `{password, code}`, with the filters in the address: the filtered audit log as CSV, up to 50,000 rows (owners only; the export is itself logged) |

All timestamps are UTC, in ISO 8601 format with a `Z` suffix. Full request and response schemas are at `/docs` while the API is running. Every route not marked public needs a session cookie, and every POST, PATCH or DELETE needs the `X-Requested-With: SecurityHub` header.

**Allowed values used by the UI**
- Asset `criticality`: `low`, `medium`, `high`
- Asset `status`: `active`, `inactive`, `maintenance`, `retired`, `lost`
- Risk `likelihood` / `impact`: `low`, `medium`, `high`
- Risk `status`: `open`, `in_progress`, `mitigated`, `accepted`
- Assessment `status` values counted as needing attention: `needs_improvement`, `not_in_place`
- Remediation `status`: `todo`, `in_progress`, `blocked`, `done`; `priority`: `low`, `medium`, `high`; `due_date`: `YYYY-MM-DD`

## I think I got hacked

| Method | Path | Purpose |
|---|---|---|
| POST | `/auth/sign-out-others` | End your other sessions; this one stays. No password needed, so at most 5 an hour. Audited, and emailed to a confirmed address. Returns `{signed_out}` |
| GET | `/bad-day` | Where you were in "I think I got hacked", or `null`. Only ever your own |
| PUT | `/bad-day` | Save it: choices only, no free text. The server adds the times. Kept 30 days after the last change. At home, the first save needs `tell_owner` |
| DELETE | `/bad-day` | Forget it |
| GET | `/bad-day/who-knows` | Which owners would be told that you started: `{names, choice}`. `choice` is `always` at work, `ask` at home, `nobody` if there's no other owner |
| GET | `/bad-day/noticed` | For "I think I got hacked": your own last 30 days. New devices, wrong passwords and codes, changes to how you sign in, and your devices with what's left to fix. Never anyone else's, owners included |
