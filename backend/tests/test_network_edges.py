"""The edges of the Network page's rules: exact limits, joining two devices, and downloads that are too big.

Every address, name and maker here is made up, and nothing here connects to anything.
"""

import copy
import io
import json
import random
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app import makers, models, network, network_api, network_doors, network_score, public_lists, sealing, server_doors, weaknesses
from tests.test_network import ROUTER, THIS_MAC, by_name, home, places, thing  # noqa: F401
from tests.test_network_doors import Home

NOW = datetime(2026, 1, 15, 12, tzinfo=timezone.utc)
A_MOMENT = timedelta(seconds=1)


def no_key(monkeypatch):
    def unreadable(*_args, **_kwargs):
        raise sealing.Unreadable("no key")
    monkeypatch.setattr(sealing, "open_stored", unreadable)


# -----------------------------------------
# Exactly at the limit
# -----------------------------------------

def test_a_scan_can_be_asked_for_after_exactly_five_minutes(home):  # noqa: F811
    home.agree()
    with home.db() as db:
        place = network.home(db)
        place.asked_at = NOW
        db.commit()
        owner = place.agreed_by_user_id
        early = NOW + network.ASK_AGAIN_AFTER - A_MOMENT
        assert network.ask(db, place, owner, early, False) is None and network.seconds_to_wait(place, early) == 1
        exact = NOW + network.ASK_AGAIN_AFTER
        assert network.seconds_to_wait(place, exact) == 0 and network.ask(db, place, owner, exact, False) is not None


def test_only_the_newest_request_waits_and_a_running_scan_is_kept(home):  # noqa: F811
    home.agree()
    running = home.check_in()["scan"]["id"]
    for _ in range(2):
        home.later(minutes=6)
        assert home.owner.post("/network/scans", json={}).status_code == 200
    with home.db() as db:
        states = dict(db.execute(select(models.NetworkScan.id, models.NetworkScan.state)).all())
    assert states[running] in ("running", "problem") and list(states.values()).count("waiting") == 1


def test_no_scan_by_itself_while_one_is_running(home):  # noqa: F811
    home.scan(ROUTER)
    home.later(hours=7)
    with home.db() as db:
        place, mac = network.home(db), home.device_id
        db.add(models.NetworkScan(device_id=mac, asked_at=NOW, started_at=NOW, state="running", this_is_home=False))
        db.flush()
        assert not network.due_by_itself(db, place, NOW + network.SCAN_EVERY)
        newest = network.latest_scan(db)
        newest.state = "done"
        db.flush()
        assert not network.due_by_itself(db, place, NOW + network.SCAN_EVERY - A_MOMENT)
        assert network.due_by_itself(db, place, NOW + network.SCAN_EVERY)


def test_a_request_for_another_mac_isnt_picked_up(home):  # noqa: F811
    """You asked, and then chose another Mac before the first one checked in."""
    home.agree()
    other, token = home.pair("Den Mac")
    home.check_in(token=token)
    assert home.owner.patch("/network", json={"device_id": other}).status_code == 200
    assert home.check_in()["scan"] is None
    with home.db() as db:
        for scan in db.scalars(select(models.NetworkScan)):
            assert scan.device_id == home.device_id and scan.state == "waiting"
    assert home.check_in(token=token)["scan"] is None


def test_asking_for_a_scan_is_in_the_audit_log(home):  # noqa: F811
    home.scan(ROUTER)
    home.scan(ROUTER)
    assert [item["summary"] for item in home.owner.get("/audit").json()["items"] if item["action"] == "network.scan"] == ["Asked for a network scan"]


def test_choosing_the_same_mac_again_is_no_news(home):  # noqa: F811
    home.agree()
    assert home.owner.patch("/network", json={"device_id": home.device_id}).status_code == 200
    assert [item for item in home.owner.get("/audit").json()["items"] if item["action"] == "network.mac"] == []


def test_a_door_check_after_exactly_an_hour(places):  # noqa: F811
    house = Home(places("a"))
    house.check()
    with house.place.db() as db:
        device = db.get(models.NetworkDevice, house.numbers["Garage camera"])
        check = network_doors.of(db, device)
        check.started_at = NOW
        db.flush()
        asks = lambda at: network_doors.ask(db, device, check.agreed_by_user_id, at)  # noqa: E731
        assert not asks(NOW + network_doors.AGAIN_AFTER - A_MOMENT)
        assert asks(NOW + network_doors.AGAIN_AFTER)


def test_a_yes_nobody_picked_up_in_time_no_longer_counts(places):  # noqa: F811
    """The Mac was off for a while: it mustn't check a device because of a yes from long ago."""
    house = Home(places("a"))
    house.ask()
    with house.place.db() as db:
        check = db.scalar(select(models.NetworkDoorCheck))
        check.asked_at = models.utc_now() - network.WAITING_LASTS - A_MOMENT
        db.commit()
    assert "doors" not in house.check_in()
    assert house.doors()["problem"] == "no_answer"


# -----------------------------------------
# What a Mac sends
# -----------------------------------------

@pytest.mark.parametrize("found", [
    [thing(30), thing(30)],  # the same device twice
    [thing(30, router=True), thing(31, router=True)],
    [thing(30, this_mac=True), thing(31, this_mac=True)],
])
def test_a_list_that_contradicts_itself_is_refused(home, found):  # noqa: F811
    home.agree()
    scan = home.check_in()["scan"]["id"]
    assert home.send(scan, "found", found).status_code == 422
    assert home.page()["devices"] == []


@pytest.mark.parametrize("version", ["", "0.5.0\x00", "0.5.0 ", "<b>", "x" * 21])
def test_a_version_looks_like_a_version(home, version):  # noqa: F811
    assert home.mac("/network/check-in", {"checker_version": version, "state": "home"}).status_code == 422


ODD = ["", "\x00", "a\x00b", "\U0001f600", "x" * 5000, "<img src=x>", "=1+1", "\n", "../../etc", None, True, -1, 2**70, 1e308, [], {}, [[]], {"a": 1}]


def spoil(value, dice):
    """The same, with one thing in it replaced by something odd."""
    value, places_in_it = copy.deepcopy(value), []

    def walk(part):
        for key in list(part) if isinstance(part, dict) else range(len(part)):
            places_in_it.append((part, key))
            if isinstance(part[key], (dict, list)):
                walk(part[key])
    walk(value)
    part, key = dice.choice(places_in_it)
    part[key] = copy.deepcopy(dice.choice(ODD))
    return value


def test_nothing_odd_a_mac_sends_breaks_the_page(home):  # noqa: F811
    """The same 400 every time (the dice have a fixed start). The test client raises whatever the server didn't handle."""
    dice = random.Random(7)
    hidden = {"address": "192.168.7.41", "names": ["Lamp"], "services": [], "details": {}}
    good = {"stage": "found", "devices": [ROUTER, THIS_MAC, thing(30, names=["Den TV"], details={"model": "X1"}), thing(40, behind=[hidden])]}
    home.agree()
    scan = home.check_in()["scan"]["id"]
    answers = [home.mac(f"/network/scans/{scan}", spoil(good, dice)).status_code for _ in range(400)]
    assert set(answers) == {204, 422} and answers.count(422) > 200
    page = home.owner.get("/network")
    assert page.status_code == 200 and all(ord(char) >= 32 for item in page.json()["devices"] for char in item["called"])
    ids = [item["id"] for item in page.json()["devices"]]
    assert home.owner.post("/network/devices/assets", json={"ids": ids}).status_code == 200


def test_a_full_house_fits_exactly():
    """254 devices, each with one behind it, is the most there can be. One more is refused."""
    hidden = lambda number: {"address": f"192.168.7.{number}", "names": [], "services": [], "details": {}}  # noqa: E731
    full = [thing(number % 250 + 1, hardware=f"00:00:5e:01:00:{number:02x}", behind=[hidden(number % 250 + 1)]) for number in range(254)]
    assert len(network_api.NetworkResults(stage="found", devices=full).devices) == 254
    full[0]["behind"].append(hidden(200))
    with pytest.raises(ValueError, match="more than a home network can hold"):
        network_api.NetworkResults(stage="found", devices=full)


def test_your_answer_about_the_router_and_this_mac_is_kept(home):  # noqa: F811
    page = home.scan(ROUTER, THIS_MAC)
    ids = [item["id"] for item in page["devices"]]
    assert {item["answer"] for item in page["devices"]} == {"mine"}
    home.owner.post("/network/devices/answers", json={"ids": ids, "answer": "not_sure"})
    before = {item["id"]: item["answered_at"] for item in home.page()["devices"]}
    page = home.scan(ROUTER, THIS_MAC)
    assert {item["answer"] for item in page["devices"]} == {"not_sure"}
    assert {item["id"]: item["answered_at"] for item in page["devices"]} == before


def test_an_extender_never_shows_the_address_of_a_device_behind_it(home):  # noqa: F811
    hidden = [{"address": f"192.168.7.{n}", "names": [], "services": [], "details": {}} for n in (50, 51, 52)]
    addresses = [item["address"] for item in hidden]
    page = home.scan(ROUTER, thing(50, addresses=addresses, behind=hidden))
    shown = [address for item in page["devices"] for address in item["addresses"]]
    assert sorted(shown) == sorted(set(shown)) and set(addresses) <= set(shown)  # each once, none lost
    extender = next(item for item in page["devices"] if item["stands_for"])
    assert extender["addresses"] == [] and extender["stands_for"] == 3 and extender["kind"] == "extender"
    # The same devices the next time, not new ones.
    assert [item["id"] for item in home.scan(ROUTER, thing(50, addresses=addresses, behind=hidden))["devices"]] == [
        item["id"] for item in page["devices"]]


def test_a_router_that_stands_for_others_keeps_its_own_address(home):  # noqa: F811
    hidden = [{"address": f"192.168.7.{n}", "names": [], "services": [], "details": {}} for n in (51, 52, 53)]
    router = {**ROUTER, "addresses": [*ROUTER["addresses"], *(item["address"] for item in hidden)], "behind": hidden}
    page = home.scan(router)
    assert next(item for item in page["devices"] if item["is_router"])["addresses"] == ROUTER["addresses"]


def test_two_with_the_same_name_behind_an_extender_stay_two(home):  # noqa: F811
    lamp = lambda address: {"address": f"192.168.7.{address}", "names": ["Lamp"], "services": [], "details": {}}  # noqa: E731
    extender = lambda *behind: thing(50, names=["HomeWiFi extender"], behind=[lamp(address) for address in behind])  # noqa: E731
    first = home.scan(ROUTER, extender(51, 52))
    again = home.scan(ROUTER, extender(61, 62))  # both have a new address
    lamps = lambda page: sorted((item["id"], item["here"]) for item in page["devices"] if item["name"] == "Lamp")  # noqa: E731
    assert len(lamps(first)) == 2 and lamps(again) == lamps(first)


def test_the_same_router_again_keeps_what_you_said_about_it(home):  # noqa: F811
    home.scan(ROUTER)
    home.owner.patch("/network", json={"answers": {"updates": "yes"}})
    assert home.scan(ROUTER)["answers"]["updates"] == "yes"


def test_scan_results_need_the_agreement_and_the_same_mac(home):  # noqa: F811
    home.agree()
    scan = home.check_in()["scan"]["id"]
    _, token = home.pair("Den Mac")
    assert home.mac(f"/network/scans/{scan}", {"stage": "found", "devices": [ROUTER]}, token).status_code == 409
    assert home.owner.delete("/network").status_code == 204
    assert home.send(scan, "found", [ROUTER]).status_code == 409
    with home.db() as db:
        assert db.scalar(select(func.count()).select_from(models.NetworkDevice)) == 0


def test_what_you_said_about_the_router_before_the_first_scan_is_kept(home):  # noqa: F811
    home.agree()
    home.owner.patch("/network", json={"answers": {"router": "netgear", "updates": "yes"}})
    scan = home.check_in()["scan"]["id"]
    assert home.send(scan, "done", [ROUTER]).status_code == 204
    answers = home.page()["answers"]
    assert (answers["router"], answers["updates"]) == ("netgear", "yes")


@pytest.mark.parametrize("answer, asked", [("mine", False), ("not_mine", False), ("not_sure", True)])
def test_only_not_sure_is_asked_again(home, answer, asked):  # noqa: F811
    number = home.scan(ROUTER, thing(30))["devices"][1]["id"]
    home.owner.post("/network/devices/answers", json={"ids": [number], "answer": answer})
    with home.db() as db:
        device = db.get(models.NetworkDevice, number)
        said = device.answered_at
        assert not network.to_ask(device, said + network.NOT_SURE_AGAIN_AFTER - A_MOMENT)
        assert network.to_ask(device, said + network.NOT_SURE_AGAIN_AFTER) is asked


def test_what_is_linked_already_isnt_offered_for_another(home):  # noqa: F811
    asset = home.owner.post("/assets", json={"name": "Den printer", "asset_type": "Printer"}).json()["id"]
    page = home.scan(ROUTER, thing(30, names=["Den printer"]), thing(31, names=["Den printer"]))
    first, second = [item["id"] for item in page["devices"] if item["name"] == "Den printer"]
    page = home.owner.patch(f"/network/devices/{first}", json={"asset_id": asset}).json()
    assert next(item for item in page["devices"] if item["id"] == second)["maybe"] is None


def test_the_same_one_with_a_new_address_is_only_suggested_until_you_answer(home):  # noqa: F811
    home.scan(ROUTER, thing(30, names=["Den tablet"]))
    page = home.scan(ROUTER, thing(31, names=["Den tablet"]))
    new = next(item for item in page["devices"] if item["here"] and item["name"] == "Den tablet")
    assert new["maybe_same"]
    page = home.owner.post("/network/devices/answers", json={"ids": [new["id"]], "answer": "mine"}).json()
    assert next(item for item in page["devices"] if item["id"] == new["id"])["maybe_same"] is None


def test_only_the_newest_scans_are_kept(home, monkeypatch):  # noqa: F811
    monkeypatch.setattr(network, "SCANS_KEPT", 2)
    for _ in range(4):
        home.scan(ROUTER)
    with home.db() as db:
        assert db.scalar(select(func.count()).select_from(models.NetworkScan)) == 2


# -----------------------------------------
# Joining two that are the same one
# -----------------------------------------

def test_joining_keeps_what_you_said_about_both(home):  # noqa: F811
    page = home.scan(ROUTER, thing(30, names=["Old look"], services=["_ipp._tcp"]), thing(31))
    old, new = by_name(page, "Old look")["id"], next(item["id"] for item in page["devices"] if item["name"] is None)
    person = home.owner.post("/network/people", json={"name": "Kids"}).json()["people"][-1]
    asset = home.owner.post("/assets", json={"name": "Den printer", "asset_type": "Printer"}).json()["id"]
    home.owner.patch(f"/network/devices/{old}", json={"name": "Den printer", "asset_id": asset, "kind": "printer"})
    with home.db() as db:
        first, second = db.get(models.NetworkDevice, old), db.get(models.NetworkDevice, new)
        first.person_id, second.is_router = person["id"], False
        first.first_seen_at -= timedelta(days=3)
        started = first.first_seen_at
        db.commit()
    page = home.owner.post(f"/network/devices/{old}/join", json={"into": new}).json()
    assert len(page["devices"]) == 2
    joined = next(item for item in page["devices"] if item["id"] == new)
    assert (joined["name"], joined["kind"], joined["asset"]["id"], joined["answer"]) == ("Den printer", "printer", asset, "mine")
    with home.db() as db:
        row = db.get(models.NetworkDevice, new)
        assert row.person_id == person["id"] and row.first_seen_at == started and not row.is_router


def test_joining_never_replaces_what_the_kept_one_has(home):  # noqa: F811
    page = home.scan(ROUTER, thing(30, names=["One"]), thing(31, names=["Two"]))
    one, two = by_name(page, "One")["id"], by_name(page, "Two")["id"]
    people = [home.owner.post("/network/people", json={"name": name}).json()["people"][-1]["id"] for name in ("Kids", "Guests")]
    for number, name in ((one, "First name"), (two, "Second name")):
        home.owner.patch(f"/network/devices/{number}", json={"name": name})
    home.owner.post("/network/devices/answers", json={"ids": [one], "answer": "not_mine"})
    home.owner.post("/network/devices/answers", json={"ids": [two], "answer": "mine"})
    with home.db() as db:
        for number, person in ((one, people[0]), (two, people[1])):
            db.get(models.NetworkDevice, number).person_id = person
        db.commit()
    page = home.owner.post(f"/network/devices/{one}/join", json={"into": two}).json()
    kept = next(item for item in page["devices"] if item["id"] == two)
    assert (kept["name"], kept["answer"]) == ("Second name", "mine")
    with home.db() as db:
        assert db.get(models.NetworkDevice, two).person_id == people[1]


def test_joining_the_router_keeps_it_the_router(home):  # noqa: F811
    page = home.scan(ROUTER, thing(30, names=["Its other address"]))
    router, other = page["devices"][0]["id"], by_name(page, "Its other address")["id"]
    home.owner.post(f"/network/devices/{router}/join", json={"into": other})
    with home.db() as db:
        assert db.get(models.NetworkDevice, other).is_router


def test_joining_keeps_the_kept_ones_own_door_check(places):  # noqa: F811
    house = Home(places("a"))
    house.check("Garage camera", 23)
    house.check("Office printer", 80)
    camera, printer = house.numbers["Garage camera"], house.numbers["Office printer"]
    assert house.place.owner.post(f"/network/devices/{camera}/join", json={"into": printer}).status_code == 200
    assert [item["door"] for item in house.doors("Office printer")["found"]["open"]] == ["settings"]
    with house.place.db() as db:
        assert db.scalar(select(func.count()).select_from(models.NetworkDoorCheck)) == 1


def test_another_computer_of_yours_can_be_checked(places):  # noqa: F811
    """Only the Mac that does the checking can't look at itself."""
    house = Home(places("a"), thing(40, names=["Den Mac"]))
    other, _ = house.place.pair("Den Mac")
    owner = house.place.owner
    assert owner.patch(f"/network/devices/{house.numbers['Den Mac']}", json={"computer_id": other}).status_code == 200
    assert house.doors("Den Mac")["cannot"] is None and house.ask("Den Mac").status_code == 200


def test_what_to_look_at_first_comes_first(places):  # noqa: F811
    house = Home(places("a"))
    camera = house.numbers["Garage camera"]
    house.check("Garage camera", 23, 80, 554, 5900)
    order = lambda: [(item["door"], item["allowed"]) for item in house.doors()["found"]["open"]]  # noqa: E731
    assert order() == [("telnet", False), ("screen", False), ("settings", False), ("video", False)]
    house.place.owner.patch(f"/network/devices/{camera}/doors", json={"on_purpose": ["telnet"]})
    assert order() == [("screen", False), ("settings", False), ("video", False), ("telnet", True)]


# -----------------------------------------
# Without the data key
# -----------------------------------------

def test_without_the_data_key_nothing_is_joined_or_changed(places, monkeypatch):  # noqa: F811
    house = Home(places("a"))
    house.check("Garage camera", 23)
    camera, printer = house.numbers["Garage camera"], house.numbers["Office printer"]
    owner = house.place.owner
    with monkeypatch.context() as without:
        no_key(without)
        assert owner.post(f"/network/devices/{camera}/join", json={"into": printer}).status_code == 409
        assert owner.patch(f"/network/devices/{camera}/doors", json={"on_purpose": ["telnet"]}).status_code == 409
        assert house.ask().status_code == 409
    assert [(item["door"], item["allowed"]) for item in house.doors()["found"]["open"]] == [("telnet", False)]


def test_doors_can_only_be_on_purpose_after_a_check(places):  # noqa: F811
    house = Home(places("a"))
    camera = house.numbers["Garage camera"]
    for _ in range(2):  # never asked, then asked and not done yet
        assert house.place.owner.patch(f"/network/devices/{camera}/doors", json={"on_purpose": ["telnet"]}).status_code == 409
        house.ask()


# -----------------------------------------
# The score
# -----------------------------------------

def a_device(number, **more):
    return {"id": number, "answer": "mine", "steps": [], "checklist": (), "called": f"Device {number}", **more}


def test_fixing_a_weakness_or_a_door_is_worth_what_it_says_and_only_when_its_there():
    answers = {"guest": "yes", "updates": "yes"}
    weak = {"found": [{"id": "CVE-2026-0001"}], "settled": False}
    ajar = {"found": {"answered": True, "to_close": ["telnet"]}}
    devices = [a_device(1), a_device(2, weaknesses=weak), a_device(3, doors=ajar)]
    result = network_score.work_out(answers, devices)
    fixes = {fix["key"]: fix for fix in result["fixes"]}
    assert fixes["known"]["device"] == {"id": 2, "name": "Device 2"} and fixes["ports"]["device"] == {"id": 3, "name": "Device 3"}
    settled = [a_device(1), a_device(2, weaknesses={**weak, "settled": True}), devices[2]]
    assert network_score.work_out(answers, settled)["score"] - result["score"] == fixes["known"]["gain"] > 0
    closed = [a_device(1), devices[1], a_device(3, doors={"found": {"answered": True, "to_close": []}})]
    assert network_score.work_out(answers, closed)["score"] - result["score"] == fixes["ports"]["gain"] > 0
    # Asleep or out of the house: there's nothing you can do to it now.
    away = [a_device(1), {**devices[1], "here": False}, {**devices[2], "here": False}]
    assert network_score.work_out(answers, away)["fixes"] == []


def test_what_is_fine_isnt_counted_as_weak_and_doesnt_hide_what_isnt():
    answers = {"guest": "yes", "updates": "yes"}
    nothing = {"found": [], "settled": False}
    assert network_score._known([a_device(1, weaknesses=nothing)]).share == 1
    fine = a_device(1, weaknesses=nothing, doors={"found": {"answered": True, "to_close": []}})
    ajar = a_device(2, doors={"found": {"answered": True, "to_close": ["telnet"]}})
    fixes = {fix["key"]: fix["device"] for fix in network_score.work_out(answers, [fine, ajar])["fixes"]}
    assert fixes == {"ports": {"id": 2, "name": "Device 2"}}


def test_something_unwanted_that_left_still_has_steps_to_finish():
    """It isn't here now, but it knows the Wi-Fi password."""
    gone = a_device(1, answer="not_mine", here=False)
    result = network_score.work_out({"guest": "yes", "updates": "yes"}, [gone])
    assert [fix["key"] for fix in result["fixes"]] == ["not_mine"]


def test_a_silent_or_unchecked_device_isnt_counted_as_closed():
    silent = {"found": {"answered": False, "to_close": []}}
    for doors in (None, {"found": None}, silent):
        ports = network_score._ports([a_device(1, doors=doors)])
        assert ports.share is None


def test_old_scores_are_forgotten_and_a_week_ago_is_a_week_ago(home):  # noqa: F811
    home.agree()
    with home.db() as db:
        db.query(models.NetworkScore).delete()
        network_score.record(db, 50, 4, NOW - network_score.KEEP - A_MOMENT)
        db.flush()
        network_score.record(db, 60, 4, NOW - timedelta(days=7))
        db.flush()
        network_score.record(db, 70, 5, NOW)
        db.flush()
        assert db.scalars(select(models.NetworkScore.score).order_by(models.NetworkScore.recorded_at)).all() == [60, 70]
        assert network_score.trend(db, 70, 5, NOW) == {"change": 10, "same_checks": False}
        assert network_score.trend(db, 70, 5, NOW - A_MOMENT) is None


def test_no_trend_since_a_time_without_a_score(home):  # noqa: F811
    home.agree()
    with home.db() as db:
        db.query(models.NetworkScore).delete()
        db.add(models.NetworkScore(recorded_at=NOW - timedelta(days=8), score=None, checked=1))
        db.flush()
        assert network_score.trend(db, 70, 5, NOW) is None


# -----------------------------------------
# Public lists
# -----------------------------------------

class Answer(io.BytesIO):
    url = "https://lists.example.com/fits"

    def __enter__(self):
        return self

    def __exit__(self, *_error):
        return False


def test_a_download_that_never_ends_is_cut_off(monkeypatch):
    monkeypatch.setattr(public_lists, "MOST_BYTES", 10)
    bodies = {"fits": b"x" * 10, "too-big": b"x" * 11}
    monkeypatch.setattr(public_lists.urllib.request, "urlopen", lambda request, timeout: Answer(bodies[request.full_url.rsplit("/")[-1]]))
    assert public_lists._fetch("https://lists.example.com/fits") == bodies["fits"]
    with pytest.raises(ValueError, match="too big"):
        public_lists._fetch("https://lists.example.com/too-big")


@pytest.mark.parametrize("sent_to", ["https://elsewhere.example.com/fits", "http://lists.example.com/fits"])
def test_a_download_thats_sent_elsewhere_isnt_used(monkeypatch, sent_to):
    answer = Answer(b"x")
    answer.url = sent_to
    monkeypatch.setattr(public_lists.urllib.request, "urlopen", lambda request, timeout: answer)
    with pytest.raises(ValueError, match="elsewhere"):
        public_lists._fetch("https://lists.example.com/fits")


def test_only_whole_lines_of_the_right_list_name_a_maker():
    lines = [
        "Registry,Assignment,Organization Name,Organization Address", "MA-L,00005E", "MA-L", "",
        "MA-M,0000AA,Wrong List,Somewhere", "MA-L,0000A,Too Short,Somewhere", "MA-L,ZZZZZZ,Not Hex,Somewhere",
        "MA-L,0000AB,Private,", "MA-L,0000AC,,Somewhere", "MA-L,0000ad,Example Devices,Somewhere",
    ]
    assert makers.parse("\n".join(lines)) == {"0000AD": "Example Devices"}


@pytest.mark.parametrize("address, private", [("02:00:5e:00:00:30", True), ("00:00:5e:00:53:01", False), ("", False), (None, False)])
def test_private_addresses(address, private):
    assert makers.is_private(address) is private


@pytest.mark.parametrize("body", [[], "text", {}, {"vulnerabilities": {}}, {"vulnerabilities": None}, 7])
def test_something_else_than_the_weakness_list_is_said(body):
    with pytest.raises(ValueError, match="not the list"):
        weaknesses.parse(json.dumps(body))


# -----------------------------------------
# A server of yours
# -----------------------------------------

def test_there_is_a_real_pause_between_two_doors(monkeypatch):
    waited = []
    monkeypatch.setattr(server_doors.time, "sleep", waited.append)
    server = server_doors.ServerNetwork()
    server.pause()
    assert waited == [server_doors.PAUSE_SECONDS] and server_doors.PAUSE_SECONDS > 0


def test_one_answer_is_enough_and_silence_is_said():
    class Doors:
        def __init__(self, first):
            self.first = first

        def pause(self):
            pass

        def knock(self, _address, door):
            return self.first if door == next(iter(server_doors.DOORS)) else "silent"

    assert server_doors.look(Doors("closed"), "203.0.113.9")["answered"] is True
    assert server_doors.look(Doors("silent"), "203.0.113.9") == {"address": "203.0.113.9", "open": [], "answered": False}


def test_removing_a_phone_only_removes_the_link(home):  # noqa: F811
    phone = home.owner.post("/mobile-devices", json={"name": "Kim's phone", "kind": "iphone"}).json()["id"]
    number = by_name(home.scan(ROUTER, thing(30, names=["Kims-iPhone"])), "Kims-iPhone")["id"]
    linked = home.owner.patch(f"/network/devices/{number}", json={"phone_id": phone}).json()
    assert next(item for item in linked["devices"] if item["id"] == number)["phone"]["id"] == phone
    assert home.owner.delete(f"/mobile-devices/{phone}").status_code == 204
    left = next(item for item in home.page()["devices"] if item["id"] == number)
    assert left["phone"] is None and left["answer"] == "mine"
