# Security Hub device checker (prototype)

A small, read-only program that looks at this Mac's security settings and prints a report. It's the first step towards Security Hub keeping track of every device and checking that each one is protected.

**Its promise: it only reads.** It never changes a setting, never runs commands sent from anywhere else, and never reads your files, browsing, messages or location. It doesn't need an administrator password, writes nothing to disk, and (for now) sends nothing anywhere: the report is printed on screen and that's all.

## Run it

```bash
python3 agent/check.py --pretty                  # readable summary
python3 agent/check.py                           # JSON report
python3 agent/check.py --pretty --check-updates  # also look for updates waiting to install
```

It runs with the Python that comes with macOS (3.9 or later) and uses only Python's standard library. It works on macOS only for now.

`--check-updates` is off by default because it asks Apple's servers, so it needs internet and can take a minute. `--updates-timeout SECONDS` changes how long it waits (default 180).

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

**Automatic updates.** The switches under System Settings → General → Software Update → Automatic Updates are stored as preferences in `com.apple.SoftwareUpdate`: `AutomaticDownload`, `AutomaticallyInstallMacOSUpdates`, and `CriticalUpdateInstall` with `ConfigDataInstall` (Security Responses and system files). The checker reads them with `defaults read`, which asks macOS's preferences service for the live values. The `.plist` file on disk can be out of date. The "Check for updates" switch often isn't stored until someone changes it, so it comes from `softwareupdate --schedule`, which reports the effective setting. Settings pushed by an organisation's device management (in `/Library/Managed Preferences`) take priority. A switch that isn't stored anywhere is reported as "not set", which makes the result unknown.

**Supported macOS versions.** Apple doesn't publish a formal policy. In practice it releases security fixes for the current major version and the two before it, as shown on its [security releases page](https://support.apple.com/en-us/100100). The list lives in one place, [`checker/supported_os.py`](checker/supported_os.py), with the date it was last checked. Update it when a new macOS comes out (usually in September).

## What it collects

The report contains only:

- the checker version, the time of the check, and the platform (`macos`)
- the device's **model name** (for example "MacBook Air") and **macOS version**
- for each check: its id, title, status, a short piece of evidence (such as `FileVault is On.`) and how to fix it

It does **not** include the serial number, hardware UUID, provisioning UDID, computer name, user name, network details or IP address. `system_profiler` prints the serial number and hardware IDs alongside the model, but the checker keeps only the model name. For Time Machine it reports only the date of the last backup, not the backup's location, which can contain the disk's or computer's name.

## Limits worth knowing

- **Screen lock** reports how soon a password is needed *after* the screen saver starts or the display turns off. It doesn't check *when* that happens, so a Mac whose display never sleeps could still pass. If macOS ever stops reporting this, or words it differently, the result is "unknown". The "screenLock is off" wording comes from Apple's documentation and wasn't seen on a real Mac during development.
- **Time Machine** needs the backup disk to be connected to read the last backup time. Otherwise the result is "unknown". On some setups, the app running the checker (such as Terminal) needs Full Disk Access to read Time Machine details. If macOS refuses, the result is "unknown" and says so. People who back up another way will see Time Machine fail, and the fix says they can ignore it.
- **Firewall** reads the built-in macOS firewall only, not third-party firewalls.
- The parsers read English messages, so the commands are run with an English locale.

## How it's built

```
agent/
  check.py              # entry point: options, then prints the report
  checker/
    __init__.py         # CHECKER_VERSION
    macos.py            # one check_*/parse_* pair per check
    report.py           # puts the checks together; JSON and --pretty output
    supported_os.py     # supported macOS versions (data, with its source)
  tests/test_macos.py   # recorded command output → expected results
```

Each check is split in two. `check_*` runs the command(s), through a `run` function that is passed in. `parse_*` turns the output into a result, without touching the system. Tests give the parsers recorded output (on, off, unexpected, errors and timeouts), so they never run real commands.

Commands run with `shell=False`, an absolute path, a timeout, no input, and a fixed `PATH`. None uses `sudo`. Each check runs inside its own error guard, so one failure can't stop the others. The checker turns off Python's `__pycache__` files so it writes nothing.

Run the tests with:

```bash
backend/.venv/bin/python -m pytest agent/tests -q
```
