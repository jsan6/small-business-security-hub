# Ideas

**Nothing here is built or decided.** It's a list to choose from. The newest hunt comes first. The one of December 30 is below it, and most of that is built by now.

**Effort:** S is up to about a day, M a few days, L a week or more.

## Second hunt, 2027-01-01

Done by reading every page again as someone who isn't technical, and by filling a throwaway copy with 200 devices, 100 accounts and 10 people. Made-up data only. Nobody outside was asked, so "who it helps" is a guess until real people try it.

### ★ The top 5

1. ★ **Stop building for a while, and watch three people use it** (idea 1).
2. ★ **A home page with one thing on it** (idea 2).
3. ★ **"Which device is this?", guided** (idea 3).
4. ★ **Sign the checker** (idea 4).
5. ★ **Prove the email address before watching it for breaches** (idea 5).

### All ideas, ranked

| # | Idea | Who it helps | Value | Effort | Risk |
|---|---|---|---|---|---|
| 1 ★ | **Watch three people use it.** A parent, a shop owner, a friend. Give them one task ("find out if your phone is safe") and stay quiet. There are now 13 or 14 pages in the menu, and nobody outside the project has used them | Everyone | High | S | None. It may show that some pages should go |
| 2 ★ | **A home page with one thing on it.** The Overview has a score, a fortress, tasks, "what to do next", getting started and a bell. All of them suggest something. Pick the single most useful next step, show that, and fold the rest | Family | High | M | Medium. It needs one honest order across network, accounts, devices and the checklist |
| 3 ★ | **"Which device is this?", guided.** Unplug one, scan again, and the page says which one went away. In the first real tests most unknown devices announced nothing, so better guessing can't help them | Everyone with a Mac | High | M | Low. In the [network plan](plans/network.md) too |
| 4 ★ | **Sign the checker.** Today a taken-over server could offer a bad checker at the next install or update. The README says so. A signature made somewhere else closes that gap | Everyone | High | M | Medium. Losing the signing key must have a way back. Apple's own signing costs $99 a year |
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

### Found while looking, and already fixed

- The bell asked the database 637 questions in a workspace with 100 computers and 100 phones (#152).
- Finding one device meant scrolling up to 165 phone screens.
- Households were sent to "Asset Inventory" and "Devices", names that aren't in their menu.
- Account said that everyone can see and edit all records. Some are private now.

### What not to build

- **More pages.** The next version should have fewer.
- **Reading messages, browsing or location,** locking or wiping devices, or signing in to someone's accounts. Security Hub promises not to have that access.
- **A promise.** "You're safe" can't be true.

## First hunt, 2026-12-30

Most of these are built, or wait in an open pull request. Left from this list: 9 (when "Getting started" ticks step 3), 16 (who uses a shared account) and 17 (a "view only" role).

A hunt for what's missing, confusing or worth adding, done on 2026-12-30. **Nothing here is built or decided.** It's a list to choose from.

It was done by comparing every server action with the pages, reading the code for dead ends, and walking through every page as a brand-new person, on a computer-sized and a phone-sized screen. That was on a throwaway copy with made-up data. Phone sizes were tried in a desktop browser, not on a real phone.

Already planned things are left out: Bad Day Mode, the welcome walkthrough, passkeys, time limits for data, deploying, the offboarding checklist, policy templates, a tamper-evident audit log, and the notice before a workspace is deleted.

### ★ The top 5

1. ★ **The checklist shouldn't answer itself.** Every item opens with "In place" already chosen (idea 1).
2. ★ **Don't say "Nothing urgent" to someone who hasn't started** (idea 2).
3. ★ **Tell people about a sign-in from a new device** (idea 3).
4. ★ **Plain words, and one list of devices, for households** (idea 4).
5. ★ **"Show me how" on each checklist item** (idea 5).

The first two are small, and they matter most: they can make someone think they're safer than they are.

### All ideas, ranked

| # | Idea | Who it helps | Value | Effort | Risk |
|---|---|---|---|---|---|
| 1 ★ | **No answer chosen in advance on the checklist.** Today, opening an item and pressing Save records it as done and raises the score | Everyone | High | S | Low. One more tap per item |
| 2 ★ | **Honest empty pages.** With 0 of 19 answered, the Overview says "Nothing urgent" with a green tick, and the report says no gaps were found. Say "Start with the checklist" instead | Everyone | High | S | Low |
| 3 ★ | **A bell alert for a sign-in from a new device:** "Was this you?" Yes, or change your password. The site already notices new devices, but only shows it in the sign-in list. An email could follow | Everyone | High | M | Medium. Browser updates or a VPN could cause false alarms, so it must stay calm |
| 4 ★ | **Household words and one list.** "Asset", "criticality", "remediation" and "control" mean little at home, and devices are in two places (Asset Inventory and Devices). For households: "Things you own", "To do", "Checklist", in one list | Josh, family | High | M to L | Medium. Joining the two lists touches real records. The words alone are safe |
| 5 ★ | **"Show me how" on each checklist item:** short steps for iPhone, Android, Mac and Windows, with links to the makers' own help pages. The phone check already works like this | Family, small businesses | High | M | Low. Steps go out of date, so show when they were last checked |
| 6 | **Lists that fit a phone.** With a risk saved, the Risk Register is 886 pixels wide on a 390-pixel phone. In the Asset Inventory, Edit and Delete are off the right edge, with no hint to scroll. Show cards instead | Anyone on a phone | High | M | Low |
| 7 | **Edit a risk.** A typo or a wrong likelihood can't be corrected: only delete and start again. The server already supports it | Everyone | High | S | Low |
| 8 | **One "to do" per gap, made for you.** "Plan a fix" could fill in the title and link, and suggest a date | Everyone | Medium | S | Low |
| 9 | **"Getting started" ticks step 3 too early.** After one action it says done, right above "2 items need attention" | New people | Medium | S | Low |
| 10 | **Ask someone to do a check.** An owner picks a person and a phone or checklist item, and it shows in that person's bell | Family, small businesses | Medium | M | Low. One nudge, no nagging |
| 11 | **Change your own name.** Owners can rename people on the server, but no page offers it, and nobody can change their own | Everyone | Medium | S | Low. The audit log should show the old name |
| 12 | **"Too old for updates".** Warn when a computer's system no longer gets security updates | Everyone | High | M | Medium. The list of versions must be kept up to date, or it says something false |
| 13 | **A 10-minute check-up every 3 months:** only the items that could have changed, one per screen | Family, small businesses | Medium | M | Low |
| 14 | **"Is this a scam?"** Five questions about a message, then what to do. Nothing is pasted in or sent | Family | Medium | S | Medium. It must never say that a message is safe |
| 15 | **An emergency sheet to print:** spaces for the bank's fraud number, the carrier and recovery pages, filled in by hand and not stored | Family | Medium | S | Low |
| 16 | **Who has access to what.** A list of shared accounts and who can use them. Never the passwords | Small businesses | Medium | M | Medium. It's a map of the business, so it should be encrypted |
| 17 | **A "view only" role** for a bookkeeper or outside IT person. Today every member can change every record | Small businesses | Medium | M to L | High. It touches every permission check |
| 18 | **"What changed since last time" in the report** | Small businesses, consultants | Medium | M | Low |
| 19 | **Add a paired computer to the inventory with one tap** | Everyone | Medium | S | Low. Not needed if idea 4 joins the lists |
| 20 | **Ask "Did you copy it somewhere else?" after a backup,** and remind until it's yes | People running it at home | Medium | S | Low |
| 21 | **Undo after "Done" and after deleting.** A few seconds to take it back | Everyone | Medium | S to M | Low |
| 22 | **A shorter Overview for new people.** It's about ten phone screens long, mostly zeros. Hide the risk charts until there's a risk | Everyone | Medium | S | Low |
| 23 | **Import devices from a spreadsheet** | Small businesses | Low | M | Low |
| 24 | **Hide "Domain check" for households,** with a way to turn it on | Family | Low | S | Low |

### a) Missing buttons

Every function the web app has for talking to the server is used somewhere. **Deleting a risk already has its button** (Risk Register, the bin at the end of the row). These server actions have none, or only part of one:

| Server action | What's missing | Where it would go | Safe to add? |
|---|---|---|---|
| `PATCH /risks/{id}` | Only the status can be changed. The title, description, likelihood, impact and proposed fix can't | A pencil next to the bin in the Risk Register, opening the same form as "Add Risk" | Yes. It's already checked and logged |
| `PATCH /users/{id}` with a name | Owners can rename someone on the server, but there's no button | Account → People, next to each name | Yes, for owners. Changing **your own** name needs a small server change |
| `GET /assets/{id}` | Nothing uses it | None needed: the list already has everything | Leave it |

The rest without a button are used by the computer checker, by links and downloads, or by the hosting service's health check.

### b) Dead ends

| Where | What happens | Better |
|---|---|---|
| Risk Register | You can create a risk but not correct it | Idea 7 |
| Asset Inventory, empty | "No matching assets found." reads as if a search failed | "Nothing here yet. Add your first device", with the button |
| Overview, empty | "Nothing urgent", "Nothing overdue" and "No open tasks", with green ticks | Idea 2 |
| My tasks | "Done" acts at once with no undo. It can be reopened on the Remediation page, but nothing says so | Idea 21 |
| Checklist → Clear | It asks first, but doesn't say that the notes go too | Add it to the question |
| Many errors | "Unable to save…" or "Unable to load…" without what to do next. Pages that load data do have **Try again** | Add one next step: try again, or who to ask |
| Turning off someone's two-step | The code is typed into a plain browser box, with no paste help or second try | The same code field as everywhere else |
| Account → Weekly email, before email is set up | Two messages say the same thing, with settings names such as `EMAIL_MODE` | One plain sentence |

Deleting was checked too. Everything that deletes asks first, and removing a computer explains what happens.

### c) Walking through as a new person

| Page | Stuck, confused or worried |
|---|---|
| Create your account | Shows `python -m app.manage reset-password`. A family member would wonder if they need to know it |
| Overview | Two blue buttons do the same thing ("Start the assessment" and "Lay your first stone"), next to "Start the checklist". A yellow backup warning is the first thing you see, before you have anything to back up |
| Asset Inventory | "Register New Asset" asks for 10 things. Only the name is needed. "e.g. Office Laptop 03" at home |
| Devices | "List your devices" in Getting started leads to Asset Inventory, not here. Which one is right? |
| Devices → Add a device | Asks you to paste a long command into Terminal. It's explained well, but it looks exactly like what scam advice warns about. Say why it's all right here, and how to check |
| Domain check | "Add your business's domain" is shown to households too |
| Security Assessments | "Assess", "Evidence status" and "Custom Control" are an auditor's words. For a household, "Do you do this?" with Yes, Partly, No, Doesn't apply, Not sure |
| Checklist on a phone | 19 long cards before the end. One question per screen would feel shorter |
| Risk Register | An empty register with nothing to start from. Three or four examples to pick would help |
| Remediation | "Needs a plan" is mentioned but isn't visible until there's a gap |
| Reports | An empty report still looks finished and official |
| Account | Very long, with everyday settings and "Delete workspace" on the same page. Two-step and email could come first |
| Every page | The bottom says "MVP" and "Security documentation and risk management platform" |

**What already works well:** the checklist's questions themselves, the phone check, the reminders in the bell, and how clearly the site says what it doesn't check.

### d) What was left out on purpose

These came up and don't fit "monitor strongly, act lightly": locking or wiping a device from here, reading messages to spot scams, watching web browsing, and scanning the home network. They need access that Security Hub promises not to have.

**Update, 2026-12-31:** looking for devices on the home network turned out not to need that access, so it's being built (the [plan](plans/network.md)). A Mac can find what's connected without administrator rights, without reading traffic and without signing in to anything. The other three stay out. The ideas for later are in that plan, under "Later".
