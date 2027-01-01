# Security Hub device checker (prototype)

A small, read-only program that looks at this Mac's security settings and prints a report. It's the first step towards Security Hub keeping track of every device and checking that each one is protected.

**Its promise: it only reads.** It never changes a setting, never runs commands sent from anywhere else, and never reads your files, browsing, messages or location. It doesn't need an administrator password. If you turn it on, it can also [list the devices on your home network](#scan-your-home-network) and [check which doors are open](#check-which-doors-are-open) on the ones you choose. Those two are all Security Hub can ask for; how they're done is fixed in the checker itself.

Checking on its own writes nothing to disk and sends nothing: the report is printed on screen and that's all. It stores something only when you ask it to: pairing saves one Keychain item holding this device's token, and `--schedule` writes a LaunchAgent plus an errors-only log (see [Send a report every day](#send-a-report-every-day)). With `--pair` or `--send` it sends exactly the JSON report it prints, and nothing else.

## Run it

```bash
python3 agent/check.py --pretty                  # readable summary
python3 agent/check.py                           # JSON report
python3 agent/check.py --pretty --check-updates  # also look for updates waiting to install
```

It runs with the Python that comes with macOS (3.9 or later) and uses only Python's standard library. This is the Mac checker; for Windows PCs, see [`windows/`](windows/README.md).

### Install it from your Security Hub

A Mac doesn't need the Security Hub folder. In Security Hub, open **Devices**, click **Add a device** (owners only) and choose **Mac**. It shows one command to paste into Terminal on that Mac. The command:

1. downloads the checker from your Security Hub (`/api/checker/macos.zip`, the files listed under [How it's built](#how-its-built) without the tests);
2. checks the download's SHA-256 against the fingerprint the page shows, and stops, installing nothing, if it differs;
3. unpacks it into `~/Library/Application Support/SecurityHub/checker`, so the daily schedule keeps working on its own;
4. pairs and sends the first report, and, if **Also send a report every day** is ticked, runs `--schedule`.

The fingerprint makes sure the download is complete and is the one the page describes. It can't protect you from a Security Hub you don't trust: the page and the download come from the same place. The download is over https (or this computer itself), and the checker refuses plain http to other computers. To update it later, use the update command below rather than adding the Mac again (which would pair it a second time).


### Keep it up to date

When Security Hub has a newer checker than a device's last report came from, the Devices page says so on that device, and owners get a reminder. Newer checkers know about newer macOS and Windows versions, so results stay accurate. Click **Update the checker** on the device for a command to paste in Terminal on it. It downloads and checks the new checker like the install command does, unpacks it over the installed copy, and sends a fresh report **with the existing pairing**, so the device isn't added twice. It can also point the daily schedule at the installed copy.

The checker never updates itself: a person chooses to run the update. That keeps its promise never to run anything sent from elsewhere, so a Security Hub can't make new code run on a device on its own.

### Send results to Security Hub

1. In Security Hub, open **Devices** and click **Add a device** (owners only). Besides the install command above, it shows the command for a computer that already has the Security Hub folder, for example:

   ```bash
   python3 agent/check.py --pair K7QM-3XPD --server http://localhost:5173
   ```

   Codes work once, for 15 minutes. The checker runs its checks, pairs, and sends this first report.
2. After that, send fresh results whenever you like:

   ```bash
   python3 agent/check.py --send --pretty
   ```

3. To forget the pairing on this Mac: `python3 agent/check.py --unpair` (this also removes any daily schedule and turns off network scanning). Removing the device on the Devices page stops its token working on the server.

The server address must be `https://`, except for this computer itself (`localhost`), so the token never crosses a network unencrypted. The checker doesn't follow redirects, so its token can't be passed on to another address.

### Send a report every day

```bash
python3 agent/check.py --schedule          # every day at 12:30
python3 agent/check.py --schedule 09:00    # or pick a time (24-hour clock)
python3 agent/check.py --unschedule        # stop
```

This uses launchd, the scheduler built into macOS. It writes a **LaunchAgent**, a small settings file at `~/Library/LaunchAgents/com.securityhub.checker.plist`, that runs `check.py --send --quiet --check-updates` once a day:

- It runs as you, only while you're logged in, which is also when it can read its Keychain item. Nothing runs as an administrator.
- If the Mac was asleep at that time, it runs when the Mac wakes. If the Mac was switched off, that day is skipped.
- It runs with Apple's `/usr/bin/python3`, so deleting a project's virtual environment doesn't break it. It points at `check.py` where it is now, so after moving the Security Hub folder, run `--schedule` again.
- The report is never written to disk. If a run fails, one line saying why, with the time, is added to `~/Library/Logs/SecurityHub/checker.log`. You can read that file in the Console app, and it's safe to delete.
- If a device hasn't reported for 3 days, the Devices page flags it and owners get a reminder.

A scheduled run may give a different result than one in Terminal for checks that macOS protects. For example, Terminal may have Full Disk Access, which can affect Time Machine. Any such difference shows up as "unknown", never as a pass.

`--check-updates` is off by default because it asks Apple's servers, so it needs internet and can take a minute. `--updates-timeout SECONDS` changes how long it waits (default 180).

### Scan your home network

Off until you turn it on. Security Hub's **Network** page shows the command, which ends with:

```bash
python3 agent/check.py --network-on      # let the Network page ask this Mac to scan
python3 agent/check.py --network-off     # stop, and forget which network is home
python3 agent/check.py --network-scan    # scan now and print what would be sent; sends nothing
```

**Only at home.** A scan needs a network you said is yours, by clicking **This is my home network** on the page while this Mac was connected to it. The checker remembers that network's router (its hardware address) and address range in `~/Library/Application Support/SecurityHub/network.json`, which only you can read. Anywhere else it doesn't scan, and says only that it isn't home. It refuses VPNs, phone hotspots, anything that isn't Wi-Fi or Ethernet, and public addresses, and never looks at more than 254 addresses.

**macOS asks once.** The first scan shows "Python would like to find devices on your local network" on this Mac. Click **Allow**; the scan waits up to 90 seconds for you. To change it later: System Settings > Privacy & Security > Local Network > Python. (That setting is for everything that uses macOS's own Python, not only the checker.)

**What a scan does.** It never opens a connection to see what a device lets in ([checking doors](#check-which-doors-are-open) does that, and only when you ask). The one connection a scan can make is listed last.

| Step | What's sent on your network | To whom |
|---|---|---|
| May I? | One empty packet, every 3 seconds until macOS allows it | Your router |
| Who's here? | One empty packet, twice, about 50 a second | Each address in the range |
| What are you? | Bonjour questions about a fixed list of announcements (printers, speakers, TVs...) | The group address every device listens on, and the names that answered |
| What are you? | Two SSDP questions | The group address |
| Tell me more | One web request for the description page a device pointed to: at most 64 KB, 3 seconds, no redirects | Only that same device |

macOS then lists who answered (`arp`, `ndp`), which needs no administrator password. Every packet is tied to the home connection and can't pass a router. A scan takes about half a minute and never runs twice within 5 minutes, whoever asks. If the Mac changes networks during a scan, what it found is thrown away.

**What it sends to Security Hub.** Every 2 minutes while the Mac is awake: the checker's version and one word ("home", "not_home", "vpn", "offline"...). After a scan, for each device: its hardware address, its addresses on your network, whether it uses IPv6, whether it's the router or this Mac, and what it announced: names, the kinds of announcements from the list in [`network_find.py`](checker/network_find.py), and maker, model and software. Not your Wi-Fi's name or password, serial numbers, or anything about what devices are doing.

**What it can't see.** Devices that are asleep, off, on a guest network, or that hide. Some Wi-Fi extenders put their own hardware address on everything behind them; those devices are listed under the extender. Phones often use a different, made-up hardware address for each Wi-Fi network.

### Check which doors are open

Only on a Mac where scanning is on, and only for a device you marked as yours and agreed to check on the **Network** page.

A "door" (a TCP port) is checked by starting a connection and closing it again. **Nothing is sent through it:** no login, no request, not one byte. A few cheap devices freeze or restart even from that, which is why the page asks first.

**This Mac decides, whatever Security Hub asks:**

- **Which doors:** a fixed list of 21 in [`network_doors.py`](checker/network_doors.py): file transfer, remote sign-in, settings pages, shared folders, camera video, databases, remote control of the screen, and UPnP. Security Hub can't name one. A printer's printing door is left out, because a connection alone can print a page.
- **Where:** only at home, never past your router. Security Hub names a device by its hardware address. The checker finds where it is now, and looks again before every door. If the Mac moves, a VPN comes on, or the address goes to another device, it stops and reports nothing.
- **How much:** one device at a time, one door at a time, at most 1 second each with a pause between. About half a minute at most.
- **How often:** once an hour for each device. Turning scanning off and on doesn't reset that.

**What it sends to Security Hub:** the numbers of the open doors, and whether the device answered at all. Devices behind a Wi-Fi extender that shares one hardware address can't be checked, because we couldn't tell which device we'd be knocking on.

## What it checks

Each check gives a status: **pass**, **fail** or **unknown**. If a command is missing, too slow, refused by macOS, or says something unexpected, the result is **unknown** with the reason. It is never assumed to pass.

| Check | How it's read | Passes when |
|---|---|---|
| Disk encryption (FileVault) | `fdesetup status` | FileVault is on. Still encrypting is "unknown" (check again later) |
| Firewall | `socketfilterfw --getglobalstate` | It's on (state 1, or 2 = block all incoming) |
| Gatekeeper | `spctl --status` | Assessments are enabled |
| System Integrity Protection | `csrutil status` | Enabled. A "custom configuration" fails, because some protections are off |
| macOS still supported | `sw_vers -productVersion` | The major version is in [`checker/supported_os.py`](checker/supported_os.py). A version newer than that list is "unknown" until the list is updated |
| Automatic updates | `softwareupdate --schedule` and `defaults read` (see below) | Checking, downloading, installing macOS updates and installing Security Responses are all on |
| Updates waiting | `softwareupdate --list` (only with `--check-updates`) | Nothing is waiting |
| Time Machine | `tmutil destinationinfo`, then `tmutil latestbackup` | A backup disk is set up and the last backup is at most 7 days old |
| Screen lock | `sysadminctl -screenLock status` | A password is needed at most 5 minutes after the screen saver starts or the display turns off |
| Automatic login | `sysadminctl -autologin status` | It's off. FileVault turns it off too |
| Guest account | `sysadminctl -guestAccount status` | It's disabled |
| Sharing | `launchctl print` for Screen Sharing, File Sharing and Remote Login | All three are off |
| Find My Mac | `system_profiler SPHardwareDataType` (Activation Lock), then `defaults read` | Activation Lock is on, which needs Find My Mac, or Find My Mac itself is on |
| XProtect | `xprotect status` and `xprotect version` | Its scans are on, and it was updated in the last 90 days |

**Automatic updates.** The switches under System Settings → General → Software Update → Automatic Updates are stored as preferences in `com.apple.SoftwareUpdate`: `AutomaticDownload`, `AutomaticallyInstallMacOSUpdates`, and `CriticalUpdateInstall` with `ConfigDataInstall` (Security Responses and system files). The checker reads them with `defaults read`, which asks macOS's preferences service for the live values. The `.plist` file on disk can be out of date. The "Check for updates" switch often isn't stored until someone changes it, so it comes from `softwareupdate --schedule`, which reports the effective setting. Settings pushed by an organisation's device management (in `/Library/Managed Preferences`) take priority. A switch that isn't stored anywhere is reported as "not set", which makes the result unknown.

**Supported macOS versions.** Apple doesn't publish a formal policy. In practice it releases security fixes for the current major version and the two before it, as shown on its [security releases page](https://support.apple.com/en-us/100100). The list lives in one place, [`checker/supported_os.py`](checker/supported_os.py), with the date it was last checked. Update it when a new macOS comes out (usually in September).

## What it collects

The report contains only:

- the checker version, the time of the check, and the platform (`macos`)
- the device's **model name** (for example "MacBook Air") and **macOS version**
- for each check: its id, title, status, a short piece of evidence (such as `FileVault is On.`) and how to fix it
- which of 16 well-known apps are there, and their versions. The list is in [`checker/apps.py`](checker/apps.py). It looks for those names in `/Applications` and `~/Applications`, and reads only the version from each one's `Info.plist`. No other app is looked at or mentioned, and no app is opened

It does **not** include the serial number, hardware UUID, provisioning UDID, computer name, user name, network details or IP address (network scanning, if you turn it on, sends its own list: see [above](#scan-your-home-network)). `system_profiler` prints the serial number and hardware IDs alongside the model, but the checker keeps only the model name and whether Activation Lock is on. If automatic login is on, the checker says so but not for whose account. For Time Machine it reports only the date of the last backup, not the backup's location, which can contain the disk's or computer's name.

## What it stores and sends (when paired)

- **Stored:** one item in your login Keychain. Its service is "Security Hub device checker", its account is the server address, and its password is the device token. You can see it in Keychain Access. The token goes into the Keychain through `security -i` on standard input, so it never appears in the list of running processes. `--unpair` deletes it.
- **Sent:** the JSON report above, to `<server>/api/devices/pair` (once, with the code) and `<server>/api/devices/reports`. The server rejects any report with fields beyond that format, so even a changed checker couldn't send more.
- **On the server:** the device's name (the model, which owners can rename), model, macOS version, and the newest 90 reports. Only a hash of the token is stored.

## Limits worth knowing

- **Screen lock** reports how soon a password is needed *after* the screen saver starts or the display turns off. It doesn't check *when* that happens, so a Mac whose display never sleeps could still pass. If macOS ever stops reporting this, or words it differently, the result is "unknown". The "screenLock is off" wording comes from Apple's documentation and wasn't seen on a real Mac during development.
- **Time Machine** needs the backup disk to be connected to read the last backup time. Otherwise the result is "unknown". On some setups, the app running the checker (such as Terminal) needs Full Disk Access to read Time Machine details. If macOS refuses, the result is "unknown" and says so. People who back up another way will see Time Machine fail, and the fix says they can ignore it.
- **Sharing** fails when any of the three is on, even if you use it on purpose. The fix says when to ignore it. Printer Sharing, Remote Management and the other switches on that page aren't checked.
- **Find My Mac** has no documented command. Activation Lock is a documented part of `system_profiler`'s report; the preference behind Find My Mac isn't documented, so it's only used when Activation Lock doesn't settle it, and an answer that isn't clearly on or off is "unknown". A Mac that work manages may not allow Find My Mac at all.
- **XProtect** needs macOS 15 or later for the `xprotect` command. Before that, the result is "unknown".
- **Not checked, because it can't be read without an administrator or a documented way:** a firmware password (older Intel Macs only; on Apple silicon, FileVault and Activation Lock do that job), and "Background Security Improvements" in macOS 26 and later (System Settings → Privacy & Security).
- **Firewall** reads the built-in macOS firewall only, not third-party firewalls.
- The parsers read English messages, so the commands are run with an English locale.

## How it's built

```
agent/
  check.py              # entry point: options, then prints the report
  checker/
    __init__.py         # CHECKER_VERSION
    macos.py            # one check_*/parse_* pair per check
    apps.py             # the versions of a few well-known apps
    report.py           # puts the checks together; JSON and --pretty output
    client.py           # pairing, sending, and the Keychain item
    schedule.py         # the LaunchAgents: daily (--schedule) and network scanning (--network-on)
    network_here.py     # which network this Mac is on, and whether it may be scanned (sends nothing)
    network_home.py     # the networks you said are yours, and the 5-minute and 1-hour limits
    network_find.py     # everything a scan sends on your network
    network_dns.py      # reading Bonjour answers
    network_doors.py    # checking which doors are open on one device, and every limit on that
    network_scan.py     # one scan, and exactly what it reports
    network_run.py      # the 2-minute check-in with Security Hub
    supported_os.py     # supported macOS versions (data, with its source)
  tests/test_macos.py   # recorded command output → expected results
  tests/test_client.py  # pairing and sending (a local test server; the Keychain is faked)
  tests/test_network.py   # scanning, with made-up command output and a fake socket
  tests/test_network_doors.py  # checking doors, the same way
  tests/test_schedule.py  # the LaunchAgent, in a temporary home folder with a fake launchctl
```

Each check is split in two. `check_*` runs the command(s), through a `run` function that is passed in. `parse_*` turns the output into a result, without touching the system. Tests give the parsers recorded output (on, off, unexpected, errors and timeouts), so they never run real commands.

Commands run with `shell=False`, an absolute path, a timeout, no input, and a fixed `PATH`. None uses `sudo`. Each check runs inside its own error guard, so one failure can't stop the others. The checker turns off Python's `__pycache__` files so it writes nothing.

**Versions.** `CHECKER_VERSION` in `checker/__init__.py` is how Security Hub tells which devices need updating, so raise it whenever the checker's files change. `backend/tests/test_checker_download.py` records each version's fingerprint and fails if the files change without a new version.

Run the tests with:

```bash
backend/.venv/bin/python -m pytest agent/tests -q
```
