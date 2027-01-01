# Plan: the first deploy

**A plan only. Nothing here is set up, and nothing has been bought.** Written 2026-12-30. Prices were read on the companies' own pages that day, in US dollars, without tax. Check them again before paying.

[deploy.md](../deploy.md) is the full checklist of what a safe server needs. This plan picks where to put it, what it costs, and the order to do it in.

## Summary

**Recommended: DigitalOcean, for about $25 a month, plus a domain for roughly $10 to $15 a year.** It's the cheapest of the three compared here that keeps 7 days of database backups. Invite only yourself first, then family, then anyone else.

Two things have to be built before that can work (section c). The most important: on DigitalOcean, the site would think that every visitor has the same address, so 20 wrong passwords, from anyone at all, would stop everyone from signing in for 15 minutes.

## Decisions for Josh

| # | Question | Recommended | Why |
|---|---|---|---|
| 1 | Which host? | **DigitalOcean App Platform** and its PostgreSQL | Section a |
| 2 | Is about $25 a month all right, before anyone pays you? | **Only when you want others to use it.** Your Mac is free | It's about $300 a year |
| 3 | Which domain, and where? | **Cloudflare Registrar, a `.com`,** after checking the name | It [doesn't add a markup](https://www.cloudflare.com/products/registrar/). The working name hasn't been screened for trademarks |
| 4 | Your real data: move it, or start fresh? | **Start fresh.** Keep your own Security Hub on your Mac | Nothing real is at risk on day one. There's also no tool that moves SQLite data to PostgreSQL |
| 5 | Where do the off-site backups go? | **Your Mac, once a week,** encrypted | Free, and a different company from the host. Section e |
| 6 | Who may sign up? | **Only people with your link** (`SIGNUP_MODE=invite`) | As decided for the beta |
| 7 | Error reports (Sentry)? | **Not for the first month.** Use the host's log and an "is it up?" check | It's another company that receives data, and it isn't built |
| 8 | Who else can get in, if something happens to you? | **One person you trust, with a sealed envelope** | Others' data will depend on it |

## a) Where to host it

What we need: one small server that's always on, PostgreSQL 17 with backups that go back at least 7 days, and HTTPS.

| | DigitalOcean | Render | Fly.io |
|---|---|---|---|
| Server, 1 GB of memory | [$10](https://docs.digitalocean.com/products/app-platform/details/pricing/) | No 1 GB size: [$7 for 512 MB, $25 for 2 GB](https://render.com/pricing) | [$6.70](https://fly.io/docs/about/pricing/) |
| PostgreSQL, 1 GB of memory | [$15.15](https://www.digitalocean.com/pricing/managed-databases) | $19 | [$38](https://fly.io/docs/mpg/) |
| Storage for it | $0.215 per GB | $0.30 per GB | $0.28 per GB |
| Plan fee | None | $25 for 7 days of backups. The free plan keeps 3 | None |
| How far back backups go | [7 days](https://docs.digitalocean.com/products/databases/postgresql/how-to/restore-from-backups/) | 3 or 7 days | 10 days |
| **A month, with 10 GB of storage** | **About $25 to $27** | **About $54** (512 MB server) | **About $48** |

- **Render on its free plan** is about $29, or about $16 with the smallest database, but only goes back 3 days. Our checklist asks for 7.
- **Fly.io's $4 database** has 256 MB of memory and is meant for development. Fly also has a monthly free allowance that would lower its total a little.
- **Why 1 GB:** checking a password takes 64 MB for a moment, on purpose. The site itself used about 190 MB when measured today. 512 MB would work for a few people, with little to spare.
- **A plain rented server** can cost less, but then you install security updates, HTTPS and the database yourself. Not recommended for other people's data.

**What else it costs:** email is free on [Resend](https://resend.com/pricing) up to 3,000 a month and 100 a day. The domain is roughly $10 to $15 a year for a `.com` (an estimate: Cloudflare's page doesn't show it).

## b) "Fix before deploy" checklist

From [status.md](../status.md), plus what today's work found. "PR" means that it's written and tested, but not merged.

**Must be done first**

- [ ] The command that makes a server's key: PR #74
- [ ] Dates in the evening (UTC): PR #72
- [ ] More than 50 devices, and links that look broken when the server can't be reached: PR #73
- [ ] Limits on what strangers can send, and safer error messages: PR #90
- [ ] **The visitor's real address on DigitalOcean:** not built (section c, 1)
- [ ] **A recipe for building the server:** not built (section c, 2)
- [ ] Many wrong passwords sent at the same instant get more than 5 tries: not built. It touches sign-in, so it needs your OK
- [ ] `PRIVACY_CONTACT_EMAIL`, and a privacy page that matches the real setup
- [ ] Time limits for data: [its own plan](retention.md). The audit log's addresses matter most

**Before strangers can sign up** (not needed for you and family)

- [ ] Someone can be kept out by typing 5 wrong passwords for their email every 15 minutes
- [ ] Creating an account says when an email is already taken
- [ ] The privacy page read by someone qualified, and an independent security review

**Already done:** account emails that reach the wrong person, codes in the log, and the limits' IPv6 and memory problems (see status.md).

## c) What has to be built first

Three small PRs. None needs a migration.

1. **The visitor's real address.** The sign-in limits, sign-in history and "Was this you?" all use it. DigitalOcean puts it in [a header of its own](https://docs.digitalocean.com/support/where-can-i-find-the-client-ip-address-of-a-request-connecting-to-my-app/), `do-connecting-ip`, and puts its own server's address in the usual one. The app only reads the usual one. So everyone would look like one person: 20 wrong passwords in 15 minutes, from anyone, and nobody can sign in for a while.
   - **Don't "fix" this with `--forwarded-allow-ips '*'`.** The app would then believe the first address in the usual header, and on hosts that pass that header on, visitors can write anything there.
   - Wanted: a setting that names the header, off unless set, and only on a shared server.
   - The test: a made-up address from a visitor is never believed.
2. **A recipe (a `Dockerfile`)** that builds the website and runs the server as an ordinary user, with one process. CI builds it, so it can't quietly break. It also needs exact versions of the Python packages. Today they're ranges, so two builds can differ.
3. **"Is it healthy?" that includes the database.** `/api/health` says ok even when the database can't be reached. A second address should say so, without any details.

## d) The first deploy, step by step

About an afternoon, most of it waiting. Do it on a day when you don't have to finish.

**Before you start:** everything under "Must be done first" is ticked, main is green, and no one has been invited.

1. **Accounts.** Make one at the host and one at the domain seller. Turn on two-step sign-in at both, and save their recovery codes. ✅ Signing in asks for a code. *These two accounts can now take over everything, so they matter as much as the key.*
2. **A spending alert** at the host, at $35. ✅ It's listed under billing.
3. **The domain.** ✅ You can see its DNS page.
4. **The database.** PostgreSQL **17** (18 is the default, and our tests use 17), the smallest size, in the region closest to you. ✅ It says it's online.
5. **Lock the database.** Make a user and a database only for Security Hub, and allow connections only from the app. ✅ Connecting from your Mac is refused.
6. **The key.** On your Mac: `python -m app.manage key for-server`. Save it in your password manager, and print a copy. ✅ The command says that the saved copy is right. *Lose this key and the encrypted parts are gone for good.*
7. **The app.** Connect it to the GitHub repository. **One** server, no automatic scaling, and **no automatic deploys**. ✅ It builds. It won't start yet, and that's right.
8. **Settings,** all in the host's secret store: `DATABASE_URL`, `SECURITY_HUB_DATA_KEY`, `SECURITY_HUB_HOSTED=1`, `SIGNUP_MODE=invite`, `COOKIE_SECURE=1`, `SECURITY_HUB_URL`, `PRIVACY_CONTACT_EMAIL`, and the visitor's address setting from section c. ✅ The secret ones show as dots.
9. **Set up the empty database,** once, from the host's console: `alembic -x i-have-a-snapshot=yes upgrade head`. ✅ `alembic current` ends in `(head)`. ✅ `SELECT lower('É')` gives `é`.
10. **Start it, and make your account straight away.** ⚠️ Until the first account exists, **anyone who finds the address can make it.** Then run `python -m app.manage list-users`. ✅ It lists one person: you. If not, stop, delete the database, and start again from step 4.
11. **Make yourself the admin:** `python -m app.manage make-admin` and your email. ✅ The Admin page appears.
12. **Turn on two-step sign-in,** and save the recovery codes. ✅ Signing in again asks for a code.
13. **Connect the domain.** ✅ `https://` shows a padlock, and `http://` changes to `https://` by itself.
14. **Is your address right?** Sign in from your phone with Wi-Fi off. ✅ Recent sign-ins shows two *different* addresses, and neither belongs to the host.
15. **Check it from outside.** Run Domain check on it. ✅ No problems with HTTPS or headers.
16. **Email,** when the domain is ready: add Resend's records, set `EMAIL_MODE=smtp`, and use **Send me a test email**. ✅ It arrives, and not in spam. Until then, "Forgot your password?" can't reach anyone, so don't invite people yet.
17. **Practise the bad day** (section e). ✅ You restored a copy, and could read an encrypted answer in it.
18. **Wait a week, using it with made-up data.** Then invite one person.

**If a step's ✅ doesn't happen, stop there.** Nobody depends on it yet, and that's the best time to be stuck.

**HTTPS that browsers remember.** The site tells browsers to only ever use HTTPS, for a year. If HTTPS then breaks, people can't get in. Safer: a day at first, then a week, then a year. That needs a setting, which can go in PR 1.

## e) Backups, and practising

| Copy | Where | How often | Protects against |
|---|---|---|---|
| The host's own | The same company | All the time, 7 days back | A mistake, a bad upgrade |
| Yours | Your Mac, encrypted | Weekly at first | Losing the host account, or a billing problem |
| The key | Password manager and paper | Once, and after each change | Losing the key. **Never next to a backup** |

- Names, emails and what people type are readable in a backup, even though the sensitive parts aren't. So your copy has to be encrypted as a whole. The Mac's own encrypted disk images (Disk Utility) can do that without installing anything. Making the copy needs PostgreSQL's own tools.
- Keep 4 weekly copies, then delete the oldest. **The privacy page must mention them.** Someone who deletes their account stays in them for up to 4 weeks.
- **Practise before inviting anyone, and every 3 months:** restore into a *new* database, start a copy of the site on it, and read one encrypted answer. Write down how long it took. Then delete the copy.

## f) Knowing when it's broken

1. **An outside "is it up?" check** every 5 minutes on the health address, with an email to you. There are free ones. It needs an account, so you choose.
2. **The host's alerts** for restarts, memory and a full database.
3. **Once a week, 5 minutes:** the log for `Leaked-password check unavailable` and errors, failed sign-ins, and the bill.
4. **Once a month:** update packages, let CI pass, deploy.

## g) Changing it later

- **Every deploy starts the site again.** Nobody is signed out, but someone in the middle of a two-step sign-in starts over, and the limits on wrong passwords begin again. Don't deploy ten times a day.
- **Hosts often start the new copy before stopping the old one.** For a moment, two run. That's fine for a normal change.
- **It isn't fine for a migration.** Follow [Upgrading the database](../deploy.md#upgrading-the-database): snapshot, rehearse, stop, apply, check. Find out how to stop the site at the host *before* you need it.
- **To go back:** the previous version can be started again, but only if there was no migration in between. Otherwise, restore the snapshot.

## h) What could go wrong

| Risk | What stops it |
|---|---|
| Someone gets into the host account | Two-step there, a password used nowhere else, and few people with access |
| Someone else makes the first account | Step 10 |
| The key is lost | Two copies, checked in step 6 and in every practice |
| A surprise bill | The spending alert, and no automatic scaling |
| The host has a bad day | Your weekly copy, and a practised restore |
| Everyone shares one address | Section c, 1, and step 14 |
| You're away and it breaks | The site is down, and nothing is lost. Tell people so before inviting them |

## i) What it must not do

- Hold anyone's real data before step 17 has worked
- Use the key, database or settings from your Mac
- Say "secure" or "certified" anywhere. No one independent has reviewed it
- Run more than one server. The limits are in memory, and each would count by itself
