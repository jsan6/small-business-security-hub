# Security Hub device checker for Windows (prototype)

A small, read-only PowerShell script that looks at this PC's security settings and prints a report. It's the Windows version of the [Mac checker](../README.md), and it sends the same kind of report, so Security Hub treats both the same way.

**Its promise: it only reads.** It never changes a setting, never runs commands sent from anywhere else, and never reads your files, browsing, messages or location. It doesn't need administrator rights.

Checking on its own writes nothing to disk and sends nothing: the report is printed on screen and that's all. It stores something only when you ask it to: pairing saves one file holding this device's token (encrypted, see below), and `-Schedule` adds a Task Scheduler task plus an errors-only log. With `-Pair` or `-Send` it sends exactly the JSON report it prints, and nothing else.

## Run it

Open PowerShell in the Security Hub folder (in File Explorer, right-click the folder and choose **Open in Terminal**), then:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File agent\windows\check.ps1 -Pretty                 # readable summary
powershell -NoProfile -ExecutionPolicy Bypass -File agent\windows\check.ps1                         # JSON report
powershell -NoProfile -ExecutionPolicy Bypass -File agent\windows\check.ps1 -Pretty -CheckUpdates   # also look for updates waiting to install
```

It runs with Windows PowerShell 5.1, which is built into Windows 10 and 11, so there's nothing to install. It also works in PowerShell 7. Windows doesn't run downloaded scripts by default; `-ExecutionPolicy Bypass` allows this one run only and changes no setting.

### Install it from your Security Hub

A PC doesn't need the Security Hub folder. In Security Hub, open **Devices**, click **Add a device** (owners only) and choose **Windows PC**. It shows one command to paste into PowerShell on that PC. The command:

1. downloads the checker from your Security Hub (`/api/checker/windows.zip`: the `.ps1` files and this README, no tests), without following redirects;
2. checks the download's SHA-256 against the fingerprint the page shows, and stops, installing nothing, if it differs;
3. unpacks it into `%LOCALAPPDATA%\SecurityHub\checker`, so the daily schedule keeps working on its own;
4. pairs and sends the first report, and, if **Also send a report every day** is ticked and pairing worked, runs `-Schedule`.

The fingerprint makes sure the download is complete and is the one the page describes. It can't protect you from a Security Hub you don't trust: the page and the download come from the same place. The GitHub workflow runs this exact command on a Windows machine, including one with a wrong fingerprint.

### Keep it up to date

When Security Hub has a newer checker than a device's last report came from, the Devices page says so on that device, and owners get a reminder. Click **Update the checker** on it for a command to paste in PowerShell on that PC. It downloads and checks the new checker, unpacks it over the installed copy, and sends a fresh report **with the existing pairing**, so the PC isn't added twice. It can also point the daily task at the installed copy. The checker never updates itself: a person chooses to run the update, so a Security Hub can't make new code run on a PC on its own. The GitHub workflow runs this command too.

### Send results to Security Hub

1. In Security Hub, open **Devices**, click **Add a device** (owners only) and choose **Windows PC**. Besides the install command above, it shows the command for a computer that already has the Security Hub folder, for example:

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File agent\windows\check.ps1 -Pair K7QM-3XPD -Server https://hub.example.com
   ```

   Codes work once, for 15 minutes. The checker runs its checks, pairs, and sends this first report.
2. After that, send fresh results whenever you like with `-Send` (add `-Pretty` to see them too).
3. To forget the pairing on this PC: `-Unpair` (this also removes any daily schedule). Removing the device on the Devices page stops its token working on the server.

The server address must be `https://`, except for this computer itself (`localhost`), so the token never crosses a network unencrypted. The checker doesn't follow redirects, so its token can't be passed on to another address.

### Send a report every day

```powershell
... check.ps1 -Schedule              # every day at 12:30
... check.ps1 -Schedule -At 09:00    # or pick a time (24-hour clock)
... check.ps1 -Unschedule            # stop
```

This adds one task, **Security Hub device checker**, to Task Scheduler (Task Scheduler Library). It runs `check.ps1 -Send -Quiet -CheckUpdates` once a day:

- It runs as you, only while you're signed in (which is also when it can read the saved pairing), with standard rights. Nothing runs as an administrator.
- If the PC was off or asleep at that time, it runs as soon as it can.
- It points at `check.ps1` where it is now, so after moving the Security Hub folder, run `-Schedule` again.
- The report is never written to disk. If a run fails, one line saying why, with the time, is added to `%LOCALAPPDATA%\SecurityHub\checker.log`. It's safe to delete.
- A PowerShell window may flash briefly when it runs.

## What it checks

Each check gives a status: **pass**, **fail** or **unknown**. If Windows doesn't answer, refuses, or says something unexpected, the result is **unknown** with the reason. It is never assumed to pass.

| Check | How it's read | Passes when |
|---|---|---|
| Disk encryption (BitLocker) | The drive's BitLocker state, as File Explorer reads it (no admin needed) | BitLocker (or Device Encryption) is on for the Windows drive. Still encrypting is "unknown"; suspended fails |
| Windows Firewall | `Get-NetFirewallProfile` (the settings in force) | On for Domain, Private and Public networks |
| Antivirus | Windows Security Center (`root/SecurityCenter2`), or `Get-MpComputerStatus` where there's no Security Center | An antivirus app (Microsoft Defender or another) is on and its definitions are up to date |
| Secure Boot | Registry: `SecureBoot\State\UEFISecureBootEnabled` | It's on. Not reported (legacy BIOS or a virtual machine) is "unknown" |
| User Account Control | Registry: `EnableLUA` and `ConsentPromptBehaviorAdmin` | It's on and not set to "Never notify" |
| Windows still supported | Registry: build, version and edition | The version still gets security updates for its edition, per [`supported_windows.ps1`](supported_windows.ps1) |
| Automatic updates | The Windows Update service, update policies, and pause settings | The service isn't disabled, no policy turns updates off or to "notify only", and updates aren't paused |
| Updates waiting | Windows Update search (only with `-CheckUpdates`); a waiting restart is noticed either way | Nothing is waiting to install or for a restart |
| Screen lock | Lock policy, screen saver settings, and `powercfg /query` | The PC locks within 15 minutes idle: by policy, a screen saver that asks for a password, or sleep that asks for a password on wake |

**Supported Windows versions.** Microsoft publishes an end date for each Windows 11 version: 24 months for Home and Pro, 36 for Enterprise and Education ([release information](https://learn.microsoft.com/en-us/windows/release-health/windows11-release-information)). The dates live in one place, [`supported_windows.ps1`](supported_windows.ps1), with the date they were last checked. Update it when a new version comes out (usually in the autumn). Windows 10 fails, because regular support ended on Oct 14, 2025. If you pay for Extended Security Updates, it still gets fixes, but the checker can't see that. Windows Server and long-term (LTSC) editions are "unknown" for now.

**Backups aren't checked yet.** Windows has no single backup setting that can be read without looking inside files, which the checker promises not to do. So Windows reports have no backup check (it doesn't count as a fail).

## What it collects

The report contains only:

- the checker version, the time of the check, and the platform (`windows`)
- the device's **maker and model** (for example "LENOVO 20XW00KXUS") and **Windows version** (for example "Windows 11 25H2 (build 26200.7462)")
- for each check: its id, title, status, a short piece of evidence and how to fix it

It does **not** include the serial number, computer name, user name, product key, network details or IP address.

## What it stores and sends (when paired)

- **Stored:** one file, `%LOCALAPPDATA%\SecurityHub\pairing.xml`, holding the server address and the device token. The token is encrypted with Windows Data Protection (DPAPI), so only your Windows account on this PC can read it. `-Unpair` deletes it.
- **Sent:** the JSON report above, to `<server>/api/devices/pair` (once, with the code) and `<server>/api/devices/reports`. The server rejects any report with fields beyond that format.
- **On the server:** the device's name (the model, which owners can rename), model, Windows version, and the newest 90 reports. Only a hash of the token is stored.

## Limits worth knowing

This is a prototype. The decisions are tested with sample values, and a GitHub workflow runs the whole thing on GitHub's Windows Server machines, but it hasn't yet run on a Windows 11 PC. In particular:

- **BitLocker:** the state numbers come from community documentation, not from Microsoft. An unexpected one gives "unknown".
- **Antivirus:** Security Center's state number is undocumented, though widely decoded the same way. Windows Server has no Security Center, so there only Microsoft Defender is checked.
- **Screen lock:** `powercfg`'s text is translated, so the checker reads only its numbers (the last two in the output: plugged in, then on battery). Locking with Dynamic Lock or a lock that a management tool sets in another way isn't seen, so such PCs may fail.
- **Task Scheduler:** creating the daily task without administrator rights is expected to work for your own account, but hasn't been tried on a standard (non-admin) account yet.

## How it's built

```
agent/windows/
  check.ps1               # entry point: options, then prints the report
  checks.ps1              # one Read-* / ConvertTo-*Check pair per check; the report
  client.ps1              # pairing, sending, and the encrypted pairing file
  schedule.ps1            # the daily Task Scheduler task (-Schedule / -Unschedule)
  supported_windows.ps1   # Windows 11 versions and end-of-support dates (data, with its source)
  tests/run-tests.ps1     # sample values -> expected results; pairing with a stand-in server
  tests/end-to-end.ps1    # on a throwaway Windows machine: pair, send, schedule, unpair
  tests/sample-report.json  # a report from sample values; the backend's tests check it fits the API
```

Each check is split in two. `Read-*` asks Windows for its settings; `ConvertTo-*Check` turns them into a result without touching the system. Tests give the `ConvertTo-*` functions sample values, so they run on any computer with PowerShell. Each check runs inside its own error guard, so one failure can't stop the others. The files are plain ASCII, because Windows PowerShell 5.1 misreads other characters.

**Versions.** `$script:CheckerVersion` in `checks.ps1` is how Security Hub tells which devices need updating, so raise it whenever the checker's files change. `backend/tests/test_checker_download.py` records each version's fingerprint and fails if the files change without a new version.

Run the tests with:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File agent\windows\tests\run-tests.ps1   # on Windows
pwsh -NoProfile -File agent/windows/tests/run-tests.ps1                                 # with PowerShell 7 anywhere
```

`.github/workflows/windows-checker.yml` runs them on GitHub's Windows machines in both PowerShell versions, checks a real machine, and pairs and sends to a throwaway Security Hub.
