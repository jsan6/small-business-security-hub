"""Is a door open on one of your devices? Only when you asked for that device in Security Hub.

A "door" (a TCP port) is checked by starting a connection and closing it again.
Nothing is ever sent through it: no login, no request, not one byte.

This Mac decides, whatever Security Hub asks for:

  - which doors: only the fixed list below. Security Hub can't name one.
  - where: only on the network you said is home (network_home.py), and never
    past its router. Security Hub names a device by its hardware address; its
    address is looked up here, and looked up again before every door.
  - how much: one device at a time, one door at a time, with a pause between.
  - how often: once an hour for each device, remembered on this Mac.
"""

from __future__ import annotations

import errno
import socket
import time
from typing import Callable, List, Optional

from . import network_find as find
from .macos import Runner, run_command
from .network_here import ROUTER_UNKNOWN, Network, NotAllowed, look, neighbours, tidy_hardware
from .network_home import Memory
from .network_scan import MOVED, NO_PERMISSION, NOT_HOME, STANDS_IN_FROM

# Doors that are risky when open, or that lead to a device's settings. What each
# one is, and what to do about it, is Security Hub's to explain (backend/app/network_doors.py).
# Not on it: printers' own printing door (9100), where a connection alone can print a page.
DOORS = (
    21, 22, 23, 2323,                       # file transfer, remote sign-in
    80, 443, 8080, 8443,                    # settings pages
    445, 548,                               # shared folders
    554, 8554,                              # camera video
    1433, 3306, 5432, 6379, 9200, 27017,    # databases
    3389, 5900,                             # remote control of the screen
    49152,                                  # UPnP
)
DOOR_SECONDS = 1.0
PAUSE_SECONDS = 0.25

DOORS_TOO_SOON = "doors_too_soon"
GONE = "gone"                    # not here now, or its address changed during the check
NOT_BY_ITSELF = "not_by_itself"  # an extender: several devices answer for this address
FAILED = "failed"                # this Mac couldn't connect, so the check says nothing about the device

OPEN, CLOSED, SILENT = "open", "closed", "silent"

_NO_ANSWER = (errno.EHOSTDOWN, errno.ETIMEDOUT)
_SAID_NO = (errno.ECONNREFUSED, errno.ECONNRESET)


class CouldntConnect(Exception):
    """Something went wrong on this Mac. Never "it didn't answer": that would say something about the device."""


def knock(network: Network, address: str, door: int) -> str:
    """Start a connection, and close it. The last checks before a device is touched are here."""
    if door not in DOORS or not find.inside(network, address):
        raise ValueError("Not a door, or an address, this checker checks.")
    return _connect(network.interface, network.address, address, door)


def _connect(interface: str, own: str, address: str, door: int) -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        # Only through the home connection, and it can't pass a router.
        sock.setsockopt(socket.IPPROTO_IP, find._IP_BOUND_IF, socket.if_nametoindex(interface))
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_TTL, 1)
        sock.bind((own, 0))
        sock.settimeout(DOOR_SECONDS)
        try:
            sock.connect((address, door))
        except socket.timeout:
            return SILENT
        except OSError as error:
            if error.errno in _SAID_NO:
                return CLOSED
            if error.errno in _NO_ANSWER:
                return SILENT
            if error.errno in find._NOT_ALLOWED:
                raise find.Blocked() from None
            raise CouldntConnect() from None
        return OPEN


def _wake(network: Network, address: Optional[str]) -> None:
    """One empty packet, so macOS asks who has this address. As a scan does for every address."""
    if isinstance(address, str) and find.inside(network, address):
        with find.open_socket(network) as sock:
            find._knock(sock, address)
        time.sleep(1)


def check(
    memory: Memory,
    hardware: str,
    last_address: Optional[str] = None,
    run: Runner = run_command,
    knock: Callable[[Network, str, int], str] = knock,
    sleep: Callable[[float], None] = time.sleep,
    wake: Callable[[Network, Optional[str]], None] = _wake,
) -> dict:
    """Which doors are open on the device with this hardware address. NotAllowed, with the reason, if it won't."""
    network = look(run)
    if not memory.is_home(network):
        raise NotAllowed(NOT_HOME)
    wanted = tidy_hardware(hardware if isinstance(hardware, str) else "")
    if wanted is None or wanted == network.hardware:
        raise NotAllowed(GONE)
    if memory.wait_for_doors(wanted):
        raise NotAllowed(DOORS_TOO_SOON)

    def where(now: Network) -> Optional[str]:
        found = sorted(
            address for address, near in neighbours(now.interface, run).items() if near == wanted and find.inside(now, address))
        if wanted == now.router_hardware:
            return now.router
        if len(found) >= STANDS_IN_FROM:
            raise NotAllowed(NOT_BY_ITSELF)
        return found[0] if found else None

    address = where(network)
    if address is None:
        wake(network, last_address)  # it only helps to find it: the hardware address still has to match
        address = where(network)
    if address is None:
        raise NotAllowed(GONE)

    memory.doors_checked(wanted)  # before the first one, so a crash can't lead to checking again and again
    opened: List[int] = []
    answered = False
    try:
        for number, door in enumerate(DOORS):
            if number:
                sleep(PAUSE_SECONDS)
            _still_there(network, address, where, run)
            result = knock(network, address, door)
            answered = answered or result in (OPEN, CLOSED)
            if result == OPEN:
                opened.append(door)
        _still_there(network, address, where, run)
    except find.Blocked:
        raise NotAllowed(NO_PERMISSION if not answered else GONE) from None
    except CouldntConnect:
        raise NotAllowed(FAILED) from None
    return {"open": opened, "answered": answered}


def _still_there(network: Network, address: str, where: Callable[[Network], Optional[str]], run: Runner) -> None:
    """Still home, and is this address still the same device? Otherwise we'd knock on someone else's door."""
    try:
        now = look(run)
    except NotAllowed as refused:
        raise NotAllowed(ROUTER_UNKNOWN if refused.reason == ROUTER_UNKNOWN else MOVED) from None
    if (now.router_hardware, now.range, now.interface) != (network.router_hardware, network.range, network.interface):
        raise NotAllowed(MOVED)
    if where(now) != address:
        raise NotAllowed(GONE)
