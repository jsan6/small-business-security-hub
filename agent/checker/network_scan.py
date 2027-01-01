"""One scan of the home network, and exactly what it reports.

    look where we are → home? → sweep → Bonjour → SSDP → still home? → report

The network is checked again before every step and every report. If the Mac moved
to another network during the scan, it stops and everything found is thrown away.
"""

from __future__ import annotations

import ipaddress
from typing import Callable, Dict, List, Optional

from . import network_find as find
from .macos import Runner, run_command
from .network_here import (
    HOTSPOT, NOT_PRIVATE, OFFLINE, OTHER_CONNECTION, ROUTER_UNKNOWN, VPN,
    Network, NotAllowed, ipv6_neighbours, look, neighbours,
)
from .network_home import Memory

NOT_HOME = "not_home"
TOO_SOON = "too_soon"
NO_PERMISSION = "no_permission"
MOVED = "moved"

EXPLAINED = {
    OFFLINE: "this Mac isn't connected to a network.",
    VPN: "a VPN is on, so this Mac's connection doesn't show your home network. Turn it off and try again.",
    HOTSPOT: "this is a phone's hotspot, not your home network.",
    OTHER_CONNECTION: "this Mac isn't on Wi-Fi or Ethernet.",
    NOT_PRIVATE: "this isn't a home network: its addresses are public.",
    ROUTER_UNKNOWN: "macOS doesn't show this network's router, so we can't tell whether it's your home.",
    NOT_HOME: "this Mac isn't on your home network. To add this one, use the Network page in Security Hub.",
    TOO_SOON: "the last scan was less than 5 minutes ago.",
    NO_PERMISSION: "macOS didn't let the checker use your local network. In System Settings > Privacy & Security > Local Network, turn on Python.",
    MOVED: "this Mac moved to another network during the scan, so what it found was thrown away.",
}

# One hardware address with this many addresses is a Wi-Fi extender (or similar)
# standing in for the devices behind it.
STANDS_IN_FROM = 3
MOST_DEVICES = 254

# Everything a report may hold about a device. Nothing else ever leaves this Mac.
DEVICE_FIELDS = ("hardware", "addresses", "ipv6", "router", "this_mac", "names", "services", "details", "behind")
BEHIND_FIELDS = ("address", "names", "services", "details")


def _said(found: Optional[find.Found]) -> dict:
    found = found or find.Found()
    return {"names": list(found.names), "services": sorted(found.services), "details": dict(found.details)}


def _merge(items: List[Optional[find.Found]]) -> find.Found:
    merged = find.Found()
    for item in items:
        if item is None:
            continue
        for name in item.names:
            merged.add_name(name)
        for service in item.services:
            merged.add_service(service)
        for key, value in item.details.items():
            merged.add_detail(key, value)
    return merged


def devices(network: Network, near: Dict[str, str], ipv6: List[str], said: Dict[str, find.Found]) -> List[dict]:
    """One entry per hardware address: who's here, and what each one said."""
    by_hardware: Dict[str, List[str]] = {network.router_hardware: [network.router], network.hardware: [network.address]}
    for address, hardware in near.items():
        if find.inside(network, address):
            known = by_hardware.setdefault(hardware, [])
            if address not in known:
                known.append(address)

    result = []
    for hardware, addresses in by_hardware.items():
        addresses = sorted(addresses, key=ipaddress.IPv4Address)
        router, this_mac = hardware == network.router_hardware, hardware == network.hardware
        entry = {
            "hardware": hardware, "addresses": addresses, "ipv6": hardware in ipv6,
            "router": router, "this_mac": this_mac, "behind": [],
        }
        others = [address for address in addresses if address != network.router]
        if not this_mac and len(addresses) >= STANDS_IN_FROM:
            # An extender. What it passes on isn't about the extender, so keep each apart.
            entry.update(_said(said.get(network.router) if router else None))
            entry["behind"] = [{"address": address, **_said(said.get(address))} for address in others]
        else:
            entry.update(_said(_merge([said.get(address) for address in addresses])))
        result.append(entry)
    result.sort(key=lambda item: (not item["router"], ipaddress.IPv4Address(item["addresses"][0])))
    return result[:MOST_DEVICES]


def only_what_we_promise(entries: List[dict]) -> List[dict]:
    """The last step before sending: drop anything that isn't on the lists above."""
    return [
        {
            **{key: entry[key] for key in DEVICE_FIELDS if key != "behind"},
            "behind": [{key: item[key] for key in BEHIND_FIELDS} for item in entry["behind"]],
        }
        for entry in entries
    ]


def scan(
    memory: Memory,
    report: Callable[[str, List[dict]], None],
    this_is_home: bool = False,
    run: Runner = run_command,
    open_socket=find.open_socket,
    read=find.read_description,
    pace: Callable[[], find.Pace] = find.Pace,
) -> Network:
    """Scan if this is home, calling report("found", ...) and then report("done", ...).

    Before those, report("asking", []) if macOS is asking the person at this Mac
    whether the checker may use the local network.

    this_is_home: you just said so in Security Hub, so remember this network first.
    NotAllowed, with the reason, if it won't.
    """
    network = look(run)
    if this_is_home:
        memory.remember(network)
    if not memory.is_home(network):
        raise NotAllowed(NOT_HOME)
    if memory.wait():
        raise NotAllowed(TOO_SOON)
    memory.scanned()  # before sending anything, so a crash can't lead to scanning again and again

    def still_home() -> None:
        try:
            now = look(run)
        except NotAllowed:
            raise NotAllowed(MOVED) from None
        if (now.router_hardware, now.range, now.interface) != (network.router_hardware, network.range, network.interface):
            raise NotAllowed(MOVED)

    def everyone(said: Dict[str, find.Found]) -> List[dict]:
        found = devices(network, neighbours(network.interface, run), ipv6_neighbours(network.interface, run), said)
        still_home()
        return only_what_we_promise(found)

    def read_at_home(*page) -> bytes:
        still_home()
        return read(*page)

    try:
        with open_socket(network) as sock:
            timing = pace()
            if not find.allowed(network, sock, lambda: report("asking", []), timing.sleep):
                raise find.Blocked()
            still_home()  # someone may have taken a while to click Allow
            for turn in range(find.TIMES_ASKED):
                find.sweep(network, sock, timing)
                if turn == 0:
                    report("found", everyone({}))
            still_home()
            said = find.ask_bonjour(network, sock, list(neighbours(network.interface, run)), timing)
            still_home()
            for address, more in find.ask_ssdp(network, sock, read=read and read_at_home).items():
                said[address] = _merge([said.get(address), more])
    except find.Blocked:
        raise NotAllowed(NO_PERMISSION) from None
    report("done", everyone(said))
    return network
