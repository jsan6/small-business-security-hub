# Plan: "Welcome to Security Hub"

**A plan only. Nothing here is built.** Written 2026-12-30.

## Summary

The first five minutes after making an account. Four short screens, each with one thing to do, and every one can be skipped: **make your account safe, check this device, answer three questions, see where you stand.** It does real work, so there's nothing to learn first and no tour of the menus.

Today a new person lands on the Overview, with a "Getting started" box that says to list devices, go through 19 or 21 questions, and plan fixes. That's correct, but it's a lot of work before anything useful happens.

## Decisions for Josh

| # | Question | Recommended | Why |
|---|---|---|---|
| 1 | Who sees it? | **Anyone's first sign-in,** in a shorter form for people who were invited | An invited member can't set up the workspace, but has an account and a phone |
| 2 | Must two-step sign-in be turned on? | **No. Ask once, clearly, and allow "Later"** | Making it a rule changes signing in. It's also hard to do at the same time as everything else |
| 3 | Show a score at the end? | **No. "3 of 19 answered", and the first thing to do** | A score from 3 answers isn't true yet, and we've just stopped doing that (PR #70) |
| 4 | Which three questions? | **Two-step on your email, a password manager, backups** | They matter most, and nearly everyone knows the answer |
| 5 | Does it replace "Getting started"? | **No, it comes before it.** The box stays for the longer work | The box is already good at the second hour |
| 6 | Offer made-up example data? | **No** | Someone will mistake it for their own, and it has to be cleaned up |

## a) The screens

A thin line at the top shows "2 of 4". **Skip this** and **Finish later** are always there. On a phone, each fits without scrolling.

**1. Welcome, Sam.**
> Let's do three useful things. It takes about 5 minutes, and you can stop at any time.
>
> Security Hub guides and checks. It can't see your passwords, files or messages, and it doesn't change anything on your devices.

[ Start ] · Skip for now

**2. Make this account safe.**
> This will hold a list of your weak spots, so it needs a good lock. Two-step sign-in asks for a code from your phone as well as your password.

[ Turn it on ] · Later

It opens the setup that exists today, and comes back here. "Later" puts one reminder in the bell, after 7 days. If email is set up, it also says "We sent a code to your email" with a box for it.

**3. Check the device in your hand.**
- **On an iPhone, iPad or Android phone:** the phone check that exists today. 5 to 8 taps.
- **On a Mac or Windows PC:** the choice between the checker (one command to paste) and "I'd rather not paste anything", which adds the computer to the list by name. Above it is the scam warning from PR #84.
- **Can't tell which it is?** Ask. The browser's guess is only what's offered first.

**4. Three quick questions.**
> Is two-step sign-in on for your email? · Do you use a password manager? · Is there a backup of what you'd hate to lose?

Yes, partly, no, or not sure. They're saved as normal checklist answers. Nothing is chosen in advance, and "not sure" is a fine answer.

**5. Here's where you are.**
> You've answered 3 of 19, and your iPhone has been checked. That's a start, not the whole picture.
>
> **Do this first:** turn on two-step sign-in for your email. [ Show me how ]
>
> When something goes wrong, **I think I got hacked** is always at the bottom of the menu.

[ Go to my Overview ]

**For a member who was invited:** 1, 2 and 3 only. The first says whose workspace it is, and what others there can see: "Alex can see your devices and their checks. Nobody here can see your password." If a temporary password has to be changed, that comes first, as it does now.

## b) How it works

- **It uses the parts that exist:** two-step setup, the phone check, pairing, checklist answers, and "Show me how". It adds the frame around them. If one changes, the walkthrough changes with it.
- **It remembers where you were,** for each person: not started, which screen, finished or skipped. That's one small column on the account, and a migration. (Keeping it in the browser would show it again on every new device.)
- **People who already have an account never see it.** The migration marks them all as finished.
- **It can be opened again** from the Account page.
- **It counts, without names:** started, finished, and which screen people left from. The admin sees totals only, as with the guide today.
- **Nothing gets in the way.** If the server can't be reached, it goes to the Overview. It's never between someone and "I think I got hacked".

## c) What could go wrong

| Risk | What stops it | The test |
|---|---|---|
| It feels like homework | Four screens, one thing on each, skip everywhere | Someone new finishes in under 5 minutes, without help |
| Someone thinks they're done and safe | The last screen says what's not answered yet | No screen says "safe", "secure" or "protected", or shows a score |
| Two-step setup breaks halfway | It's the same setup as today, which only counts once a code has worked | Leaving halfway: signing in still works without a code |
| Locked out after turning it on | The recovery codes are shown, as today, and the walkthrough asks if they're saved before it goes on | Going on without answering isn't possible |
| Existing people are bothered | The migration | Every existing account goes straight to the Overview |
| An invited member sees owner things | A separate, shorter list | A member never gets a screen that the server would refuse |
| It hides an emergency | The hacked link is on every screen | Present on all of them |

## d) Small PRs

| PR | What | Migration | Hand test |
|---|---|---|---|
| 1 | The frame, the welcome, two-step, and the last screen. Remembered per person | **Yes,** one column | Quick |
| 2 | Check this device | No | Medium |
| 3 | Three questions, and "do this first" | No | Quick |
| 4 | The shorter one for invited members, and counting | No | Quick |

**Build it after** today's PRs are merged: it needs the honest checklist (#70), "Show me how" (#78), household words (#79), the calmer start (#84) and Bad Day Mode (#80 to #83).

## e) Hand test (after PR 3, on a throwaway copy)

1. Make a new account on your iPhone. ✅ "Welcome", and not the Overview.
2. Tap **Start**, then **Later** on two-step. ✅ It goes on, and doesn't ask again today.
3. Do the phone check. ✅ It knew that it's an iPhone.
4. Answer the questions, one of them with **Not sure**. ✅ The last screen says "3 of 19", and shows no score.
5. Close Safari halfway through another new account, and sign in on the Mac. ✅ It carries on from the same screen.
6. Sign in with an old account. ✅ Straight to the Overview.
7. **The real test:** give it to someone in your family, and say nothing. Watch where they stop.

## f) What it must not do

- Block anyone from using the site
- Make two-step sign-in, email or pairing a condition
- Point at menus with arrows, or explain what they could simply try
- Show made-up data, or a score that isn't earned
- Send anything anywhere, or ask for a phone number
