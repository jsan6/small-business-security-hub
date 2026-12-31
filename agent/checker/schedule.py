"""Running the checker once a day with launchd, the scheduler built into macOS.

`check.py --schedule` writes a LaunchAgent: a small settings file in
~/Library/LaunchAgents that tells macOS to run `check.py --send --quiet
--check-updates` every day. It runs as you, only while you're logged in (so
it can read its Keychain item), and if the Mac was asleep at that time, it
runs when the Mac wakes.

Nothing runs as an administrator. The job only does what --send does: read
settings and send the report.

What it writes:
  ~/Library/LaunchAgents/com.securityhub.checker.plist   the schedule
  ~/Library/Logs/SecurityHub/checker.log                 errors only, one line each

`check.py --unschedule` (or --unpair) removes the schedule. The log stays, so
you can still read why past runs failed; it's safe to delete.

Scanning your home network is a second, separate job, and only exists if you
turned it on with `check.py --network-on`. It asks Security Hub every 2 minutes
whether you asked for a scan (network_run.py). `--network-off` removes it.

  ~/Library/LaunchAgents/com.securityhub.network.plist
"""

from __future__ import annotations

import os
import plistlib
import subprocess
import tempfile
from pathlib import Path
from typing import Callable, Optional

from .client import ClientError

LABEL = "com.securityhub.checker"
NETWORK_LABEL = "com.securityhub.network"
NETWORK_SECONDS = 120
LAUNCHCTL = "/bin/launchctl"
SYSTEM_PYTHON = "/usr/bin/python3"
DEFAULT_TIME = "12:30"  # midday: a time most Macs are awake

Run = Callable[..., subprocess.CompletedProcess]


def plist_path(home: Path, label: str = LABEL) -> Path:
    return home / "Library" / "LaunchAgents" / f"{label}.plist"


def log_path(home: Path) -> Path:
    return home / "Library" / "Logs" / "SecurityHub" / "checker.log"


def parse_time(text: str) -> tuple:
    """ "12:30" → (12, 30). 24-hour clock."""
    try:
        hour_text, minute_text = text.strip().split(":")
        hour, minute = int(hour_text), int(minute_text)
    except ValueError:
        raise ClientError(f"{text!r} isn't a time. Use the 24-hour clock, e.g. 12:30 or 09:00.") from None
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ClientError(f"{text!r} isn't a time. Use the 24-hour clock, e.g. 12:30 or 09:00.")
    return hour, minute


def build_plist(python: str, script: str, hour: int, minute: int, home: Path) -> dict:
    return {
        "Label": LABEL,
        # -B: don't write __pycache__ files.
        "ProgramArguments": [python, "-B", script, "--send", "--quiet", "--check-updates"],
        "StartCalendarInterval": {"Hour": hour, "Minute": minute},
        # The report itself is never logged: only error lines (stderr).
        "StandardOutPath": "/dev/null",
        "StandardErrorPath": str(log_path(home)),
        # A background job: macOS may run it a little later to save energy.
        "ProcessType": "Background",
        "LowPriorityIO": True,
        "Nice": 10,
    }


def build_network_plist(python: str, script: str, home: Path) -> dict:
    return {
        "Label": NETWORK_LABEL,
        "ProgramArguments": [python, "-B", script, "--network-check-in", "--quiet"],
        "StartInterval": NETWORK_SECONDS,  # not while the Mac sleeps
        "RunAtLoad": True,                 # the first one right away, so the page sees this Mac
        "StandardOutPath": "/dev/null",
        "StandardErrorPath": str(log_path(home)),
        # Not "ProcessType": "Background": macOS stretches its short pauses, and a scan took 87 seconds.
        "LowPriorityIO": True,
        "Nice": 10,
    }


def _launchctl(args, run: Run) -> subprocess.CompletedProcess:
    return run([LAUNCHCTL, *args], shell=False, timeout=15, capture_output=True, text=True,
               stdin=subprocess.DEVNULL)


def _domain() -> str:
    return f"gui/{os.getuid()}"


def is_scheduled(run: Run = subprocess.run, label: str = LABEL) -> bool:
    """True if launchd has the job loaded (`launchctl print` exits 113 if not)."""
    return _launchctl(["print", f"{_domain()}/{label}"], run).returncode == 0


def python_for_schedule(current: str) -> str:
    """The Python the scheduled job uses.

    Apple's own /usr/bin/python3 is preferred: it doesn't disappear when a
    project's virtual environment is deleted or a Homebrew Python is upgraded.
    """
    return SYSTEM_PYTHON if os.path.exists(SYSTEM_PYTHON) else current


def install(
    script: str,
    python: str,
    time_text: str = DEFAULT_TIME,
    home: Optional[Path] = None,
    run: Run = subprocess.run,
) -> dict:
    """Write the LaunchAgent and load it, replacing any earlier one."""
    hour, minute = parse_time(time_text)
    home = home or Path.home()
    path = _load(LABEL, build_plist(python, os.path.abspath(script), hour, minute, home), home, run)
    return {"time": f"{hour:02d}:{minute:02d}", "plist": str(path), "log": str(log_path(home))}


def install_network(script: str, python: str, home: Optional[Path] = None, run: Run = subprocess.run) -> Path:
    """Start asking Security Hub every 2 minutes whether to scan the home network."""
    home = home or Path.home()
    return _load(NETWORK_LABEL, build_network_plist(python, os.path.abspath(script), home), home, run)


def _load(label: str, settings: dict, home: Path, run: Run) -> Path:
    """Write a LaunchAgent and load it, replacing any earlier one with the same name."""
    path = plist_path(home, label)
    path.parent.mkdir(parents=True, exist_ok=True)
    log_path(home).parent.mkdir(parents=True, exist_ok=True)

    # Write to a temporary file, then move it into place, so launchd never
    # sees a half-written file.
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{label}.", suffix=".plist")
    try:
        with os.fdopen(handle, "wb") as file:
            plistlib.dump(settings, file)
        os.chmod(temporary, 0o644)
        os.replace(temporary, path)
    except BaseException:
        if os.path.exists(temporary):
            os.unlink(temporary)
        raise

    _launchctl(["bootout", f"{_domain()}/{label}"], run)  # fine if it wasn't loaded
    loaded = _launchctl(["bootstrap", _domain(), str(path)], run)
    if loaded.returncode != 0:
        raise ClientError(
            f"macOS didn't accept the schedule: {(loaded.stderr or loaded.stdout or '').strip() or loaded.returncode}"
        )
    return path


def uninstall(home: Optional[Path] = None, run: Run = subprocess.run, label: str = LABEL) -> bool:
    """Unload and delete the LaunchAgent. True if there was one."""
    home = home or Path.home()
    path = plist_path(home, label)
    existed = path.exists()
    if existed:
        path.unlink()  # first: unloading a job from inside itself ends it right there
    unloaded = _launchctl(["bootout", f"{_domain()}/{label}"], run).returncode == 0
    return unloaded or existed
