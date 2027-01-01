"""Read-only security checks for macOS.

Each check is split in two:

  check_<name>(run)   calls the command(s). `run` is passed in, so tests can
                      hand it recorded output instead of touching the system.
  parse_<name>(...)   turns that output into a result. Pure: no system calls.

A result is a dict with id, title, status ("pass" | "fail" | "unknown"),
evidence (a short raw value) and fix (plain-English steps, or None if it passed).

The rule throughout: if output is missing, unexpected, denied or late, the
status is "unknown" with the reason. Nothing is ever assumed to pass.

Every command here only reads settings. None needs sudo, none changes
anything, and none is run through a shell.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional

from .supported_os import AS_OF, SUPPORTED_MACOS_MAJORS

# -----------------------------------------
# Running commands
# -----------------------------------------

DEFAULT_TIMEOUT = 15            # seconds; most of these answer instantly
UPDATES_TIMEOUT = 180           # softwareupdate --list contacts Apple; ~30s is normal
MAX_EVIDENCE = 200              # characters of raw output kept as evidence

# Full paths, so a program with the same name earlier on PATH can't stand in.
FDESETUP = "/usr/bin/fdesetup"
SOCKETFILTERFW = "/usr/libexec/ApplicationFirewall/socketfilterfw"
SPCTL = "/usr/sbin/spctl"
CSRUTIL = "/usr/bin/csrutil"
SW_VERS = "/usr/bin/sw_vers"
DEFAULTS = "/usr/bin/defaults"
SOFTWAREUPDATE = "/usr/sbin/softwareupdate"
TMUTIL = "/usr/bin/tmutil"
SYSADMINCTL = "/usr/sbin/sysadminctl"
SYSTEM_PROFILER = "/usr/sbin/system_profiler"
LAUNCHCTL = "/bin/launchctl"
XPROTECT = "/usr/bin/xprotect"

# The environment the commands see: the person's own, with a fixed PATH and
# English output (the parsers read English messages).
_ENV = dict(os.environ, PATH="/usr/bin:/bin:/usr/sbin:/sbin", LANG="en_US.UTF-8", LC_ALL="en_US.UTF-8")


@dataclass(frozen=True)
class CommandResult:
    stdout: str = ""
    stderr: str = ""
    returncode: Optional[int] = None
    # Set when the command couldn't run or finish: missing, denied, timed out.
    error: Optional[str] = None

    @property
    def output(self) -> str:
        """stdout and stderr together; some tools answer on stderr."""
        return "\n".join(part for part in (self.stdout, self.stderr) if part).strip()


Runner = Callable[[List[str], float], CommandResult]


def run_command(args: List[str], timeout: float = DEFAULT_TIMEOUT) -> CommandResult:
    """Run one read-only command. Never raises: problems come back in `error`."""
    try:
        completed = subprocess.run(
            args,
            shell=False,
            timeout=timeout,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=_ENV,
            stdin=subprocess.DEVNULL,  # nothing can wait for typed input
        )
    except FileNotFoundError:
        return CommandResult(error=f"{args[0]} isn't on this Mac")
    except subprocess.TimeoutExpired:
        return CommandResult(error=f"{os.path.basename(args[0])} didn't answer within {timeout:g} seconds")
    except PermissionError:
        return CommandResult(error=f"not allowed to run {args[0]}")
    except OSError as error:
        return CommandResult(error=f"couldn't run {args[0]}: {error.strerror}")
    return CommandResult(completed.stdout, completed.stderr, completed.returncode)


# -----------------------------------------
# Results
# -----------------------------------------

def _short(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= MAX_EVIDENCE else text[: MAX_EVIDENCE - 1] + "…"


def _first_line(text: str) -> str:
    for line in text.splitlines():
        if line.strip():
            return line.strip()
    return ""


class _Check:
    """What a check is called, how to fix it, and how to look by hand."""

    def __init__(self, id: str, title: str, fix: str, look: str):
        self.id = id
        self.title = title
        self.fix_steps = fix
        self.look = look

    def _result(self, status: str, evidence: str, fix: Optional[str]) -> dict:
        return {"id": self.id, "title": self.title, "status": status, "evidence": _short(evidence), "fix": fix}

    def passed(self, evidence: str) -> dict:
        return self._result("pass", evidence, None)

    def failed(self, evidence: str, fix: Optional[str] = None) -> dict:
        return self._result("fail", evidence, fix or self.fix_steps)

    def unknown(self, evidence: str) -> dict:
        return self._result("unknown", evidence, f"Couldn't check automatically. To check yourself: {self.look}")

    def unexpected(self, result: CommandResult) -> dict:
        """The command ran but said something these parsers don't recognise."""
        if result.error:
            return self.unknown(result.error)
        said = result.output
        if not said:
            return self.unknown(f"No output (exit code {result.returncode})")
        return self.unknown(f"Unexpected output: {_first_line(said)}")


# -----------------------------------------
# Disk encryption (FileVault)
# -----------------------------------------

FILEVAULT = _Check(
    "disk_encryption",
    "Disk encryption (FileVault)",
    "Open System Settings → Privacy & Security, scroll down to FileVault and click Turn On. "
    "Keep the recovery key somewhere safe that isn't this Mac. Encryption runs in the background "
    "while you keep working.",
    "System Settings → Privacy & Security → FileVault.",
)


def parse_disk_encryption(result: CommandResult) -> dict:
    text = result.stdout.strip()
    if result.error or not text:
        return FILEVAULT.unexpected(result)
    first = _first_line(text)
    if "will be enabled after the next restart" in text:
        return FILEVAULT.failed(first, "FileVault turns on when you restart. Save your work and restart this Mac.")
    if first.startswith("FileVault is On."):
        return FILEVAULT.passed(first)
    if first.startswith("FileVault is Off."):
        return FILEVAULT.failed(first)
    if "Encryption in progress" in text:
        return FILEVAULT.unknown(f"{first} Check again when it finishes.")
    if "Decryption in progress" in text:
        return FILEVAULT.failed(f"{first} (FileVault is being turned off)")
    return FILEVAULT.unexpected(result)


def check_disk_encryption(run: Runner = run_command) -> dict:
    return parse_disk_encryption(run([FDESETUP, "status"], DEFAULT_TIMEOUT))


# -----------------------------------------
# Firewall
# -----------------------------------------

FIREWALL = _Check(
    "firewall",
    "Firewall",
    "Open System Settings → Network → Firewall and turn it on.",
    "System Settings → Network → Firewall.",
)


def parse_firewall(result: CommandResult) -> dict:
    # "Firewall is enabled. (State = 1)", "... disabled. (State = 0)",
    # "Firewall is blocking all non-essential incoming connections. (State = 2)"
    match = re.search(r"\(State = (\d+)\)", result.stdout)
    if result.error or not match:
        return FIREWALL.unexpected(result)
    evidence = _first_line(result.stdout)
    state = int(match.group(1))
    if state in (1, 2):
        return FIREWALL.passed(evidence)
    if state == 0:
        return FIREWALL.failed(evidence)
    return FIREWALL.unexpected(result)


def check_firewall(run: Runner = run_command) -> dict:
    return parse_firewall(run([SOCKETFILTERFW, "--getglobalstate"], DEFAULT_TIMEOUT))


# -----------------------------------------
# Gatekeeper
# -----------------------------------------

GATEKEEPER = _Check(
    "gatekeeper",
    "Gatekeeper (only run trusted apps)",
    "Open System Settings → Privacy & Security. Under Security, set \"Allow applications from\" "
    "to \"App Store & Known Developers\". If that choice is missing, Gatekeeper was turned off "
    "with a Terminal command: ask whoever looks after this Mac to turn it back on.",
    "System Settings → Privacy & Security → Security → Allow applications from.",
)


def parse_gatekeeper(result: CommandResult) -> dict:
    text = result.output
    if result.error:
        return GATEKEEPER.unexpected(result)
    if re.search(r"^assessments enabled$", text, re.MULTILINE):
        return GATEKEEPER.passed("assessments enabled")
    if re.search(r"^assessments disabled$", text, re.MULTILINE):
        return GATEKEEPER.failed("assessments disabled")
    return GATEKEEPER.unexpected(result)


def check_gatekeeper(run: Runner = run_command) -> dict:
    return parse_gatekeeper(run([SPCTL, "--status"], DEFAULT_TIMEOUT))


# -----------------------------------------
# System Integrity Protection
# -----------------------------------------

SIP = _Check(
    "system_integrity_protection",
    "System Integrity Protection",
    "This can only be turned back on from Recovery, so ask whoever looks after this Mac (or an "
    "Apple Store) to help. The steps: shut down, hold the power button until Options appears, "
    "open Utilities → Terminal, type csrutil enable, press Return, then restart.",
    "it can only be checked in Terminal, so ask whoever looks after this Mac.",
)


def parse_system_integrity_protection(result: CommandResult) -> dict:
    match = re.search(r"System Integrity Protection status: (\w+)", result.stdout)
    if result.error or not match:
        return SIP.unexpected(result)
    evidence = _first_line(result.stdout)
    state = match.group(1)
    if state == "enabled":
        return SIP.passed(evidence)
    if state == "disabled":
        return SIP.failed(evidence)
    if "Custom Configuration" in result.stdout:
        # Some protections are on and some off: not fully protected.
        return SIP.failed(f"{evidence} Some protections are turned off.")
    return SIP.unexpected(result)


def check_system_integrity_protection(run: Runner = run_command) -> dict:
    return parse_system_integrity_protection(run([CSRUTIL, "status"], DEFAULT_TIMEOUT))


# -----------------------------------------
# macOS version still supported
# -----------------------------------------

OS_SUPPORTED = _Check(
    "os_supported",
    "macOS version still gets security updates",
    "This version of macOS no longer gets security fixes. Open System Settings → General → "
    "Software Update and upgrade to the newest macOS. If this Mac can't run a supported "
    "version, plan to replace it.",
    "System Settings → General → About shows your version; compare it with Apple's list at "
    "https://support.apple.com/en-us/100100.",
)


def parse_os_version(result: CommandResult) -> Optional[str]:
    """The version from `sw_vers -productVersion`, e.g. "27.2.1", or None."""
    text = result.stdout.strip()
    if result.error or not re.fullmatch(r"\d+(\.\d+){0,2}", text):
        return None
    return text


def parse_os_supported(result: CommandResult) -> dict:
    version = parse_os_version(result)
    if version is None:
        return OS_SUPPORTED.unexpected(result)
    major = int(version.split(".")[0])
    evidence = f"macOS {version}"
    if major in SUPPORTED_MACOS_MAJORS:
        return OS_SUPPORTED.passed(f"{evidence} (supported as of {AS_OF})")
    if major > max(SUPPORTED_MACOS_MAJORS):
        return OS_SUPPORTED.unknown(
            f"{evidence} is newer than this checker's list (as of {AS_OF}). The checker needs updating."
        )
    return OS_SUPPORTED.failed(f"{evidence} no longer gets security updates (as of {AS_OF})")


def check_os_supported(run: Runner = run_command) -> dict:
    return parse_os_supported(run([SW_VERS, "-productVersion"], DEFAULT_TIMEOUT))


# -----------------------------------------
# Automatic updates
# -----------------------------------------
#
# System Settings → General → Software Update → Automatic Updates (ⓘ) has
# switches that are stored as preferences:
#
#   Check for updates                       `softwareupdate --schedule` (see below)
#   Download new updates when available     AutomaticDownload
#   Install macOS updates                   AutomaticallyInstallMacOSUpdates
#   Install Security Responses and
#     system files                          CriticalUpdateInstall and ConfigDataInstall
#
# They're read with `defaults read` rather than by opening the .plist file,
# because `defaults` asks the preferences service (cfprefsd), which has the
# live values; the file on disk can be out of date.
#
# The "check" switch is often not stored at all until someone changes it
# (it isn't on this developer's Mac), so `softwareupdate --schedule`, which
# reports the effective setting, is the reliable source for that one.
#
# Settings pushed by an organisation's device management (MDM) live under
# /Library/Managed Preferences and win over the person's own; they're read too.

UPDATE_PREFS = "/Library/Preferences/com.apple.SoftwareUpdate"
MANAGED_UPDATE_PREFS = "/Library/Managed Preferences/com.apple.SoftwareUpdate"

UPDATE_SWITCHES = (
    ("AutomaticDownload", "Download new updates"),
    ("AutomaticallyInstallMacOSUpdates", "Install macOS updates"),
    ("CriticalUpdateInstall", "Install Security Responses"),
    ("ConfigDataInstall", "Install system data files"),
)

AUTO_UPDATES = _Check(
    "automatic_updates",
    "Automatic updates",
    "Open System Settings → General → Software Update, click the ⓘ next to Automatic Updates, "
    "and turn on: Check for updates, Download new updates when available, Install macOS updates, "
    "and Install Security Responses and system files.",
    "System Settings → General → Software Update → the ⓘ next to Automatic Updates.",
)


def parse_bool_pref(result: CommandResult) -> Optional[bool]:
    """`defaults read <domain> <key>` → True, False, or None if not set or unreadable."""
    value = result.stdout.strip()
    if result.error or result.returncode != 0:
        return None
    if value in ("1", "true", "YES"):
        return True
    if value in ("0", "false", "NO"):
        return False
    return None


def parse_update_schedule(result: CommandResult) -> Optional[bool]:
    text = result.output
    if result.error:
        return None
    if "Automatic checking for updates is turned on" in text:
        return True
    if "Automatic checking for updates is turned off" in text:
        return False
    return None


def parse_automatic_updates(schedule: CommandResult, prefs: Dict[str, Optional[bool]]) -> dict:
    """prefs: each key in UPDATE_SWITCHES → True, False or None (not set or unreadable)."""
    states = [("Check for updates", parse_update_schedule(schedule))]
    states += [(label, prefs.get(key)) for key, label in UPDATE_SWITCHES]

    def word(value):
        return "on" if value else "not set" if value is None else "off"

    evidence = ", ".join(f"{label}: {word(value)}" for label, value in states)
    off = [label for label, value in states if value is False]
    if off:
        return AUTO_UPDATES.failed(evidence)
    if any(value is None for _, value in states):
        return AUTO_UPDATES.unknown(evidence)
    return AUTO_UPDATES.passed(evidence)


def check_automatic_updates(run: Runner = run_command) -> dict:
    schedule = run([SOFTWAREUPDATE, "--schedule"], DEFAULT_TIMEOUT)
    prefs: Dict[str, Optional[bool]] = {}
    for key, _ in UPDATE_SWITCHES:
        managed = parse_bool_pref(run([DEFAULTS, "read", MANAGED_UPDATE_PREFS, key], DEFAULT_TIMEOUT))
        own = parse_bool_pref(run([DEFAULTS, "read", UPDATE_PREFS, key], DEFAULT_TIMEOUT))
        prefs[key] = managed if managed is not None else own
    return parse_automatic_updates(schedule, prefs)


# -----------------------------------------
# Pending updates
# -----------------------------------------

PENDING_UPDATES = _Check(
    "pending_updates",
    "Updates waiting to install",
    "Save your work, then open System Settings → General → Software Update and click Update Now "
    "(or Restart Now). Your Mac may restart.",
    "System Settings → General → Software Update.",
)


def parse_pending_updates(result: CommandResult) -> dict:
    if result.error:
        return PENDING_UPDATES.unexpected(result)
    text = result.output
    if "No new software available" in text:
        return PENDING_UPDATES.passed("No new software available.")
    # "* Label: macOS 27.3-26C62" then "\tTitle: macOS 27.3, Version: 27.3, ..."
    labels = re.findall(r"^\* Label: (.+)$", result.stdout, re.MULTILINE)
    if labels:
        titles = re.findall(r"^\s*Title: (.+?), Version:", result.stdout, re.MULTILINE) or labels
        return PENDING_UPDATES.failed(f"{len(labels)} waiting: " + "; ".join(t.strip() for t in titles))
    return PENDING_UPDATES.unexpected(result)


def skipped_pending_updates() -> dict:
    return PENDING_UPDATES.unknown(
        "Not checked. Run with --check-updates (it asks Apple's servers, so it needs internet "
        "and can take a minute)."
    )


def check_pending_updates(run: Runner = run_command, timeout: float = UPDATES_TIMEOUT) -> dict:
    return parse_pending_updates(run([SOFTWAREUPDATE, "--list"], timeout))


# -----------------------------------------
# Time Machine
# -----------------------------------------

MAX_BACKUP_AGE_DAYS = 7

TIME_MACHINE = _Check(
    "time_machine",
    "Time Machine backups",
    "Plug in an external drive at least as big as this Mac's storage, then open System Settings → "
    "General → Time Machine → Add Backup Disk. Keep it plugged in (or plug it in often) so backups "
    "run. If you back up another way, such as a backup app, you can ignore this.",
    "System Settings → General → Time Machine shows the latest backup.",
)

# Messages that mean macOS refused to share the information.
_DENIED = ("Operation not permitted", "Full Disk Access", "not authorized", "Permission denied")


def _denied(text: str) -> bool:
    return any(phrase.lower() in text.lower() for phrase in _DENIED)


def parse_time_machine(destinations: CommandResult, latest: Optional[CommandResult], now: datetime) -> dict:
    """destinations: `tmutil destinationinfo`; latest: `tmutil latestbackup` (None if not run).

    Only the date of the latest backup is kept: the backup path holds the disk's
    name and sometimes the computer's, so it isn't reported.
    """
    if destinations.error:
        return TIME_MACHINE.unexpected(destinations)
    text = destinations.output
    if _denied(text):
        return TIME_MACHINE.unknown(
            "macOS didn't allow reading Time Machine settings. The app running the checker "
            "(for example Terminal) may need Full Disk Access."
        )
    if "No destinations configured" in text:
        return TIME_MACHINE.failed("No backup disk is set up for Time Machine.")
    if not re.search(r"^(Name|Kind)\s*:", text, re.MULTILINE):
        return TIME_MACHINE.unexpected(destinations)

    if latest is None or latest.error:
        return TIME_MACHINE.unknown(
            f"A backup disk is set up, but the last backup time couldn't be read: {latest.error if latest else 'not checked'}."
        )
    found = re.search(r"(\d{4}-\d{2}-\d{2}-\d{6})", latest.stdout)
    if found:
        # Time Machine names each backup with the local date and time it finished.
        when = datetime.strptime(found.group(1), "%Y-%m-%d-%H%M%S")
        days = (now - when).days
        evidence = f"Last backup {when:%Y-%m-%d %H:%M}"
        if days <= MAX_BACKUP_AGE_DAYS:
            return TIME_MACHINE.passed(f"{evidence} ({days} days ago)")
        return TIME_MACHINE.failed(
            f"{evidence}, {days} days ago",
            "Connect your backup disk so Time Machine can catch up, or open System Settings → General → "
            "Time Machine and choose Back Up Now.",
        )
    said = latest.output
    if _denied(said):
        return TIME_MACHINE.unknown(
            "A backup disk is set up, but macOS didn't allow reading the last backup time. The app "
            "running the checker (for example Terminal) may need Full Disk Access."
        )
    if "Failed to mount" in said or "not mounted" in said.lower():
        return TIME_MACHINE.unknown(
            "A backup disk is set up, but it isn't connected right now, so the last backup time "
            "can't be read."
        )
    return TIME_MACHINE.unexpected(latest)


def check_time_machine(run: Runner = run_command, now: Optional[datetime] = None) -> dict:
    destinations = run([TMUTIL, "destinationinfo"], DEFAULT_TIMEOUT)
    latest = None
    if not destinations.error and "No destinations configured" not in destinations.output:
        latest = run([TMUTIL, "latestbackup"], 30)
    return parse_time_machine(destinations, latest, now or datetime.now())


# -----------------------------------------
# Screen lock
# -----------------------------------------
#
# `sysadminctl -screenLock status` writes its answer to stderr, after a
# timestamp: "2026-12-19 04:13:28.851 sysadminctl[5188:71370] screenLock delay is 300 seconds".
# It reports how long after the screen saver starts or the display turns off
# a password is needed. It doesn't say when that happens (the idle timer), so
# a Mac whose display never sleeps can still pass; see the README.

MAX_SCREEN_LOCK_DELAY_SECONDS = 300  # 5 minutes

SCREEN_LOCK = _Check(
    "screen_lock",
    "Screen lock",
    "Open System Settings → Lock Screen and set \"Require password after screen saver begins or "
    "display is turned off\" to Immediately (or 5 minutes at most).",
    "System Settings → Lock Screen → Require password after screen saver begins or display is turned off.",
)


def parse_screen_lock(result: CommandResult) -> dict:
    if result.error:
        return SCREEN_LOCK.unexpected(result)
    text = result.output
    match = re.search(r"screenLock delay is (\d+) seconds", text)
    if match:
        seconds = int(match.group(1))
        evidence = f"Password required {seconds} seconds after the screen saver starts or display turns off"
        if seconds <= MAX_SCREEN_LOCK_DELAY_SECONDS:
            return SCREEN_LOCK.passed(evidence)
        return SCREEN_LOCK.failed(evidence)
    if re.search(r"screenLock delay is immediate", text):
        return SCREEN_LOCK.passed("Password required immediately after the screen saver starts or display turns off")
    if re.search(r"screenLock is off", text):
        return SCREEN_LOCK.failed("No password is required after the screen saver starts or display turns off")
    return SCREEN_LOCK.unexpected(result)


def check_screen_lock(run: Runner = run_command) -> dict:
    return parse_screen_lock(run([SYSADMINCTL, "-screenLock", "status"], DEFAULT_TIMEOUT))


# -----------------------------------------
# Automatic login
# -----------------------------------------
#
# sysadminctl writes its answers to stderr, after a timestamp. When automatic
# login is on, the answer has the account's name in it, which isn't reported.

AUTO_LOGIN = _Check(
    "automatic_login",
    "Automatic login",
    "Anyone who turns this Mac on is signed in without a password. Open System Settings → Users & Groups "
    "and set \"Automatically log in as\" to Off.",
    "System Settings → Users & Groups → Automatically log in as.",
)


def parse_automatic_login(result: CommandResult) -> dict:
    if result.error:
        return AUTO_LOGIN.unexpected(result)
    text = result.output
    if re.search(r"\bAutomatic login user: ", text):
        return AUTO_LOGIN.failed("Automatic login is on.")
    for says in (
        "Automatic login is OFF.",
        "Automatic login is disabled because FileVault is enabled.",
        "Automatic login is disabled by your system administrator.",
    ):
        if says in text:
            return AUTO_LOGIN.passed(says)
    return AUTO_LOGIN.unknown("sysadminctl gave an answer this checker doesn't know.")


def check_automatic_login(run: Runner = run_command) -> dict:
    return parse_automatic_login(run([SYSADMINCTL, "-autologin", "status"], DEFAULT_TIMEOUT))


# -----------------------------------------
# Guest account
# -----------------------------------------

GUEST = _Check(
    "guest_account",
    "Guest account",
    "Anyone can use this Mac without a password. Open System Settings → Users & Groups, click the ⓘ next to "
    "Guest User and turn off \"Allow guests to log in to this computer\".",
    "System Settings → Users & Groups → Guest User.",
)


def parse_guest_account(result: CommandResult) -> dict:
    match = re.search(r"\bGuest account (enabled|disabled)\.", result.output)
    if result.error or not match:
        return GUEST.unexpected(result)
    if match.group(1) == "disabled":
        return GUEST.passed(match.group(0))
    return GUEST.failed(match.group(0))


def check_guest_account(run: Runner = run_command) -> dict:
    return parse_guest_account(run([SYSADMINCTL, "-guestAccount", "status"], DEFAULT_TIMEOUT))


# -----------------------------------------
# Sharing: ways into this Mac from the network
# -----------------------------------------
#
# Each of these is a system service that macOS only loads while its switch in
# System Settings → General → Sharing is on. `launchctl print` shows a loaded
# one, and says "Could not find service" otherwise. (`systemsetup` would need
# an administrator.)

SHARING_SERVICES = (
    ("com.apple.screensharing", "Screen Sharing"),
    ("com.apple.smbd", "File Sharing"),
    ("com.openssh.sshd", "Remote Login"),
)

SHARING = _Check(
    "sharing_services",
    "Sharing (screen, files, remote login)",
    "Open System Settings → General → Sharing and turn off what you don't use. If you turned it on yourself and "
    "use it, you can ignore this: check that only the right people are allowed, with the ⓘ next to it.",
    "System Settings → General → Sharing: Screen Sharing, File Sharing and Remote Login (under Advanced).",
)


def parse_service_loaded(label: str, result: CommandResult) -> Optional[bool]:
    """True or False, or None if launchctl said neither."""
    if result.error:
        return None
    if result.returncode == 0 and result.stdout.startswith(f"system/{label} = {{"):
        return True
    if result.returncode != 0 and f'Could not find service "{label}" in domain for system' in result.output:
        return False
    return None


def parse_sharing_services(loaded: Dict[str, Optional[bool]]) -> dict:
    """loaded: each label in SHARING_SERVICES → True (on), False (off) or None (couldn't tell)."""
    def named(value):
        return [name for label, name in SHARING_SERVICES if loaded.get(label) is value]

    on, unsure = named(True), named(None)
    evidence = "; ".join(part for part in (
        f"On: {', '.join(on)}" if on else "",
        f"Couldn't tell: {', '.join(unsure)}" if unsure else "",
        f"Off: {', '.join(named(False))}" if named(False) else "",
    ) if part)
    if on:
        return SHARING.failed(evidence)
    if unsure:
        return SHARING.unknown(evidence)
    return SHARING.passed(evidence)


def check_sharing_services(run: Runner = run_command) -> dict:
    return parse_sharing_services({
        label: parse_service_loaded(label, run([LAUNCHCTL, "print", f"system/{label}"], DEFAULT_TIMEOUT))
        for label, _ in SHARING_SERVICES
    })


# -----------------------------------------
# Find My Mac and Activation Lock
# -----------------------------------------
#
# macOS has no documented command for Find My Mac. Activation Lock is in
# system_profiler, and it only goes on together with Find My Mac, so "on" there
# settles both. Otherwise the switch's own preference is read.

FIND_MY_PREFS = "/Library/Preferences/com.apple.FindMyMac"

FIND_MY = _Check(
    "find_my_mac",
    "Find My Mac",
    "If this Mac is lost or stolen, you couldn't find, lock or erase it, and someone else could set it up as "
    "their own. Open System Settings → click your name → iCloud → Find My Mac and turn it on. If work looks "
    "after this Mac, ask them first: they may protect it another way.",
    "System Settings → click your name → iCloud → Find My Mac.",
)


def parse_activation_lock(result: CommandResult) -> Optional[bool]:
    """Only this one value is taken: the same output has the serial number."""
    if result.error:
        return None
    try:
        status = json.loads(result.stdout)["SPHardwareDataType"][0].get("activation_lock_status")
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        return None
    return {"activation_lock_enabled": True, "activation_lock_disabled": False}.get(status)


def parse_find_my_mac(locked: Optional[bool], find_my: Optional[bool]) -> dict:
    """Each True, False or None (not set, not on this Mac, or unreadable)."""
    if locked:
        return FIND_MY.passed("Activation Lock is on, so Find My Mac is too.")
    lock = "Activation Lock is off." if locked is False else "This Mac doesn't say whether Activation Lock is on."
    if find_my:
        return FIND_MY.passed(f"Find My Mac is on. {lock}")
    if find_my is False:
        return FIND_MY.failed(f"Find My Mac is off. {lock}")
    return FIND_MY.unknown(f"Couldn't tell whether Find My Mac is on. {lock}")


def check_find_my_mac(run: Runner = run_command) -> dict:
    locked = parse_activation_lock(run([SYSTEM_PROFILER, "SPHardwareDataType", "-json"], 30))
    find_my = None if locked else parse_bool_pref(run([DEFAULTS, "read", FIND_MY_PREFS, "FMMEnabled"], DEFAULT_TIMEOUT))
    return parse_find_my_mac(locked, find_my)


# -----------------------------------------
# XProtect, the malware scanner built into macOS
# -----------------------------------------

# Apple usually updates it every few weeks. Three months without one means something stops it.
MAX_XPROTECT_AGE_DAYS = 90

XPROTECT_CHECK = _Check(
    "xprotect",
    "Built-in malware protection (XProtect)",
    "Restart this Mac and let it stay on and online for a while. Then check that \"Install Security Responses and "
    "system files\" is on: System Settings → General → Software Update → the ⓘ next to Automatic Updates. If this "
    "stays, ask whoever looks after this Mac, or Apple Support.",
    "it can only be checked in Terminal, by typing xprotect status and pressing Return.",
)


def parse_xprotect(status: CommandResult, version: CommandResult, now: datetime) -> dict:
    """status: `xprotect status`; version: `xprotect version`; now: with its time zone."""
    if status.error:
        return XPROTECT_CHECK.unexpected(status)
    scans = {
        name: re.search(rf"^XProtect {name} scans: (enabled|disabled)\s*$", status.stdout, re.MULTILINE)
        for name in ("launch", "background")
    }
    if any(found and found.group(1) == "disabled" for found in scans.values()):
        return XPROTECT_CHECK.failed(" ".join(found.group(0).strip() + "." for found in scans.values() if found))
    if not all(scans.values()):
        return XPROTECT_CHECK.unexpected(status)

    dated = re.search(r"^Version: (\d+) Installed: (\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} [+-]\d{4})", version.stdout, re.MULTILINE)
    if version.error or not dated:
        return XPROTECT_CHECK.unknown("Its scans are on, but the date of its last update couldn't be read.")
    updated = datetime.strptime(dated.group(2), "%Y-%m-%d %H:%M:%S %z")
    days = max(0, (now - updated).days)
    evidence = f"Scans are on. Version {dated.group(1)}, updated {updated:%Y-%m-%d} ({days} days ago)"
    if days > MAX_XPROTECT_AGE_DAYS:
        return XPROTECT_CHECK.failed(evidence)
    return XPROTECT_CHECK.passed(evidence)


def check_xprotect(run: Runner = run_command, now: Optional[datetime] = None) -> dict:
    status = run([XPROTECT, "status"], DEFAULT_TIMEOUT)
    version = run([XPROTECT, "version"], DEFAULT_TIMEOUT)
    return parse_xprotect(status, version, now or datetime.now(timezone.utc))


# -----------------------------------------
# Device identity
# -----------------------------------------

def parse_device_model(result: CommandResult) -> str:
    """The model name only, e.g. "MacBook Air".

    system_profiler's output also includes the serial number, hardware UUID
    and provisioning UDID. Only the model name is taken from it.
    """
    if result.error or not result.stdout.strip():
        return "unknown"
    try:
        data = json.loads(result.stdout)
        hardware = data["SPHardwareDataType"][0]
    except (ValueError, KeyError, IndexError, TypeError):
        return "unknown"
    model = hardware.get("machine_name") if isinstance(hardware, dict) else None
    return model.strip() if isinstance(model, str) and model.strip() else "unknown"


def device_model(run: Runner = run_command) -> str:
    return parse_device_model(run([SYSTEM_PROFILER, "SPHardwareDataType", "-json"], 30))


def os_version(run: Runner = run_command) -> str:
    return parse_os_version(run([SW_VERS, "-productVersion"], DEFAULT_TIMEOUT)) or "unknown"
