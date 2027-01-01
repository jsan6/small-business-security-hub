"""Which network is this Mac on, and may it be scanned?

Only reads what macOS already knows (its routes, its own addresses, the list
of its network ports, and its neighbour list). Sends nothing.

Refused, each with its own reason: no network, a VPN, a phone's hotspot, any
connection that isn't Wi-Fi or Ethernet, a public address range, and a router
whose hardware address can't be read (without it we can't tell your home from
somewhere else). Being allowed here isn't enough to scan: it must also be a
network you said is yours (network_home.py).
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from .macos import Runner, run_command

ROUTE = "/sbin/route"
IFCONFIG = "/sbin/ifconfig"
NETWORKSETUP = "/usr/sbin/networksetup"
ARP = "/usr/sbin/arp"
NDP = "/usr/sbin/ndp"

SMALLEST_PREFIX = 24  # never more than 254 addresses, however big the network is

# The address ranges home and office networks use (RFC 1918). Not 100.64/10 or 169.254/16.
PRIVATE_RANGES = tuple(ipaddress.ip_network(text) for text in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
# What every iPhone and iPad hotspot uses.
APPLE_HOTSPOT = ipaddress.ip_network("172.20.10.0/28")
# Any public address: only used to ask macOS which way it would go. Nothing is sent to it.
SOMEWHERE_PUBLIC = "1.1.1.1"

OFFLINE = "offline"
VPN = "vpn"
HOTSPOT = "hotspot"
OTHER_CONNECTION = "other_connection"
NOT_PRIVATE = "not_private"
ROUTER_UNKNOWN = "router_unknown"


@dataclass(frozen=True)
class Network:
    interface: str
    kind: str                       # "wifi" or "ethernet"
    address: str                    # this Mac's own
    hardware: str                   # this Mac's own
    router: str
    router_hardware: str
    range: ipaddress.IPv4Network    # what may be scanned: a /24 or smaller


class NotAllowed(Exception):
    """This network won't be scanned. `reason` is one of the words above."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


# -----------------------------------------
# Reading the tools' output
# -----------------------------------------

_HARDWARE = re.compile(r"^[0-9a-fA-F]{1,2}(:[0-9a-fA-F]{1,2}){5}$")


def tidy_hardware(text: str) -> Optional[str]:
    """ "0:1a:2:3:4:5" → "00:1a:02:03:04:05". None for anything that isn't one device's address."""
    if not _HARDWARE.match(text or ""):
        return None
    parts = [int(part, 16) for part in text.split(":")]
    if parts[0] & 1 or not any(parts):  # a group address (also ff:ff:...), or all zeros
        return None
    return ":".join(f"{part:02x}" for part in parts)


def parse_route(text: str) -> Tuple[Optional[str], Optional[str]]:
    """(gateway, interface) from `route -n get`."""
    found = dict(re.findall(r"^\s*(gateway|interface):\s*(\S+)", text, re.M))
    return found.get("gateway"), found.get("interface")


def parse_ports(text: str) -> Dict[str, str]:
    """{"en0": "Wi-Fi"} from `networksetup -listallhardwareports`."""
    return dict(
        (device, name.strip())
        for name, device in re.findall(r"^Hardware Port: (.+)\nDevice: (\S+)", text, re.M)
    )


def parse_addresses(text: str) -> Tuple[Optional[str], Optional[ipaddress.IPv4Interface]]:
    """(hardware address, IPv4 address with its mask) from `ifconfig en0`."""
    hardware = re.search(r"^\s*ether (\S+)", text, re.M)
    address = re.search(r"^\s*inet (\S+) netmask 0x([0-9a-f]{8})", text, re.M)
    own = tidy_hardware(hardware.group(1)) if hardware else None
    if not address:
        return own, None
    prefix = bin(int(address.group(2), 16)).count("1")
    try:
        return own, ipaddress.IPv4Interface(f"{address.group(1)}/{prefix}")
    except ValueError:
        return own, None


def parse_neighbours(text: str, interface: str) -> Dict[str, str]:
    """{IPv4 address: hardware address} from `arp -an`, for one connection only."""
    found = {}
    for address, hardware, device in re.findall(r"\(([0-9.]+)\) at (\S+) on (\S+)", text):
        tidy = tidy_hardware(hardware)
        if tidy and device == interface:
            found[address] = tidy
    return found


def parse_ipv6_neighbours(text: str, interface: str) -> List[str]:
    """Hardware addresses in macOS's IPv6 neighbour list (`ndp -an`), for one connection only."""
    found = []
    for line in text.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 3 and parts[2] == interface:
            tidy = tidy_hardware(parts[1])
            if tidy and tidy not in found:
                found.append(tidy)
    return found


# -----------------------------------------
# Where are we?
# -----------------------------------------

def _kind(port: Optional[str]) -> Optional[str]:
    """Wi-Fi or Ethernet, by the name macOS gives the port. None for everything else."""
    name = (port or "").lower()
    if any(word in name for word in ("iphone", "ipad", "android", "bluetooth", "bridge")):
        return None
    if name == "wi-fi":
        return "wifi"
    if "ethernet" in name or re.search(r"\blan\b", name):
        return "ethernet"
    return None


def scan_range(address: ipaddress.IPv4Interface) -> ipaddress.IPv4Network:
    """The part of the network that may be scanned: all of it, or the /24 around this Mac if it's bigger."""
    network = address.network
    if network.prefixlen < SMALLEST_PREFIX:
        return ipaddress.IPv4Network(f"{address.ip}/{SMALLEST_PREFIX}", strict=False)
    return network


def look(run: Runner = run_command) -> Network:
    """The network this Mac is on, or NotAllowed with the reason."""
    router, interface = parse_route(run([ROUTE, "-n", "get", "default"], 5).stdout)
    if not interface:
        raise NotAllowed(OFFLINE)
    # A VPN takes the default route, or leaves it and catches everything with two bigger halves.
    _, really = parse_route(run([ROUTE, "-n", "get", SOMEWHERE_PUBLIC], 5).stdout)
    if not re.match(r"^en\d+$", interface) or (really and really != interface):
        tunnel = re.match(r"^(utun|ppp|ipsec|tun|tap|gif|wg)", really or interface)
        raise NotAllowed(VPN if tunnel else OTHER_CONNECTION)

    port = parse_ports(run([NETWORKSETUP, "-listallhardwareports"], 10).stdout).get(interface)
    if port and re.search(r"iphone|ipad|android|bluetooth", port, re.I):
        raise NotAllowed(HOTSPOT)
    kind = _kind(port)
    if kind is None:
        raise NotAllowed(OTHER_CONNECTION)

    hardware, address = parse_addresses(run([IFCONFIG, interface], 5).stdout)
    if address is None or hardware is None:
        raise NotAllowed(OFFLINE)
    if address.ip in APPLE_HOTSPOT:
        raise NotAllowed(HOTSPOT)
    if not any(address.network.subnet_of(private) for private in PRIVATE_RANGES):
        raise NotAllowed(NOT_PRIVATE)

    try:
        inside = ipaddress.IPv4Address(router or "") in address.network
    except ValueError:
        inside = False
    router_hardware = neighbours(interface, run).get(router or "") if inside else None
    if not router_hardware:
        raise NotAllowed(ROUTER_UNKNOWN)
    return Network(interface, kind, str(address.ip), hardware, router, router_hardware, scan_range(address))


def neighbours(interface: str, run: Runner = run_command) -> Dict[str, str]:
    return parse_neighbours(run([ARP, "-an", "-i", interface], 10).stdout, interface)


def ipv6_neighbours(interface: str, run: Runner = run_command) -> List[str]:
    return parse_ipv6_neighbours(run([NDP, "-an"], 10).stdout, interface)
