# Plan: Bad Day Mode

**A plan only. Nothing here is built.** Written 2026-12-30. Josh agreed to all seven decisions below the same day. Ideas 1 and 2 in [docs/ideas.md](../ideas.md) come first.

## Summary

A button that says **"I think I got hacked"**. It walks a stressed person through what to do, one step at a time, most urgent first. Inside Security Hub it can do a few things for them, each with one tap and a confirm. For everything else (email, bank, Apple, Google, phone company), it says what to do and links to the official page. It guides and checks. It never changes a device from afar, and never reads files or messages.

## Decisions (all agreed by Josh, 2026-12-30)

| # | Question | Decided | Why |
|---|---|---|---|
| 1 | Should the steps also work **without signing in**? | **Yes**, as a public page with the guidance only | Someone whose password was changed can't sign in. That's when they need it most |
| 2 | Is an owner told when someone starts? | **At work: yes,** and the person is told so first. **At home: the person chooses,** with nothing chosen in advance | A business needs to know. At home, the owner could be the person they're afraid of |
| 3 | What does the owner see? | **Only that it was started, when, and whether it's finished** | Answers can be embarrassing. People stop asking for help if they're seen |
| 4 | Does "Sign out everywhere else" need the password? | **No**, but it's limited to 5 an hour, and it sends an email | In a panic, speed matters. The most a thief could do with it is annoy: the real person signs back in |
| 5 | How long is progress kept? | **30 days after the last change**, or until the person deletes it | Long enough to finish with a bank. It isn't a diary |
| 6 | Which countries' official pages? | **The US first,** with "I'm somewhere else" showing only the makers' pages and "your bank" and "your local police" | Every link has to be checked and kept up to date. A wrong one is worse than none |
| 7 | What should the button say? | **"I think I got hacked"** | It's what people say. "Incident response" isn't |

## a) Where it is, and the first screen

- **On every page:** at the bottom of the side menu, always visible, also in the phone menu. On a phone it's also at the top of the Overview, so it takes one tap.
- **On the sign-in page:** "Think you've been hacked? Start here" (decision 1).
- **After an alert:** the bell's "Was this you?" kind of reminder can open it with that answer already filled in.
- It's calm, not red. A big red button on every page would worry people who are fine.

> **You're not in trouble. Let's go step by step.**
>
> This takes about 10 minutes. You can stop and come back. We'll start with what matters most.
>
> **Are you on a phone or computer you trust?** If the problem is on this one, use another if you can.
>
> [ Start ]

At work, it also says: "Alex will see that you started this, but not your answers."

## b) Questions that pick the path

At most three, with big buttons and one question on each screen.

1. **"What happened?"** One of these:
   - I got a strange sign-in alert
   - Someone got into my email
   - Money is missing
   - My phone or computer is lost or stolen
   - I clicked something bad
   - I gave a code or password to someone
   - A message says my files are locked
   - I'm not sure
2. **"Which account?"** Only if it matters: email, bank, Apple, Google, Microsoft, Security Hub, my phone company, something else.
3. **"Can you still sign in to it?"** Yes, no, or I don't know.

More than one can be true. The most urgent goes first: **money, then email, then the phone number, then everything else.** Email matters so much because it can reset most other passwords.

## c) The steps

**Inside Security Hub**, each with one tap and a confirm:

| Step | What exists today | What's new |
|---|---|---|
| Sign out everywhere else | Only happens when you change your password | A button and a small server action |
| Change your password | Yes, needs the current one and a two-step code | A link to it. If it's been changed: "Forgot your password?" |
| Check two-step sign-in | Yes | It shows on or off, and opens it |
| Review recent sign-ins | Yes | "Was this you?" next to each one |
| Review the audit log | Yes, for owners | Members see only their own sign-ins and changes |
| Check devices again | Phones: yes, by hand. Computers: they report by themselves | Shows when each last reported. **Security Hub can't make a computer check itself**, so it shows how to do it there |

**Everywhere else**, only guidance and official links. Most urgent first:

| Path | Steps, in order |
|---|---|
| **Strange sign-in alert** | 1. Don't use links in the alert. Open the site yourself. 2. Look at recent sign-ins there. 3. Not you? Change the password and sign out other devices. 4. Turn on two-step |
| **Email taken over** | 1. Get back in on the maker's own recovery page. 2. Change the password. 3. Remove unknown devices, recovery details and **forwarding rules**. 4. Turn on two-step. 5. Then the accounts that use this email, starting with the bank |
| **Money missing** | 1. Call your bank **now**, with the number on the back of your card or in its app. 2. Ask them to stop the card or payment. 3. Write down what was taken and when. 4. Change the bank password, then the email's. 5. Report it |
| **Lost or stolen** | 1. Mark it as lost with Find My or Find Hub. 2. Call your phone company to stop the SIM. 3. Change your email password. 4. Sign out everywhere here, and remove the device from Security Hub if it won't come back. 5. Erase it only if you're sure, because you may not be able to find it afterwards. 6. Tell the police if it was stolen |
| **Clicked something bad** | 1. Did you type a password? Change it, on another device. 2. Did you type card details? Call your bank. 3. Did you install something, or let someone control the computer? Disconnect it from the internet and scan it. 4. None of these? Update your browser and phone or computer, and watch for alerts |
| **Gave away a code or password** | 1. Change that password now. 2. Sign out other devices there. 3. Was it a bank or payment? Call them. 4. Was it from your phone company? Call them: someone may be taking over your number |
| **Files are locked** | 1. Disconnect that computer from Wi-Fi and cables. **Leave it switched on.** 2. Take a photo of the message with your phone. 3. Unplug backup drives that aren't affected yet. 4. At work, tell whoever is in charge, by phone. 5. Open CISA's checklist, or get expert help |
| **Not sure** | 1. Check recent sign-ins here. 2. Check your email account's sign-ins. 3. Look at your bank account. 4. Anything strange? It takes you to that path. Nothing? It says what you checked, and what you didn't |

### Official sources

Checked on 2026-12-30. Each link is saved with the date it was last checked, and the page shows that date.

| For | Source |
|---|---|
| Apple Account | [If you think your Apple Account has been compromised](https://support.apple.com/102560) |
| Google Account and Gmail | [Secure a hacked or compromised Google Account](https://support.google.com/accounts/answer/6294825) |
| Microsoft account | [Recover a hacked or compromised Microsoft account](https://support.microsoft.com/en-us/accounts-billing/manage/how-to-recover-a-hacked-or-compromised-microsoft-account) |
| Lost iPhone, iPad or Mac | [Apple: find a lost device](https://support.apple.com/101593) |
| Lost Android device | [Google: find, secure or erase](https://support.google.com/android/answer/6160491) |
| Scams and lost money (US) | [FTC: what to do if you were scammed](https://consumer.ftc.gov/articles/what-do-if-you-were-scammed) and [ReportFraud.ftc.gov](https://reportfraud.ftc.gov) |
| Identity theft (US) | [IdentityTheft.gov](https://www.identitytheft.gov) |
| Stolen phone number (US) | [FCC: port-out fraud](https://www.fcc.gov/consumers/scam-alert/port-out-fraud-targets-your-private-accounts) |
| Ransomware (US) | [CISA: I've been hit by ransomware](https://www.cisa.gov/stopransomware/ive-been-hit-ransomware) |
| Fraud (UK, if added later) | [Report Fraud](https://www.reportfraud.police.uk), which replaced Action Fraud in December 2025 |

**No phone numbers are shown, ever.** They change, and fake ones are a common scam. It says where to find the real one: the back of the card, the bank's app, or a bill.

## d) "Here's what we noticed"

It only reads what Security Hub already has:

- **This person's own** sign-ins from the last 30 days: new devices, failed tries, and right password with a wrong code
- Changes to their password, email address or two-step
- Failing checks on their own devices, and when each last reported

The wording stays with the facts:

| Say | Never say |
|---|---|
| "A sign-in from a new device on 28 December. Was this you?" | "A hacker signed in" |
| "We didn't notice anything unusual **in Security Hub**. We can't see your email, bank or other accounts." | "You're safe", "All clear" |
| "This computer last reported 12 days ago, so we don't know how it is now." | "This computer is fine" |

If encrypted data can't be read, it says so instead of showing nothing.

## e) Saved progress and the summary

- Each step is **Done**, **Skipped** or **Not yet**, with the time. A reload, or another device, carries on at the same step.
- **"What I did and when"** can be printed or saved, for a bank, the police or an IT person. It has the date, the path, the steps with their times, and what was noticed.
- It leaves out passwords, codes, account numbers and network addresses. There's **no free text box**, so nobody can type a secret into it. The printed page has empty lines to write on by hand.
- It says at the top: "Written by the person named here. Security Hub didn't investigate or confirm it."

## f) Households and businesses

- **Owners see** "Sam started 'I think I got hacked' today at 14:10" in the bell, with "Ask how you can help". Later it says "finished". Never the path or the answers.
- **At work** it's always shown, and the first screen says so before anything starts.
- **At home** the person is asked "Do you want Pat to know?", with no answer chosen in advance. This protects people whose partner or relative controls the workspace.
- If the person starting it **is** the only owner, nobody is told, and it suggests asking someone they trust.
- **The limit:** an owner can already see the audit log. So "signed out everywhere" and "password changed" show up there as today. Starting Bad Day Mode at home without telling anyone is **not** put in the audit log.

## g) Safety

- **It can't lock the real person out.** It never turns off two-step, never changes an email address, and never deactivates an account. "Sign out everywhere else" keeps this browser signed in.
- **Nothing irreversible without a confirm.** Erasing a device happens on Apple's or Google's page, with its own warning.
- **A thief who's signed in** gains nothing: every sensitive step still needs the password, and the two-step code if it's on. They could see which path was chosen, so the first step for a Security Hub problem is signing out everywhere else. They could delete the progress, but the emails about changes have already been sent.
- **Encrypted (E4):** the path, answers and steps, in one sealed column. **Readable:** whose it is, when it started and finished, and whether an owner is told.
- **Deleted** 30 days after the last change, by the hourly job, or at once by the person. It goes with the account, and is included in "Download my data".
- **The public page** knows nothing about anyone. It stores nothing and counts nothing.

## h) How it gets built

### Risks

| Risk | How it's prevented | Test |
|---|---|---|
| Someone feels safe when they aren't | Fixed wording, always with what wasn't checked | No screen contains "you're safe", "all clear" or the like, on any path |
| A wrong or dead link | A short list of allowed official sites, each with a date | Every link is https and on the list. A page older than 180 days says that it may be out of date |
| A made-up phone number | None are shown | No path contains anything that looks like one |
| The wrong order | The order is data, with money first | Every mix of answers puts the bank before the rest |
| The owner sees private answers | The server sends owners only three facts | An owner asks for a member's, and gets nothing more |
| Told without knowing, or at home against their will | The first screen says it, and home asks | Each choice, at home and at work |
| Another workspace or member reads it | The same rules as every other table | Isolation tests, both ways |
| A stolen session makes things worse | Existing password and two-step checks. The limit on signing out | Each sensitive step without them is refused |
| Signing out everywhere signs *you* out | This browser is kept | It still works afterwards, and the others don't |
| Answers in a stolen database or backup | Sealed | Planted words aren't found in the file |
| Kept too long | The hourly job | Gone after 30 days, and not before |
| Unusable in a panic | Big buttons, one thing on each screen, plain words | Page tests at phone size. Josh's hand test |

### The migration (described only)

One new table, `bad_days`: `id`, `workspace_id`, `user_id` (deleted with the account), `started_at`, `changed_at`, `finished_at`, `owner_told` (yes or no), and `answers` (sealed). No existing table changes. The downgrade drops it. It also has to be added to the lists that `undo-encryption` and changing the key use, and a test already insists on the first.

### Small PRs

| PR | What | Migration | Hand test |
|---|---|---|---|
| 1 | The steps and links as data, and the public page | No | Short |
| 2 | The button, the questions, "what we noticed", and "Sign out everywhere else". Nothing saved yet | No | Yes |
| 3 | Saved progress, the summary, deleting it | **Yes** | Yes |
| 4 | Telling the owner | No | Short |

PR 1 is useful by itself, even if the rest waits. The "Sign out everywhere else" button would also be useful on the Account page.

### Hand test (after PR 3, on a throwaway copy)

1. On your iPhone, open the menu and tap **I think I got hacked**. ✅ "You're not in trouble. Let's go step by step."
2. Choose **Someone got into my email**, then **Google**, then **No**. ✅ The first step is Google's own recovery page, and it opens `support.google.com`.
3. Go back, and choose **Money is missing** too. ✅ The bank is now first. There's no phone number anywhere.
4. Sign in on the Mac too. On the iPhone, tap **Sign out everywhere else** and confirm. ✅ The Mac is signed out, and the iPhone isn't.
5. Close Safari and open it again. ✅ It carries on where you stopped.
6. Open the summary. ✅ It shows what you did and when, and nothing secret.
7. As a member of a business workspace, start it. ✅ It says who will know, before you start. The owner sees only that you started.
8. Finish. ✅ It says what was checked and what wasn't. It doesn't say you're safe.
9. **The real test:** give it to someone who doesn't like computers, and say nothing. ✅ They get to the first step within a minute.

## i) What it must not do

- Promise that anyone is safe, or that the problem is over
- Give legal or financial advice, including whether to pay a ransom. It links to what the authorities say
- Contact anyone for them: not a bank, not the police, not a relative
- Act outside Security Hub, or change anything on a device from afar
- Read files, messages or browsing, or ask for them to be pasted in
- Ask for a password, code or account number, except on the existing password and two-step screens
- Blame them. No "you should have"
