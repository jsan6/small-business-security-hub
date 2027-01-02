# Privacy: what's stored, and deleting it

> **Not legal advice.** The privacy page and this document describe what the code does. They haven't been reviewed by a lawyer. Have them reviewed before a wider launch, especially if you have users outside your own country (for example the UK or EU, where GDPR applies).

The public page is at **`/privacy`** (no sign-in needed), linked from the sign-in screen and the footer of every page. It's built from `GET /api/privacy`, which reads the server's real settings, so its numbers can't drift from the code. The code is [backend/app/privacy.py](../backend/app/privacy.py) and [frontend/src/components/PrivacyPage.tsx](../frontend/src/components/PrivacyPage.tsx).

**Contact address.** Set `PRIVACY_CONTACT_EMAIL` on the server. Until it's set, the page shows a visible placeholder, "[contact email to be added]".

## What's stored, and for how long

| Data | What it holds | How long |
|---|---|---|
| Accounts | Name, email, role, password hash, admin flag | Until the account or workspace is deleted |
| Two-step sign-in (if turned on) | The authenticator secret (`users.two_step_secret`, **encrypted**), when it was turned on, the last code used; recovery codes as SHA-256 hashes (`recovery_codes`). Never in "Download my data" | Until it's turned off or the account is deleted |
| Workspace data | Assets, assessments, risks, tasks, domains, settings, score history, reminder state | Until deleted |
| Computers | Name, model, OS, token hash; reports with each check's result and evidence (**encrypted**). From a Mac with checker 0.6.0 or newer, also which of 16 well-known apps are there, their versions and since when (**encrypted**) | Newest **90** reports per computer; only the newest app versions |
| Phones | Name, type, owner; checklist answers (**encrypted**) | Newest **20** checks per phone |
| Online accounts someone lists (`online_accounts`) | The kind, their name for it, the email address it uses, how important it is, and their answers about two-step sign-in, recovery and, for a phone company, whether the number is locked (**encrypted**). Whose it is, and when it was added and last looked at. Never a password, PIN, recovery code or security answer: the server refuses any extra field. Owners see everyone's, others only their own. The audit log says that one was added, changed or removed, never which. One number about all of them together is part of the security score, which everyone in the workspace sees (`score_snapshots.accounts_points`, not encrypted) | Until it's taken off the list. The score history stays |
| Leaving checklists (`leavings`, business only) | The name of someone who leaves, and which steps an owner did and when (**encrypted**); whose account here it is, and when the list was started and finished. Only owners see it. The audit log has the steps, without the name | Until an owner removes the list, also after the person's account is removed |
| Security calendar (`calendar_items`) | When each of its four things is next, and when it was last done | Until an owner turns it off |
| Progress through a guide (`guide_progress`) | Which steps someone did and when (**encrypted**), which guide, and the day they want a reminder. Only that person sees it: not owners, not in the workspace's download | Until they clear it |
| Who helps a home (`helper_links`; only on a shared server) | Whose account helps, when an owner said yes, when they last looked, and for an open code only its hash. The home's owners see the helper's name and email address. The helper sees the home's name, score and parts, and the title, date and priority of its open to-dos, nothing else | Until either side ends it. Codes nobody used: 2 days, then deleted the next time an owner opens the list or makes a code |
| Email addresses watched for data breaches (`breach_watches`; only where breach alerts are on) | The address and the breaches found (**encrypted**), whose it is, when they agreed and when it was last checked. Only that person sees it: not owners, not in the workspace's download | Until they stop watching it |
| "I think I got hacked" (`bad_days`) | Whose it is, when it started, changed and finished; the answers and steps (**encrypted**). Owners never see the answers, in the app or in the workspace's download. At work, the bell tells them who started it, when, and whether it's finished; at home, only if the person said yes. It's in the person's own download. Whoever runs the server can see the readable parts in the database | **30 days** after the last change (`bad_day.KEPT`), or when the person deletes it |
| Sign-in records | Time, outcome, IP address, browser, OS, device type; city and country only if a GeoLite2 file is installed | **90 days** (removed by the hourly job in `app.serve`, and now and then during sign-ins) |
| Codes sent by email (`email_codes`) | Which account (empty if someone asked to reset an email that has none; what was typed is never kept), the new address if you're changing yours, or the other address you want watched for data breaches, when, tries left, a hash of the asking browser's cookie, and a hash of the code that can't be checked without the data key. **Never the code itself.** Never in "Download my data" | Each works for 15 minutes; the hourly job then deletes it |
| Failed sign-ins with an email that has no account | Time, IP address, browser, in a sign-in record and an audit entry that belong to no workspace. **Never what was typed**: people sometimes type their password into the email box | **30 days** (`login_events.UNKNOWN_ACCOUNT_RETENTION`) |
| Sessions | Hash of the sign-in cookie | **14 days**, or sign-out |
| Audit log | Who changed what, when, the IP address and User-Agent. Sign-in entries lose the IP address and User-Agent after 90 days | **No limit yet** |
| Certificate watch (`certificate_watches`) | For a verified domain an owner wants watched: when its certificate runs out, when it was last looked at, and whether something was wrong | Until an owner stops it, or the domain is removed or no longer verified |
| Domain scans | Results of each domain check (**encrypted**) | **No limit yet** |
| Score snapshots | Score and its parts at each change | **No limit yet** |
| Usage events | Event name, workspace, time (no person) | **No limit yet** |
| How often pages are used (`page_counts`) | The name of a page or button from a fixed list, the week, and how many times. Not who, and nothing typed. "I think I got hacked" and the guides are never counted. Only the workspace's owners see it, not the admin | **13 weeks**, or at once when an owner switches it off |
| Invites, pairing codes, sign-up links | Hashes, invited email, who created them | Usable for 14 days (sign-up links), 7 days (invites) or 15 minutes (pairing codes); **the expired rows are kept with no limit yet** |
| Feedback | Message, page, account type, sender | Until the admin deletes it, or the sender's account is deleted |
| Network page: devices found | Each one's hardware address, addresses on the network, names, maker, model, and what it announced (**encrypted**). Its type, your answer, which member it belongs to and when it was seen stay readable | Removed after **90 days** without being seen, or when you turn scanning off |
| Network page: open doors | For a device you had checked: which doors on a short list were open, and which of those you said are on purpose (**encrypted**). Who agreed, when, and how the check went stay readable | With the device: after **90 days** without being seen, or when you turn scanning off. The audit log keeps that someone agreed to a check, without the device's name |
| Open doors on a server | For a verified domain: the server's address, which doors were open, and which should be (**encrypted**). Who agreed and when stay readable | Until you remove the domain. The audit log keeps that someone agreed, with the domain's name |
| Network page: the rest | Who agreed to scanning and when, the answers about the network, which Macs scan and the one word each last said (such as "home"), the newest **50** scans (when, how many devices), and the network score each time it changed (a number, for 400 days). Names you make up for people (**encrypted**) | Until you turn scanning off. The audit log keeps that it was turned on and off |
| Email preferences | On/off, frequency, unsubscribe link hashes | Until deleted |
| Deleted-workspace records | Workspace number, time, and how (`owner` or `command line`) | **No limit**: kept on purpose, see below |

**Expired sessions** are removed when someone tries to use them. There's no sweep yet, so an expired session nobody uses again stays in the table. It can't be used to sign in.

**Gaps to decide on before a wider launch:** the rows marked "no limit yet" above. The privacy page says "until you delete it" for those, which is true today. Adding limits (for example the audit log after a year) is a small, separate change.

**Encrypted** means encrypted in the database with a key kept apart from it ([decision 3](decisions.md)), so a stolen database file or backup doesn't show it. Phone checklist answers are also copied into the audit log, encrypted there too. Names, emails, the names and models of computers and phones you add, and everything people type stay readable. Names on the Network page are encrypted, but adding one of those devices to your assets makes a readable copy of its name there. "Download my data" gives readable check results, and says so. It leaves out the two-step secret.

## Outside services

- **None by default.** No ads, no analytics, no trackers, no fonts or scripts from other sites.
- **Email**, only when `EMAIL_MODE=smtp`: the summaries go through the configured SMTP provider. The privacy page mentions it only when it's on.
- **Domain check:** looks up the domain the person types (DNS) and connects to it. If an owner has a verified domain's certificate watched, the server looks up and connects by itself, once a week and daily in the certificate's last month, without asking for a page. If an owner asks for a door check of a server they proved is theirs, it also reads one small file there and connects to a short list of ports, sending nothing through them.
- **Have I Been Pwned (leaked-password check)**, on unless `PASSWORD_BREACH_CHECK=off`: when a password is set, and after each sign-in, the server sends the first 5 characters of the password's SHA-1 hash to `api.pwnedpasswords.com` and gets back 800 to 1,000 hash endings (with `Add-Padding: true`, so the reply's size gives nothing away). The match is done on our server, so the service never learns the password, its full hash or whether it matched. Nothing about the check is stored or logged; after sign-in only a yes/no is kept in memory for that session. Their terms ask for no key and no attribution for this API; the privacy page names them anyway.
- **Breach alerts**, off unless `BREACH_ALERTS=on` and a key are set: for an email address someone typed and agreed to, the whole address goes to Have I Been Pwned once a day, until they stop. See [the plan](plans/breach-alerts.md).
- **Network scans:** nothing about your devices is sent to any outside service. Makers are looked up in a list kept on this server. If `SECURITY_HUB_MAKER_LIST=on` (it's off unless someone sets it), the server downloads that public list from the IEEE once a month, and sends nothing about you. The same goes for the list of known weaknesses from CISA (once a day at most, and only once someone uses the Network page or has a Mac that sends app versions; `SECURITY_HUB_WEAKNESS_LIST=off` turns it off).
- **Hosting:** on a hosted copy, the hosting and database provider stores the data.
- **Sentry** (planned): add it to the privacy page *before* switching it on.

## Backups

- **Backups made before encryption was switched on aren't encrypted.** The Account page marks them "Made before encryption". Restoring one encrypts what it restores, but the file itself stays as it is.
- **Built-in (SQLite):** daily automatic backups, the newest 7 kept (`BACKUP_KEEP`). Up to 20 manual, 5 before-upgrade and 5 before-restore backups are also kept. Deleted data stays in backups until they're replaced: about a week for daily backups, longer for the others. If the database file is damaged and replaced by a backup, the damaged file stays in the same folder until someone deletes it by hand.
- **Hosted (PostgreSQL):** the provider's backups, typically 7 to 35 days. Check yours, and update the privacy page if it's outside that range.

## Deleting

**An owner deletes the workspace** (Account page, or `python -m app.manage delete-workspace owner@example.com` for whoever runs the server):

- The owner first sees what will be deleted: every account (named), and counts of assets, computers, phones, domains, assessments, risks, tasks, audit entries and sign-in records. They can download everything as JSON.
- To confirm, they type the workspace's name and their password again. Five wrong passwords in 15 minutes blocks further tries for a while. (There's no two-step sign-in yet. When there is, its code should be required here too.)
- **Everything in the workspace is deleted:** every scoped table ([backend/app/tenancy.py](../backend/app/tenancy.py) lists them), so devices and their keys, reports, phones, domains, invites, pairing codes, sign-in records, the audit log, settings and email preferences. Also the workspace's feedback, the sign-up links its people created, and every session, so everyone in it is signed out at once.
- **Other members' accounts are deleted too.** An account belongs to exactly one workspace, so there's nowhere to move them. The owner is warned, with their names, before confirming.
- If the owner was the server's admin, the admin role goes too. Grant it to another account with `make-admin`.
- Admins can't delete other people's workspaces from the app. There's no route for it. Whoever runs the server can, with the command above.

**A member leaves** (Account page): their account, sign-in records, feedback, email preferences and sessions are deleted. The workspace and its audit log stay. The audit log keeps entries that name them, which is how it records history. Owners can't leave; they delete the workspace instead.

**What's kept after a workspace is deleted:** one row in `deleted_workspaces` with the old workspace number, the time and `owner` or `command line`. No names, emails or device details. It's there so the admin can tell that a workspace was deleted on purpose, not lost.

**The audit log and deletion.** The audit log is a plain table in each workspace. It isn't tamper-evident (there's no hash chain or signature), and it's deleted with its workspace, because it contains people's names, emails and IP addresses. So the record that a deletion happened has to live outside the workspace, in `deleted_workspaces`. If a tamper-evident log is added later, it should hash its entries per workspace, so deleting a workspace removes its chain without breaking anyone else's.

## Before a wider launch

- [ ] Have the privacy page and this document reviewed by someone qualified.
- [ ] Set `PRIVACY_CONTACT_EMAIL`.
- [ ] Decide retention limits for the "no limit yet" rows.
- [ ] Confirm your database provider's backup retention, and that the page's description matches.
