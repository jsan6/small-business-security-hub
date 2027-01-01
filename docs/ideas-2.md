# Ideas, second hunt (2027-01-01)

**Nothing here is built or decided.** It's a list to choose from. The [first list](ideas.md), from December 30, is mostly built by now.

**Effort:** S is up to about a day, M a few days, L a week or more.

Done by reading every page again as someone who isn't technical, and by filling a throwaway copy with 200 devices, 100 accounts and 10 people. Made-up data only. Nobody outside was asked, so "who it helps" is a guess until real people try it.

## ★ The top 5

1. ★ **Stop building for a while, and watch three people use it** (idea 1).
2. ★ **A home page with one thing on it** (idea 2).
3. ★ **"Which device is this?", guided** (idea 3).
4. ★ **Sign the checker** (idea 4).
5. ★ **Prove the email address before watching it for breaches** (idea 5).

## All ideas, ranked

| # | Idea | Who it helps | Value | Effort | Risk |
|---|---|---|---|---|---|
| 1 ★ | **Watch three people use it.** A parent, a shop owner, a friend. Give them one task ("find out if your phone is safe") and stay quiet. There are now 13 or 14 pages in the menu, and nobody outside the project has used them | Everyone | High | S | None. It may show that some pages should go |
| 2 ★ | **A home page with one thing on it.** The Overview has a score, a fortress, tasks, "what to do next", getting started and a bell. All of them suggest something. Pick the single most useful next step, show that, and fold the rest | Family | High | M | Medium. It needs one honest order across network, accounts, devices and the checklist |
| 3 ★ | **"Which device is this?", guided.** Unplug one, scan again, and the page says which one went away. In the first real tests most unknown devices announced nothing, so better guessing can't help them | Everyone with a Mac | High | M | Low. In the [network plan](plans/network.md) too |
| 4 ★ | **Sign the checker.** ([plan](plans/sign-the-checker.md)) Today a taken-over server could offer a bad checker at the next install or update. The README says so. A signature made somewhere else closes that gap | Everyone | High | M | Medium. Losing the signing key must have a way back. Apple's own signing costs $99 a year |
| 5 ★ | **Prove the email address before watching it.** Breach alerts only ask you to say that an address is yours. Send a code to it first. **Needed before strangers can sign up** and alerts are switched on | Shared servers | High | S | Low. Needs email to be set up |
| 6 | **Group the menu.** 13 or 14 entries in one list. Three groups would do: What you have, What to do, Your workspace | Everyone | Medium | S | Low. Every page test opens pages through the menu |
| 7 | **Show only what needs attention on the devices page.** With many computers, fold the ones where everything passes into one line each | Small businesses | Medium | S | Low. "Passes" must still show when the last report was |
| 8 | **Who can see what, on one page.** Accounts, guide ticks, breach alerts and the hacked guide are private in different ways. A small table under Account, for everyone | Family, small businesses | Medium | S | Low. A test should compare it with the real permissions |
| 9 | **A "view only" role** for a bookkeeper, or someone from outside. The family helper shows the way, but only for homes on a shared server | Small businesses | Medium | L | High. It touches every permission check |
| 10 | **Questionnaires in the client's own form.** Upload their spreadsheet, and get suggestions next to each question. Only from our 21 answers, never made up | Small businesses | Medium | L | Medium. Matching questions wrongly would put a false answer in front of a client |
| 11 | **Watch the domain name too.** Tell owners before the name itself runs out, not only the certificate. Losing the name means losing the website and all email | Small businesses | High | M | Medium. It asks a public registry, so it's another outside service to approve |
| 12 | **Passkeys** for signing in to Security Hub itself | Everyone | High | M to L | Medium. Losing the phone must not lock anyone out |
| 13 | **Leaving home.** The leaving checklist, for a breakup or a grown-up child: shared streaming, the router, cameras, location sharing | Family | High | M | High. It matters for safety, so the words need someone who knows this work |
| 14 | **"We moved" and "new phone" guides.** The next two in the style of "Just bought something" | Family | Medium | S | Low |
| 15 | **Say what a score of 70 means.** "Better than most" can't be said honestly. "These two things would bring it to 82" can | Everyone | Medium | S | Low |
| 16 | **Other languages.** Every sentence is written inside the pages, so this starts with moving them out | Families with parents who read another language | Medium | L | Medium. Guides link to US pages, and laws differ |
| 17 | **Other countries.** Credit freezes, Do Not Call and the three phone companies are US only. Say so at setup, and hide them elsewhere | Everyone outside the US | Medium | S | Low |
| 18 | **Print less.** The report of a full workspace is about 20 screens long. Offer one page first, details after | Small businesses | Medium | S | Low |
| 19 | **A check that our links still work.** Guides point to dozens of official pages. They were read by hand once, and pages move | Everyone | Medium | S | Low. It would contact those sites, so run it by hand, or once a month |

## Found while looking, and already fixed

- The bell asked the database 637 questions in a workspace with 100 computers and 100 phones (#152).
- Finding one device meant scrolling up to 165 phone screens.
- Households were sent to "Asset Inventory" and "Devices", names that aren't in their menu.
- Account said that everyone can see and edit all records. Some are private now.

## What not to build

- **More pages.** The next version should have fewer.
- **Reading messages, browsing or location,** locking or wiping devices, or signing in to someone's accounts. Security Hub promises not to have that access.
- **A promise.** "You're safe" can't be true.
