# Plan: the iPhone app

**A plan only. Nothing here is built.** Written 2026-12-30. The iPhone is the next platform after the Mac.

## Summary

A small app that guides someone through their iPhone's security settings, checks by itself the few things Apple lets an app see, and sends the answers to Security Hub.

The most important thing to know first: **an iPhone app can't do what the Mac checker does.** Apple keeps every app in its own box. Of the 8 things we ask about on an iPhone, an app can check one by itself (the passcode) and help with a second (the iOS version). For the other 6, the person still has to look.

So the app is worth building for convenience (reminders, a link that opens in one tap, two checks that aren't just someone's word), not because it can see more. That's why the recommended order below puts two cheaper steps first.

## Decisions for Josh

| # | Question | Recommended | Why |
|---|---|---|---|
| 1 | When? | **After the first deploy** | The app needs an `https://` address it can reach from anywhere. Today Security Hub is on your Mac |
| 2 | What comes first? | **Make the website good on an iPhone's Home Screen,** then the app | It costs nothing, needs no review by Apple, and shows whether people use it |
| 3 | How does the app connect? | **A pairing code, like the Mac checker.** No signing in inside the app | Your password and two-step code never go into the app. A stolen phone's key can only send that phone's check |
| 4 | iPhone only, or iPad too? | **iPhone first.** The iPad has the same checks but one | One screen size to get right |
| 5 | Can people pay in the app? | **No. Free, with nothing sold in it** | Apple has its own rules and fees for selling in apps. Decide that when there's a price |
| 6 | Join Apple's developer program now? | **Not yet.** Join when step 2 below is done | It's [99 USD a year](https://developer.apple.com/programs/whats-included/), and the year starts when you pay |
| 7 | Your own name, or a company, in the App Store? | **Decide with someone who knows the tax and legal side** | The seller's name is shown in public. Changing it later is work |

## a) What an iPhone lets an app see

| Our question today | Can the app check it? | How |
|---|---|---|
| A passcode is on | **Yes** (on or off, not how long it is) | Apple's [LocalAuthentication](https://developer.apple.com/documentation/localauthentication/lacontext) says whether the owner can be authenticated. OWASP's testing guide [documents the same check](https://mas.owasp.org/MASTG/demos/ios/MASVS-RESILIENCE/MASTG-DEMO-0026/MASTG-DEMO-0026) |
| Software Update says it's up to date | **Partly** | The app can read the iOS version. It can't ask whether an update is waiting, so our server would need a list of the newest versions |
| Automatic updates are on | No | The person looks |
| Find My is on | No | The person looks |
| iCloud Backup is on | No | The person looks |
| Auto-Lock is 5 minutes or less | No | The person looks |
| Previews show only when unlocked | No | The person looks |
| Stolen Device Protection is on | No | The person looks |

It also can't see other apps, find viruses, read messages, or change any setting. It can open **its own** page in Settings, but not the Face ID or Find My page: the private links that do that aren't a public feature, and [apps may only use public ones](https://developer.apple.com/app-store/review/guidelines/) (guideline 2.5.1).

"No" here means that we know of no public way. Before building, each row gets tried on a real iPhone.

**The list of newest iOS versions has a cost.** Someone must update it whenever Apple releases one. If it's more than 45 days old, the app must say "couldn't check" instead of "up to date".

## b) What the app does

1. **Check my iPhone.** One question on each screen, as on the website now. The passcode and version answer themselves, marked "Checked by the app". The rest say "You told us".
2. **Remind me.** Every 90 days, a notification from the phone itself. Nothing is sent from our server, so there's no push service to run.
3. **I think I got hacked.** The steps from Bad Day Mode, kept inside the app, so they work without a connection. The official links need one.
4. **My last result,** and a button that opens Security Hub in Safari.

What it doesn't do: show the whole workspace, change records, or manage people. That stays on the website.

**In the score,** the two checks the app makes count like the Mac's. The other answers still count half, as they do today.

**It won't check by itself every day.** The [system decides when](https://developer.apple.com/documentation/backgroundtasks/choosing-background-strategies-for-your-app) an app may work in the background, and for about 30 seconds. So the app checks when it's opened, and we never promise more.

## c) How it pairs

1. On the website, signed in: **Devices › Phones › Connect the app.** It shows a QR code that works once, for 15 minutes.
2. In the app: **Connect,** and point the camera at it (or type the 8 letters).
3. The app shows which Security Hub and which workspace it's about to join. The person confirms.
4. The server gives the app its own key. It's kept in the iPhone's Keychain, set to never leave that phone.

What's the same as the Mac checker: codes work once, wrong guesses are limited, only a hash of the key is stored, and removing the phone on the website ends its key at once.

What's different, and has to be built:

- **Members can connect their own phone.** Today only owners make pairing codes. The code must say whose phone it is, and the server decides that, not the app.
- **The key can do one thing:** send this phone's check. It can't read anything back except "saved".
- **It fits the phone list we have.** A phone already added by hand can be connected, instead of appearing twice.
- **An address in a QR code can be a trap.** Someone could show a code that leads to their own server. The app shows the address, only accepts `https://`, and sends nothing before the person confirms.

This needs a small migration: a key hash, when it was connected, and which answers were checked by the app.

**Sign-in and two-step don't change at all.**

## d) What Apple asks for

From the [App Review Guidelines](https://developer.apple.com/app-store/review/guidelines/) and the pages linked below, read on 2026-12-30:

| Rule | What it means for us |
|---|---|
| **2.3.1: no false promises.** It names "iOS-based virus and malware scanners" as a reason for removal | Never "scan", "antivirus" or "protects your iPhone", in the app, its name, its pictures or its description. "Guides you through your settings" is true |
| **4.2: more than a website in a box** | The two automatic checks, reminders, and working offline have to be real parts of it |
| **2.1: a way in for the reviewer** | They need a working server with a made-up workspace, and a code that doesn't run out in 15 minutes. A demo mode needs Apple's approval first |
| **5.1.1(v): deleting an account inside the app,** if accounts can be made there | The app never makes accounts, so this shouldn't apply. It gets a clear **Disconnect and delete this phone's checks** anyway |
| **4.8: other ways to sign in** | Doesn't apply: there's no signing in with Google or the like |
| **[Privacy details](https://developer.apple.com/app-store/app-privacy-details/) and a public privacy policy** | We declare the device's name, model, version and answers as linked to the person, and no tracking. `/privacy` needs a part about the app |
| **[A privacy file inside the app](https://developer.apple.com/documentation/bundleresources/privacy-manifest-files)** | Lists what's collected, and why certain Apple features are used |

**Testing before release** is through [TestFlight](https://developer.apple.com/testflight/): up to 100 people on the team, or 10,000 outside testers after Apple has reviewed the first build. Each build works for [90 days](https://developer.apple.com/help/app-store-connect/test-a-beta-version/testflight-overview).

**Without paying,** you can put the app on your own iPhone from Xcode, but it [stops after 7 days](https://developer.apple.com/support/compare-memberships/) and has to be installed again. That's enough to find out whether section a is right.

## e) What could go wrong

| Risk | What stops it | The test |
|---|---|---|
| People think it protects the phone | Fixed wording. The result always says what the app couldn't see | No screen contains "scan", "protected" or "safe" |
| "Up to date" is wrong because our list is old | The list has a date. Too old means "couldn't check" | A list from 46 days ago never gives a pass |
| A stolen key | It can only send one phone's checks, and removing the phone ends it | It's refused everywhere else, on every route |
| Someone connects a phone to the wrong person | The server takes the person from the code | A changed request can't pick another person |
| A trick QR code | The address is shown, `https://` only, nothing is sent before confirming | `http://`, odd addresses and redirects are refused |
| An old app sends something the server no longer knows | The app sends its version. The server says "Please update" | An unknown version gets a clear answer, not an error |
| Apple says no | The website does everything the app does except two checks and reminders | – |

## f) Small steps, in order

| Step | What | Needs | Migration |
|---|---|---|---|
| 1 | The website on the Home Screen: an icon, a name, opening on the phone check | Nothing | No |
| 2 | **A trial app on your own iPhone** that only tries section a and shows what it finds. Never published | Xcode, free, about an evening of your time to set up | No |
| 3 | The server side: connecting a phone, its key, "checked by the app" | The deploy | **Yes** |
| 4 | The app: connect, check, send | Step 2's results | No |
| 5 | Reminders, and the Bad Day steps offline | – | No |
| 6 | TestFlight with family | The developer program | No |
| 7 | The App Store | A privacy policy someone qualified has read | No |

Stop after step 2 if it shows less than this plan expects.

**A bonus of joining the developer program:** it also covers signing Mac software. A signed Mac checker could then be a normal download, instead of a command to paste. That's worth its own plan.

## g) What it must not do

- Say or suggest that it scans, cleans, protects or guarantees anything
- Ask for a password, passcode, two-step code or Apple Account
- Ask for contacts, photos, location, or to follow people across apps. The camera is only for the QR code, and typing works instead
- Install a management profile. Apple allows those only for [certain organizations](https://developer.apple.com/app-store/review/guidelines/) (5.5), and it's a power over someone's phone that we don't want
- Tell an owner anything about a member's phone that the website doesn't show today
