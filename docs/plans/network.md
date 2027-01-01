# Plan: Network

**Written the night of 2026-12-31, and brought up to date once the parts were built.** "Built" means it's in an open pull request with tests, not that it's merged or tried by hand. Each part says whether it's built, planned, or only an idea. The rules marked "agreed" are Josh's. Everything decided without Josh is under [Decided tonight](#decided-tonight-check-in-the-morning).

## Summary

A page called **Network** that shows what's connected to your home or office network, asks "Do you recognize this device?", and walks you through protecting each one. One of your own Macs does the looking, using the checker it already runs. It only looks at a network you said is yours. It never reads traffic, never logs in to anything, and never changes another device.

What makes it different from a list of gadgets: every device leads to one clear next step, and your computers, phones and people in Security Hub are already connected to it.

## Rules (agreed)

1. **Home only.** The first scan asks "This is my home network". The Mac remembers that router and address range, and scans nowhere else. Away from home it says nothing about where it is, and the page says: "Your Mac wasn't on your home network, so it didn't scan."
2. **No administrator password.** Only things any program may do.
3. **At most 254 addresses,** however big the network is. Never a VPN, a phone's hotspot, or any connection that isn't Wi-Fi or Ethernet.
4. **"Scan now"** works through a check-in every 2 minutes, using the token the Mac got when it was paired. At most one scan every 5 minutes.
5. **Makers** come from one function: the public IEEE list on the server, then what the device says, then "Maker unknown". Private (made-up) Wi-Fi addresses are labelled and never looked up.
6. **Encrypted:** hardware addresses, device names and port check results. Devices not seen for 90 days are removed. Who agreed to scanning, and when, is in the audit log.
7. **"Network" sits directly under Overview.**
8. **Honest.** Never "total protection", never scary. "Not checked yet" is never counted as good or bad.

## The parts

| # | Part | What you get | State |
|---|---|---|---|
| 1 | This plan | | Built |
| 2 | The Mac finds devices | Discovery in the checker (0.4.0) | Built, #107 |
| 3 | Security Hub keeps them | Tables, encryption, Scan now, makers | Built, #108 |
| 4 | The Network page | Agree, watch the first scan, answer about each device | Built, #109 |
| 5 | Questions first | "You said about 25. We found 18", with what to try | Built, #110 |
| 6 | People and cameras | Whose is it, and "Do you recognize all of these cameras?" | Built, #111 |
| 7 | One next step per device | Checker, phone check, or a short checklist | Built, #112 |
| 8 | Network score | The score and its top 3 fixes (#113), bell, weekly email and overall score (#114), known weaknesses (#115) | Built. The two public lists are off |
| 9 | Port checks | On the Mac (#116), for a device that's yours (#117), for a server you proved is yours (#118) | Built. Never tried on a real device |
| 10 | Docs | Ideas, privacy page, guide, README | Built, #119 |
| 11 | Many devices | "Find a device", from 15 devices on | Built, #120 |
| 12 | More hints | More names and makers recognized. Changes nothing on the network it was tried on | Built, #121. Optional |
| 13 | Fixes from the review | Three bugs in the checker (below), one on the server. Clearer texts, more tests | Built, #122 |
| 14 | What is it? | How to find out what an unknown device is, and "Not here now" in every list | Built, #123 |

**Update the checker on a real Mac only after #122 is merged.** Without its three fixes, turning off twice forgets the time limits, a locked Keychain can switch scanning off, and one very slow device can hold up a scan for hours.

[Later ideas](#later-only-ideas) aren't started.

## How a scan works

```
Network page: "Scan now"
   ↓  noted in Security Hub
Your Mac checks in (every 2 minutes): "I'm home. Anything to do?"  →  "Yes, scan 12"
   ↓
Still the home network?  →  no: stop, send only "not home"
   ↓ yes
Who's here?  →  first list appears on the page (after about 6 seconds)
What are you?  →  names, types and makers fill in
Still the home network?  →  no: throw it all away
   ↓ yes
Final list  →  "11 devices. 4 you haven't looked at yet."
```

### What's sent on your network

| Step | What | To | Limit |
|---|---|---|---|
| May I? | One empty packet, every 3 seconds until macOS allows it | Your router | 90 seconds |
| Who's here? | One empty packet (UDP, port 9, "discard") | Each address in the range | Twice each, 50 a second: about 10 seconds in all |
| Who answered? | Nothing. Reads the Mac's own lists (`arp -an`, `ndp -an`) | | |
| What are you? | Bonjour questions about 38 kinds of announcements, then each name's model, then each address's name | The group address 224.0.0.251 | 50 a second |
| What are you? | Two SSDP questions | The group address 239.255.255.250 | |
| Tell me more | One web request for the description page that a device pointed to | Only that same device | 64 KB, 3 seconds, no redirects, 15 seconds for all |

Every packet is tied to the home connection and is marked so that no router passes it on (TTL 1). A whole scan is under a minute; it took 25 seconds in the real test.

**Why an empty packet and not a ping?** Both make the Mac ask "who has this address?", and it's the answer to that which counts. A device that ignores pings still answers it. One program sending 253 empty packets is also much lighter than starting 253 pings.

### What's sent to Security Hub

| When | What |
|---|---|
| Every 2 minutes while awake | The checker's version, and one word: `home`, `not_home`, `no_home_yet`, `vpn`, `offline`, `router_unknown` |
| When a scan finds devices, and when it ends | For each device: hardware address, addresses on your network, uses IPv6 or not, router or not, this Mac or not, and what it announced (names, kinds of announcements, maker, model, software) |
| After a door check you agreed to | Which doors on the short list were open, and whether the device answered at all |
| If macOS asks for permission | One word: `asking` |
| When a scan can't run | One word for why |

Not sent: the Wi-Fi's name or password, your public address, serial numbers, IPv6 addresses, or anything about what devices do.

### What Security Hub can ask the Mac

Only four things: nothing, "scan" (with "this is home", if you just clicked it), "check the doors of this one device", or "stop". Not where to scan, not how, not which doors, not a scan more often than every 5 minutes, and not one device's doors more than once an hour: those limits are on the Mac. Turning it on takes a command you paste on the Mac, so Security Hub can't start this on its own.

**What that leaves:** someone who took over your Security Hub could pretend you clicked "This is my home network" while the Mac is in a café. The Mac would then list that café's devices once. They could also ask for door checks of devices at home that you didn't agree to, one at a time and once an hour each: the Mac can't tell your click from theirs. That's the worst they could do with it. It can't sign in to, change or read anything.

### What a check-in costs (measured)

About 0.1 seconds of processor time and 363 bytes, in a program that uses 24 MB for that moment. That's about 1 to 2 minutes of processor time on a day when the Mac never sleeps, and none while it sleeps. The connection to a Security Hub on the internet adds a few kilobytes each time, so a few megabytes a day.

## The macOS permission

Tested on a real Mac (macOS 27), with the same code run three ways:

| How it ran | What happened |
|---|---|
| From Terminal | Worked at once: 27 seconds |
| In the background, the first time | Blocked for about 33 seconds. Then macOS recorded "allowed" for Python, and it worked |
| In the background, after that | Worked at once: 25 seconds |

**So a scan in the background needs one click.** macOS asks: "Python would like to find devices on your local network." Until someone clicks **Allow**, everything the checker sends is refused.

**What we do about it:**
- The scan first sends one packet to the router. If macOS refuses it, the checker waits up to 90 seconds, and the page says "Your Mac is asking for permission. Click Allow on it."
- If nobody clicks, the page shows where the switch is: System Settings > Privacy & Security > Local Network > Python.
- No administrator password, and no way around macOS's question.

**What's not ideal:** the question names "Python", not Security Hub, and the permission covers everything that uses macOS's own Python. Fixing that takes a small signed app of our own (later, needs a paid Apple developer account).

**Also found:** macOS makes "background" jobs pause longer than asked, so the first version took 87 seconds. The checker now keeps time by the clock, and its job isn't marked as background.

## Which networks are refused

| Situation | How the Mac knows | What the page says |
|---|---|---|
| Not the home router, or not the same range | The router's hardware address and the range | "Your Mac wasn't on your home network, so it didn't scan." |
| A VPN is on | Traffic goes out through a tunnel | "A VPN is on. Turn it off to scan." |
| A phone's hotspot | Its fixed range, or the connection's name | The same as not home |
| Something other than Wi-Fi or Ethernet | macOS's name for the connection | The same as not home |
| Public addresses | Not one of the three ranges home networks use | The same as not home |

Android hotspots look like ordinary Wi-Fi, so only the home rule stops those.

**A new router, or an extender,** can change the router's hardware address. The page then offers **"My Mac is at home"**, which adds this network as home too (at most three are remembered).

## Extenders

Some extenders put their own hardware address on everything behind them. This isn't rare: the first real test found one, with five devices behind it. For those devices:

- They're listed, each on its own, as connected through the extender.
- They're told apart by the name they announce, or else by their address on the network. An address can change, so one can show up twice. The page says so and offers **"Same device as..."**.
- They never cause an alert unless they announce a name.
- Whether something is connected to the router or an extender is only shown where it's known this way. Otherwise the page doesn't guess.

## The page

### Before anything works

| Situation | What it shows |
|---|---|
| No Mac has the checker | Why a Mac is needed, and the command that adds one |
| Only Windows PCs or phones | "Scanning needs a Mac for now. Windows is planned." and **Add by hand** |
| The Mac's checker is too old, or scanning isn't turned on there | One command that does both |
| The Mac hasn't checked in | "Your Mac seems to be asleep or off", and when it was last heard from |
| macOS blocks the local network | The exact steps in System Settings |
| Not at home, or a VPN is on | As above |
| Nothing found, or only the router | What usually causes it: a guest network, or "client isolation" |

On a shared (hosted) Security Hub it's the same: your own Mac does the scanning, and only your workspace sees the results.

### The first time

1. **"Is this your network?"** What a scan does and doesn't do, then "Only scan a network you own or are allowed to scan", a box to tick, and **This is my home network**. At work it says "your office network".
2. **Up to five questions,** each with Skip and "I don't know": the router's brand, extenders or mesh, a guest network, about how many devices, and which kinds.
3. **The first scan, live.** Devices appear as they're found, each with an icon.
4. **The summary.** "23 devices. 4 you haven't looked at yet."

### Your router comes first

"Looks like your router is a Netgear. Is that right?" Yes, No (pick another), or I don't know. It's asked once. After that, the steps on every page are for that brand: where the device list is, how to block, how to update, and how to change the admin password. Netgear has its own steps first; everything else gets general ones.

### Each device

An icon, a name, a type, and **why we think so** ("Announces itself as a printer"). Then: **Do you recognize this device?**

- **Yes** → "Add to my devices" opens the Asset Inventory form, filled in. Both stay linked. "Whose is it?" is optional.
- **No** → "Not mine", then calm steps, in this order:
  1. Block it in your router.
  2. Change your Wi-Fi password, because blocking alone can be undone by someone who has it.
  3. Reconnect your own devices.
  4. If something else seems wrong, "I think I got hacked" (when Bad Day Mode is there).
- **Not sure** → it asks again later, with hints: turn a device off and scan again, or look at the label on the bottom.
- Several at once: **These are all mine**.

Security Hub only guides. It never blocks anything itself.

### One next step, by type

| Type | Next step |
|---|---|
| Mac or Windows PC | Install the checker on it |
| iPhone, iPad, Android | Run the phone check |
| TV, camera, doorbell, speaker, plug, printer | A short checklist: update it, change its default password, move it to a guest network. Printers, storage, extenders and game consoles don't get the guest network step: they'd stop working with your other devices |
| Router | The router steps |

### People and cameras

Give a device to a member, or to a simple name ("Kids", "Guests"). Look at the list by person, by type, or by what it's connected to. Cameras and doorbells get their own card: **"Do you recognize all of these cameras?"**

## No duplicates

| Where a device can already be | How they're joined |
|---|---|
| The Mac that scans | Certain: the scan says which one it is. Linked by itself |
| Other computers with the checker, and self-checked phones | Suggested by name or model, and you confirm. Never joined by itself |
| Asset Inventory | "Add to my devices" links the new entry. If one with the same name is there, it offers to link that one |
| Itself, with a new private address | "Same device as...", and you confirm. Never by itself, because anyone can copy a name |

## What's stored

Five migrations, one after the other. Each was tested up, down and up again, and rehearsed on a copy of the real data.

| Migration | For | In |
|---|---|---|
| `c7e2a9d4f681` | Devices, scans, Macs, people | #108 |
| `d1f4b8c26e90` | Score history | #113 |
| `a6c3e8f15b72` | The network's part of the overall score's history | #114 |
| `b9f2d7a4c518` | Doors on a device | #117 |
| `e4a8c1f6d273` | Doors on a server | #118 |

**If Bad Day Mode (#82) is applied first,** its migration and this one both follow `f3b7a91d5c28`. Whichever merges second needs one line changed so they follow each other. The tests fail until that's done, so it can't be missed.

| Table | Holds | Encrypted |
|---|---|---|
| `network_homes` (one per workspace) | Which Mac scans, who agreed and when, the answers to the five questions | |
| `network_macs` | The Macs where scanning is on, when each last checked in, and its one word | |
| `network_scans` | When, how it went, how many found, how many new. The last 50 | |
| `network_devices` | First and last seen, the type you chose, your answer, the links to other pages, finished steps | Hardware address, addresses, names, model, everything it announced |
| `network_people` | Simple names | The name |
| `network_scores` | A number and how many things were checked, each time it changed. 400 days | |
| `network_door_checks` | When, who agreed, how it went | What was open, and what you said is on purpose |
| `server_door_checks` | When, who agreed | The server's address, what was open, what should be |

- **Matching without a readable address:** each scan opens the encrypted addresses in memory and compares. There's no readable copy, and no fingerprint of an address, in the database. (An address has so few possible values that a plain fingerprint could be guessed.)
- **Not kept:** when a device came and went. Only the first and last time it was seen, and the page shows just the day. A full history would show when each person in the house is home.
- **Turning it off** deletes the devices, scans and people, tells the Mac to forget your network, and stops its check-ins.
- Everything is per workspace, and goes with "Download my data" and "Delete workspace".

## Makers and known weaknesses

| List | For | How often | State |
|---|---|---|---|
| IEEE MA-L | The maker, from the first half of a hardware address | Monthly at most | Code only. Tested with a small made-up sample |
| CISA KEV | Weaknesses known to be used in real attacks | Daily at most | The same |
| NVD | More detail, by exact model and version | Daily at most | Later |

The server downloads whole lists and compares here, so **no device's details are ever sent out**. Downloading is off until Josh has checked each list's terms. A match only ever says "This model may be affected": CISA's list names models, not versions, so it can't say more. Computers, phones, tablets, and anything by Apple, Google or Microsoft aren't compared, because the list names their system and not their model.

## The network score

Shown as four parts, never only as one number:

| Part | Points | What counts |
|---|---|---|
| Network setup | 30 | Router password changed (10), router updates (8), WPA2 or WPA3 (7), a guest network (5). Your own answers |
| Check results | 30 | The share of checked devices with no risky door open |
| Your actions | 20 | Devices looked at (8), checklists done (7), steps for "Not mine" finished (5) |
| Known weaknesses | 20 | The share of compared devices not on the public list. One that may be affected costs half its share |

Why these weights: the router protects everything behind it, and an open door is the clearest risk, so those two count most. Actions are what you control today. Weaknesses count less because the match is often uncertain.

- **"Not checked yet" is left out,** and the rest is scaled up. The page says "Based on 5 of 8 checks", and shows no number until 3 are checked.
- Every point has a plain reason and a link to the fix, and the top three show what they're worth: "Change your router's admin password: +8".
- "Up 6 since last week", and one line in the weekly email.
- In the overall score it becomes a fifth part worth 10 points, once it has a number. Those 10 come out of the checklist's 45 or 60, so the overall score can move that day, up or down.
- Homes and businesses use the same rules. Only the wording differs.

## Alerts

One entry in the bell for each truly new device ("New device on your Wi-Fi: do you recognize it?") and for each new risky finding, at most once each, ever. Nothing for the devices in the first day's scans (those are your starting list), or for one behind an extender that has no name. The weekly email says "2 new devices this week", never which.

## Port checks (part 9)

A port check asks "is this door open?" by starting a connection and closing it. It never sends a login or anything else.

| Limit | |
|---|---|
| Whose | A home device you marked as yours, checked by your Mac at home. Or a server you proved is yours, checked by Security Hub |
| Agreeing | Per device: "Some cheap devices can freeze or restart when checked. Check this device?" Kept in the audit log |
| How | One device at a time, one door at a time, 1 second each, a short pause between |
| How often | Once an hour per device |
| Which doors | A short fixed list, also held by the Mac, so Security Hub can't ask for others: remote desktop, screen sharing, file sharing, Telnet, FTP, databases, admin pages, camera video, UPnP |

**Proving a server is yours needs more than the domain check has.** A DNS record proves you control the name, but a name can point at anyone's server. So the server must also serve a small file with your code, and it's read from the exact address that will be checked.

You can also say what should be open ("this server: only 443"). Anything else open is flagged, with why it matters and how to close it.

**Tonight** port checks only ran against this Mac and test programs on it. The first check of a real device waits for Josh to watch.

## Decided tonight, check in the morning

| # | Decided | Why | The other choice |
|---|---|---|---|
| 1 | Scanning is turned on with a command pasted on the Mac, separate from the daily report | Security Hub can't start it on its own, and Macs that don't scan don't check in | Turn it on for every Mac when it updates |
| 2 | One Mac per workspace scans | No double scans, and one clear "which Mac?" | Several, merged |
| 3 | A scan by itself every 6 hours when the Mac is awake and home (every 2 hours on the first day if fewer were found than you said) | New devices show up the same day, for little power | Only when asked |
| 4 | Only owners see the Network page | It shows everyone's devices | Everyone can look, as on Devices |
| 5 | No history of when devices come and go | It would show who's home when | Show it to owners |
| 6 | Port 9 packets instead of pings | See above | Pings |
| 7 | The Wi-Fi's name isn't read | macOS wants Location permission for it | Ask for that |
| 8 | A server's ownership needs a file on the server too | A DNS record alone could point a check at a stranger | DNS only |
| 9 | Network is worth 10 of the overall 100 | It shouldn't outweigh passwords and backups | 15 or 20 |
| 10 | Built on the new Mac checks (#95) | Both change the checker's version, so one would clash with the other | On its own |
| 11 | "Scan now" can be tried again at once if the Mac sent nothing (not home, VPN, offline) | Waiting 5 minutes for a scan that never ran helps nobody | Always wait |
| 12 | The real test tonight skipped description pages | Reading one opens a connection to a device, and only this Mac was approved for that | |
| 13 | The network's 10 points come out of the checklist's share only | Devices, risks and follow-through keep their weight | Take a little from each |
| 14 | No number until 3 things are checked | One answer would give 0 or 100 | Show it from the first |
| 15 | "I don't know" is the same as not checked | Not knowing isn't a fault | Count it as no |
| 16 | A new router drops your answers about the old one | They were about another device | Keep them and ask |
| 17 | A known weakness that *may* apply costs half | Yours may be fixed already | Full, or nothing |
| 18 | Only CISA's list, and both lists off | Their terms aren't checked yet. NVD is far bigger and needs exact versions | Add NVD now |
| 19 | Settings pages, SSH and UPnP are shown and never counted | They're normal on many devices | Count them |
| 20 | A device that didn't answer at all counts as not checked | Silence isn't the same as closed | Count it as closed |
| 21 | A printer's own printing door (9100) is never checked | On some printers a connection there prints a page | Check it with a warning |
| 22 | One server door check an hour, IPv4 only, from Security Hub's own address | Simple and gentle | IPv6 too |
| 23 | Servers shared by many customers (known by their answers) are refused | The address isn't only yours, and hosting companies may object. The list of signs is from general knowledge and needs checking | Ask and go ahead |
| 24 | Server doors are on the Domain check page and not in the network score | A server isn't on your home network | One place for all doors |
| 25 | A door you dismissed doesn't ring again if it closes and opens again | At most once per finding, as agreed | Ring each time |
| 26 | Whose a device is: names you make up are encrypted, a link to a member isn't | The link is only a number | Encrypt both |
| 27 | Adding many at once skips unknown devices without a name, and names already there | They'd fill the inventory with "Unknown device" | Add all |
| 28 | The Fortress doesn't show the network | It's drawn from the four older parts | A new tower |
| 29 | The search box shows from 15 devices on | With fewer, looking is quicker | Always |
| 30 | A short explanation of how to find out what a device is, not a guided "Which one is this?" yet | Small, and useful today | Build the guided one now |

## Later: only ideas

**Router**
- *Read-only checks:* is UPnP on, is the admin page reachable from outside, WPS, Wi-Fi security. UPnP can be asked without a login. The rest needs the router's help or your answer.
- *"Block this device" button:* only if a brand offers an official way in. Never by pretending to be your browser with your password.
- *The router's own list* of devices, including sleeping ones. The same limit.

**Watching quietly**
- *Outage log:* "Your internet was down Tuesday, 2:10 to 2:25", from the check-ins, without a speed test company.
- *Seen again:* a device marked "Not mine" is back.
- *Quieter over time:* suggest fewer scans when nothing changes.

**More ways to look**
- *Windows checker,* then more than one network (home and office), Bluetooth trackers, an iPhone app (Apple's own local network rules apply), a menu bar app instead of Terminal commands.
- *Travel check:* "Is this hotel Wi-Fi safe to use?", from this Mac's own connection only, without looking at anyone else's devices.

**Better guesses**
- Names from the router's own naming service, Windows computers' names, and cameras' own announcement (ONVIF).
- Learn from corrections: "You said this was a camera" helps your own next guess. It stays in your workspace.

**Finding out what something is**

In the first real tests, 10 of 16 devices stayed "Unknown" (11 of 17 in a later one). 9 of those 10 announce nothing at all and have no name, so better guessing can't help them. The IEEE list would name the maker of about 3. Five are behind an extender that hides even that. So these two matter more than any other improvement: checking the IEEE list's terms, and this:

- *"Which one is this?"* Turn a device off, scan again, and the page says which one went away. #123 explains how to do this by hand. **Built, guided:** the page remembers which ones were there, and says what went away or came back. Phones, tablets, watches and computers are only counted, as everywhere. An *unknown* device is named here, because finding out which one that is, is what the person asked for. It needs nothing new on the server.
- *Ask at home:* send "Is this yours?" about one device to someone in your workspace, who answers yes or no. Goes well with "Ask someone" (#87).
- *New phone, or the same one?* When a private address disappears and a similar device appears the same day, offer "Same device as...". You confirm.

**After a door check**
- *"Check again"* once you've closed something, so you see it worked.
- *Before and after an update,* because updates sometimes switch things on again.

**Helping people**
- *A three-minute look every season:* only what's new, what you weren't sure about, and what hasn't been seen for a while.
- *Before you buy:* what to look for in a camera, and when a maker stops updates.
- *Moving out, or a breakup:* change the Wi-Fi password, check cameras and speakers, see who still has access. This one matters for safety and needs careful wording.
- *Guest day:* turn new-device alerts off until tomorrow.
- *A printed page for the fridge:* the guest network's name, and who to ask.
- *Spare drawer:* devices not seen for 60 days. "Still use it? Wipe it before you give it away."

**Free or paid,** as a starting point: finding devices, answering about them, and every safety step stay free. Paid could be more networks, scheduled port checks of servers, and longer score history. Never charge for a warning.

**Why we'll never read traffic or attack Wi-Fi.** Reading traffic would show what everyone at home does, needs an administrator password, and is illegal in many places without everyone's agreement. Knocking devices off Wi-Fi or testing passwords can break things and looks exactly like an attack. None of it is needed to answer "what's here, is it mine, and is it protected?"

## Before going live

- Terms of use for the IEEE, CISA and NVD lists.
- Check every router help link by hand.
- Hand test on the real network, compared with the router's "Attached Devices" list.
- One port check of one real device, with Josh watching.
