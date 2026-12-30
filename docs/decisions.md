# Decisions

Short records of decisions that shape Security Hub: what was decided, why, and what it means in practice. Newest last. When a decision changes, add a new entry that replaces the old one rather than editing history.

Each entry has a status: **in effect** (the code works this way today) or **decided, not built yet**.

---

## 1. Personal first, business kept

**Status:** in effect

**Decision.** The main audience is individuals and households: people with phones, laptops and online accounts but no IT department. Small businesses and teams remain fully supported.

**Why.** Personal security is where the gap is widest, and where a guided checklist, device checks and plain-English reminders help most. The business features (owners and members, audit log, remediation owners) were already built and cost little to keep.

**In practice.** Each workspace chooses **Just me, or my household** or **A business or team** (see [Personal or business](GUIDE.md#personal-or-business)). The choice sets the checklist (19 personal items or 21 business items), the score and the wording. New features are designed for personal use first and must also make sense for a business.

---

## 2. The device checker reads and reports only

**Status:** in effect

**Decision.** The Mac and Windows checkers only read settings such as disk encryption, firewall, updates and screen lock, and report them to the user's own Security Hub. They never change settings, never run commands sent from the server, and never read files, browsing history, messages or location.

**Why.** People are asked to run a program on their own computer, so it has to be safe even if the server were compromised. Something that can only read a fixed list of settings is easy to explain, easy to audit and hard to misuse. Fixes stay with the person: Security Hub explains each one, and the person makes the change.

**In practice.** The checker's code is served from the user's own Security Hub with a published SHA-256 and verified before it runs. The Mac checker uses the Python standard library only. The server can't send it instructions. Phones and tablets are self-checked by hand, because their systems don't let an app read these settings.

---

## 3. Device data is encrypted in the database

**Status:** decided, being built. The key exists, and the code to encrypt, to change the key and to recover from a lost one is written, but it's switched off, so nothing is encrypted yet. Changed 2026-12-29: names and models stay readable, and more kinds of check results are included

**Decision.** Two-step sign-in secrets, device reports, phone check answers (with their copies in the audit log) and domain check results are stored encrypted with AES-GCM. The key is kept and backed up separately from the database. The names and models of devices stay readable.

**Why.** Device details describe someone's home or business: what they own and which protections are off. A leaked database file or backup shouldn't reveal which protections are off, or let anyone make sign-in codes. Names and models also appear in audit log entries, which have to be searchable, so encrypting one copy would protect little. Text people typed, such as risks and notes, stays readable too: a lost key would destroy it, while check results can be made again.

**In practice, once built.** On a shared server the key is set in `SECURITY_HUB_DATA_KEY`. At home it's a file only that account can read, outside the project folder, made on the first start. A migration encrypts data already stored, and the key can be rotated. This protects against a leaked database or backup. It doesn't protect against someone who controls the running server, because the server holds the key. **Until this is built, beta testers shouldn't add devices to a hosted copy.**

**Switching it on (decided 2026-12-30, being built).**

1. The migration works on a copy, which replaces the database only when it's finished and checked. That's the only way to get both "all or nothing" and no old values left in the file. The old file is replaced; a verified backup of it is kept.
2. No separate manual backup beforehand. `apply-migrations` makes and checks its own, and another manual one would push out the oldest.
3. To confirm the key, the person types the last 4 characters of its fingerprint. A particular fingerprint doesn't belong in code that others run.
4. A backup from before encryption is encrypted as it's restored, so nobody ends up without encryption by accident.
5. On battery power it warns and asks for a `yes`. It doesn't refuse, because losing power is safe.
6. New installs are encrypted from their first start.
7. Dismissed reminders are protected too. Their stored codes could be guessed, which would show which checks fail.
8. Two-step sign-in is set up again after the old backups are cleaned up, because they hold the present secret.
9. Once a database should be encrypted, the site refuses to start if it isn't.

The database and the code must also be at the same version, however the database is used. Starting the site never upgrades a database, and old code never opens a newer one.

---

## 4. Invite-only beta

**Status:** in effect (sign-up links, feedback, usage counts, privacy page, deleting a workspace)

**Decision.** The first hosted copy is a private beta for friends and family. New accounts can only be created with a sign-up invite link from the admin. A setting opens sign-up to everyone later.

**Why.** A small group of people who know the founder gives honest feedback, and keeps the amount of real personal data small while the service is young.

**In practice.** On a shared server, `SIGNUP_MODE` is `closed`, `invite` or `open`, and anything missing or unclear means closed, never open. Production uses `invite`. Sign-up links reuse the invite-link design: shown once, stored only as a hash, one use, expiring after 14 days, and cancellable. Each one starts its own new workspace, and can't be used to join an existing one. Workspace invites still work in any mode, because an owner vouches for the person and they join that owner's workspace. A **Feedback** button on every page sends the admin a message, with the page name, the account type and who sent it, and never a link's token. Usage counts are kept in Security Hub's own database, with no outside trackers: each is only an event name, its workspace and the time, and the admin sees totals only. A public [privacy page](privacy.md) says what's stored, why and for how long, built from the server's real settings. Owners can download and delete their workspace, and members can leave; afterwards only a record that a workspace was deleted, and when, is kept.

---

## 5. A server admin, separate from workspace owners

**Status:** in effect

**Decision.** Whoever runs the server has an admin flag on their own account, separate from workspace roles. Admins see totals across the server (and, as the beta grows, feedback and usage counts), but never another workspace's records, and the flag opens no other workspace's pages.

**Why.** Running a beta needs a view across accounts, but friends and family trust the service with details about their homes and devices. Keeping the admin to counts means even the person running it can't browse anyone's data through the app.

**In practice.** Granted only with `python -m app.manage make-admin`, never through the API. Admin routes answer `404` to everyone else. Tests check that admin responses contain no names, emails or device details, and that an admin can't reach another workspace's records. The one exception is feedback, which comes with the sender's name and email because they chose to send it, and the form says so.
