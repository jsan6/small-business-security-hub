"""What happens at the edges: odd answers, things that change halfway, and limits met exactly.

Most of these were found by making small breaks automatically and seeing which
ones no test noticed. Everything here is made up; nothing real is touched.
"""

import errno
import ipaddress
import random
import socket
import struct
import subprocess
import sys
import threading

import pytest

import check
from checker import network_dns as dns, network_doors as doors, network_find as find, network_here as here
from checker import client, network_home, network_run, network_scan
from checker.macos import CommandResult
from checker.network_here import NotAllowed
from checker.network_home import Memory
from tests.test_network import (  # noqa: F401
    MAC, MAC_HW, ROUTER, ROUTER_HW, FakeMac, FakeSocket, answer, encode, memory, network, nothing_real, record, refused, scan, ssdp, text,
)
from tests.test_network_doors import CAMERA, CAMERA_HW, NEAR, at_home, never_real, run_check  # noqa: F401


class Says(FakeMac):
    """An ordinary Mac, except that one command answers this."""

    def __init__(self, command, output, **options):
        super().__init__(**options)
        self.command, self.output = command, output

    def __call__(self, args, timeout):
        usual = super().__call__(args, timeout)
        return CommandResult(self.output, returncode=0) if self.command in args[0] and args[-1] != "default" else usual


# -----------------------------------------
# Which network
# -----------------------------------------

@pytest.mark.parametrize("ifconfig", [
    f"en0: flags=8863<UP>\n\tether {MAC_HW}\n\tstatus: active\n",                  # connected, no address yet
    f"en0: flags=8863<UP>\n\tinet {MAC} netmask 0xffffff00\n\tstatus: active\n",  # no hardware address
    "",
])
def test_half_a_connection_is_offline(ifconfig):
    assert refused(Says("ifconfig", ifconfig)) == here.OFFLINE


def test_a_connection_macos_has_no_name_for_is_refused():
    assert refused(Says("networksetup", "\nHardware Port: Thunderbolt Bridge\nDevice: bridge0\n")) == here.OTHER_CONNECTION


def test_without_a_way_to_the_internet_home_is_still_home():
    assert here.look(Says("/sbin/route", "")).router == ROUTER


def test_only_this_connections_neighbours_count():
    arp = (f"? ({ROUTER}) at {ROUTER_HW} on en0 ifscope [ethernet]\n"
           "? (192.168.7.50) at 2:0:5e:0:0:50 on en5 ifscope [ethernet]\n? (192.168.7.51) at 2:0:5e:0:0:51 on en0 ifscope [ethernet]\n")
    assert here.parse_neighbours(arp, "en0") == {ROUTER: ROUTER_HW, "192.168.7.51": "02:00:5e:00:00:51"}
    ndp = ("Neighbor Linklayer Address Netif Expire\nfe80::1 2:0:5e:0:0:50 en5 1h\nfe80::2 2:0:5e:0:0:51 en0 1h\n"
           "fe80::3 2:0:5e:0:0:51 en0 1h\nfe80::4 (incomplete) en0\nfe80::5\n\n")
    assert here.parse_ipv6_neighbours(ndp, "en0") == ["02:00:5e:00:00:51"]


# -----------------------------------------
# What it remembers
# -----------------------------------------

def test_the_limits_at_the_exact_second_and_when_the_clock_is_put_back(memory):  # noqa: F811
    memory.scanned(now=1000.0)
    assert [memory.wait(now) for now in (999.0, 1000.0, 1299.5, 1300.0)] == [0, 300, 1, 0]
    memory.doors_checked(CAMERA_HW, now=1000.0)
    assert [memory.wait_for_doors(CAMERA_HW, now) for now in (999.0, 1000.0, 4599.5, 4600.0)] == [0, 3600, 1, 0]


def test_home_is_kept_even_if_the_scan_has_to_wait(memory):  # noqa: F811
    memory.scanned()
    with pytest.raises(NotAllowed) as caught:
        scan(memory, FakeMac(), this_is_home=True)
    assert caught.value.reason == "too_soon" and Memory(memory.file).is_home(network())


def test_turning_it_off_twice_does_not_get_around_the_limits(at_home):  # noqa: F811
    at_home.scanned()
    at_home.doors_checked(CAMERA_HW)
    assert at_home.forget() is True
    again = Memory(at_home.file)
    assert again.forget() is False  # nothing left to turn off
    after = Memory(at_home.file)
    assert after.homes == [] and after.wait() > 290 and after.wait_for_doors(CAMERA_HW) > 3500


def test_once_the_limits_are_over_nothing_is_left(at_home):  # noqa: F811
    at_home.scanned(now=1.0)
    assert at_home.forget() is True and not at_home.file.exists()
    assert Memory(at_home.file).forget() is False


def test_saving_makes_the_folder_and_leaves_no_half_a_file(tmp_path, monkeypatch):
    memory = Memory(tmp_path / "a" / "b" / "network.json")  # noqa: F811
    memory.remember(network())
    assert Memory(memory.file).is_home(network())

    def full(*_args):
        raise OSError(errno.ENOSPC, "full")

    monkeypatch.setattr(network_home.os, "replace", full)
    with pytest.raises(OSError):
        memory.scanned()
    assert [file.name for file in memory.file.parent.iterdir()] == ["network.json"]


@pytest.mark.parametrize("entry", ['{"router": 1, "range": "192.168.7.0/24"}', '{"router": "02:00:5e:00:00:01", "range": null}'])
def test_half_a_home_is_no_home(tmp_path, entry):
    file = tmp_path / "network.json"
    file.write_text('{"homes": [%s], "last_scan_at": null, "doors": null}' % entry)
    memory = Memory(file)  # noqa: F811
    assert (memory.homes, memory.last_scan_at, memory.doors) == ([], 0, {})


@pytest.mark.parametrize("job, home, was_on", [(True, False, True), (False, True, True), (True, True, True), (False, False, False)])
def test_turning_off_says_whether_it_was_on(memory, monkeypatch, job, home, was_on):  # noqa: F811
    removed = []
    monkeypatch.setattr(network_run.schedule, "uninstall", lambda run, label: removed.append(label) or job)
    if home:
        memory.remember(network())
    assert network_run.turn_off(memory=memory) is was_on
    assert removed == [network_run.schedule.NETWORK_LABEL] and memory.homes == []


# -----------------------------------------
# During a scan
# -----------------------------------------

def test_the_first_list_comes_after_one_pass(memory):  # noqa: F811
    sock, sent = FakeSocket(), []
    network_scan.scan(memory, lambda stage, _devices: sent.append((stage, len(sock.sent))), this_is_home=True, run=FakeMac(),
                      open_socket=lambda _n: sock, pace=find_pace())
    assert sent[0] == ("found", 1 + 253) and [stage for stage, _ in sent] == ["found", "done"]


def find_pace():
    from tests.test_network import FakePace
    return FakePace


def test_a_vpn_that_comes_on_halfway_stops_it(memory):  # noqa: F811
    mac, stages = FakeMac(), []

    def report(stage, _devices):
        stages.append(stage)
        mac.public_via = "utun3"

    with pytest.raises(NotAllowed) as caught:
        network_scan.scan(memory, report, this_is_home=True, run=mac, open_socket=lambda _n: FakeSocket(), pace=find_pace())
    assert caught.value.reason == "moved" and stages == ["found"]


def test_without_permission_to_read_descriptions_none_is_read(memory, monkeypatch):  # noqa: F811
    monkeypatch.setattr(find, "listen", lambda sock, _seconds, handle: sock.sent[-1][1] == find.SSDP and handle(
        ssdp(LOCATION="http://192.168.7.30:80/d.xml", SERVER="made up"), "192.168.7.30"))
    reports = scan(memory, FakeMac(near=NEAR), this_is_home=True, read=None)
    found = next(item for item in reports[-1][1] if item["hardware"] == CAMERA_HW)
    assert found["details"] == {"software": "made up"}


def test_the_router_comes_first_and_this_mac_is_never_an_extender():
    mac = FakeMac(near={"192.168.7.5": "02:00:5e:00:00:05"})
    here_ = here.look(mac)
    near = {"192.168.7.5": "02:00:5e:00:00:05", "192.168.7.21": MAC_HW, "192.168.7.22": MAC_HW, "192.168.7.200": ROUTER_HW}
    listed = network_scan.devices(here.Network(**{**vars(here_), "router": "192.168.7.200"}), near, [], {})
    assert [item["hardware"] for item in listed] == [ROUTER_HW, "02:00:5e:00:00:05", MAC_HW]
    assert listed[-1]["this_mac"] and len(listed[-1]["addresses"]) == 3 and listed[-1]["behind"] == []


def test_one_device_with_two_addresses_says_everything_it_said():
    said = {"192.168.7.40": find.Found(["Den TV"], ["_airplay._tcp"], {"model": "X1"}), "192.168.7.41": find.Found([], [], {"maker": "Example"})}
    near = {"192.168.7.40": "02:00:5e:00:00:40", "192.168.7.41": "02:00:5e:00:00:40"}
    entry = next(item for item in network_scan.devices(network(), near, [], said) if item["hardware"] == "02:00:5e:00:00:40")
    assert entry["details"] == {"model": "X1", "maker": "Example"} and entry["names"] == ["Den TV"]


# -----------------------------------------
# Answers from other devices
# -----------------------------------------

def test_no_answer_however_odd_can_stop_a_scan():
    good = answer(
        record("_ipp._tcp.local", dns.PTR, encode("Den printer._ipp._tcp.local")),
        record("Den printer._ipp._tcp.local", dns.SRV, b"\0" * 6 + encode("printer.local")),
        record("Den printer._ipp._tcp.local", dns.TXT, text(ty="Example 5")),
        record("printer.local", dns.A, bytes([192, 168, 7, 30])),
    )
    assert len(dns.answers(good)) == 4
    dice = random.Random(7)  # the same every time
    packets = [good[:cut] for cut in range(len(good))]
    for _ in range(4000):
        odd = bytearray(good)
        for _ in range(dice.randint(1, 4)):
            odd[dice.randrange(2, len(odd))] = dice.choice((0, 1, 0x3F, 0x40, 0xC0, 0xFF, dice.randrange(256)))
        packets.append(bytes(odd[:dice.randint(12, len(odd))]) if dice.random() < 0.3 else bytes(odd))
    heard = find.Bonjour(network())
    for packet in packets:
        heard.handle(packet, CAMERA)  # dns.Bad is ignored there; anything else would end the scan
    assert set(heard.results()) <= {str(address) for address in network().range.hosts()}


def _packet(questions=0, records=0, body=b""):
    return struct.pack("!6H", 0, 0x8400, questions, records, 0, 0) + body


def test_the_limits_on_one_answer():
    one = record("printer.local", dns.A, bytes([192, 168, 7, 30]))
    assert len(dns.answers(_packet(records=dns.MOST_RECORDS, body=one * dns.MOST_RECORDS))) == dns.MOST_RECORDS
    ask = encode("a.local") + b"\0\x0c\0\x01"
    assert dns.answers(_packet(questions=50, body=ask * 50)) == [] == dns.answers(_packet())
    for packet in (
        _packet(records=dns.MOST_RECORDS + 1, body=one * (dns.MOST_RECORDS + 1)),
        _packet(questions=51, body=ask * 51),
        _packet(records=1, body=record(".".join(["x" * 63] * 4), dns.A, b"\1\2\3\4")),  # a name of 256
    ):
        with pytest.raises(dns.Bad):
            dns.answers(packet)
    assert len(dns.answers(_packet(records=1, body=record(".".join(["x" * 63] * 3 + ["y" * 62]), dns.A, b"\1\2\3\4")))) == 1  # 255


def test_records_of_the_wrong_size_or_kind_say_nothing():
    odd = [record("a.local", dns.A, b"\1\2\3"), record("a.local", 28, b"\1\2\3\4"), record("a.local", dns.SRV, b"\0" * 6)]
    assert dns.answers(answer(*odd)) == []
    [found] = dns.answers(answer(record("a.local", dns.TXT, b"\x04flag\x02=x\x03k=v\x03K=w\x02e=")))
    assert found.data == {"k": "v", "e": ""}


@pytest.mark.parametrize("name", ["", "a..local", "x" * 64 + ".local"])
def test_a_name_that_cannot_be_asked_about(name):
    with pytest.raises(dns.Bad):
        dns.question(name)


# -----------------------------------------
# Doors
# -----------------------------------------

def test_one_answer_is_an_answer(at_home):  # noqa: F811
    silent = dict.fromkeys(doors.DOORS, doors.SILENT)
    result, *_ = run_check(at_home, answers={**silent, doors.DOORS[0]: doors.CLOSED})
    assert result == {"open": [], "answered": True}


def test_a_device_that_changed_during_the_last_door_reports_nothing(at_home):  # noqa: F811
    mac, tried = FakeMac(near=NEAR), []

    def knock(_network, _address, door):
        tried.append(door)
        if door == doors.DOORS[-1]:
            mac.near = {CAMERA: "02:00:5e:00:00:66"}
        return doors.OPEN

    with pytest.raises(NotAllowed) as caught:
        doors.check(at_home, CAMERA_HW, run=mac, knock=knock, sleep=lambda _s: None)
    assert caught.value.reason == doors.GONE and tried == list(doors.DOORS)


@pytest.mark.parametrize("number, result", [
    (errno.EHOSTUNREACH, "refused"), (errno.EPERM, "refused"), (errno.ECONNREFUSED, doors.CLOSED),
    (errno.EHOSTDOWN, doors.SILENT), (errno.ETIMEDOUT, doors.SILENT), (errno.ECONNRESET, doors.CLOSED),
    # Something wrong on this Mac says nothing about the device.
    (errno.ENETDOWN, "failed"), (errno.ENETUNREACH, "failed"), (errno.EADDRNOTAVAIL, "failed"), (errno.EMFILE, "failed"),
    (errno.EINVAL, "failed"),
])
def test_what_a_failed_connection_means(monkeypatch, number, result):
    monkeypatch.undo()

    class Refuses:
        def __init__(self, *_args): pass
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def setsockopt(self, *_args): pass
        def bind(self, _where): pass
        def settimeout(self, _seconds): pass
        def connect(self, _where): raise OSError(number, "made up")

    monkeypatch.setattr(doors.socket, "socket", Refuses)
    monkeypatch.setattr(doors.socket, "if_nametoindex", lambda _name: 4)
    try:
        found = doors.knock(network(), CAMERA, 80)
    except find.Blocked:
        found = "refused"
    except doors.CouldntConnect:
        found = "failed"
    assert found == result


@pytest.mark.parametrize("before", [doors.SILENT, doors.CLOSED, doors.OPEN])
def test_an_error_of_this_mac_is_never_shown_as_no_answer(at_home, before):
    """Whatever was found until then, the check as a whole says nothing."""
    result, *_ = run_check(at_home, answers={**dict.fromkeys(doors.DOORS, before), doors.DOORS[-1]: doors.CouldntConnect()})
    assert result == doors.FAILED
    assert run_check(at_home)[0] == doors.DOORS_TOO_SOON  # the device was touched, so its hour counts


def test_waking_a_device_is_one_empty_packet(monkeypatch):
    sock, naps = FakeSocket(), []
    monkeypatch.setattr(find, "open_socket", lambda _network: sock)
    monkeypatch.setattr(doors.time, "sleep", naps.append)
    doors._wake(network(), CAMERA)
    assert sock.sent == [(b"", (CAMERA, find.DISCARD_PORT))] and sock.closed and naps == [1]


# -----------------------------------------
# A Keychain that can't be read just now
# -----------------------------------------

def _keychain(monkeypatch, find, token=0):
    """`security`, with these exit codes for finding the item and for reading its token."""
    def security(args, _run, stdin=None):
        if find == "busy":
            raise subprocess.TimeoutExpired(args, 15)
        code = token if "-w" in args else find
        return subprocess.CompletedProcess(args, code, '    "acct"<blob>="http://localhost:5173"\n' if code == 0 else "", "")
    monkeypatch.setattr(client, "_security", security)
    did = []
    monkeypatch.setattr(check.sys, "platform", "darwin")
    monkeypatch.setattr(network_run, "turn_off", lambda *a: did.append("off") or True)
    monkeypatch.setattr(network_run, "check_in", lambda *a, **k: did.append("check-in") or "nothing to do")
    monkeypatch.setattr(check.schedule, "install_network", lambda *a: did.append("on"))
    return did


@pytest.mark.parametrize("find, token", [(0, 36), (0, 51), (36, 36), (1, 1), ("busy", 0)])
def test_a_locked_or_busy_keychain_doesnt_turn_scanning_off(monkeypatch, capsys, find, token):
    did = _keychain(monkeypatch, find, token)
    assert check.main(["--network-check-in", "--quiet"]) == 1
    assert did == [] and capsys.readouterr() == ("", "")  # nothing in the log either: the next try is in 2 minutes


def test_really_unpaired_does(monkeypatch):
    did = _keychain(monkeypatch, 44)
    assert check.main(["--network-check-in", "--quiet"]) == 1 and did == ["off"]


@pytest.mark.parametrize("find, says", [(44, "pair this Mac first"), (36, "Keychain couldn't be read"), ("busy", "Keychain couldn't be read")])
def test_turning_it_on_says_which_it_is(monkeypatch, capsys, find, says):
    did = _keychain(monkeypatch, find, find)
    assert check.main(["--network-on"]) == 1 and did == []
    assert says in capsys.readouterr().err


# -----------------------------------------
# A device that means harm
# -----------------------------------------

@pytest.mark.parametrize("starts", [b"", b"HTTP/1.1 200 OK\r\nX: ", b"HTTP/1.1 200 OK\r\n\r\n<root>"])
def test_a_device_that_answers_one_letter_at_a_time_cant_hold_up_the_scan(monkeypatch, starts):
    """The time limit is for the whole answer: status, headers and page."""
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    ended, hung_up = threading.Event(), threading.Event()

    def slowly():
        with listener.accept()[0] as connection:
            try:
                connection.sendall(starts)
                while not ended.wait(0.05):  # not time.sleep: these tests don't allow it
                    connection.sendall(b"H")
            except OSError:
                hung_up.set()
    slow = threading.Thread(target=slowly, daemon=True)
    slow.start()
    monkeypatch.setattr(find, "inside", lambda _network, address: address == "127.0.0.1")
    monkeypatch.setattr(find, "DESCRIPTION_SECONDS", 0.5)
    if sys.platform != "darwin":
        monkeypatch.setattr(find, "_IP_BOUND_IF", socket.IP_TOS)
    own = next(name for _, name in socket.if_nameindex() if name in ("lo0", "lo"))
    here_ = here.Network(own, "wifi", "127.0.0.1", MAC_HW, "127.0.0.1", ROUTER_HW, ipaddress.ip_network("127.0.0.0/24"))
    said = []

    def read():
        try:
            said.append(find.parse_description(find.read_description("127.0.0.1", listener.getsockname()[1], "/", here_)))
        except (OSError, find.http.client.HTTPException, ValueError):  # what ask_ssdp skips a device for
            said.append({})
    reading = threading.Thread(target=read, daemon=True)
    reading.start()
    reading.join(10)
    held_up = reading.is_alive()
    we_hung_up = hung_up.wait(0 if held_up else 5)  # it was still sending when we did
    ended.set()
    slow.join(5)
    listener.close()
    assert not held_up and we_hung_up and said == [{}]


def test_garbage_from_other_devices_never_stops_the_scan():
    """The same thousands of odd packets every time (the dice have a fixed start)."""
    dice = random.Random(11)
    real = [
        answer(record("_ipp._tcp.local", dns.PTR, encode("Office printer._ipp._tcp.local"))),
        ssdp(SERVER="Example/1.0", LOCATION="http://192.168.7.30/d.xml", ST="urn:schemas-upnp-org:device:MediaRenderer:1"),
        b'<root><device><friendlyName>Den TV</friendlyName><modelName>X1</modelName></device></root>',
    ]
    for turn in range(6000):
        packet = bytearray(dice.choice(real))
        for _ in range(dice.randint(1, 8)):
            what, at = dice.random(), dice.randrange(len(packet) or 1)
            if what < 0.6 and packet:
                packet[at] = dice.randrange(256)
            elif what < 0.8:
                del packet[at:at + dice.randint(1, 9)]
            else:
                packet[at:at] = dice.randbytes(3) if hasattr(dice, "randbytes") else b"\xc0\x0c\xff"
        heard = find.Bonjour(network())
        heard.handle(bytes(packet), "192.168.7.30")
        for found in heard.results().values():
            assert all(name.isprintable() and len(name) <= 80 for name in found.names)
        heard.names()
        find.description_address(find.parse_ssdp(bytes(packet)).get("location", ""), "192.168.7.30", network())
        assert isinstance(find.parse_description(bytes(packet)), dict)
