"""Scanning the home network, with made-up command output and a fake socket.

Nothing here touches a network, launchd, the Keychain or the real home folder.
Every address and name is invented.
"""

import errno
import ipaddress
import json
import plistlib
import socket
import stat
import struct
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

import check
from checker import client, network_dns as dns, network_find as find, network_here as here
from checker import network_home, network_run, network_scan, schedule
from checker.macos import CommandResult
from checker.network_here import NotAllowed
from checker.network_home import Memory

ROUTER, ROUTER_HW = "192.168.7.1", "02:00:5e:00:00:01"
MAC, MAC_HW = "192.168.7.20", "02:00:5e:00:00:20"


class FakeMac:
    """Answers the five commands the scan reads. Anything else is a failure."""

    def __init__(self, router=ROUTER, router_hw=ROUTER_HW, address=MAC, mask="ffffff00", interface="en0",
                 port="Wi-Fi", near=None, public_via=None):
        self.router, self.router_hw, self.address, self.mask = router, router_hw, address, mask
        self.interface, self.port, self.public_via = interface, port, public_via or interface
        self.near = dict(near or {})
        self.commands = []

    def __call__(self, args, timeout):
        self.commands.append(args)
        if args == ["/sbin/route", "-n", "get", "default"]:
            if self.interface is None:
                return CommandResult(stderr="route: writing to routing socket: not in table", returncode=1)
            return CommandResult(f"   route to: default\n    gateway: {self.router}\n  interface: {self.interface}\n", returncode=0)
        if args == ["/sbin/route", "-n", "get", "1.1.1.1"]:
            return CommandResult(f"   route to: 1.1.1.1\n  interface: {self.public_via}\n", returncode=0)
        if args[0] == "/usr/sbin/networksetup" and args[1:] == ["-listallhardwareports"]:
            return CommandResult(
                f"\nHardware Port: {self.port}\nDevice: en0\nEthernet Address: {MAC_HW}\n\n"
                "Hardware Port: Thunderbolt Bridge\nDevice: bridge0\nEthernet Address: N/A\n", returncode=0)
        if args == ["/sbin/ifconfig", "en0"]:
            return CommandResult(
                f"en0: flags=8863<UP> mtu 1500\n\tether {MAC_HW}\n\tinet6 fe80::1%en0 prefixlen 64\n"
                f"\tinet {self.address} netmask 0x{self.mask} broadcast 192.168.7.255\n\tstatus: active\n", returncode=0)
        if args == ["/usr/sbin/arp", "-an", "-i", "en0"]:
            lines = [f"? ({self.router}) at {self.router_hw} on en0 ifscope [ethernet]",
                     f"? ({self.address}) at {MAC_HW} on en0 ifscope permanent [ethernet]",
                     "? (192.168.7.99) at (incomplete) on en0 ifscope [ethernet]",
                     "? (224.0.0.251) at 1:0:5e:0:0:fb on en0 ifscope permanent [ethernet]",
                     "? (192.168.7.255) at ff:ff:ff:ff:ff:ff on en0 ifscope [ethernet]"]
            lines += [f"? ({address}) at {hardware} on en0 ifscope [ethernet]" for address, hardware in self.near.items()]
            return CommandResult("\n".join(lines), returncode=0)
        if args == ["/usr/sbin/ndp", "-an"]:
            return CommandResult("Neighbor Linklayer Address Netif Expire St Flgs Prbs\n"
                                 "fe80::9 2:0:5e:0:0:30 en0 23h S\n", returncode=0)
        raise AssertionError(f"unexpected command: {args}")


class FakeSocket:
    def __init__(self, fail=None):
        self.sent, self.fail, self.closed = [], fail, False

    def sendto(self, packet, where):
        self.sent.append((packet, where))
        if self.fail:
            raise OSError(self.fail, "no")

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.closed = True


@pytest.fixture
def memory(tmp_path):
    return Memory(tmp_path / "network.json")


@pytest.fixture(autouse=True)
def nothing_real(monkeypatch, tmp_path):
    """If a test forgets to pass a fake, fail instead of touching this computer."""
    def no(*_args, **_kwargs):
        raise AssertionError("this would have touched the real computer")
    monkeypatch.setattr(find, "listen", lambda sock, seconds, handle: None)
    monkeypatch.setattr(network_home.Path, "home", classmethod(lambda cls: tmp_path / "home"))
    monkeypatch.setattr(client, "_security", no)


class FakePace(find.Pace):
    """A clock that only moves when we wait. `late`: how much longer than asked each pause takes."""

    def __init__(self, late=0.0):
        self.now, self.late, self.naps = 0.0, late, []
        super().__init__(lambda: self.now, self.nap)

    def nap(self, seconds):
        self.naps.append(seconds)
        self.now += seconds + self.late


def scan(memory, mac, sock=None, reports=None, **options):
    reports = [] if reports is None else reports
    sock = sock or FakeSocket()
    network_scan.scan(memory, lambda stage, devices: reports.append((stage, devices)), run=mac,
                      open_socket=lambda _network: sock, pace=FakePace, **options)
    return reports


def network(**options):
    return here.look(FakeMac(**options))


def refused(mac):
    with pytest.raises(NotAllowed) as caught:
        here.look(mac)
    return caught.value.reason


# -----------------------------------------
# Which network
# -----------------------------------------

def test_an_ordinary_home_network():
    found = network()
    assert (found.interface, found.kind, found.address, found.router, found.router_hardware, str(found.range)) == (
        "en0", "wifi", MAC, ROUTER, ROUTER_HW, "192.168.7.0/24")


@pytest.mark.parametrize("mac, reason", [
    (FakeMac(interface=None), "offline"),
    (FakeMac(interface="utun4"), "vpn"),
    (FakeMac(public_via="utun4"), "vpn"),                  # a VPN that leaves the default route alone
    (FakeMac(public_via="ppp0"), "vpn"),
    (FakeMac(interface="bridge0"), "other_connection"),
    (FakeMac(port="Thunderbolt Bridge"), "other_connection"),
    (FakeMac(port="Something New"), "other_connection"),   # not known to be Wi-Fi or Ethernet
    (FakeMac(port="iPhone USB"), "hotspot"),
    (FakeMac(port="Bluetooth PAN"), "hotspot"),
    (FakeMac(address="172.20.10.3", router="172.20.10.1", mask="fffffff0"), "hotspot"),
    (FakeMac(address="8.8.4.20", router="8.8.4.1"), "not_private"),
    (FakeMac(address="100.64.0.20", router="100.64.0.1"), "not_private"),
    (FakeMac(address="169.254.3.4", router="169.254.3.1", mask="ffff0000"), "not_private"),
    (FakeMac(router_hw="(incomplete)"), "router_unknown"),
    (FakeMac(router="192.168.9.1"), "router_unknown"),     # a router outside the network
    (FakeMac(router="link#5"), "router_unknown"),
])
def test_networks_that_are_refused(mac, reason):
    assert refused(mac) == reason


@pytest.mark.parametrize("port, kind", [
    ("Wi-Fi", "wifi"), ("Ethernet", "ethernet"), ("USB 10/100/1000 LAN", "ethernet"), ("Thunderbolt Ethernet Slot 1", "ethernet"),
])
def test_wifi_and_ethernet_are_fine(port, kind):
    assert network(port=port).kind == kind


@pytest.mark.parametrize("address, router, mask, expected", [
    ("10.1.2.3", "10.1.2.1", "ff000000", "10.1.2.0/24"),          # a huge network: only the part around this Mac
    ("192.168.7.20", "192.168.7.1", "fffff800", "192.168.7.0/24"),
    ("192.168.7.20", "192.168.7.17", "fffffff0", "192.168.7.16/28"),
])
def test_never_more_than_254_addresses(address, router, mask, expected):
    found = network(address=address, router=router, mask=mask)
    assert str(found.range) == expected
    asked = find.addresses(found)
    assert len(asked) <= 254 and address not in asked
    assert all(ipaddress.ip_address(item) in ipaddress.ip_network(expected) for item in asked)


def test_a_range_that_is_too_big_is_refused_even_if_something_upstream_allows_it():
    big = here.Network("en0", "wifi", "10.0.0.5", MAC_HW, "10.0.0.1", ROUTER_HW, ipaddress.ip_network("10.0.0.0/22"))
    with pytest.raises(ValueError):
        find.addresses(big)
    public = here.Network("en0", "wifi", "8.8.4.5", MAC_HW, "8.8.4.1", ROUTER_HW, ipaddress.ip_network("8.8.4.0/24"))
    with pytest.raises(ValueError):
        find.addresses(public)


def test_looking_around_sends_nothing_and_needs_no_administrator():
    mac = FakeMac()
    here.look(mac)
    here.ipv6_neighbours("en0", mac)
    assert {command[0] for command in mac.commands} == {
        "/sbin/route", "/usr/sbin/networksetup", "/sbin/ifconfig", "/usr/sbin/arp", "/usr/sbin/ndp"}
    assert not any("sudo" in part for command in mac.commands for part in command)


@pytest.mark.parametrize("text, expected", [
    ("0:1a:2:3:4:5", "00:1a:02:03:04:05"), ("AA:BB:CC:DD:EE:F0", "aa:bb:cc:dd:ee:f0"),
    ("(incomplete)", None), ("ff:ff:ff:ff:ff:ff", None), ("1:0:5e:0:0:fb", None), ("0:0:0:0:0:0", None), ("", None),
])
def test_hardware_addresses(text, expected):
    assert here.tidy_hardware(text) == expected


# -----------------------------------------
# Only at home
# -----------------------------------------

def test_a_network_nobody_said_is_home_is_never_scanned(memory):
    sock = FakeSocket()
    with pytest.raises(NotAllowed) as caught:
        scan(memory, FakeMac(), sock)
    assert caught.value.reason == "not_home" and sock.sent == []


@pytest.mark.parametrize("elsewhere", [
    FakeMac(router_hw="02:00:5e:00:00:77"),                              # the same numbers, another router: a café
    FakeMac(address="192.168.8.20", router="192.168.8.1"),               # the same router, another range
    FakeMac(mask="ffffff80"),
])
def test_only_the_same_router_and_range_is_home(memory, elsewhere):
    scan(memory, FakeMac(), this_is_home=True)
    memory.last_scan_at = 0
    sock = FakeSocket()
    with pytest.raises(NotAllowed) as caught:
        scan(memory, elsewhere, sock)
    assert caught.value.reason == "not_home" and sock.sent == []


def test_home_is_remembered_and_only_you_can_read_the_file(memory):
    scan(memory, FakeMac(), this_is_home=True)
    again = Memory(memory.file)
    assert again.is_home(network()) and again.last_scan_at > 0
    assert stat.S_IMODE(memory.file.stat().st_mode) == 0o600
    assert set(json.loads(memory.file.read_text())) == {"homes", "last_scan_at", "doors"}


@pytest.mark.parametrize("damaged", ["", "{", "[]", '{"homes": 3}', '{"homes": [{"router": 1, "range": null}]}', '{"homes": [3]}',
                                     '{"homes": [{"router": "02:00:5e:00:00:01", "range": "192.168.7.0/24"}], "doors": [1]}'])
def test_a_damaged_file_means_no_home(tmp_path, damaged):
    file = tmp_path / "network.json"
    file.write_text(damaged)
    assert Memory(file).homes == []


def test_a_few_homes_at_most(memory):
    for number in range(5):
        memory.remember(network(router_hw=f"02:00:5e:00:01:0{number}"))
    assert len(memory.homes) == network_home.MOST_HOMES
    assert memory.is_home(network(router_hw="02:00:5e:00:01:04"))
    assert not memory.is_home(network(router_hw="02:00:5e:00:01:00"))


def test_at_most_one_scan_every_five_minutes(memory):
    assert network_home.LEAST_SECONDS_BETWEEN_SCANS == 300
    scan(memory, FakeMac(), this_is_home=True)
    sock = FakeSocket()
    with pytest.raises(NotAllowed) as caught:
        scan(Memory(memory.file), FakeMac(), sock, this_is_home=True)
    assert caught.value.reason == "too_soon" and sock.sent == []
    assert memory.wait(memory.last_scan_at + 299) == 1
    assert memory.wait(memory.last_scan_at + 300) == 0
    assert memory.wait(memory.last_scan_at - 50) == 0  # the clock was put back


def test_forgetting_home_keeps_only_the_five_minutes(memory):
    scan(memory, FakeMac(), this_is_home=True)
    assert memory.forget()
    again = Memory(memory.file)
    assert again.homes == [] and again.wait() > 0 and "02:00" not in memory.file.read_text()
    again.last_scan_at -= 301
    assert again.forget() and not memory.file.exists()
    assert not Memory(memory.file).forget()


def test_a_scan_that_crashes_still_counts(memory):
    with pytest.raises(OSError):
        scan(memory, FakeMac(), FakeSocket(fail=errno.EIO), this_is_home=True)
    assert Memory(memory.file).wait() > 0


@pytest.mark.parametrize("after, sent, asked", [
    (1, [], set()), (2, [], set()), (3, ["found"], set()), (4, ["found"], {find.BONJOUR}),
    (5, ["found"], {find.BONJOUR, find.SSDP}),
])
def test_moving_to_another_network_stops_the_scan_and_throws_the_results_away(memory, after, sent, asked):
    class Moves(FakeMac):
        looks = 0

        def __call__(self, args, timeout):
            if args[-1] == "default":
                self.looks += 1
                if self.looks > after:
                    self.router_hw = "02:00:5e:00:00:77"
            return super().__call__(args, timeout)

    reports, sock = [], FakeSocket()
    with pytest.raises(NotAllowed) as caught:
        network_scan.scan(memory, lambda *report: reports.append(report), this_is_home=True, run=Moves(),
                          open_socket=lambda _n: sock, pace=FakePace)
    assert caught.value.reason == "moved" and [stage for stage, _ in reports] == sent
    assert {where for _, where in sock.sent} & {find.BONJOUR, find.SSDP} == asked


def test_a_device_is_not_asked_for_its_description_after_moving(memory, monkeypatch):
    mac, read = FakeMac(), []
    packet = ssdp(LOCATION="http://192.168.7.30:80/d.xml")

    def moves_after_answering(sock, _seconds, handle):
        if sock.sent[-1][1] == find.SSDP:
            handle(packet, "192.168.7.30")
            mac.router_hw = "02:00:5e:00:00:77"

    monkeypatch.setattr(find, "listen", moves_after_answering)
    with pytest.raises(NotAllowed) as caught:
        network_scan.scan(memory, lambda *_: None, this_is_home=True, run=mac, open_socket=lambda _n: FakeSocket(),
                          pace=FakePace, read=lambda *page: read.append(page) or b"")
    assert caught.value.reason == "moved" and read == []


# -----------------------------------------
# What's sent to the network
# -----------------------------------------

def test_everything_a_scan_sends(memory):
    sock = FakeSocket()
    scan(memory, FakeMac(near={"192.168.7.30": "02:00:5e:00:00:30"}), sock, this_is_home=True)
    unicast = [(packet, where) for packet, where in sock.sent if where not in (find.BONJOUR, find.SSDP)]
    assert unicast.pop(0)[1][0] == ROUTER                              # are we allowed?
    assert len(unicast) == 2 * 253                                    # twice, everyone but this Mac
    assert {packet for packet, _ in unicast} == {b""}                 # empty
    assert {port for _, (_, port) in unicast} == {9}
    home = ipaddress.ip_network("192.168.7.0/24")
    assert all(ipaddress.ip_address(address) in home for _, (address, _) in unicast)
    assert sock.closed


@pytest.mark.parametrize("late", [0.0, 0.05, 0.13])
def test_the_sweep_is_gentle_and_on_time(late):
    """Also when macOS makes every pause longer than asked, as it does for jobs that run by themselves."""
    pace, sent = FakePace(late), []

    class Timed(FakeSocket):
        def sendto(self, packet, where):
            sent.append(pace.now)

    find.sweep(network(), Timed(), pace)
    assert len(sent) == 253 and 253 / 50 - 0.1 <= pace.now <= 253 / 50 + 0.2
    busiest = max(sum(1 for other in sent if at <= other < at + 0.2) for at in sent)
    assert busiest <= 21


def test_after_a_long_stretch_it_does_not_catch_up_all_at_once():
    pace = FakePace()
    pace.now = 60.0  # the Mac slept
    before = len(pace.naps)
    for _ in range(find.Pace.MOST_AT_ONCE):
        pace.wait()
    assert len(pace.naps) - before <= 1
    pace.wait()
    pace.wait()
    assert len(pace.naps) - before >= 2


def test_a_whole_scan_fits_in_a_minute():
    sweeps = 2 * 253 / find.PACKETS_PER_SECOND
    questions = (2 * len(find.SERVICES) + 2 * 40) / find.PACKETS_PER_SECOND  # 40 devices with names
    listening = 3 * find.LISTEN_SECONDS + 2 * find.LISTEN_SECONDS
    assert sweeps + questions + listening + find.ALL_DESCRIPTIONS_SECONDS < 60


def test_a_real_socket_cannot_leave_the_home_connection():
    import socket
    if not hasattr(socket, "AF_INET") or subprocess.run(["uname"], capture_output=True, text=True).stdout.strip() != "Darwin":
        pytest.skip("macOS only")
    loopback = here.Network("lo0", "wifi", "127.0.0.1", MAC_HW, "127.0.0.1", ROUTER_HW, ipaddress.ip_network("127.0.0.0/24"))
    with find.open_socket(loopback) as sock:
        assert sock.getsockopt(socket.IPPROTO_IP, 25) == socket.if_nametoindex("lo0")
        assert sock.getsockopt(socket.IPPROTO_IP, socket.IP_TTL) == 1
        assert sock.getsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL) == 1
        assert sock.getsockname()[0] == "127.0.0.1"


class AsksFirst(FakeSocket):
    """macOS, until someone clicks Allow. `answers`: how many tries it takes; None: never."""

    def __init__(self, answers):
        super().__init__()
        self.answers = answers

    def sendto(self, packet, where):
        super().sendto(packet, where)
        if self.answers is None or len(self.sent) < self.answers:
            raise OSError(errno.EHOSTUNREACH, "No route to host")


def test_it_waits_for_someone_to_click_allow(memory):
    sock = AsksFirst(answers=10)
    reports = scan(memory, FakeMac(), sock, this_is_home=True)
    assert [stage for stage, _ in reports] == ["asking", "found", "done"] and reports[0][1] == []
    assert {where for _, where in sock.sent[:10]} == {(ROUTER, 9)}  # nobody else hears from us until then


def test_nobody_clicks_allow(memory):
    sock, reports = AsksFirst(answers=None), []
    with pytest.raises(NotAllowed) as caught:
        scan(memory, FakeMac(), sock, reports, this_is_home=True)
    assert caught.value.reason == "no_permission" and reports == [("asking", [])]
    assert {where for _, where in sock.sent} == {(ROUTER, 9)} and len(sock.sent) == 31


def test_moving_while_macos_asks_sends_nothing(memory):
    mac = FakeMac()
    sock = AsksFirst(answers=3)

    def asked(stage, _devices):
        mac.router_hw = "02:00:5e:00:00:77"

    with pytest.raises(NotAllowed) as caught:
        network_scan.scan(memory, asked, this_is_home=True, run=mac, open_socket=lambda _n: sock, pace=FakePace)
    assert caught.value.reason == "moved" and {where for _, where in sock.sent} == {(ROUTER, 9)}


def test_nobody_home_at_an_address_is_not_a_refusal(memory):
    class Quiet(FakeSocket):
        def sendto(self, packet, where):
            super().sendto(packet, where)
            if where[1] == 9 and where[0] != ROUTER:
                raise OSError([errno.EHOSTDOWN, errno.ENOBUFS, errno.EHOSTUNREACH][len(self.sent) % 3], "no")

    assert [stage for stage, _ in scan(memory, FakeMac(), Quiet(), this_is_home=True)] == ["found", "done"]


# -----------------------------------------
# Bonjour
# -----------------------------------------

def encode(name):
    return b"".join(bytes([len(label.encode())]) + label.encode() for label in dns.split_name(name)) + b"\0"


def record(name, kind, raw):
    return encode(name) + struct.pack("!HHIH", kind, 1, 120, len(raw)) + raw


def answer(*records):
    return struct.pack("!6H", 0, 0x8400, 0, len(records), 0, 0) + b"".join(records)


def text(**pairs):
    return b"".join(bytes([len(f"{k}={v}".encode())]) + f"{k}={v}".encode() for k, v in pairs.items())


def heard(*packets, sender="192.168.7.30"):
    bonjour = find.Bonjour(network())
    for packet in packets:
        bonjour.handle(packet, sender)
    return bonjour.results()


def test_a_printer_announces_itself():
    instance = "Front Room Printer._ipp._tcp.local"
    found = heard(answer(
        record("_ipp._tcp.local", dns.PTR, encode(instance)),
        record(instance, dns.SRV, b"\0\0\0\0\x02\x77" + encode("printer.local")),
        record(instance, dns.TXT, text(ty="Example Jet 100", usb_MFG="Example", adminurl="http://192.168.7.31/")),
        record("printer.local", dns.A, bytes([192, 168, 7, 31])),
    ))
    entry = found["192.168.7.31"]  # where the printer is, not who answered
    assert entry.names == ["Front Room Printer"] and entry.services == ["_ipp._tcp"]
    assert entry.details == {"model": "Example Jet 100", "maker": "Example"}


def test_a_macs_model_comes_from_its_device_info():
    found = heard(
        answer(record("_companion-link._tcp.local", dns.PTR, encode("Study Mac._companion-link._tcp.local"))),
        answer(record("Study Mac._device-info._tcp.local", dns.TXT, text(model="MacBookPro18,1"))),
    )
    assert found["192.168.7.30"].details["model"] == "MacBookPro18,1"


def test_serial_numbers_are_not_names():
    found = heard(answer(
        record("_googlecast._tcp.local", dns.PTR, encode("Example-TV-0a1b2c3d4e5f60718293a4b5c6d7e8f9._googlecast._tcp.local")),
        record("Example-TV-0a1b2c3d4e5f60718293a4b5c6d7e8f9._googlecast._tcp.local", dns.TXT, text(fn="Den TV", md="Example TV", id="secret-id")),
        record("_raop._tcp.local", dns.PTR, encode("0A1B2C3D4E5F@Den._raop._tcp.local")),
    ))
    assert found["192.168.7.30"].names == ["Den TV", "Den"]
    assert "secret-id" not in repr(found)


def test_unknown_announcements_and_strangers_are_ignored():
    assert heard(answer(record("_secret-app._tcp.local", dns.PTR, encode("Diary._secret-app._tcp.local")))) == {}
    printer = answer(record("_ipp._tcp.local", dns.PTR, encode("P._ipp._tcp.local")))
    assert heard(printer, sender="8.8.4.4") == {} and heard(printer, sender="192.168.8.4") == {}
    lie = answer(record("_ipp._tcp.local", dns.PTR, encode("P._ipp._tcp.local")),
                 record("P._ipp._tcp.local", dns.SRV, b"\0" * 6 + encode("p.local")),
                 record("p.local", dns.A, bytes([8, 8, 4, 4])))
    assert set(heard(lie)) == {"192.168.7.30"}


@pytest.mark.parametrize("packet", [
    b"", b"\0" * 11,
    answer(record("a.local", dns.PTR, b"\xc0\xff")),                       # points forwards
    struct.pack("!6H", 0, 0x8400, 0, 1, 0, 0) + b"\xc0\x0c",              # points at itself
    answer(*[record("_ipp._tcp.local", dns.PTR, encode("P._ipp._tcp.local"))] * (dns.MOST_RECORDS + 1)),  # far too many
    answer(record("a.local", dns.A, b"\1\2\3\4"))[:-2],                     # cut short
    struct.pack("!6H", 0, 0x8400, 0, 1, 0, 0) + b"\x3fshort",
])
def test_broken_answers_are_ignored(packet):
    assert heard(packet) == {}


def test_names_with_dots_and_other_alphabets_survive():
    name = dns.join_name(["Mr. Müller's プリンタ", "_ipp", "_tcp", "local"])
    assert dns.split_name(name)[0] == "Mr. Müller's プリンタ"
    found = heard(answer(record("_ipp._tcp.local", dns.PTR, encode(name))))
    assert found["192.168.7.30"].names == ["Mr. Müller's プリンタ"]


def test_text_from_devices_is_made_safe():
    assert find.clean("a\x00b\n\tc\x1b[31m\u202ed" + "x" * 500, 80).startswith("a b c [31m d")
    assert len(find.clean("x" * 500, 80)) == 80


# -----------------------------------------
# SSDP and descriptions
# -----------------------------------------

def ssdp(**headers):
    lines = "".join(f"{key}: {value}\r\n" for key, value in headers.items())
    return f"HTTP/1.1 200 OK\r\n{lines}\r\n".encode()


@pytest.mark.parametrize("location, expected", [
    ("http://192.168.7.30:8080/desc.xml", (8080, "/desc.xml")),
    ("http://192.168.7.30/", (80, "/")),
    ("http://192.168.7.31/desc.xml", None),       # another device
    ("http://192.168.7.1/desc.xml", None),
    ("http://8.8.4.4/desc.xml", None),            # the internet
    ("http://127.0.0.1:8000/api", None),
    ("https://192.168.7.30/desc.xml", None),
    ("file:///etc/passwd", None),
    ("http://user:pw@192.168.7.30/", None),
    ("http://example.com/", None),
    ("http://192.168.7.30:99999/", None),
    ("http://192.168.7.30/a b", None),
    ("http://192.168.7.30/a\r\nX-Evil: 1", None),
    ("", None),
])
def test_only_a_devices_own_description_is_read(location, expected):
    assert find.description_address(location, "192.168.7.30", network()) == expected


def ask_ssdp(*packets, read):
    def listen_for(_sock, _seconds, handle):
        for packet, sender in packets:
            handle(packet, sender)
    return find.ask_ssdp(network(), FakeSocket(), listen_for=listen_for, read=read)


def test_a_tv_describes_itself_once():
    reads = []

    def read(sender, port, path, _network):
        reads.append((sender, port, path))
        return (b'<?xml version="1.0"?><root xmlns="urn:schemas-upnp-org:device-1-0"><device>'
                b"<deviceType>urn:schemas-upnp-org:device:MediaRenderer:1</deviceType>"
                b"<friendlyName>Den TV</friendlyName><manufacturer>Example</manufacturer><modelName>Q1</modelName>"
                b"<serialNumber>SN-SECRET</serialNumber></device></root>")

    packet = ssdp(LOCATION="http://192.168.7.30:8080/d.xml", SERVER="Linux UPnP/1.0 Example/1", ST="urn:schemas-upnp-org:service:RenderingControl:1", USN="uuid:secret")
    found = ask_ssdp((packet, "192.168.7.30"), (packet, "192.168.7.30"), (packet, "8.8.4.4"), read=read)
    assert reads == [("192.168.7.30", 8080, "/d.xml")] and set(found) == {"192.168.7.30"}
    entry = found["192.168.7.30"]
    assert entry.names == ["Den TV"]
    assert entry.details == {"software": "Linux UPnP/1.0 Example/1", "kind": "MediaRenderer", "maker": "Example", "model": "Q1"}
    assert "SECRET" not in repr(found).upper()


@pytest.mark.parametrize("raw", [
    b"", b"not xml", b"<a>\0</a>",
    b'<!DOCTYPE x [<!ENTITY a "b">]><root><friendlyName>&a;</friendlyName></root>',
    b'<!doctype x SYSTEM "http://192.168.7.1/"><root><friendlyName>x</friendlyName></root>',
])
def test_odd_descriptions_say_nothing(raw):
    assert find.parse_description(raw) == {}


class Handler(BaseHTTPRequestHandler):
    answer = (200, {}, b"<root/>")
    seen = []

    def do_GET(self):
        Handler.seen.append(self.path)
        status, headers, body = Handler.answer
        self.send_response(status)
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:
            pass

    def log_message(self, *_args):
        pass


@pytest.fixture
def device(monkeypatch):
    """A made-up device on this computer, standing in for one on the home network."""
    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(find, "inside", lambda _network, address: address == "127.0.0.1")
    Handler.seen = []
    if sys.platform != "darwin":  # Linux, in CI, has no such setting: the test below holds that it's used
        monkeypatch.setattr(find, "_IP_BOUND_IF", socket.IP_TOS)
    own = next(name for _, name in socket.if_nameindex() if name in ("lo0", "lo"))
    here_ = here.Network(own, "wifi", "127.0.0.1", MAC_HW, "127.0.0.1", ROUTER_HW, ipaddress.ip_network("127.0.0.0/24"))
    yield lambda: find.read_description("127.0.0.1", server.server_port, "/d.xml", here_)
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize("given, body", [
    ((200, {}, b"<root/>"), b"<root/>"),
    ((302, {"Location": "http://127.0.0.1:1/other"}, b"moved"), b""),  # never followed
    ((404, {}, b"<root/>"), b""),
    ((200, {}, b"x" * (find.DESCRIPTION_BYTES + 5000)), b""),            # too long
])
def test_reading_a_description(device, given, body):
    Handler.answer = given
    assert device() == body and Handler.seen == ["/d.xml"]


def test_reading_a_description_is_tied_to_the_home_network(monkeypatch):
    done = []

    class Recorder:
        def __init__(self, *_args): pass
        def setsockopt(self, _level, option, value): done.append((option, value))
        def bind(self, where): done.append(("from", where))
        def settimeout(self, seconds): done.append(("wait", seconds))
        def close(self): done.append("closed")

        def connect(self, where):
            done.append(("to", where))
            raise ConnectionRefusedError

    monkeypatch.setattr(find.socket, "socket", Recorder)
    monkeypatch.setattr(find.socket, "if_nametoindex", lambda name: {"en0": 4}[name])
    with pytest.raises(ConnectionRefusedError):
        find.read_description("192.168.7.30", 8080, "/d.xml", network())
    assert done == [(find._IP_BOUND_IF, 4), (socket.IP_TTL, 1), ("from", (MAC, 0)), ("wait", find.DESCRIPTION_SECONDS),
                    ("to", ("192.168.7.30", 8080)), "closed"]


def test_a_description_off_the_home_network_is_never_read():
    with pytest.raises(ValueError):
        find.read_description("127.0.0.1", 80, "/", network())


# -----------------------------------------
# The report
# -----------------------------------------

def test_the_report_holds_devices_and_nothing_else(memory):
    near = {"192.168.7.30": "02:00:5e:00:00:30", "192.168.7.31": "02:00:5e:00:00:31", "192.168.99.4": "02:00:5e:00:00:32"}
    reports = scan(memory, FakeMac(near=near), this_is_home=True)
    assert [stage for stage, _ in reports] == ["found", "done"]
    entries = reports[-1][1]
    assert [entry["addresses"] for entry in entries] == [[ROUTER], [MAC], ["192.168.7.30"], ["192.168.7.31"]]
    for entry in entries:
        assert set(entry) == {"hardware", "addresses", "ipv6", "router", "this_mac", "names", "services", "details", "behind"}
    assert [entry["router"] for entry in entries] == [True, False, False, False]
    assert [entry["this_mac"] for entry in entries] == [False, True, False, False]
    assert [entry["ipv6"] for entry in entries] == [False, False, True, False]


def test_anything_extra_is_dropped_before_sending():
    behind = {"address": "192.168.7.40", "names": [], "services": [], "details": {}, "wifi_password": "x"}
    entry = {"hardware": "h", "addresses": [], "ipv6": False, "router": False, "this_mac": False, "names": [], "services": [],
             "details": {}, "behind": [behind], "wifi_name": "HomeWiFi", "location": "x"}
    sent = network_scan.only_what_we_promise([entry])
    assert "wifi_name" not in sent[0] and "location" not in sent[0] and "wifi_password" not in sent[0]["behind"][0]


def test_devices_behind_an_extender_are_listed_apart():
    extender = "02:00:5e:00:00:50"
    near = {f"192.168.7.{n}": extender for n in (50, 51, 52)}
    said = {"192.168.7.51": find.Found(names=["Kitchen speaker"]), "192.168.7.52": find.Found(names=["Tablet"])}
    entry = network_scan.devices(network(), near, [], said)[-1]
    assert entry["hardware"] == extender and entry["names"] == []
    assert [(item["address"], item["names"]) for item in entry["behind"]] == [
        ("192.168.7.50", []), ("192.168.7.51", ["Kitchen speaker"]), ("192.168.7.52", ["Tablet"])]


def test_a_device_with_two_addresses_is_one_device():
    near = {"192.168.7.60": "02:00:5e:00:00:60", "192.168.7.61": "02:00:5e:00:00:60"}
    said = {"192.168.7.60": find.Found(names=["Laptop"]), "192.168.7.61": find.Found(services=["_ssh._tcp"])}
    entry = network_scan.devices(network(), near, [], said)[-1]
    assert (entry["addresses"], entry["names"], entry["services"], entry["behind"]) == (
        ["192.168.7.60", "192.168.7.61"], ["Laptop"], ["_ssh._tcp"], [])


# -----------------------------------------
# Checking in
# -----------------------------------------

class FakeHub:
    def __init__(self, answer):
        self.answer, self.requests = answer, []

    def __call__(self, url, payload, token=None):
        self.requests.append((url, payload, token))
        return self.answer if url.endswith("/check-in") else {}


PAIRING = ("https://hub.example.com", "shd_made-up")


def check_in(memory, answer, mac=None, scan=None, stop=None):
    hub = FakeHub(answer)
    did = network_run.check_in(PAIRING, memory, run=mac or FakeMac(), post=hub, scan=scan or no_scan, stop=stop)
    return did, hub.requests


def no_scan(*_args, **_kwargs):
    raise AssertionError("nobody asked for a scan")


def test_a_check_in_says_almost_nothing(memory):
    did, requests = check_in(memory, {"scan": None})
    assert did == "nothing to do"
    assert requests == [("https://hub.example.com/api/network/check-in",
                         {"checker_version": network_run.CHECKER_VERSION, "state": "no_home_yet"}, "shd_made-up")]


@pytest.mark.parametrize("mac, state", [
    (FakeMac(), "home"),
    (FakeMac(router_hw="02:00:5e:00:00:77"), "not_home"),
    (FakeMac(public_via="utun3"), "vpn"),
    (FakeMac(interface=None), "offline"),
    (FakeMac(port="iPhone USB"), "not_home"),                         # where it is stays here
    (FakeMac(address="8.8.4.20", router="8.8.4.1"), "not_home"),
])
def test_away_from_home_only_that_is_said(memory, mac, state):
    memory.remember(network())
    _, requests = check_in(memory, {}, mac)
    assert requests[0][1]["state"] == state
    assert not any(secret in json.dumps(requests) for secret in ("192.168", "8.8.4", "02:00:5e", "iPhone"))


def test_a_requested_scan_is_sent_in_two_steps(memory):
    def scan(_memory, report, this_is_home, run):
        assert this_is_home is True
        report("found", [1])
        report("done", [1, 2])
    did, requests = check_in(memory, {"scan": {"id": 7, "this_is_home": True}}, scan=scan)
    assert did == "scanned"
    assert [(url.partition("/api")[2], payload) for url, payload, _ in requests[1:]] == [
        ("/network/scans/7", {"stage": "found", "devices": [1]}), ("/network/scans/7", {"stage": "done", "devices": [1, 2]})]
    assert {token for *_, token in requests} == {"shd_made-up"}


@pytest.mark.parametrize("value", ["yes", 1, None])
def test_only_a_plain_true_makes_a_network_home(memory, value):
    said = []
    check_in(memory, {"scan": {"id": 7, "this_is_home": value}}, scan=lambda *_a, this_is_home, run: said.append(this_is_home))
    assert said == [False]


def test_a_refused_scan_says_why_and_no_more(memory):
    memory.remember(network(router_hw="02:00:5e:00:00:77"))
    did, requests = check_in(memory, {"scan": {"id": 7}}, scan=network_scan.scan)
    assert did == "not scanned: not_home"
    assert requests[-1][1] == {"stage": "problem", "problem": "not_home"}
    assert not any(secret in json.dumps(requests) for secret in ("192.168", "02:00:5e"))


@pytest.mark.parametrize("number", ["7", "../devices", 0, -1, None, True, 1.5])
def test_an_odd_scan_number_is_refused(memory, number):
    with pytest.raises(client.ClientError):
        check_in(memory, {"scan": {"id": number}})


def test_being_told_to_stop(memory):
    memory.remember(network())
    stopped = []
    did, requests = check_in(memory, {"stop": True, "scan": {"id": 1}}, stop=lambda: stopped.append(1))
    assert did == "stopped" and stopped == [1] and len(requests) == 1
    assert not memory.file.exists()


# -----------------------------------------
# The job, and the commands
# -----------------------------------------

class FakeLaunchctl:
    def __init__(self):
        self.calls = []

    def __call__(self, args, **kwargs):
        assert args[0] == "/bin/launchctl" and kwargs["shell"] is False
        self.calls.append(args[1:])
        return subprocess.CompletedProcess(args, 0, "", "")


def test_the_network_job_is_its_own(tmp_path):
    launchctl = FakeLaunchctl()
    path = schedule.install_network("/opt/hub/agent/check.py", "/usr/bin/python3", home=tmp_path, run=launchctl)
    assert path == tmp_path / "Library/LaunchAgents/com.securityhub.network.plist"
    settings = plistlib.loads(path.read_bytes())
    assert settings["ProgramArguments"] == ["/usr/bin/python3", "-B", "/opt/hub/agent/check.py", "--network-check-in", "--quiet"]
    assert settings["StartInterval"] == 120 and settings["RunAtLoad"] is True and "KeepAlive" not in settings
    assert settings["StandardOutPath"] == "/dev/null" and "ProcessType" not in settings
    assert not any("com.securityhub.checker" in part for call in launchctl.calls for part in call)
    assert schedule.uninstall(home=tmp_path, run=launchctl, label=schedule.NETWORK_LABEL) and not path.exists()


@pytest.fixture
def commands(monkeypatch):
    """check.py's network commands, with launchd, the Keychain and the scan faked."""
    did = []
    monkeypatch.setattr(check.sys, "platform", "darwin")
    monkeypatch.setattr(client, "load_pairing", lambda: PAIRING)
    monkeypatch.setattr(schedule, "install_network", lambda *a: did.append("on"))
    monkeypatch.setattr(network_run, "turn_off", lambda *a: did.append("off") or True)
    monkeypatch.setattr(network_run, "check_in", lambda *a, **k: did.append("check-in") or "nothing to do")
    return did


def test_turning_it_on_and_off(commands, capsys, monkeypatch):
    assert check.main(["--network-on"]) == 0 and commands == ["on"]
    assert "every 2 minutes" in capsys.readouterr().out
    assert check.main(["--network-off"]) == 0 and commands == ["on", "off"]
    monkeypatch.setattr(client, "load_pairing", lambda: None)
    monkeypatch.setattr(client, "is_unpaired", lambda: True)
    assert check.main(["--network-on"]) == 1 and commands == ["on", "off"]
    assert "pair this Mac first" in capsys.readouterr().err


def test_a_quiet_check_in_logs_nothing_when_offline_and_stops_when_removed(commands, capsys, monkeypatch):
    def fails(message):
        def check_in(*_args, **_kwargs):
            raise client.ClientError(message)
        monkeypatch.setattr(network_run, "check_in", check_in)

    assert check.main(["--network-check-in", "--quiet"]) == 0
    fails("Couldn't reach Security Hub")
    assert check.main(["--network-check-in", "--quiet"]) == 1 and commands == ["check-in"]
    assert capsys.readouterr() == ("", "")
    fails("Security Hub said no (401): This device isn't paired")
    assert check.main(["--network-check-in", "--quiet"]) == 1 and commands == ["check-in", "off"]
    assert "doesn't recognize this Mac" in capsys.readouterr().err


def test_an_unpaired_mac_stops_asking(commands, monkeypatch):
    monkeypatch.setattr(client, "load_pairing", lambda: None)
    monkeypatch.setattr(client, "is_unpaired", lambda: True)
    assert check.main(["--network-check-in", "--quiet"]) == 1 and commands == ["off"]


def test_scanning_by_hand_only_works_at_home(monkeypatch, capsys):
    monkeypatch.setattr(check.sys, "platform", "darwin")
    monkeypatch.setattr(here.look, "__defaults__", (FakeMac(),))
    monkeypatch.setattr(network_scan.scan, "__defaults__", (False, FakeMac(), no_scan, None, None))
    assert check.main(["--network-scan"]) == 1
    printed = capsys.readouterr()
    assert printed.out == "" and "isn't on your home network" in printed.err


def test_every_reason_has_words():
    reasons = {value for module in (here, network_scan) for name, value in vars(module).items()
               if name.isupper() and isinstance(value, str) and value.islower() and "/" not in value and "." not in value}
    assert reasons == set(network_scan.EXPLAINED)


# -----------------------------------------
# Trying it with a test copy
# -----------------------------------------

def test_trying_it_touches_nothing_installed(monkeypatch, tmp_path, capsys):
    import try_network

    def no(*_args, **_kwargs):
        raise AssertionError("this would have touched the installed checker")

    for module, name in ((client, "load_pairing"), (client, "save_pairing"), (client, "forget_pairing"),
                         (schedule, "install_network"), (schedule, "install"), (schedule, "uninstall")):
        monkeypatch.setattr(module, name, no)
    asked = iter([{"token": "shd_made-up", "name": "Mac"}, {"scan": {"id": 1, "this_is_home": True}}, {}, {}, {}, {}, {"stop": True}])
    sent = []

    def post(url, payload, token=None):
        sent.append((url, payload))
        return next(asked)

    monkeypatch.setattr(client, "post_json", post)
    monkeypatch.setattr(network_run.check_in, "__defaults__", (FakeMac(), post, None, None, None))
    monkeypatch.setattr(try_network, "build_report", lambda: {})
    monkeypatch.setattr(try_network.time, "sleep", lambda _s: None)
    assert try_network.main(["--server", "http://localhost:8010", "--code", "ABCD-2345", "--made-up", "50"]) == 0
    found = [payload for url, payload in sent if url.endswith("/scans/1")]
    assert [item["stage"] for item in found] == ["found", "found", "found", "done"]
    assert sum(1 + len(item["behind"]) for item in found[-1]["devices"]) == 50
    assert not (tmp_path / "home").exists()


def test_the_test_tool_is_not_handed_out():
    from pathlib import Path
    assert not (Path(network_run.__file__).parent / "try_network.py").exists()
