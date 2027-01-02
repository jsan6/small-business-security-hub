# Deploying Security Hub online

A checklist for running a hosted copy safely, for example the invite-only beta. It describes what to set up; nothing here has been deployed yet.

Security Hub was built to run on your own computer first. Putting it on the internet means other people's data is on a server you're responsible for, so go through every section before inviting anyone. Items marked **(not built yet)** depend on work still to come; see [decisions.md](decisions.md).

## Before you start

- [ ] The server's data key is set and backed up (section 5). A database can't be created without it, and the site won't start without it. To make it, on your Mac: `python -m app.manage key for-server`.
- [ ] `SIGNUP_MODE=invite` is set, so only people with a sign-up link from the admin can create an account. If it's missing or misspelled, sign-up is closed, and the server warns at startup.
- [ ] Your own account is the admin (`python -m app.manage make-admin you@example.com`), so you can create sign-up links on the Admin page.
- [ ] The privacy page (`/privacy`) matches what the server stores, and `PRIVACY_CONTACT_EMAIL` is set.
- [ ] The README's remaining items are understood: no independent security review yet, and audit entries other than sign-ins keep IP addresses indefinitely.

## 1. The server

- [ ] Run the app with `python -m app.serve` (or `python start.py`) as **a single process**. Sign-in, invite and email rate limits are kept in memory, so several processes or replicas would each have their own limits.
- [ ] The leaked-password banner keeps its result in memory, so it needs a single worker process. Before running more than one, move the result to the database or a shared cache.
- [ ] The two-step sign-in ticket (between a correct password and the code) is also kept in memory, along with its 5-tries count and the per-account limit on wrong codes. Same rule: one worker process, or move them to the database or a shared cache first.
- [ ] The server must be able to reach `https://api.pwnedpasswords.com` for the leaked-password check. If it can't, passwords are allowed and the log says `Leaked-password check unavailable`; watch for that line. If Python has no trusted certificates, the server warns about it at startup.
- [ ] Set `SECURITY_HUB_HOSTED=1` and `SIGNUP_MODE=invite`. Hosted mode gives each sign-up its own workspace and hides the built-in backup controls from customers, because a backup holds everyone's data. Change to `SIGNUP_MODE=open` only when you're ready for anyone to sign up.
- [ ] Optional: `SECURITY_HUB_DEMO=1` adds a demo at `/demo`, with a link on the sign-in page. It's off unless set. Its people are made up, and it runs in the visitor's browser without asking the server anything, so it can't reach anybody's data.
- [ ] Keep the default `--host 127.0.0.1` and put a reverse proxy (or your platform's load balancer) in front. Start with `--forwarded-allow-ips <proxy address>` so sign-in limits, sign-in history and the audit log see each person's real address. Without it, everyone appears to come from the proxy.
- [ ] Build the web interface (`npm run build` in `frontend/`) as part of the deploy, or use `python start.py`, which builds it.
- [ ] Don't pass `--api-docs` in production.
- [ ] Run the server as an ordinary user with no other privileges, on a machine or container used only for Security Hub.

## 2. HTTPS

- [ ] Serve only over HTTPS. Terminate TLS at the proxy or platform with an automatically renewed certificate (for example Let's Encrypt), or give the app `--certfile` and `--keyfile` itself.
- [ ] Redirect plain HTTP to HTTPS at the proxy.
- [ ] Set `COOKIE_SECURE=1`, so the session cookie is never sent over plain HTTP.
- [ ] Check that the app sees requests as HTTPS: the proxy must send `X-Forwarded-Proto: https` and be trusted with `--forwarded-allow-ips`. The app then adds `Strict-Transport-Security` by itself.
- [ ] Run Security Hub's own **Domain check** against the live site, and fix anything it reports about HTTPS and security headers.

## 3. The database: managed PostgreSQL

- [ ] Use a managed PostgreSQL service with **automatic daily backups and point-in-time recovery** turned on, kept for at least 7 days.
- [ ] **Match PostgreSQL versions.** CI ([ci.yml](../.github/workflows/ci.yml)) and local testing use PostgreSQL 17 for now (18 and 19 are also out). They must use the same major version as the hosting provider, so update them when the provider is chosen, and again before any major upgrade there.
- [ ] Install the exact versions that were tested, with the driver (`pip install --require-hashes -r requirements.lock -r requirements-postgres.lock`, from `backend/`), and set `DATABASE_URL` to the address the provider gives you (`postgres://…` or `postgresql://…`), with TLS required by the provider (for example `?sslmode=require`).
- [ ] Give the app a database user that owns only Security Hub's database. Don't use the provider's admin account.
- [ ] Make sure the database accepts connections only from the app server (private network or IP allow-list), never from the whole internet.
- [ ] Check that the database knows every alphabet, so searches ignore capitals like É as they do on SQLite: `SELECT lower('É')` must give `é`. If it doesn't, the database was made with the `C` locale: make it again with a UTF-8 one, such as `en_US.UTF-8`.
- [ ] **Take a snapshot before every upgrade**, and follow [Upgrading the database](#upgrading-the-database). The site never upgrades a PostgreSQL database itself, and there's no automatic backup as there is with SQLite.
- [ ] Rehearse a restore into a separate database once before inviting anyone, and note how long it took.
- [ ] The built-in backups (`/backups` and `python -m app.manage backup`) only work with SQLite, so the provider's backups replace them.

### Upgrading the database

The site refuses to start on PostgreSQL until the database is at the version its code needs, and says so. A new, empty database is refused too: run step 4 once to set it up.

`manage test-migration` and `manage apply-migrations` only work with SQLite files. On PostgreSQL, from `backend/` with its venv active and the new code installed:

1. **Take a snapshot** with the provider, and wait until it says it's finished.
2. **Rehearse on a copy.** Restore that snapshot into a new, separate database. In a terminal of its own, set `DATABASE_URL` to the **copy's** address, and run:

   ```bash
   alembic current                                      # the version it's at now
   alembic -x i-have-a-snapshot=yes upgrade head
   alembic check                                        # must say: No new upgrade operations detected
   ```

   Then start the site on the copy, sign in, and look at a few pages. If anything is wrong, stop here: the real database hasn't been touched. Close that terminal, so the copy's address can't be mixed up with the real one.
3. **Stop the site.** If anyone used it since step 1, take a new snapshot now.
4. **Apply.** With `DATABASE_URL` set to the real database: `alembic -x i-have-a-snapshot=yes upgrade head`. It all happens or none of it does. If two people run it at once, the second waits, then finds nothing to do.
5. **Check.** `alembic current` must show `(head)` and `alembic check` must find nothing. Start the site, sign in, and look at a few pages.
6. **Delete the copy** from step 2. It holds real data.

If step 5 goes wrong, stop the site, restore the snapshot, and go back to the previous code. Don't downgrade to undo an upgrade: a downgrade can delete data, and Alembic refuses it without the same flag.

## 4. Secrets in environment variables

- [ ] Keep every secret in environment variables or your platform's secret store: `DATABASE_URL`, `SMTP_PASSWORD`, `SENTRY_DSN` and the data key. Never in the repository, the database, a Dockerfile, or a file served by the app.
- [ ] Don't keep a `.env` file in the project folder on the server. If your platform needs one, keep it outside the folder and readable only by the app's user.
- [ ] Give each secret only to the service that needs it, and keep a private list of where each one lives and how to rotate it.
- [ ] Use separate secrets for development and production. Development data should be synthetic only.

## 5. The encryption key

The key that encrypts sensitive data (`SECURITY_HUB_DATA_KEY`) has to survive anything that happens to the database, and must never travel with it.

- [ ] Make a key for this server only, never the one from your Mac (a shared server refuses that one). Run `python -m app.manage key for-server` on your Mac, from `backend/` with its environment active. It hands you a new key on the clipboard for your password manager, then checks the copy you saved. The key is never shown, and your Mac doesn't keep it. To replace a server's key later, add `--version 2` (one higher than the one in use).
- [ ] Store it in the platform's secret store for the app.
- [ ] **Back it up separately from the database**, for example in a password manager, plus a printed copy kept somewhere safe. Database backups are useless without it.
- [ ] Never put it in the database, its backups, logs, the repository or Sentry.
- [ ] After changing the key, keep the old one in `SECURITY_HUB_OLD_DATA_KEYS` for as long as any backup needs it.
- [ ] Set the key before the first `alembic upgrade head`: a new database is encrypted from the start. If you ever upgrade a hosted database from before encryption, old readable values stay in the table files until `VACUUM FULL`, and in earlier snapshots until those expire.
- [ ] Before inviting anyone, test that a database backup restores and decrypts with the backed-up key.

## 6. Error reporting with Sentry **(not built yet)**

- [ ] Create a Sentry project and set `SENTRY_DSN` in the environment. With no DSN set, nothing is sent.
- [ ] Turn off personal data: `send_default_pii=False`, and drop request bodies, cookies and the `Authorization` header in `before_send`. Errors must not carry passwords, session tokens, device reports or email addresses.
- [ ] Turn off local-variable capture (`include_local_variables=False`), or scrub the functions in `app/pwned_passwords.py`, `security.py` and `auth.py`. Their local variables hold passwords and password hashes, and Sentry would otherwise send them with an error's stack trace.
- [ ] Name Sentry on the privacy page: it receives error details from the server, not personal data.
- [ ] Turn on alerts for new errors, so you hear about problems before your testers do.

## 7. Email (optional)

- [ ] Email is off on a shared server until it's set up. `EMAIL_MODE=catch` is refused there.

- [ ] To send weekly summaries, set `EMAIL_MODE=smtp`, `SECURITY_HUB_URL` (the public `https://` address) and the `SMTP_*` settings, as described in the guide's [Weekly email summary](GUIDE.md#weekly-email-summary) section.
- [ ] Use a sending service that supports SPF, DKIM and DMARC for your domain, and run the Domain check on that domain.
- [ ] Use **Send me a test email** before turning it on for anyone else.

## 8. After launch

- [ ] Check Sentry and the server log for the first days.
- [ ] Apply security updates to the server, Python packages (`pip list --outdated`) and npm packages, and redeploy, at least monthly.
- [ ] Review the audit log's sign-in records for repeated failures.
- [ ] Keep a written note of how to restore from backup and who to contact, in case you're not the one doing it.
- [ ] Set `PRIVACY_CONTACT_EMAIL`, and read the privacy page at `/privacy` on the live site: check that it matches your email and backup setup. Have it reviewed before a wider launch (see [privacy.md](privacy.md)).
