"""Guessing what a device is, and who made it. All names and makers are made up or generic."""

import os
import re

import pytest

from app import makers, network_types
from app.network_types import KINDS, guess


def seen(*names, services=(), **details):
    return {"names": list(names), "services": list(services), "details": details}


@pytest.mark.parametrize("what, kind, sure", [
    (seen(services=["_ipp._tcp"]), "printer", True),
    (seen("TV", services=["_ipp._tcp"]), "printer", True),               # what it announces beats its name
    (seen(services=["_companion-link._tcp"], model="MacBookPro18,1"), "computer", True),
    (seen(services=["_companion-link._tcp"], model="Mac14,2"), "computer", True),
    (seen(services=["_airplay._tcp"], model="AppleTV11,1"), "streaming", True),
    (seen(services=["_airplay._tcp", "_raop._tcp"], model="AudioAccessory5,1"), "speaker", True),
    (seen(services=["_companion-link._tcp"], model="iPad13,4"), "tablet", True),
    (seen(services=["_companion-link._tcp"], model="Watch6,1"), "watch", True),
    (seen(services=["_companion-link._tcp"], model="D99AP"), "unknown", False),
    (seen(services=["_hap._tcp"], category="17"), "camera", True),
    (seen("Front camera", services=["_hap._tcp"], category="18"), "doorbell", True),
    (seen(services=["_hap._tcp"], category="7"), "plug", True),
    (seen(services=["_hap._tcp"], category="99"), "other", False),
    (seen(services=["_googlecast._tcp"], model="Example Nest Mini"), "speaker", True),
    (seen(services=["_googlecast._tcp"], model="Chromecast"), "streaming", True),
    (seen(services=["_googlecast._tcp"], model="Bigscreen 55"), "tv", False),
    (seen(services=["_sonos._tcp"]), "speaker", True),
    (seen(services=["_androidtvremote2._tcp"]), "tv", True),
    (seen(kind="DigitalSecurityCamera"), "camera", True),
    (seen("Den soundbar", kind="MediaRenderer"), "speaker", False),
    (seen("Den", kind="MediaRenderer"), "tv", False),
    (seen("PS5-123", kind="MediaServer"), "console", False),
    (seen("Attic", kind="MediaServer"), "storage", False),
    (seen("Front Doorbell Camera"), "doorbell", False),
    (seen("Kim's iPhone"), "phone", False),
    (seen("Kims iPad"), "tablet", False),
    (seen("Galaxy Tab S9"), "tablet", False),
    (seen("DESKTOP PC"), "computer", False),
    (seen("Kitchen plug"), "plug", False),
    (seen("Cameron's thing"), "unknown", False),                         # not a camera
    (seen("Platform 9"), "unknown", False),
    (seen("Switchboard"), "unknown", False),
    (seen(services=["_smb._tcp"]), "computer", False),
    (seen(services=["_hap._tcp"]), "other", False),
    (seen(), "unknown", False),
])
def test_guesses(what, kind, sure):
    found = guess(what)
    assert (found.kind, found.sure) == (kind, sure), found


@pytest.mark.parametrize("name, kind", [
    ("android 1a2b3c4d", "phone"), ("Galaxy S23", "phone"), ("SM-S911U", "phone"), ("Galaxy Z Flip", "phone"), ("moto g power", "phone"),
    ("SM-X200", "tablet"), ("[LG] webOS TV", "tv"), ("LGwebOSTV", "tv"), ("LGTV_2", "tv"), ("Living_Room-TV", "tv"), ("NPI1A2B3C", "printer"),
    ("EPSON1A2B3C", "printer"), ("Nursery baby monitor", "camera"), ("RingDoorbell", "doorbell"), ("steamdeck", "console"),
    ("Meta Quest 3", "console"), ("raspberrypi", "computer"), ("Pixelbook", "computer"), ("HS103", "plug"), ("SmartPlug1", "plug"),
    ("Hue Bridge", "hub"), ("Roborock S7", "appliance"),
])
def test_names_devices_often_have(name, kind):
    found = guess(seen(name))
    assert (found.kind, found.sure) == (kind, False)  # a name is a hint: "Probably a..."


@pytest.mark.parametrize("name", [
    "RE6300 DD1", "Linksys RE7000", "RE450", "TP-Link RE605X", "EX6120", "NETGEAR_EX8000", "EAX15", "WN3000RPv3", "DAP-1610", "RP-AC1900",
])
def test_extenders_that_only_say_their_model(name):
    for found in (guess(seen(name)), guess(seen(model=name))):
        assert (found.kind, found.sure) == ("extender", False)


def test_every_type_reads_well_in_a_sentence():
    said = {kind: network_types._a(kind) for kind in network_types.KINDS if kind not in ("unknown", "other")}
    assert said == {
        "router": "a router", "extender": "a Wi-Fi extender", "computer": "a computer", "phone": "a phone", "tablet": "a tablet",
        "watch": "a watch", "tv": "a TV", "streaming": "a streaming box", "speaker": "a speaker", "camera": "a camera",
        "doorbell": "a doorbell", "printer": "a printer", "console": "a game console", "plug": "a smart plug", "light": "a light",
        "hub": "a smart home hub", "lock": "a smart lock", "thermostat": "a thermostat", "appliance": "an appliance",
        "storage": "a storage device",
    }


@pytest.mark.parametrize("name", [
    "Epson EX3280", "RE12", "More600", "Rex6000", "EX12345", "Fire500",
    "Kim's thing", "Brother", "Quest", "Motorhome", "Moto", "SM", "Oneplusone", "Conquest", "Epson", "NPI", "Webos", "Ring", "Androids",
    "Spring door", "Wemos D1", "Plugin", "Bridge", "Lightning", "Phoenix", "Cambridge", "Hs1", "Stvincent",
])
def test_names_that_say_nothing(name):
    assert guess(seen(name)).kind == "unknown"


@pytest.mark.parametrize("services, maker, kind", [
    (["_rtsp._tcp"], None, "camera"), (["_xbmc-jsonrpc-h._tcp"], None, "streaming"), (["_plexmediasvr._tcp"], None, "storage"),
    (["_spotify-connect._tcp"], None, "speaker"), ([], "Espressif Inc.", "other"), ([], "Tuya Smart Inc.", "other"),
    ([], "Axis Communications AB", "camera"), ([], "Brother industries, LTD.", "printer"), ([], "Vizio, Inc", "tv"), ([], "Dell Inc.", "computer"),
    ([], "Example Networks", "unknown"),
])
def test_weaker_hints_are_never_sure(services, maker, kind):
    found = guess(seen(services=services), maker)
    assert (found.kind, found.sure) == (kind, False)
    # What it's called says more.
    assert guess(seen("Front doorbell", services=services), maker).kind == "doorbell"


def test_reasons_read_well():
    assert guess(seen(), "Vizio, Inc").reason == "Its maker mostly makes things like this: TVs"
    assert guess(seen(), "Axis Communications AB").reason == "Its maker mostly makes things like this: cameras"


def test_the_router_and_extenders():
    assert guess(seen("Some TV"), router=True).kind == "router"
    found = guess(seen(), behind=5)
    assert (found.kind, found.reason) == ("extender", "5 other devices connect through it")


def test_every_guess_has_a_reason_that_reads_well():
    reasons = {guess(seen(services=[service])).reason for _, services in network_types._ANNOUNCES for service in services}
    reasons |= {guess(seen(services=["_hap._tcp"], category=number)).reason for number in network_types._HOME_CATEGORIES}
    reasons |= {guess(seen(kind=kind)).reason for kind in network_types._DESCRIBES if kind != "MediaServer"}
    reasons |= {guess(seen(model=model)).reason for model in ("Mac1", "iPhone1", "iPad1", "Watch1", "AppleTV1", "AudioAccessory1")}
    for reason in reasons:
        assert re.search(r"\b(a|an|video)\b", reason), reason
        assert not re.search(r"\ba [aeio]|\ban [^aeiow]", reason.replace("an HomePod", "?"), re.I) or "iP" in reason, reason
    assert "Announces itself as a TV" in reasons and "Announces itself as an iPhone" in reasons
    assert "Announces itself as an Apple TV" in reasons and "Announces itself as a HomePod" in reasons
    assert "Describes itself as a Wi-Fi extender" in reasons


def test_every_kind_a_rule_can_give_exists():
    rules = [kind for kind, _ in network_types._ANNOUNCES + network_types._WORDS]
    rules += [kind for _, kind in network_types._CASTS + network_types._MAKERS]
    rules += [kind for _, kind, _ in network_types._APPLE_MODELS]
    rules += [*network_types._HOME_CATEGORIES.values(), *network_types._DESCRIBES.values(), *network_types.CAMERAS]
    assert set(rules) <= set(KINDS)


def test_a_maker_is_only_a_hint():
    found = guess(seen(), "Arlo Technologies")
    assert (found.kind, found.sure) == ("camera", False) and "mostly makes" in found.reason
    assert guess(seen(services=["_ipp._tcp"]), "Arlo Technologies").kind == "printer"
    assert guess(seen(), "Springfield Boring Co").kind == "unknown"


# -----------------------------------------
# Makers
# -----------------------------------------

SAMPLE = '''Registry,Assignment,Organization Name,Organization Address
MA-L,00005E,"Example Widgets Co.,Ltd.",1 Example Street
MA-L,AABBCC,SAMPLE NETWORKS,"2 Example Street, Exampleton"
MA-L,020000,Never Looked Up Inc,Nowhere
MA-M,123456,Too Short LLC,Nowhere
MA-L,112233,Private,
MA-L,XYZ,Broken,Nowhere
'''


@pytest.fixture
def folder(monkeypatch, tmp_path):
    monkeypatch.setenv("SECURITY_HUB_LISTS_DIR", str(tmp_path))
    monkeypatch.delenv("SECURITY_HUB_MAKER_LIST", raising=False)
    makers.forget()
    yield tmp_path
    makers.forget()


@pytest.fixture
def listed(folder):
    (folder / "makers.csv").write_text(SAMPLE)
    return folder


@pytest.mark.parametrize("hardware, announced, expected", [
    ("00:00:5e:12:34:56", None, "Example Widgets"),
    ("00:00:5e:12:34:56", "Something Else Inc.", "Example Widgets"),   # the list first
    ("aa:bb:cc:00:00:01", None, None),                                  # a private address (aa = ...1010)
    ("02:00:00:00:00:01", None, None),                                  # private: never looked up, even if listed
    ("02:00:00:00:00:01", "Example Phones Inc.", "Example Phones"),
    ("12:34:56:00:00:01", None, None), ("11:22:33:00:00:01", None, None),
    ("44:44:44:00:00:01", "  Example\tCorp. ", "Example"), ("44:44:44:00:00:01", None, None), (None, "Example", "Example"), (None, None, None),
])
def test_makers(listed, hardware, announced, expected):
    assert makers.maker(hardware, announced) == expected


def test_without_the_list_everything_still_works(folder):
    assert makers.maker("00:00:5e:12:34:56") is None
    assert makers.maker("00:00:5e:12:34:56", "Example") == "Example"


def test_a_new_list_is_picked_up(listed):
    assert makers.maker("00:00:5e:12:34:56") == "Example Widgets"
    (listed / "makers.csv").write_text("MA-L,00005E,Renamed,x\n")
    os.utime(listed / "makers.csv", (1, 1))
    assert makers.maker("00:00:5e:12:34:56") == "Renamed"


def big():
    return ("Registry,Assignment,Organization Name,Organization Address\n" + "".join(
        f"MA-L,{number:06X},Maker {number},x\n" for number in range(1500))).encode()


def test_nothing_is_downloaded_unless_it_is_switched_on(folder, monkeypatch):
    asked = []

    def fetch(url):
        asked.append(url)
        return big()

    for setting in (None, "off", "", "no"):
        if setting is not None:
            monkeypatch.setenv("SECURITY_HUB_MAKER_LIST", setting)
        assert makers.update(fetch) is False
    assert asked == [] and list(folder.iterdir()) == []


def test_at_most_once_a_month_and_only_the_whole_list(folder, monkeypatch):
    monkeypatch.setenv("SECURITY_HUB_MAKER_LIST", "on")
    asked = []

    def fetch(url):
        asked.append(url)
        return big()

    month = 30 * 24 * 3600
    assert makers.update(fetch, now=1000.0) is True and makers.maker("00:00:07:00:00:00") == "Maker 7"
    assert makers.update(fetch, now=1000.0 + month - 1) is False
    assert makers.update(fetch, now=1000.0 + month + 1) is True
    assert asked == [makers.LIST_URL] * 2  # the same address each time: no device's details in it


@pytest.mark.parametrize("answer", [b"<html>Not found</html>", b"", big()[:9000], OSError("no network"), ValueError("too big")])
def test_a_bad_download_keeps_the_old_list(listed, monkeypatch, answer):
    monkeypatch.setenv("SECURITY_HUB_MAKER_LIST", "on")
    os.utime(listed / "makers.csv", (1, 1))
    tries = []

    def fetch(url):
        tries.append(url)
        if isinstance(answer, Exception):
            raise answer
        return answer

    now = 40 * 24 * 3600.0
    assert makers.update(fetch, now=now) is False and makers.maker("00:00:5e:12:34:56") == "Example Widgets"
    assert makers.update(fetch, now=now + 3600) is False and len(tries) == 1   # and not again until tomorrow
    assert makers.update(fetch, now=now + 25 * 3600) is False and len(tries) == 2


@pytest.mark.parametrize("name, kind, maker, called", [
    ("Kitchen TV", "tv", "Samsung", "Kitchen TV"), (None, "camera", "Arlo Technologies, Inc.", "Arlo camera"),
    (None, "tv", "LG Electronics", "LG TV"), (None, "extender", "NETGEAR", "NETGEAR Wi-Fi extender"),
    (None, "printer", None, "Printer"), (None, "unknown", "Espressif Inc.", "Unknown device by Espressif"),
    (None, "unknown", None, "Unknown device"), (None, "other", "Tuya", "Tuya device"), (None, "other", None, "Smart home device"), (None, "camera", "Inc.", "Camera"),
])
def test_what_to_call_it(name, kind, maker, called):
    assert network_types.called(name, kind, maker) == called


@pytest.mark.parametrize("kind, words, wanted", [
    ("computer", "Sam's MacBook Air", "Laptop"), ("computer", "Study iMac", "Desktop"), ("router", "", "Network Equipment"),
    ("watch", "", "Mobile Device"), ("tablet", "", "Tablet"), ("printer", "", "Printer"), ("camera", "", "Other"),
])
def test_what_asset_inventory_calls_it(kind, words, wanted):
    assert network_types.asset_type(kind, words) == wanted


def test_one_with_the_checker_is_a_computer():
    assert guess({}, has_checker=True) == network_types.Guess("computer", "It has the checker", True)
    assert guess({"names": ["Games console"]}).kind == "console"
