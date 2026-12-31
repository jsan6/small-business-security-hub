"""Finding the devices on the home network, gently, without administrator rights.

Never port checks (those are in network_doors.py, one device at a time, when
you ask): no connection is opened to a device, with one exception, a
description page a device itself points us to. What's sent:

  1. One empty UDP packet to every address in the range (at most 254), twice,
     about 50 a second. Nobody needs to answer it: sending it makes macOS ask
     "who has this address?", and the answers are in its neighbour list.
  2. Bonjour questions ("which printers, speakers, TVs... are here?") to the
     group address every device listens on.
  3. One SSDP question ("who's here?"), also to a group address. A device that
     answers may say where its description is. That one page is read, from that
     same device only.

Every packet is tied to the home connection and may not pass a router (TTL 1),
so none can leave the home network, even if the Mac's connection changes while
this runs.
"""

from __future__ import annotations

import errno
import http.client
import ipaddress
import re
import select
import socket
import threading
import time
import xml.etree.ElementTree as ElementTree
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, Optional
from urllib.parse import urlsplit

from . import network_dns as dns
from .network_here import Network

PACKETS_PER_SECOND = 50
TIMES_ASKED = 2
MOST_ADDRESSES = 254
ALLOW_SECONDS = 90   # how long to wait for someone to click Allow
ALLOW_EVERY = 3
DISCARD_PORT = 9  # the port set aside for "throw this away"

BONJOUR = ("224.0.0.251", 5353)
SSDP = ("239.255.255.250", 1900)
LISTEN_SECONDS = 3.0
MOST_PACKETS = 2000

MOST_DESCRIPTIONS = 40
DESCRIPTION_SECONDS = 3.0
DESCRIPTION_BYTES = 64 * 1024
ALL_DESCRIPTIONS_SECONDS = 15.0

_IP_BOUND_IF = 25  # macOS: send only through this connection

# What devices announce, and what it's for. Only these are asked about, and only these are reported.
# After the name: the few details worth keeping from each announcement.
SERVICES: Dict[str, tuple] = {
    "_airplay._tcp": ("model", "manufacturer"),
    "_raop._tcp": ("am",),
    "_companion-link._tcp": ("rpmd",),
    "_apple-mobdev2._tcp": (),
    "_googlecast._tcp": ("fn", "md"),
    "_androidtvremote2._tcp": (),
    "_amzn-wplay._tcp": ("n",),
    "_amzn-alexa._tcp": (),
    "_spotify-connect._tcp": (),
    "_sonos._tcp": (),
    "_viziocast._tcp": (),
    "_ipp._tcp": ("ty", "usb_mfg", "usb_mdl"),
    "_ipps._tcp": ("ty", "usb_mfg", "usb_mdl"),
    "_printer._tcp": ("ty", "usb_mfg", "usb_mdl"),
    "_pdl-datastream._tcp": ("ty", "usb_mfg", "usb_mdl"),
    "_scanner._tcp": ("ty", "mfg", "mdl"),
    "_uscan._tcp": ("ty",),
    "_hap._tcp": ("md", "ci"),
    "_matter._tcp": (),
    "_matterc._udp": (),
    "_meshcop._udp": ("vn", "mn"),
    "_hue._tcp": ("modelid",),
    "_esphomelib._tcp": ("friendly_name",),
    "_wled._tcp": (),
    "_shelly._tcp": ("app",),
    "_nanoleafapi._tcp": ("md",),
    "_leap._tcp": (),
    "_miio._udp": (),
    "_axis-video._tcp": (),
    "_rtsp._tcp": (),
    "_home-assistant._tcp": (),
    "_smb._tcp": (),
    "_afpovertcp._tcp": (),
    "_adisk._tcp": (),
    "_ssh._tcp": (),
    "_rfb._tcp": (),
    "_workstation._tcp": (),
    "_nvstream._tcp": (),
    "_xbmc-jsonrpc-h._tcp": (),
    "_plexmediasvr._tcp": (),
}
_DEVICE_INFO = "_device-info._tcp"

# The detail's name in an announcement → what we call it.
_DETAILS = {
    "model": "model", "am": "model", "md": "model", "ty": "model", "usb_mdl": "model", "mdl": "model",
    "modelid": "model", "rpmd": "model", "mn": "model", "app": "model",
    "manufacturer": "maker", "usb_mfg": "maker", "mfg": "maker", "vn": "maker",
    "ci": "category",
}
_NAMES = {"fn", "n", "friendly_name"}


class Blocked(Exception):
    """macOS didn't let us reach the local network."""


class Pace:
    """Keeps to PACKETS_PER_SECOND by the clock.

    macOS stretches short pauses in jobs that run by themselves, so waiting the
    same moment after every packet made a scan three times as long. This waits
    until each packet is due. After a long stretch it carries on from there,
    rather than sending everything it missed at once.
    """

    MOST_AT_ONCE = 10

    def __init__(self, clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep):
        self.clock, self.sleep = clock, sleep
        self.due = clock()

    def wait(self) -> None:
        self.due = max(self.due, self.clock() - self.MOST_AT_ONCE / PACKETS_PER_SECOND) + 1 / PACKETS_PER_SECOND
        early = self.due - self.clock()
        if early > 0:
            self.sleep(early)


@dataclass
class Found:
    """What one address on the network said about itself."""

    names: List[str] = field(default_factory=list)
    services: List[str] = field(default_factory=list)
    details: Dict[str, str] = field(default_factory=dict)

    def add_name(self, text: Optional[str]) -> None:
        name = clean(text, 80)
        if name and name not in self.names and len(self.names) < 5:
            self.names.append(name)

    def add_service(self, service: str) -> None:
        if service not in self.services:
            self.services.append(service)

    def add_detail(self, key: str, text: Optional[str]) -> None:
        value = clean(text, 80)
        if value:
            self.details.setdefault(key, value)


def clean(text: Optional[str], limit: int) -> str:
    """Text another device sent, made safe to store and show: one line, no control characters, not too long."""
    printable = "".join(char if char.isprintable() else " " for char in text or "")
    return " ".join(printable.split())[:limit].strip()


# -----------------------------------------
# Sending, only on the home network
# -----------------------------------------

def open_socket(network: Network) -> socket.socket:
    """A UDP socket that can only reach the home network."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.setsockopt(socket.IPPROTO_IP, _IP_BOUND_IF, socket.if_nametoindex(network.interface))
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_TTL, 1)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(network.address))
        sock.bind((network.address, 0))
        sock.setblocking(False)
    except BaseException:
        sock.close()
        raise
    return sock


def inside(network: Network, address: str) -> bool:
    """Is this address one we may talk to? The last check before anything is sent to a device."""
    try:
        parsed = ipaddress.IPv4Address(address)
    except ValueError:
        return False
    allowed = network.range
    return (
        allowed.prefixlen >= 24 and allowed.is_private and parsed in allowed
        and parsed not in (allowed.network_address, allowed.broadcast_address)
    )


def addresses(network: Network) -> List[str]:
    """Every address to ask: the range's own, without this Mac."""
    found = [str(address) for address in network.range.hosts() if str(address) != network.address]
    if len(found) > MOST_ADDRESSES or not all(inside(network, address) for address in found):
        raise ValueError("That range is too big, or isn't a home network.")
    return found


_NOT_ALLOWED = (errno.EHOSTUNREACH, errno.EPERM, errno.EACCES)
_FULL = (errno.ENOBUFS, errno.EAGAIN)
_NOBODY_THERE = (errno.EHOSTDOWN, errno.ECONNREFUSED)


def _knock(sock, address: str) -> bool:
    """One empty packet. False if macOS refused to send it."""
    try:
        sock.sendto(b"", (address, DISCARD_PORT))
    except OSError as error:
        if error.errno in _NOT_ALLOWED:
            return False
        if error.errno not in _FULL + _NOBODY_THERE:
            raise
    return True


def allowed(network: Network, sock, asking: Callable[[], None] = lambda: None,
            sleep: Callable[[float], None] = time.sleep) -> bool:
    """May we use the local network? The first time, macOS asks the person at the Mac, so wait for their answer.

    Tried on the router, which is certainly there: macOS already knows its
    hardware address, so a refusal can only mean "not allowed".
    """
    if not inside(network, network.router) or _knock(sock, network.router):
        return True
    asking()
    for _ in range(int(ALLOW_SECONDS / ALLOW_EVERY)):
        sleep(ALLOW_EVERY)
        if _knock(sock, network.router):
            return True
    return False


def sweep(network: Network, sock, pace: Pace) -> None:
    """One gentle pass over the range."""
    for address in addresses(network):
        _knock(sock, address)
        pace.wait()


def listen(sock, seconds: float, handle: Callable[[bytes, str], None], clock=time.monotonic) -> None:
    """Hand over every answer that arrives in the next few seconds."""
    until = clock() + seconds
    for _ in range(MOST_PACKETS):
        left = until - clock()
        if left <= 0:
            return
        ready, _write, _errors = select.select([sock], [], [], left)
        if not ready:
            return
        try:
            packet, sender = sock.recvfrom(9000)
        except (BlockingIOError, ConnectionRefusedError):
            continue
        handle(packet, sender[0])


# -----------------------------------------
# Bonjour
# -----------------------------------------

class Bonjour:
    """Collects answers, then says what each address announced."""

    def __init__(self, network: Network):
        self.network = network
        self.instances: Dict[str, tuple] = {}   # "Office printer._ipp._tcp.local" → (service, sender)
        self.hosts: Dict[str, str] = {}         # instance → "printer.local"
        self.text: Dict[str, Dict[str, str]] = {}
        self.where: Dict[str, str] = {}         # "printer.local" → address
        self.info: Dict[str, str] = {}          # name → model, from _device-info
        self.host_names: Dict[str, str] = {}    # address → "printer.local", from asking about the address

    def handle(self, packet: bytes, sender: str) -> None:
        if not inside(self.network, sender) and sender != self.network.address:
            return
        try:
            records = dns.answers(packet)
        except dns.Bad:
            return
        for record in records:
            name = record.name.lower()
            if record.type == dns.PTR:
                service = name[: -len(".local")] if name.endswith(".local") else name
                if service in SERVICES and len(self.instances) < 1000:
                    self.instances.setdefault(record.data, (service, sender))
                elif name.endswith(".in-addr.arpa"):
                    address = ".".join(reversed(name[: -len(".in-addr.arpa")].split(".")))
                    if inside(self.network, address):
                        self.host_names[address] = record.data
            elif record.type == dns.SRV:
                self.hosts[record.name] = record.data
            elif record.type == dns.TXT:
                if name.endswith("." + _DEVICE_INFO + ".local"):
                    self.info[dns.split_name(record.name)[0]] = record.data.get("model", "")
                else:
                    self.text[record.name] = record.data
            elif record.type == dns.A and inside(self.network, record.data):
                self.where[record.name] = record.data

    def names(self) -> List[str]:
        """The instance names seen, to ask each for its model."""
        return sorted({dns.split_name(instance)[0] for instance in self.instances})

    def results(self) -> Dict[str, Found]:
        found: Dict[str, Found] = {}
        for instance, (service, sender) in self.instances.items():
            # The device it runs on, not always the one that answered: an Apple TV answers for sleeping Macs.
            host = self.hosts.get(instance)
            address = self.where.get(host or "", sender)
            entry = found.setdefault(address, Found())
            entry.add_service(service)
            label = dns.split_name(instance)[0]
            text = self.text.get(instance, {})
            for key in SERVICES[service]:
                if key in _NAMES:
                    entry.add_name(text.get(key))
                else:
                    entry.add_detail(_DETAILS[key], text.get(key))
            if self.info.get(label):
                entry.add_detail("model", self.info[label])
            if service == "_raop._tcp":  # "A1B2C3D4E5F6@Living Room"
                label = label.partition("@")[2]
            if not looks_like_a_number(label):
                entry.add_name(label)
            self._host_name(entry, host)
        for address, host in self.host_names.items():
            self._host_name(found.setdefault(address, Found()), host)
        return found

    @staticmethod
    def _host_name(entry: Found, host: Optional[str]) -> None:
        name = dns.split_name(host)[0] if host else ""
        if name and not looks_like_a_number(name) and not entry.names:
            entry.add_name(name.replace("-", " "))


def looks_like_a_number(name: str) -> bool:
    """Serial numbers and ids, which say nothing to a person: "BRW0123456789AB", "Chromecast-1a2b3c…"."""
    return bool(re.search(r"[0-9a-fA-F]{10,}", name.replace("-", "").replace(":", "")))


def ask_bonjour(network: Network, sock, known: Iterable[str], pace: Pace, listen_for=None) -> Dict[str, Found]:
    listen_for = listen_for or listen
    heard = Bonjour(network)

    def ask(names: Iterable[str], kind: int = dns.PTR) -> None:
        for name in names:
            try:
                sock.sendto(dns.question(name, kind), BONJOUR)
            except dns.Bad:
                continue
            except OSError as error:
                if error.errno not in _FULL:
                    raise _why(error) from None
            pace.wait()

    services = [f"{service}.local" for service in SERVICES]
    ask(services)
    listen_for(sock, LISTEN_SECONDS / 2, heard.handle)
    ask(services)  # Wi-Fi drops these easily, so once more
    listen_for(sock, LISTEN_SECONDS, heard.handle)
    ask([dns.join_name([name]) + f".{_DEVICE_INFO}.local" for name in heard.names()[:MOST_ADDRESSES]], dns.TXT)
    ask([".".join(reversed(address.split("."))) + ".in-addr.arpa" for address in known if inside(network, address)])
    listen_for(sock, LISTEN_SECONDS / 2, heard.handle)
    return heard.results()


def _why(error: OSError) -> Exception:
    return Blocked() if error.errno in _NOT_ALLOWED else error


# -----------------------------------------
# SSDP, and the description a device points to
# -----------------------------------------

_SEARCH = (
    "M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\n"
    "MX: 2\r\nST: {}\r\n\r\n"
)


def parse_ssdp(packet: bytes) -> Dict[str, str]:
    lines = packet[:4096].decode("utf-8", "replace").split("\r\n")
    if not re.match(r"HTTP/1\.[01] 200", lines[0]):
        return {}
    pairs = (line.partition(":") for line in lines[1:])
    return {key.strip().lower(): value.strip() for key, colon, value in pairs if colon}


def description_address(location: str, sender: str, network: Network):
    """(port, path) of a description we may read, or None. Only on the device that sent it, only plain http."""
    try:
        parts = urlsplit(location)
        port = parts.port or 80
    except ValueError:
        return None
    if parts.scheme != "http" or parts.username or parts.password or parts.hostname != sender:
        return None
    if not inside(network, sender) or re.search(r"[\s\x00-\x1f\x7f]", location) or not location.isascii():
        return None
    return port, (parts.path or "/") + (f"?{parts.query}" if parts.query else "")


def parse_description(raw: bytes) -> Dict[str, str]:
    """Name, maker and model from a UPnP device description. {} if it isn't one."""
    # No document types or entities: that's where the tricks in XML are.
    if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper() or b"\0" in raw:
        return {}
    try:
        root = ElementTree.fromstring(raw)
    except (ElementTree.ParseError, ValueError, LookupError):
        return {}
    wanted = {"friendlyName": "name", "manufacturer": "maker", "modelName": "model", "deviceType": "kind"}
    found: Dict[str, str] = {}
    for element in root.iter():
        key = wanted.get(str(element.tag).rpartition("}")[2])
        if key and element.text:
            found.setdefault(key, element.text)  # the first is the device itself; later ones are parts of it
    return found


def _connect_at_home(network: Network, address: str, port: int) -> socket.socket:
    """A connection that can only go through the home connection, and can't pass a router."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.setsockopt(socket.IPPROTO_IP, _IP_BOUND_IF, socket.if_nametoindex(network.interface))
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_TTL, 1)
        sock.bind((network.address, 0))
        sock.settimeout(DESCRIPTION_SECONDS)
        sock.connect((address, port))
    except BaseException:
        sock.close()
        raise
    return sock


def _hang_up(sock: socket.socket) -> None:
    try:
        sock.shutdown(socket.SHUT_RDWR)  # unlike close, this also ends a read that's waiting
    except OSError:
        pass  # it had ended already


def read_description(sender: str, port: int, path: str, network: Network) -> bytes:
    """One GET to the device, never following a redirect, never more than 64 KB or a few seconds."""
    if not inside(network, sender):
        raise ValueError("not on the home network")
    connection = http.client.HTTPConnection(sender, port, timeout=DESCRIPTION_SECONDS)
    until = time.monotonic() + DESCRIPTION_SECONDS
    connection.sock = sock = _connect_at_home(network, sender, port)
    # The socket's own limit starts again with every byte, so a device that sends one now and then could
    # hold up the scan for hours. This one is for everything together.
    hang_up = threading.Timer(DESCRIPTION_SECONDS, _hang_up, (sock,))
    hang_up.daemon = True
    hang_up.start()
    try:
        connection.request("GET", path, headers={"User-Agent": "SecurityHubChecker"})
        answer = connection.getresponse()
        if answer.status != 200:
            return b""
        body = b""
        while len(body) <= DESCRIPTION_BYTES and time.monotonic() < until:
            piece = answer.read1(8192)
            if not piece:
                return body
            body += piece
        return b""
    finally:
        hang_up.cancel()
        connection.close()


def ask_ssdp(network: Network, sock, listen_for=None, read=read_description, clock=time.monotonic) -> Dict[str, Found]:
    """read=None: don't fetch descriptions, only use what the answers say."""
    listen_for = listen_for or listen
    found: Dict[str, Found] = {}
    pages: Dict[str, tuple] = {}

    def handle(packet: bytes, sender: str) -> None:
        if not inside(network, sender):
            return
        answer = parse_ssdp(packet)
        if not answer:
            return
        entry = found.setdefault(sender, Found())
        entry.add_detail("software", answer.get("server"))
        kind = re.match(r"urn:[\w.-]+:(?:device|service):([\w-]+):", answer.get("st", ""))
        if kind:
            entry.add_detail("kind", kind.group(1))
        page = description_address(answer.get("location", ""), sender, network)
        if page and len(pages) < MOST_DESCRIPTIONS:
            pages.setdefault(sender, page)

    for target in ("upnp:rootdevice", "ssdp:all"):
        try:
            sock.sendto(_SEARCH.format(target).encode(), SSDP)
        except OSError as error:
            raise _why(error) from None
        listen_for(sock, LISTEN_SECONDS, handle)

    until = clock() + ALL_DESCRIPTIONS_SECONDS
    for sender, (port, path) in pages.items() if read else ():
        if clock() > until:
            break
        try:
            said = parse_description(read(sender, port, path, network))
        except (OSError, http.client.HTTPException, ValueError):
            continue
        entry = found[sender]
        entry.add_name(said.get("name"))
        entry.add_detail("maker", said.get("maker"))
        entry.add_detail("model", said.get("model"))
        kind = re.match(r"urn:[\w.-]+:device:([\w-]+):", said.get("kind", ""))
        if kind:  # better than the answer's own, which can be about one part of the device
            entry.details["kind"] = clean(kind.group(1), 80)
    return found
