# Launch plan

**A plan only. Nothing here is set up, bought or online.** Written 2027-01-01. It says what has to be true before people Josh doesn't know can sign up, and what it costs. The steps for the first server are in [the first deploy](plans/first-deploy.md), and the full checklist for a safe one is in [deploy.md](deploy.md).

## The short answer

**Not yet.** The app works, and its tests pass. But it has never run on a public server, two things a server needs aren't built, and nobody independent has looked at its security.

Go in four steps, and only take the next one when the list for it is done:

| Step | Who can use it | Where the data is |
|---|---|---|
| **1. Now** | You, and people in your home | Your own computer |
| **2. A server with made-up data** | Only you | The server, and nothing real on it |
| **3. People you know, with a link** | Family and friends, up to about 10 | The server |
| **4. Strangers** | Anyone with the address | The server |

## What must be true

### Before step 2: a server with made-up data

- [ ] **The visitor's real address is read correctly.** Not built. Many hosts put it in a header that the app doesn't read. Then everyone looks like one person, and 20 wrong passwords from anyone keep everyone out for 15 minutes ([details](plans/first-deploy.md#c-what-has-to-be-built-first))
- [ ] **A recipe that builds the server** (a `Dockerfile`), built by CI too. Not built. The exact versions of every Python package are already fixed (#104). The recipe must copy `docs/help` as well, because the help pages are made from it
- [ ] **A health check that includes the database.** Not built. Today `/api/health` says ok even when the database can't be reached
- [ ] **HTTPS remembered for a day at first,** not a year, until it's proven to work. Needs a small setting
- [ ] The host and the domain are chosen, with two-step sign-in on both accounts

### Before step 3: people you know

- [ ] Step 2 ran for a week without a surprise
- [ ] **A backup was restored on the server, and an encrypted answer could be read in it.** On a home computer this was practised on 2027-01-01, with the file damaged, emptied and deleted. On PostgreSQL nobody has done it yet
- [ ] The server's key is in a password manager and on paper, and not next to a backup
- [ ] Email arrives, and not as spam. Without it, "Forgot your password?" can't help anyone
- [ ] `PRIVACY_CONTACT_EMAIL` is set, and the privacy page matches the host, the email company and your own copies of the backups
- [ ] [Time limits for old data](plans/retention.md) are decided and built. Today most of the audit log is kept forever, with addresses
- [ ] Sign-up is by link only (`SIGNUP_MODE=invite`), and the first account is yours
- [ ] Everyone is told that it's a test, that it may be down, and how to delete everything

### Before step 4: strangers

- [ ] **An independent security review,** and its serious findings fixed. Our own reviews and [threat model](threat-model.md) don't replace it: we look where we already thought of looking
- [ ] **The privacy page and the terms read by a lawyer.** There are no terms yet
- [ ] **Signing up sends a code to the address first** ([plan](plans/sign-up-with-a-code.md)). Today, being refused is a hint that someone has an account
- [ ] **Nobody can keep you out by typing wrong passwords for your email.** Today 5 in 15 minutes do that. Accepted for now, not for strangers
- [ ] **The checker is signed** ([plan](plans/sign-the-checker.md)). Strangers are asked to paste a command, and the checker comes from the server. Someone who took over the server could send a bad one
- [ ] Someone answers the email address within a few days, including "I lost my phone and my codes" and "there's a security problem"
- [ ] Private security reports are on at GitHub (Settings, Security)
- [ ] You know what to do when data gets out: who to tell, how fast, and what the law says. Ask the same lawyer
- [ ] Someone else can get in and turn it off, if you can't
- [ ] Ten people who aren't good with computers got through the first five minutes without help ([how to watch them](user-testing.md))
- [ ] Someone who uses a screen reader every day has tried it
- [ ] The name is checked for trademarks

## HTTPS

Without HTTPS, anyone on the same Wi-Fi can read a password. So the server has no other way in.

- The host makes the certificate and renews it. All three hosts below do that.
- `http://` changes to `https://` by itself, and `COOKIE_SECURE=1` keeps the sign-in from ever going over the open line.
- The app tells browsers to only use HTTPS. Once a browser remembers that, a broken certificate means that nobody gets in. So: a day first, then a week, then a year.
- **Proof, not hope:** run Security Hub's own Domain check on it, and turn on the certificate watch. It warns 3 weeks before one runs out.

## Where, and what it costs

Read on the companies' own pages on 2026-12-30, in US dollars, without tax. [The comparison](plans/first-deploy.md#a-where-to-host-it) has the sources. Check again before paying.

| | A month | Database backups go back | Good to know |
|---|---|---|---|
| **DigitalOcean** (recommended) | **About $25 to $27** | 7 days | The cheapest of the three with a week of backups |
| **Fly.io** | About $48 | 10 days | The small server is cheap, its managed database isn't |
| **Render** | About $54 | 7 days | $29 on the free plan, but then only 3 days back |
| **Your own computer** | Nothing | Your own copies | Only for your home. Don't open it to the internet |

On top of that:

| | Cost | When |
|---|---|---|
| The domain | Roughly $10 to $15 a year (an estimate) | Step 2 |
| Email | Free up to 3,000 a month | Step 3 |
| Signing the Mac checker | $99 a year, if it goes through Apple. Our own key needs no fee | Step 4 |
| Leak alerts for email addresses | $4.39 a month, paid for a year at once. Off today | Your choice |
| A security review, and a lawyer | **Not known.** Ask for two offers each before setting a date | Step 4 |

So the first months cost **about $25 to $27 a month, plus the domain**. The review and the lawyer are what make step 4 expensive, not the server.

## Backups

| Copy | Where | Protects against |
|---|---|---|
| The host's own, 7 days back | The same company | A mistake, or a bad update |
| Yours, once a week, encrypted | Your Mac: another company, another place | Losing the host account |
| The key | Password manager, and paper | Without it, no backup can be fully read |

- Restore one into a **new** database before inviting anyone, and every 3 months. Write down how long it took.
- Someone who deletes their account stays in the backups until they're replaced: up to 4 weeks with four weekly copies. The privacy page has to say so.
- The app's own backup button works only on a home computer. On a server it's hidden, because a backup holds everyone's data.

## The day something goes wrong

Decide this before step 3, and keep it on paper:

1. **How you find out:** an outside check every 5 minutes, the host's alerts, and the contact address.
2. **How you stop it:** where the off button is at the host. Down is better than leaking.
3. **Who you tell:** the people who use it, in plain words, even when you don't know everything yet.
4. **How you go back:** the last snapshot and the version before. Practised, not guessed.

## Decisions for Josh

| # | Question | Recommended |
|---|---|---|
| 1 | Is about $25 a month all right before anyone pays? | Only once someone outside your home wants to use it |
| 2 | Which host? | DigitalOcean |
| 3 | How long is old data kept? | The table in [the plan](plans/retention.md) |
| 4 | Apple's signing, or our own key? | Our own key first ([why](plans/sign-the-checker.md)) |
| 5 | When do you ask for offers for a security review? | When step 3 starts. It may take a while to get one |

## What we won't do

- Move real data from your Mac to the server. Start fresh there.
- Run more than one server. The limits on wrong passwords are kept in memory, and each would count by itself.
- Say "secure" or "certified" anywhere before someone independent has said so.
