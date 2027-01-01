"""Checking doors, with made-up command output. The only real connections are to
this computer itself (127.0.0.1), to doors these tests open."""

import socket
import sys
import stat
import threading

import pytest

from checker import network_doors as doors, network_find as find, network_here as here, network_run
from checker.network_here import NotAllowed
from checker.network_home import Memory
from tests.test_network import MAC_HW, PAIRING, ROUTER, ROUTER_HW, FakeHub, FakeMac, memory, network, no_scan, nothing_real  # noqa: F401

CAMERA, CAMERA_HW = "192.168.7.30", "02:00:5e:00:00:30"
NEAR = {CAMERA: CAMERA_HW, "192.168.7.31": "02:00:5e:00:00:31"}


@pytest.fixture(autouse=True)
def never_real(monkeypatch):
    def no(*_args, **_kwargs):
        raise AssertionError("this would have touched a real device")
    monkeypatch.setattr(doors, "_connect", no)
    monkeypatch.setattr(doors.time, "sleep", no)


@pytest.fixture
def at_home(memory):  # noqa: F811
    memory.remember(network())
    return memory


def run_check(memory, mac=None, hardware=CAMERA_HW, answers=None, last=None, wake=None):  # noqa: F811
    """What came back, every door knocked on, and every pause."""
    knocked, naps = [], []

    def knock(_network, address, door):
        knocked.append((address, door))
        answer = (answers or {}).get(door, doors.CLOSED)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def no_wake(_network, address):
        assert wake is not None, "nobody had to be woken"
        wake(address)

    try:
        result = doors.check(memory, hardware, last, run=mac or FakeMac(near=NEAR), knock=knock, sleep=naps.append, wake=no_wake)
    except NotAllowed as refused:
        result = refused.reason
    return result, knocked, naps


# -----------------------------------------
# What a check does
# -----------------------------------------

def test_every_door_once_one_at_a_time_with_a_pause(at_home):
    result, knocked, naps = run_check(at_home, answers={80: doors.OPEN, 23: doors.OPEN, 443: doors.SILENT})
    assert result == {"open": [23, 80], "answered": True}
    assert knocked == [(CAMERA, door) for door in doors.DOORS] and len(set(doors.DOORS)) == len(doors.DOORS) <= 25
    assert naps == [doors.PAUSE_SECONDS] * (len(doors.DOORS) - 1) and doors.PAUSE_SECONDS >= 0.2
    assert len(doors.DOORS) * (doors.DOOR_SECONDS + doors.PAUSE_SECONDS) <= 30
    assert 9100 not in doors.DOORS  # a connection to it can make a printer print


def test_a_device_that_says_nothing_is_not_all_closed(at_home):
    result, *_ = run_check(at_home, answers=dict.fromkeys(doors.DOORS, doors.SILENT))
    assert result == {"open": [], "answered": False}


def test_the_router_is_checked_at_its_own_address(at_home):
    _, knocked, _ = run_check(at_home, hardware=ROUTER_HW)
    assert {address for address, _ in knocked} == {ROUTER}


# -----------------------------------------
# Where, and which
# -----------------------------------------

@pytest.mark.parametrize("mac", [
    FakeMac(router_hw="02:00:5e:00:00:77", near=NEAR), FakeMac(public_via="utun3", near=NEAR), FakeMac(interface=None),
    FakeMac(port="iPhone USB", near=NEAR), FakeMac(address="8.8.4.20", router="8.8.4.1", near=NEAR),
])
def test_never_away_from_home(at_home, mac):
    result, knocked, _ = run_check(at_home, mac)
    assert isinstance(result, str) and knocked == []


def test_never_before_a_network_is_home(memory):  # noqa: F811
    assert run_check(memory)[:2] == ("not_home", [])


@pytest.mark.parametrize("hardware", [
    "02:00:5e:00:00:99", MAC_HW, "", None, 5, ["02:00:5e:00:00:30"], "192.168.7.30", "hub.example.com", "ff:ff:ff:ff:ff:ff", "00:00:00:00:00:00",
])
def test_only_a_device_thats_here_and_never_this_mac(at_home, hardware):
    result, knocked, _ = run_check(at_home, hardware=hardware, wake=lambda _address: None)
    assert (result, knocked) == (doors.GONE, [])
    assert at_home.doors == {}  # nothing was checked, so trying again needn't wait


@pytest.mark.parametrize("address", ["203.0.113.5", "10.0.0.5", "192.168.8.30", "192.168.7.0", "192.168.7.255", "127.0.0.1"])
def test_never_an_address_off_the_home_network(at_home, address):
    # Even if macOS lists the device there.
    assert run_check(at_home, FakeMac(near={address: CAMERA_HW}), wake=lambda _address: None)[:2] == (doors.GONE, [])
    with pytest.raises(ValueError):
        doors.knock(network(), address, 80)


@pytest.mark.parametrize("door", [25, 53, 9100, 8000, 65535, 0, -1, "80", None])
def test_never_a_door_that_isnt_on_the_list(door):
    with pytest.raises(ValueError):
        doors.knock(network(), CAMERA, door)


def test_an_extender_is_left_alone(at_home):
    mac = FakeMac(near={f"192.168.7.{number}": CAMERA_HW for number in (30, 31, 32)})
    assert run_check(at_home, mac)[:2] == (doors.NOT_BY_ITSELF, [])


def test_the_last_address_only_helps_to_find_it(at_home):
    mac, woken = FakeMac(near={}), []

    def wake(address):
        woken.append(address)
        mac.near = {"192.168.7.44": CAMERA_HW, "192.168.7.66": "02:00:5e:00:00:66"}

    _, knocked, _ = run_check(at_home, mac, last="192.168.7.66", wake=wake)
    assert woken == ["192.168.7.66"] and {address for address, _ in knocked} == {"192.168.7.44"}


@pytest.mark.parametrize("address", ["203.0.113.5", "127.0.0.1", "192.168.8.1", "hub.example.com", None, 7])
def test_nothing_is_sent_to_a_last_address_elsewhere(address, monkeypatch):
    monkeypatch.setattr(find, "open_socket", lambda _network: pytest.fail("a packet left"))
    doors._wake(network(), address)


# -----------------------------------------
# Things change while it runs
# -----------------------------------------

@pytest.mark.parametrize("change, reason", [
    (lambda mac: setattr(mac, "router_hw", "02:00:5e:00:00:77"), "moved"),        # another Wi-Fi with the same addresses
    (lambda mac: setattr(mac, "public_via", "utun3"), "moved"),                    # a VPN came on
    (lambda mac: setattr(mac, "near", {CAMERA: "02:00:5e:00:00:66"}), doors.GONE),  # its address went to another device
    (lambda mac: setattr(mac, "near", {}), doors.GONE),
])
def test_it_stops_at_once_and_reports_nothing(at_home, change, reason):
    mac, knocked = FakeMac(near=NEAR), []

    def knock(_network, _address, door):
        knocked.append(door)
        if len(knocked) == 3:
            change(mac)
        return doors.OPEN

    with pytest.raises(NotAllowed) as refused:
        doors.check(at_home, CAMERA_HW, run=mac, knock=knock, sleep=lambda _s: None)
    assert refused.value.reason == reason and len(knocked) == 3


def test_when_macos_says_no(at_home):
    assert run_check(at_home, answers={doors.DOORS[0]: find.Blocked()})[0] == "no_permission"


# -----------------------------------------
# How often
# -----------------------------------------

def test_once_an_hour_for_each_device_whoever_asks(at_home):
    assert isinstance(run_check(at_home)[0], dict)
    again = Memory(at_home.file)  # the next check-in is another process
    assert run_check(again)[:2] == (doors.DOORS_TOO_SOON, [])
    assert isinstance(run_check(again, hardware="02:00:5e:00:00:31")[0], dict)  # another device
    again.doors[CAMERA_HW] -= 3590
    assert run_check(again)[0] == doors.DOORS_TOO_SOON
    again.doors[CAMERA_HW] -= 11
    assert isinstance(run_check(again)[0], dict)
    assert stat.S_IMODE(at_home.file.stat().st_mode) == 0o600


def test_a_check_that_crashes_still_counts(at_home):
    with pytest.raises(RuntimeError):
        run_check(at_home, answers={doors.DOORS[0]: RuntimeError("made up")})
    assert run_check(Memory(at_home.file))[0] == doors.DOORS_TOO_SOON


def test_turning_it_off_and_on_doesnt_get_around_the_hour(at_home):
    run_check(at_home)
    assert at_home.forget() is True
    again = Memory(at_home.file)
    assert again.homes == []
    again.remember(network())
    assert run_check(again)[0] == doors.DOORS_TOO_SOON


def test_older_checks_are_forgotten(at_home):
    at_home.doors_checked("02:00:5e:00:00:31", now=1000.0)
    at_home.doors_checked(CAMERA_HW, now=1000.0 + 3601)
    assert set(at_home.doors) == {CAMERA_HW}


# -----------------------------------------
# A real connection, to this computer only
# -----------------------------------------

LOOPBACK = "127.0.0.1"


@pytest.fixture
def real_connect(monkeypatch):
    monkeypatch.undo()
    from checker import network_doors
    if sys.platform != "darwin":  # Linux, in CI, has no such setting: the test below holds that it's used
        monkeypatch.setattr(find, "_IP_BOUND_IF", socket.IP_TOS)
    own = next(name for _, name in socket.if_nameindex() if name in ("lo0", "lo"))  # macOS, and Linux where CI runs
    return lambda door: network_doors._connect(own, LOOPBACK, LOOPBACK, door)


def test_open_and_closed_and_not_one_byte_sent(real_connect):
    received = []
    with socket.create_server((LOOPBACK, 0)) as listening:
        listening.settimeout(5)  # so a failure is a failure, not a wait without end
        door = listening.getsockname()[1]

        def answer():
            connection, _ = listening.accept()
            with connection:
                connection.settimeout(5)
                received.append(connection.recv(100))  # b"": it was closed without sending anything

        thread = threading.Thread(target=answer)
        thread.start()
        assert real_connect(door) == doors.OPEN
        thread.join(10)
    assert received == [b""]
    assert real_connect(door) == doors.CLOSED


def test_a_connection_is_tied_to_the_home_network(real_connect, monkeypatch):
    done = []

    class Recorder:
        def __init__(self, *_args): pass
        def __enter__(self): return self
        def __exit__(self, *_): done.append("closed")
        def setsockopt(self, _level, option, value): done.append((option, value))
        def bind(self, where): done.append(("from", where))
        def settimeout(self, seconds): done.append(("wait", seconds))
        def connect(self, _where): done.append("connect")

    from checker import network_doors
    monkeypatch.setattr(network_doors.socket, "socket", Recorder)
    monkeypatch.setattr(network_doors.socket, "if_nametoindex", lambda _name: 4)
    real_connect(80)
    assert done == [(find._IP_BOUND_IF, 4), (socket.IP_TTL, 1), ("from", (LOOPBACK, 0)), ("wait", doors.DOOR_SECONDS), "connect", "closed"]


# -----------------------------------------
# Asked by Security Hub
# -----------------------------------------

def check_in(memory, answer, found=None):  # noqa: F811
    hub, asked = FakeHub(answer), []

    def check(_memory, hardware, last_address, run):
        asked.append((hardware, last_address))
        if isinstance(found, Exception):
            raise found
        return {"open": [80], "answered": True, "extra": "stays here"}

    did = network_run.check_in(PAIRING, memory, run=FakeMac(), post=hub, scan=no_scan, doors=check)
    return did, [(url.partition("/api")[2], payload) for url, payload, _ in hub.requests[1:]], asked


def test_the_answer_is_the_open_doors_and_nothing_else(at_home):
    # Security Hub says which device. A list of doors, an address to use or a faster pace would be ignored.
    did, sent, asked = check_in(at_home, {"scan": None, "doors": {"id": 4, "hardware": CAMERA_HW, "last_address": CAMERA, "open": [1], "doors": [1, 2]}})
    assert did == "doors checked" and asked == [(CAMERA_HW, CAMERA)]
    assert sent == [("/network/doors/4", {"stage": "done", "open": [80], "answered": True})]


def test_a_refusal_says_why_and_no_more(at_home):
    did, sent, _ = check_in(at_home, {"doors": {"id": 4, "hardware": CAMERA_HW}}, NotAllowed(here.HOTSPOT))
    assert sent == [("/network/doors/4", {"stage": "problem", "problem": "not_home"})] and "not checked" in did
    _, sent, _ = check_in(at_home, {"doors": {"id": 4, "hardware": CAMERA_HW}}, NotAllowed(doors.GONE))
    assert sent[0][1]["problem"] == doors.GONE


@pytest.mark.parametrize("asked", [None, [], "all", 3])
def test_anything_odd_checks_nothing(at_home, asked):
    assert check_in(at_home, {"doors": asked})[0] == "nothing to do"


@pytest.mark.parametrize("number", [None, 0, -1, "4", True, 1.5, "../devices"])
def test_an_odd_number_is_refused(at_home, number):
    from checker import client
    with pytest.raises(client.ClientError):
        check_in(at_home, {"doors": {"id": number, "hardware": CAMERA_HW}})


def test_only_one_thing_for_each_check_in(at_home):
    hub = FakeHub({"scan": {"id": 7}, "doors": {"id": 4, "hardware": CAMERA_HW}})
    scanned = []
    network_run.check_in(PAIRING, at_home, run=FakeMac(), post=hub, scan=lambda *_a, **_k: scanned.append(1),
                         doors=lambda *_a, **_k: pytest.fail("both at once"))
    assert scanned == [1]

