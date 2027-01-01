# Plan: how long data is kept

**A plan only. Nothing here is built, and nothing is deleted.** Written 2026-12-30.

## Summary

Some data is kept forever today: the audit log, old domain checks, score history, usage numbers, used-up links, and sessions nobody closed. Old data has little use and some risk: whatever isn't there can't be stolen. The plan is to delete it on a schedule, **starting with what nobody would miss,** and with a dry run that only counts before anything is deleted.

Deleting can't be undone, so each step has its own PR, and the first one deletes nothing.

## Decisions for Josh

| # | Question | Recommended | Why |
|---|---|---|---|
| 1 | How long is the audit log kept? | **1 year** | Long enough to look back at "who changed this last spring?" |
| 2 | Can a business choose longer? | **Not at first.** Offer the CSV download before entries go | Some may have to keep records longer. If one asks, add the choice then |
| 3 | How long do audit entries keep an address and browser? | **90 days, for every kind of entry** | Sign-ins already work this way. It's the most personal part, and of little use later |
| 4 | Score history? | **2 years, then one point per month** | Security Wrapped and the chart keep working. A gap would look like a fault |
| 5 | Old domain checks? | **The newest 20 for each domain** | The same as phones. If you check weekly, that's about 5 months |
| 6 | Usage numbers? | **13 months** | Enough to compare with a year ago |
| 7 | Used, expired and cancelled links and codes? | **30 days. Pairing codes: 1 day** | They no longer work. 30 days answers "did they use my invite?" |
| 8 | Feedback? | **1 year after it's marked resolved** | Unresolved feedback stays |
| 9 | Should your own copy at home do this too? | **Yes, but only after you turn it on** | It's your data on your disk. Nothing should disappear because of an update |
| 10 | When does the first real deletion happen? | **30 days after people have been told** | They can download first |

## a) What's kept, today and after

| Data | Today | Recommended | Who'd notice |
|---|---|---|---|
| Expired sessions | Until someone tries to use one | Removed by the hourly job | Nobody |
| Pairing codes | Forever | 1 day after they stop working | Nobody |
| Invites, sign-up links | Forever | 30 days after they stop working | Owners and the admin: old rows leave the list |
| Usage numbers | Forever | 13 months | The admin: "in total" would then mean the last 13 months. The page must say so |
| Domain checks | Forever | Newest 20 per domain | Someone who looks far back in a domain's history |
| Audit log: address and browser | Forever, except sign-ins | 90 days | Owners, when looking at old entries |
| Audit log: entries | Forever | 1 year | Owners. **Also Security Wrapped** (section c) |
| Score history | Forever | 2 years, then one a month | Nobody, if done as in decision 4 |
| Feedback | Until the admin deletes it | 1 year after it's resolved | The admin |

**Not changed:** the risks, tasks, devices and answers people typed in. Those are the product, and only people delete them. Also unchanged: records that a workspace was deleted (no names in them), and the limits that exist already: sign-ins (90 days), unknown emails (30 days), computer reports (90), phone checks (20), Bad Day answers (30 days, PR #82), and backups.

## b) How it works

- **One list, in one file:** each kind of data, its limit, and why. The deleting, the privacy page and the "what's kept" text all read that list, so they can't disagree.
- **The hourly job that exists already** does the work, a few hundred rows at a time, so the site never stops for it.
- **Off by default on your own Mac** (decision 9).
- **Never a surprise.** An owner sees it on the Account page: "Audit entries older than a year are removed. The next go on 3 March (214 entries). Download them."
- **It leaves a trace.** One audit entry per day at most: "Removed 214 audit entries from before 3 March 2027, as set by the time limits." No content.

## c) What depends on old data

Found by reading the code. Each needs a test before anything is deleted:

1. **Security Wrapped** counts closed risks, improved checklist answers and who finished most from the audit log, and finds its first month from the oldest entry. With a 1-year limit, months from before then would show less than they did. **It should offer only months that are still complete.**
2. **The score chart** needs the last point *before* its window to know where the line starts. The limit must always leave one.
3. **"The month is ready" in the bell** checks whether there was anything before the month. That still works, as long as one older point is left.
4. **The Domain check page** shows a short history for each domain. Today it shows up to 100, so with 20 the history gets shorter, and the page must be changed to match.
5. **Usage events that count once per workspace** ("finished the guide"). If the old one is deleted, the next would be counted again. Keep those, or remember that they happened.
6. **Backups still contain deleted data** until they're replaced: about a week for the daily ones, and longer for the ones made by hand. The privacy page says so already, and has to go on saying it.

## d) Small PRs, in order

| PR | What | Deletes? | Migration | Hand test |
|---|---|---|---|---|
| 1 | The list, and a page and command that only **count** what would go | **No** | No | Quick |
| 2 | Expired sessions, used-up links and codes | Yes: things that no longer work | No | Quick |
| 3 | Address and browser cleared from all audit entries after 90 days | Clears two fields | No | Quick |
| 4 | Domain checks and usage numbers | Yes | Maybe, for point 5 above | Quick |
| 5 | Wrapped offers only complete months. Score history is thinned out | Yes | No | Medium |
| 6 | The audit log after a year, with the notice and the download | Yes | Yes: when an owner was told | Medium |

PR 1 is useful by itself: it shows whether the numbers are big enough to matter. **Run it on your real database (it only reads) before deciding the rest.**

## e) What could go wrong

| Risk | What stops it | The test |
|---|---|---|
| It deletes too much | Limits only come from the list. A limit under 30 days is refused, except for expired sessions and pairing codes | One row a minute too young and one too old, for every kind |
| It deletes in the wrong workspace | The same rules as every other query | Two workspaces, in both directions |
| The clock is wrong, and everything looks old | If one run would remove more than half of a table, it stops and writes to the log | A clock set 5 years ahead deletes nothing |
| Nobody knew | The notice, the download, and 30 days | Without a notice, nothing is deleted |
| Wrapped shows false numbers | Only complete months | A month that's partly gone isn't offered |
| It needs undoing | It can't be. That's why the order is what it is. A backup is made first | – |

## f) What it must not do

- Delete anything that someone typed in
- Start by itself after an update
- Say that data is "gone" while it's still in backups
- Promise that this meets a law. How long a business must keep records depends on where it is and what it does
