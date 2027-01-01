# Plan: signing up with a code sent to the email first

Status: a plan. Nothing here is built. It's needed before `SIGNUP_MODE=open`, not for invites.

## The problem

Each email can have one account. So when someone signs up with an email that's taken, they're refused, and that
refusal is a hint: this address probably has an account here. Different words don't change that.

What's done already: the refusal doesn't say why, and there are 3 tries an hour with one link and 5 from one place.
With invites that's enough, because each free address that's tried uses up the link.

With open sign-up it isn't. Somebody with many addresses on the internet could slowly try a list of emails.

## The answer

Ask for the email first, and always say the same thing: "We've sent an email to that address."

| The address | What the email says |
|---|---|
| has no account | A code. Typing it opens the rest of the form |
| has an account | "You already have an account. Sign in, or choose a new password." No code |

Only whoever reads that mailbox learns which one it was. Changing your email address already works this way
(`email_address_api.py`), so most parts exist.

## What to build

1. A table for codes that don't belong to an account yet: a hash of the code, the address (encrypted), when it ends,
   and the tries left. One migration. Rows go after 15 minutes.
2. `POST /auth/signup/start` with the email. The same answer, in about the same time, for every address.
   Limits per address, per place and in total, as for the forgotten-password codes.
3. `POST /auth/signup` needs the code. The address is confirmed from the start.
4. The page: email, then code, then name and password.

## Decisions for later

- **It needs a mail server.** A copy without one can't do this. Suggested: `SIGNUP_MODE=open` doesn't start without
  email set up, and links keep working as they do now.
- **Owners adding someone by hand** have the same limit as now. Suggested: on a shared server, offer only invite links.
