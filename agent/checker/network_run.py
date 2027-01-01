"""Asking Security Hub whether there's something to do, and sending what was found.

Runs every 2 minutes, only on a Mac where you ran `check.py --network-on`:

  1. POST /api/network/check-in   "I'm here, and I am (or am not) at home."
     The answer: nothing to do, scan now, check one device's doors, or stop.
  2. If it's time to scan: POST /api/network/scans/<number>, once when the
     first devices are found and once at the end.
  3. If it's to check a device's doors: POST /api/network/doors/<number>, once,
     with the numbers of the open ones.

Both use the token this Mac got when it was paired. Away from home it says only
that it isn't home, never where it is. Security Hub can ask for those two things and
nothing else. Where, how, which doors and how often are decided on this Mac
(network_scan.py, network_doors.py).
"""

from __future__ import annotations

import subprocess
from typing import Callable, List, Optional, Set, Tuple

from . import CHECKER_VERSION, client, network_doors, network_here, network_scan, schedule
from .macos import Runner, run_command
from .network_here import NotAllowed
from .network_home import Memory

HOME = "home"
NO_HOME_YET = "no_home_yet"

# What we say when this Mac can't scan. Anything about where it is stays here.
_SAYABLE = {
    network_here.OFFLINE, network_here.VPN, network_here.ROUTER_UNKNOWN,
    network_scan.NOT_HOME, network_scan.NO_PERMISSION, network_scan.TOO_SOON, network_scan.MOVED,
}
# The same, when it can't check a device's doors.
_SAYABLE_ABOUT_DOORS = (_SAYABLE - {network_scan.TOO_SOON}) | {
    network_doors.DOORS_TOO_SOON, network_doors.GONE, network_doors.NOT_BY_ITSELF, network_doors.FAILED,
}


def sayable(reason: str, words: Set[str] = _SAYABLE) -> str:
    return reason if reason in words else network_scan.NOT_HOME


def where(memory: Memory, run: Runner = run_command) -> str:
    try:
        network = network_here.look(run)
    except NotAllowed as refused:
        return sayable(refused.reason)
    if not memory.homes:
        return NO_HOME_YET
    return HOME if memory.is_home(network) else network_scan.NOT_HOME


def check_in(
    pairing: Tuple[str, str],
    memory: Memory,
    run: Runner = run_command,
    post: Callable = client.post_json,
    scan: Callable = network_scan.scan,
    doors: Callable = network_doors.check,
    stop: Optional[Callable[[], None]] = None,
) -> str:
    """One check-in. Returns what happened, in a word or two."""
    server, token = pairing

    def tell(path: str, payload: dict) -> dict:
        return post(client.api_url(server, path), payload, token=token)

    answer = tell("/network/check-in", {"checker_version": CHECKER_VERSION, "state": where(memory, run)})
    if answer.get("stop") is True:
        memory.forget()
        if stop:
            stop()
        return "stopped"
    asked = answer.get("scan")
    if not isinstance(asked, dict):
        if isinstance(answer.get("doors"), dict):
            return check_doors(answer["doors"], memory, run, tell, doors)
        return "nothing to do"
    number = _number(asked)

    def report(stage: str, devices: List[dict]) -> None:
        tell(f"/network/scans/{number}", {"stage": stage, "devices": devices})

    try:
        scan(memory, report, this_is_home=asked.get("this_is_home") is True, run=run)
    except NotAllowed as refused:
        tell(f"/network/scans/{number}", {"stage": "problem", "problem": sayable(refused.reason)})
        return f"not scanned: {sayable(refused.reason)}"
    return "scanned"


def _number(asked: dict) -> int:
    number = asked.get("id")
    if type(number) is not int or number < 1:
        raise client.ClientError("Security Hub sent back something unexpected.")
    return number


def check_doors(asked: dict, memory: Memory, run: Runner, tell: Callable[[str, dict], dict], doors: Callable) -> str:
    number = _number(asked)
    try:
        # Only which device. Anything else in the answer, such as a list of doors, isn't looked at.
        found = doors(memory, asked.get("hardware"), asked.get("last_address"), run=run)
    except NotAllowed as refused:
        reason = sayable(refused.reason, _SAYABLE_ABOUT_DOORS)
        tell(f"/network/doors/{number}", {"stage": "problem", "problem": reason})
        return f"doors not checked: {reason}"
    tell(f"/network/doors/{number}", {"stage": "done", "open": found["open"], "answered": found["answered"]})
    return "doors checked"


def turn_off(run: Callable = subprocess.run, memory: Optional[Memory] = None) -> bool:
    """Forget the home network and stop checking in. True if it was on."""
    forgot = (memory or Memory()).forget()  # before removing the job, which may be what's running this
    return schedule.uninstall(run=run, label=schedule.NETWORK_LABEL) or forgot
