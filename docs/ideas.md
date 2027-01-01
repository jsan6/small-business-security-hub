# Ideas

> **2026-12-30:** built: 1 to 11, 13 to 15, 18 to 20, and 22 to 24 (PRs #70 to #99). Number 12 turned out to be there already: both checkers say when a system no longer gets security updates. Waiting for a decision: 16 (who has access to what), 17 (a "view only" role), and the part of 21 about undoing a deletion.

A hunt for what's missing, confusing or worth adding, done on 2026-12-30. **Nothing here is built or decided.** It's a list to choose from.

It was done by comparing every server action with the pages, reading the code for dead ends, and walking through every page as a brand-new person, on a computer-sized and a phone-sized screen. That was on a throwaway copy with made-up data. Phone sizes were tried in a desktop browser, not on a real phone.

Already planned things are left out: Bad Day Mode, the welcome walkthrough, passkeys, time limits for data, deploying, the offboarding checklist, policy templates, a tamper-evident audit log, and the notice before a workspace is deleted.

**Effort:** S is up to about a day, M a few days, L a week or more.

## ★ The top 5

1. ★ **The checklist shouldn't answer itself.** Every item opens with "In place" already chosen (idea 1).
2. ★ **Don't say "Nothing urgent" to someone who hasn't started** (idea 2).
3. ★ **Tell people about a sign-in from a new device** (idea 3).
4. ★ **Plain words, and one list of devices, for households** (idea 4).
5. ★ **"Show me how" on each checklist item** (idea 5).

The first two are small, and they matter most: they can make someone think they're safer than they are.

## All ideas, ranked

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

## a) Missing buttons

Every function the web app has for talking to the server is used somewhere. **Deleting a risk already has its button** (Risk Register, the bin at the end of the row). These server actions have none, or only part of one:

| Server action | What's missing | Where it would go | Safe to add? |
|---|---|---|---|
| `PATCH /risks/{id}` | Only the status can be changed. The title, description, likelihood, impact and proposed fix can't | A pencil next to the bin in the Risk Register, opening the same form as "Add Risk" | Yes. It's already checked and logged |
| `PATCH /users/{id}` with a name | Owners can rename someone on the server, but there's no button | Account → People, next to each name | Yes, for owners. Changing **your own** name needs a small server change |
| `GET /assets/{id}` | Nothing uses it | None needed: the list already has everything | Leave it |

The rest without a button are used by the computer checker, by links and downloads, or by the hosting service's health check.

## b) Dead ends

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

## c) Walking through as a new person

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

## d) What was left out on purpose

These came up and don't fit "monitor strongly, act lightly": locking or wiping a device from here, reading messages to spot scams, watching web browsing, and scanning the home network. They need access that Security Hub promises not to have.

**Update, 2026-12-31:** looking for devices on the home network turned out not to need that access, so it's being built (the [plan](plans/network.md)). A Mac can find what's connected without administrator rights, without reading traffic and without signing in to anything. The other three stay out. The ideas for later are in that plan, under "Later".
