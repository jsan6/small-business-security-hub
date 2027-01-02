# Threat model

Who might attack Security Hub or the people who use it, what stops them, and what doesn't. Written on January 1, 2027, after reading all of the server, the Mac checker and the pages that handle pasted text. It's our own review, not an outside one. Nobody from outside has tested this yet.

Change this file together with the code it describes.

## What's worth protecting

| What | Why someone would want it |
|---|---|
| Accounts and sessions | They lead to everything below |
| What's wrong with a home or business: failed checks, open doors, accounts without two-step sign-in, risks | It's a list of where to break in |
| Names, email addresses, sign-in times and IP addresses | To find, follow or trick someone |
| "I think I got hacked" answers, guides, watched addresses | Private even from the owners of the same workspace |
| The data key, backups and the database file | Everything at once |
| A paired Mac | It runs our code every day, and can look at the home network |

We don't have passwords, PINs or recovery codes of anyone's other accounts. There's no field for them, and the server refuses extra fields.

## Who we think about

1. **A stranger on the internet**, or on the same Wi-Fi.
2. **Someone who reads your email**, or has your password from a leak.
3. **Someone at your computer** while it's signed in.
4. **Someone in your own workspace**: a member, a former employee, or an owner who controls someone at home.
5. **Another customer** on a shared server.
6. **A device or website we look at**, which answers with something nasty.
7. **Someone with a copy of the database** or a backup.
8. **A Security Hub server that was taken over**, from the point of view of a paired Mac.

## What stops them

### 1. A stranger

| They try | What stops it |
|---|---|
| Guessing passwords | 5 wrong tries per email and 20 per network address in 15 minutes. A try is counted before the password is checked, so many at the same moment don't help. Passwords are stored with Argon2id |
| Finding out who has an account | The same answer and the same work for known and unknown emails, at sign-in and at "Forgot your password?". Emails go out in the background, so their time doesn't show either |
| Using someone else's email address | Anything that reaches other people or outside services (breach alerts, helping a home, the weekly email) waits until the address is confirmed with a code from an email that was really sent. A password reset needs a confirmed address too |
| Guessing codes and links | Emailed codes: 8 digits, 15 minutes, 5 tries. Invites, sign-up links, pairing and helper codes are long or short-lived, limited, and work once. Only hashes are stored |
| Acting through your browser from another website | Every change needs a header that other websites can't send, and the session cookie doesn't go along with their hidden requests |
| Filling the server | Request size limit of 2 MB before anything is read |
| Putting a script into a page | Text is shown as text everywhere. The content policy only allows our own script files |
| Getting to real data through the demo (`/demo`, off unless it's switched on) | There's no way from one to the other. The demo's answers come with the page, it asks the server nothing, and it can't read or write what the browser keeps for the real app. Tests watch every request it makes |

### 2. Someone who reads your email, or has your password

- With two-step sign-in on, a password reset by email doesn't sign anyone in, and doesn't turn two-step off. A code from the app or a recovery code is always needed.
- A new browser, a password change, a changed address and signing out everywhere are reported in the bell or by email. A changed address is reported to the old one.
- An owner can turn off two-step sign-in for someone else, with their own code. They must have used two-step themselves for 3 days. Otherwise, whoever got into an owner's email could turn it on and reach everyone's account a minute later.

**Without two-step sign-in, your email is enough to take over your account here.** The bell and the next step on the Overview ask you to turn it on.

### 3. Someone at your open computer

The password is asked again, and the two-step code if it's on, before: downloading data or backups, restoring, deleting, leaving, changing the password or email address, two-step settings, and inviting a helper. Turning two-step sign-in off for someone else asks for your own code.

They can still read everything that you can, and change records, until the session ends. It lasts 14 days at most. At an **owner's** open computer they can also set a new password for a member, and then sign in as them, unless that member uses two-step sign-in.

### 4. Someone in your workspace

- A **viewer** can look at what a member sees and change nothing but their own sign-in and settings. That's decided in one place before any route runs ([backend/app/auth.py](../backend/app/auth.py), `VIEWER_MAY_CHANGE`), so a new route is closed to them until someone lists it. It limits changes, not reading.
- Members can't reach backups, the audit log, the network, other people's accounts or domain changes. [A test](../backend/tests/test_who_may_call.py) calls every route without signing in and as a member, and a new route fails it until someone decides who may use it.
- [Another test](../backend/tests/test_who_sees_what.py) holds the "Who can see what" page to what the server really sends.
- Owners can't see who started "I think I got hacked" at home unless that person chose it, and never the answers. Guides and watched addresses are private too. They aren't in the workspace's download.
- Someone who's removed or deactivated is signed out at once.
- The audit log can't be edited in the app. It doesn't hold the names of network devices or online accounts.

An owner can always set a new password for a member **who doesn't use two-step sign-in**, and then sign in as them. At home, that's a reason for everyone to turn it on.

### 5. Another customer on a shared server

Every query is limited to one workspace in one place ([tenancy.py](../backend/app/tenancy.py)), and code that forgets to choose a workspace fails instead of showing everyone's data. A helper sees only the score and the titles of open tasks, after the home said yes, and every look is in that home's audit log.

### 6. What we look at

- **Domain checks** connect only to public addresses. Every address a name has is checked, the connection goes to the address that was checked, and each redirect is checked again. IPv6 addresses that hide a private IPv4 address are refused. Sizes and times are limited.
- **Checking a server's doors** needs a DNS record and a file at that exact address, each time. Addresses that many websites share are refused.
- **The home network scan** reads a device's description only from that device, without redirects, at most 64 KB and 3 seconds. XML with document types is refused. Everything a device says is cut to one short line without control characters.
- **Pasted messages** are looked at in the browser. Nothing is sent, saved or opened, and it never says that a message is safe.

### 7. A copy of the database

The most sensitive columns are encrypted with AES-256-GCM: two-step secrets, check results, network devices, online accounts, and the private answers above. The key isn't in the database or in its backups. **Not encrypted:** names, email addresses, risks, tasks, assets, the score, and most of the audit log. [privacy.md](privacy.md) lists every table.

### 8. A Security Hub that was taken over

The checker on a Mac decides for itself. The server can ask for a scan, or a check of one device's doors, and nothing else. The Mac only scans a network that you said is home, at most 254 addresses, every 5 minutes at most. The list of doors is its own, one device an hour. It never runs a command from the server.

**What's left:** the command that installs or updates the checker comes from the same server. A server that was taken over could offer a changed one. [sign-the-checker.md](plans/sign-the-checker.md) is the plan for that.

## What we accept for now

| What | Why, and when to look again |
|---|---|
| Someone can keep you from signing in, by typing 5 wrong passwords for your email every 15 minutes | Without a limit, they could guess. A password reset by email clears it once |
| Being refused at sign-up is a hint that an email has an account | Only a few tries an hour. [Signing up with a code](plans/sign-up-with-a-code.md) is the plan, before sign-up is open to everyone |
| The limits on tries are kept in memory | Fine for one process. They start again after a restart. Needs a change before a second server process |
| Owners can set a new password for others without typing their own again | It's recorded, and the member gets an email if their address is confirmed and email is set up. Two-step sign-in still protects them. Asking for the owner's password first is a small step that would close this |
| One person can use up a shared limit (300 accounts on the list, 100 phones) | It's visible, and an owner can remove them |
| Many wrong pairing codes from many addresses can block pairing for 15 minutes | It stops guessing. Nothing is lost |
| The server doesn't check which name a browser used to reach it | Cookies don't go along to another name, so only the sign-in page could be reached that way. On a new install, create the first account right away |
| Emailed codes and app codes can be given to a scammer on the phone | No code can stop that. Passkeys would help, and aren't built |
| On a home computer the data key and the database are on the same disk | The Mac's own disk encryption and account protect both |
| Whoever runs a shared server can read its data | The key is there. The privacy page has to say so |

## What nobody has tested

- An outside security test.
- A real attack with a lot of traffic.
- The mail server, proxy and hosting of a real public server, because there isn't one yet.
- Windows: there's no checker for it in use.

## Found in this review and fixed

| What | What could happen |
|---|---|
| An owner could turn two-step off for others right after turning it on for themselves | Getting into the email of an owner without two-step led to everyone's account |
| Some IPv6 addresses that carry a private IPv4 address counted as public | On some hosting networks, a domain check could have reached the server's own inside network. The page itself is never shown, only what the check found about it |
| Breach alerts looked up any address someone typed | With breach alerts on (they're off by default), a person could learn where a neighbour or colleague has accounts. Now the address is first shown to be theirs, with a code sent to it |
| Someone could offer to help a home under an email address that isn't theirs | The home decides by that address whether it's the person they asked, so a made-up one could have fooled them. Now it must be confirmed first |
| The weekly email went to an address nobody had confirmed | One typing mistake at sign-up, and a stranger would get the summary every week |
| A sign-in code typed with unusual digits crashed the request | An error instead of "That code isn't right". Nothing was let in |
| The audit log couldn't be filtered for the security calendar | Only a nuisance |

Each has a test that fails on the code from before.

## Reporting a problem

Don't open a public issue with the details. Private reports aren't switched on for this repository yet (Settings → Security → Private vulnerability reporting). Until they are, open an issue that only says you found a security problem, and ask for a private way to send it.
