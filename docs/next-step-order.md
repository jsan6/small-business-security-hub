# The order of the next step

The Overview shows one thing to do. This page says how it's picked, so nobody has to guess and nobody can quietly change it: `backend/tests/test_next_step.py` compares this table with the code.

**The idea:** what may be going wrong right now comes first. Then what stands wide open. Then whatever protects the most other things. Questions and routine come last.

| # | Level | What's in it | Why here |
|---|---|---|---|
| 1 | `now` | A sign-in you didn't recognize yet, your password used without your code, your email in a new breach, someone using your helper code, someone in the workspace who started "I think I got hacked" | Somebody may be busy right now. Waiting makes it worse |
| 2 | `open` | A core protection is off on a computer or phone, a certificate that stopped or is about to, a device you said isn't yours and is still on the network | One open door is enough |
| 3 | `first` | Nothing has been checked yet: check one device | One checked device says more than any question |
| 4 | `accounts` | Two-step sign-in is off on your email, on an account you marked very important, or on Security Hub itself. Email first | Whoever reads your email can reset the passwords of everything else |
| 5 | `router` | You said that the router still has its first admin password, gets no updates, or uses an old kind of Wi-Fi security | Everything at home or in the office is behind it |
| 6 | `late` | Tasks past their date: yours, and those without an owner | You already decided that these matter |
| 7 | `repair` | Smaller things to fix on a device, a model that may have a known weakness, a risky door that's open, an app that may be affected, a new device nobody has recognized | Real, but rarely the way in by itself |
| 8 | `gaps` | Checklist items you answered with "not in place", then "needs improvement", without a plan yet. In the checklist's own order | You know about it, and nobody is on it |
| 9 | `questions` | Checklist questions without an answer | Until they're answered, we can't tell what needs doing |
| 10 | `soon` | Tasks due this week, risks nobody looked at for 90 days, a device that went quiet, a missing backup, a phone to check again | It can wait a day, not a month |
| 11 | `network` | See what's on your Wi-Fi, if you have a Mac here and haven't started | Useful, and a choice |
| 12 | `small` | Check-ups, newer checkers, your own reminders, two-step sign-in for less important accounts | When there's nothing better to do |

## Rules

- **Within a level** the most urgent reminder comes first, then the oldest date. Our own steps follow, in a fixed order, so the same situation always gives the same step.
- **Only what you may see.** A member never gets a step about the network, about a computer, or about somebody else's account. A viewer only gets steps about their own sign-in and guides.
- **The bell and this page agree.** What you put away in the bell stays away here, and "Not now" here puts it away in the bell.
- **"Not now" lasts a week.** The first two levels don't have it: those you answer, or fix.
- **Nothing left isn't "safe".** Then the page says that nothing is waiting, and that it only knows what you've told it.

## What it doesn't know

It can't see how hard something is for you, or what you'd lose. It goes by the same order for a household and a business; only the words and the checklist differ. If real people keep pressing "Not now" on the same level, the order is wrong and this page should change.
