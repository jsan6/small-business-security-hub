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
LAUNCHCTL = "/bin/launchctl"
SYSTEM_PYTHON = "/usr/bin/python3"
DEFAULT_TIME = "12:30"  # midday: a time most Macs are awake

Run = Callable[..., subprocess.CompletedProcess]


def plist_path(home: Path) -> Path:
    return home / "Library" / "LaunchAgents" / f"{LABEL}.plist"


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


def _launchctl(args, run: Run) -> subprocess.CompletedProcess:
    return run([LAUNCHCTL, *args], shell=False, timeout=15, capture_output=True, text=True,
               stdin=subprocess.DEVNULL)


def _domain() -> str:
    return f"gui/{os.getuid()}"


def is_scheduled(run: Run = subprocess.run) -> bool:
    """True if launchd has the job loaded (`launchctl print` exits 113 if not)."""
    return _launchctl(["print", f"{_domain()}/{LABEL}"], run).returncode == 0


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
    path = plist_path(home)
    settings = build_plist(python, os.path.abspath(script), hour, minute, home)

    path.parent.mkdir(parents=True, exist_ok=True)
    log_path(home).parent.mkdir(parents=True, exist_ok=True)

    # Write to a temporary file, then move it into place, so launchd never
    # sees a half-written file.
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{LABEL}.", suffix=".plist")
    try:
        with os.fdopen(handle, "wb") as file:
            plistlib.dump(settings, file)
        os.chmod(temporary, 0o644)
        os.replace(temporary, path)
    except BaseException:
        if os.path.exists(temporary):
            os.unlink(temporary)
        raise

    _launchctl(["bootout", f"{_domain()}/{LABEL}"], run)  # fine if it wasn't loaded
    loaded = _launchctl(["bootstrap", _domain(), str(path)], run)
    if loaded.returncode != 0:
        raise ClientError(
            f"macOS didn't accept the schedule: {(loaded.stderr or loaded.stdout or '').strip() or loaded.returncode}"
        )
    return {"time": f"{hour:02d}:{minute:02d}", "plist": str(path), "log": str(log_path(home))}


def uninstall(home: Optional[Path] = None, run: Run = subprocess.run) -> bool:
    """Unload and delete the LaunchAgent. True if there was one."""
    home = home or Path.home()
    path = plist_path(home)
    unloaded = _launchctl(["bootout", f"{_domain()}/{LABEL}"], run).returncode == 0
    existed = path.exists()
    if existed:
        path.unlink()
    return unloaded or existed
