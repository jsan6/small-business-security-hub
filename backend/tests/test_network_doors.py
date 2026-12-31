"""Which doors are open: only on a device of yours, only after a yes for that device, and kept encrypted.

Nothing here connects to anything: the Mac's side is tested in agent/tests/test_network_doors.py.
"""

import re
import sys
from datetime import timedelta

import pytest
from sqlalchemy import select, text

from app import models, network, network_api, network_doors, network_score, reminders
from tests.conftest import BACKEND_DIR
from tests.test_network import ROUTER, THIS_MAC, places, thing  # noqa: F401

YES = {"check_this_device": True}
CAMERA = thing(30, names=["Garage camera"], services=["_axis-video._tcp"])
PRINTER = thing(31, names=["Office printer"], services=["_ipp._tcp"])
CAMERA_HW = CAMERA["hardware"]


class Home:
    """A place with a scanned network, everything on it "mine", and a Mac that can check doors."""

    def __init__(self, place, *found, version="0.5.0"):
        self.place, self.version = place, version
        page = place.scan(ROUTER, THIS_MAC, CAMERA, PRINTER, *found)
        self.numbers = {item["called"]: item["id"] for item in page["devices"]}
        place.owner.post("/network/devices/answers", json={"ids": list(self.numbers.values()), "answer": "mine"})
        self.check_in()

    def check_in(self, state="home", token=None):
        answer = self.place.mac("/network/check-in", {"checker_version": self.version, "state": state}, token)
        assert answer.status_code == 200, answer.text
        return answer.json()

    def ask(self, name="Garage camera", body=YES, by=None):
        return (by or self.place.owner).post(f"/network/devices/{self.numbers[name]}/doors", json=body)

    def send(self, number, *opened, answered=True, token=None):
        return self.place.mac(f"/network/doors/{number}", {"stage": "done", "open": list(opened), "answered": answered}, token)

    def problem(self, number, word):
        return self.place.mac(f"/network/doors/{number}", {"stage": "problem", "problem": word})

    def check(self, name="Garage camera", *opened, answered=True):
        """Ask, pick up and finish one check, as if the last one was long ago."""
        self.later(hours=2)
        assert self.ask(name).status_code == 200
        assert self.send(self.check_in()["doors"]["id"], *opened, answered=answered).status_code == 204
        return self.doors(name)

    def device(self, name="Garage camera"):
        return next(item for item in self.place.page()["devices"] if item["id"] == self.numbers[name])

    def doors(self, name="Garage camera"):
        return self.device(name)["doors"]

    def later(self, **ago):
        with self.place.db() as db:
            for row in db.scalars(select(models.NetworkDoorCheck)):
                for field in ("asked_at", "started_at", "results_at"):
                    if getattr(row, field):
                        setattr(row, field, getattr(row, field) - timedelta(**ago))
            db.commit()


@pytest.fixture
def home(places):  # noqa: F811
    return Home(places("a"))


# -----------------------------------------
# From a yes to results
# -----------------------------------------

def test_one_device_from_the_yes_to_the_results(home):
    assert home.doors() == {"cannot": None, "state": None, "problem": None, "again_in": 0, "found": None}
    assert "doors" not in home.check_in()
    page = home.ask().json()
    assert next(item for item in page["devices"] if item["id"] == home.numbers["Garage camera"])["doors"]["state"] == "waiting"
    asked = home.check_in()
    assert asked["scan"] is None
    # Which device, and nothing about which doors or how.
    assert asked["doors"] == {"id": asked["doors"]["id"], "hardware": CAMERA_HW, "last_address": "192.168.7.30"}
    assert home.doors()["state"] == "running" and "doors" not in home.check_in()
    assert home.send(asked["doors"]["id"], 554, 23, 80, 8080).status_code == 204
    doors = home.doors()
    assert doors["state"] == "done" and doors["found"]["answered"]
    assert [(item["door"], item["numbers"], item["level"]) for item in doors["found"]["open"]] == [
        ("telnet", [23], "risky"), ("settings", [80, 8080], "look"), ("video", [554], "expected")]
    assert doors["found"]["to_close"] == ["telnet"]


@pytest.mark.parametrize("body", [{}, {"check_this_device": False}, {**YES, "open": [22]}, {**YES, "address": "192.168.7.31"}])
def test_without_a_yes_for_this_device_nothing_is_asked(home, body):
    assert home.ask(body=body).status_code == 422
    assert "doors" not in home.check_in() and home.doors()["state"] is None


def test_the_yes_is_in_the_audit_log_without_a_name(home):
    home.ask()
    with home.place.db() as db:
        event = db.scalars(select(models.AuditEvent).where(models.AuditEvent.action == "network.doors")).one()
        assert event.entity_id == str(home.numbers["Garage camera"]) and event.occurred_at and event.actor_user_id
        assert "Garage" not in f"{event.summary}{event.changes}" and CAMERA_HW not in f"{event.summary}{event.changes}"


@pytest.mark.parametrize("answer", ["not_mine", "not_sure", None])
def test_only_a_device_that_is_yours(home, answer):
    camera = home.numbers["Garage camera"]
    home.place.owner.post("/network/devices/answers", json={"ids": [camera], "answer": answer})
    refused = home.ask()
    assert refused.status_code == 409 and "yours" in refused.json()["detail"]
    assert home.doors() is None and "doors" not in home.check_in()


def test_not_yours_any_more_before_the_mac_picked_it_up(home):
    home.ask()
    home.place.owner.post("/network/devices/answers", json={"ids": [home.numbers["Garage camera"]], "answer": "not_mine"})
    assert "doors" not in home.check_in()
    with home.place.db() as db:
        assert db.scalar(select(models.NetworkDoorCheck)).started_at is None


def test_what_cant_be_checked_says_why(places):  # noqa: F811
    behind = {"address": "192.168.7.41", "names": ["Porch speaker"], "services": [], "details": {}}
    extender = thing(40, names=["HomeWiFi extender"], behind=[behind])
    home = Home(places("a"), extender)
    for name, why in (("Study Mac", "this_mac"), ("HomeWiFi extender", "extender"), ("Porch speaker", "behind")):
        assert home.doors(name)["cannot"] == why
        refused = home.ask(name)
        assert (refused.status_code, refused.json()["detail"]) == (409, network_api.CANNOT_CHECK[why])
    assert "doors" not in home.check_in()
    assert home.doors("HomeWiFi router")["cannot"] is None  # the router can: it's where most of this matters


# -----------------------------------------
# Not too often, and one at a time
# -----------------------------------------

def test_once_an_hour_for_each_device(home):
    home.check("Garage camera", 80)
    refused = home.ask()
    assert refused.status_code == 429 and 3500 < int(refused.headers["Retry-After"]) <= 3600
    assert 3500 < home.doors()["again_in"] <= 3600
    home.later(minutes=59)
    assert home.ask().status_code == 429
    assert home.ask("Office printer").status_code == 200  # each device has its own hour
    home.send(home.check_in()["doors"]["id"], 80)
    home.later(minutes=2)
    assert home.ask().status_code == 200


def test_one_device_at_a_time(home):
    home.ask()
    for _ in range(2):  # waiting, then running
        refused = home.ask("Office printer")
        assert refused.status_code == 409 and "one device at a time" in refused.json()["detail"]
        home.check_in()


def test_a_scan_goes_first(home):
    home.place.later(minutes=10)
    home.check_in()
    home.ask()
    home.place.owner.post("/network/scans", json={})
    first = home.check_in()
    assert first["scan"] and "doors" not in first
    assert home.check_in()["doors"]["hardware"] == CAMERA_HW


@pytest.mark.parametrize("word,again", [("not_home", True), ("gone", True), ("doors_too_soon", True), ("moved", False), ("no_permission", False), ("failed", False)])
def test_when_the_mac_couldnt_check(home, word, again):
    """If the device was never touched, trying again needn't wait."""
    home.ask()
    assert home.problem(home.check_in()["doors"]["id"], word).status_code == 204
    doors = home.doors()
    assert (doors["state"], doors["problem"], doors["found"]) == ("problem", word, None)
    assert home.ask().status_code == (200 if again else 429)


def test_the_last_results_stay_when_the_next_check_doesnt_work(home):
    home.check("Garage camera", 23)
    home.later(hours=2)
    home.ask()
    assert home.doors()["found"]["to_close"] == ["telnet"]
    home.problem(home.check_in()["doors"]["id"], "gone")
    assert home.doors()["found"]["to_close"] == ["telnet"]


def test_a_mac_that_never_answers(home):
    home.ask()
    home.later(minutes=11)
    assert home.doors()["problem"] == "no_answer" and "doors" not in home.check_in()
    assert home.ask().status_code == 200
    number = home.check_in()["doors"]["id"]
    home.later(minutes=6)
    assert home.send(number, 23).status_code == 409  # too late to count
    assert home.doors()["problem"] == "no_answer" and home.doors()["found"] is None
    assert home.ask().status_code == 429  # it may have been checked


def test_an_older_checker_is_never_asked(places):  # noqa: F811
    home = Home(places("a"), version="0.4.0")
    refused = home.ask()
    assert refused.status_code == 409 and "needs an update" in refused.json()["detail"]
    assert home.doors()["cannot"] == "old_checker"
    home.version = "0.5.0"
    home.check_in()
    assert home.doors()["cannot"] is None and home.ask().status_code == 200


# -----------------------------------------
# Who may ask, and who may answer
# -----------------------------------------

def test_members_and_other_workspaces(places):  # noqa: F811
    home, other = Home(places("a")), Home(places("b"))
    member = home.place.member()
    assert home.ask(by=member).status_code == 403
    url = f"/network/devices/{home.numbers['Garage camera']}/doors"
    assert member.patch(url, json={"on_purpose": []}).status_code == 403
    assert other.place.owner.post(url, json=YES).status_code == 404
    assert other.place.owner.patch(url, json={"on_purpose": []}).status_code == 404
    home.ask()
    assert "doors" not in other.check_in()
    number = home.check_in()["doors"]["id"]
    assert home.send(number, 23, token=other.place.token).status_code == 409
    assert home.doors()["state"] == "running" and all(not item["doors"]["found"] for item in other.place.page()["devices"])


def test_only_the_mac_that_scans_is_asked_and_heard(home):
    number, token = home.place.pair("Kitchen Mac")
    home.ask()
    assert "doors" not in home.check_in(token=token)
    check = home.check_in()["doors"]["id"]
    assert home.send(check, 23, token=token).status_code == 409
    assert home.send(check, 80).status_code == 204
    assert home.send(check, 23).status_code == 409  # only once
    assert home.doors()["found"]["to_close"] == []


def test_nothing_after_turning_the_network_off(home):
    home.ask()
    number = home.check_in()["doors"]["id"]
    assert home.place.owner.delete("/network").status_code == 204
    assert home.send(number, 23).status_code == 409
    with home.place.db() as db:
        assert db.scalars(select(models.NetworkDoorCheck)).all() == []
    assert home.ask().status_code == 409


def test_without_a_mac_that_scans(home):
    with home.place.db() as db:
        db.delete(db.scalar(select(models.NetworkMac)))
        db.commit()
    assert home.doors()["cannot"] == "no_mac" and home.ask().status_code == 409


@pytest.mark.parametrize("body", [
    {"stage": "done", "open": [9100], "answered": True},          # a door that isn't on the list
    {"stage": "done", "open": [23, 23], "answered": True},
    {"stage": "done", "open": [23], "answered": False},
    {"stage": "done", "open": [23]},
    {"stage": "problem", "problem": "no_answer"},                 # ours to say, not the Mac's
    {"stage": "problem", "problem": "gone", "answered": True},
    {"stage": "done", "answered": True, "problem": "gone"},
    {"stage": "done", "open": [], "answered": True, "banner": "hello"},
])
def test_results_that_dont_fit_are_refused(home, body):
    home.ask()
    number = home.check_in()["doors"]["id"]
    assert home.place.mac(f"/network/doors/{number}", body).status_code == 422
    assert home.doors()["state"] == "running"


# -----------------------------------------
# Kept encrypted, and gone with the device
# -----------------------------------------

def test_results_are_stored_encrypted(home):
    home.check("Garage camera", 23)
    with home.place.db() as db:
        stored = str(db.execute(text("SELECT results FROM network_door_checks")).scalar_one())
    assert "shd1." in stored and "open" not in stored and "23" not in stored.split("shd1.")[0]
    assert home.doors()["found"]["to_close"] == ["telnet"]


def test_results_go_with_the_device(home):
    home.check("Garage camera", 23)
    with home.place.db() as db:
        network.forget_old(db, models.utc_now() + timedelta(days=91))
        db.commit()
        assert db.scalars(select(models.NetworkDoorCheck)).all() == []


def test_joining_two_keeps_one_check(home):
    home.check("Garage camera", 23)
    camera, printer = home.numbers["Garage camera"], home.numbers["Office printer"]
    home.place.owner.post(f"/network/devices/{camera}/join", json={"into": printer})
    assert home.doors("Office printer")["found"]["to_close"] == ["telnet"]
    assert home.ask("Office printer").status_code == 429  # the hour comes along too


def test_joining_two_that_were_both_checked(home):
    home.check("Garage camera", 23)
    home.check("Office printer", 21)
    camera, printer = home.numbers["Garage camera"], home.numbers["Office printer"]
    assert home.place.owner.post(f"/network/devices/{camera}/join", json={"into": printer}).status_code == 200
    assert home.doors("Office printer")["found"]["to_close"] == ["ftp"]


# -----------------------------------------
# What counts
# -----------------------------------------

def test_silence_isnt_all_closed(home):
    found = home.check("Garage camera", answered=False)["found"]
    assert found["answered"] is False and found["open"] == []
    assert ports(home)["points"] is None


@pytest.mark.parametrize("door,kind,level", [
    ("video", "camera", "expected"), ("video", "printer", "risky"), ("files", "storage", "expected"), ("files", "computer", "risky"),
    ("telnet", "camera", "risky"), ("telnet", "router", "risky"), ("settings", "camera", "look"), ("ssh", "computer", "look"),
    ("upnp", "tv", "look"), ("screen", "computer", "risky"), ("database", "storage", "risky"), ("ftp", "storage", "risky"),
])
def test_whats_risky_depends_on_the_device(door, kind, level):
    assert network_doors.level(door, kind) == level


def test_changing_the_type_changes_what_is_expected(home):
    assert home.check("Garage camera", 554)["found"]["to_close"] == []
    home.place.owner.patch(f"/network/devices/{home.numbers['Garage camera']}", json={"kind": "plug"})
    assert home.doors()["found"]["to_close"] == ["video"]


def test_open_on_purpose(home):
    url = f"/network/devices/{home.numbers['Garage camera']}/doors"
    assert home.place.owner.patch(url, json={"on_purpose": ["telnet"]}).status_code == 409  # nothing checked yet
    home.check("Garage camera", 23, 5900)
    assert home.place.owner.patch(url, json={"on_purpose": ["screen"]}).status_code == 200
    found = home.doors()["found"]
    assert found["to_close"] == ["telnet"] and [item["door"] for item in found["open"] if item["allowed"]] == ["screen"]
    assert home.check("Garage camera", 23, 5900, 21)["found"]["to_close"] == ["ftp", "telnet"]  # remembered at the next check
    assert home.place.owner.patch(url, json={"on_purpose": []}).status_code == 200
    assert "screen" in home.doors()["found"]["to_close"]
    assert home.place.owner.patch(url, json={"on_purpose": ["everything"]}).status_code == 422


def ports(home):
    score = home.place.page()["score"]
    part = next(part for part in score["parts"] if part["key"] == "checks")
    return {**part["checks"][0], "part": part["points"], "score": score}


def test_not_checked_yet_never_changes_the_score(home):
    home.place.owner.patch("/network", json={"answers": {"admin_password": "yes", "updates": "yes", "wifi_security": "no"}})
    before = ports(home)
    assert before["points"] is None and before["part"] is None
    home.ask()
    home.problem(home.check_in()["doors"]["id"], "gone")
    home.check("Office printer", answered=False)
    after = ports(home)["score"]
    assert (after["score"], after["checked"]) == (before["score"]["score"], before["score"]["checked"])


def test_checked_devices_count_and_the_fix_leads_to_the_open_one(home):
    home.place.owner.patch("/network", json={"answers": {"admin_password": "yes", "updates": "yes", "wifi_security": "yes"}})
    home.check("Office printer", 80)
    assert (ports(home)["points"], ports(home)["done"], ports(home)["of"]) == (30, 1, 1)
    good = ports(home)["score"]["score"]
    home.check("Garage camera", 23)
    now = ports(home)
    assert (now["points"], now["done"], now["of"]) == (15, 1, 2) and now["score"]["score"] < good
    fix = next(fix for fix in now["score"]["fixes"] if fix["key"] == "ports")
    assert fix["device"]["name"] == "Garage camera" and fix["gain"] > 0
    assert now["score"]["score"] + fix["gain"] == good
    home.place.owner.patch(f"/network/devices/{home.numbers['Garage camera']}/doors", json={"on_purpose": ["telnet"]})
    assert ports(home)["points"] == 30


def test_the_score_is_kept_as_soon_as_the_results_are_in(home):
    home.place.owner.patch("/network", json={"answers": {"admin_password": "yes", "updates": "yes", "wifi_security": "yes"}})
    home.place.page()
    home.ask()
    number = home.check_in()["doors"]["id"]
    with home.place.db() as db:
        before = network_score.latest(db).score
    home.send(number, 23)
    with home.place.db() as db:
        assert network_score.latest(db).score < before


# -----------------------------------------
# The bell
# -----------------------------------------

def bell(home, by=None):
    items = (by or home.place.owner).get("/reminders").json()["items"]
    return [item for item in items if item["kind"] == "network_door"]


def test_the_bell_says_it_once_for_each_door_on_each_device(home):
    assert bell(home) == []
    home.check("Garage camera", 23, 2323, 80, 554)
    (item,) = bell(home)
    assert item["title"] == "Garage camera has a door open: remote sign-in without encryption (Telnet)" and item["page"] == "Network"
    assert bell(home, by=home.place.member()) == []  # members don't see the network
    home.place.owner.post("/reminders/dismiss", json={"key": item["key"]})
    home.check("Garage camera", 23)
    assert bell(home) == []  # the same one again says nothing new
    home.check("Garage camera", 23, 21)
    assert [item["key"].split(":")[-1] for item in bell(home)] == ["ftp"]


def test_the_bell_stops_when_its_closed_allowed_or_not_yours(home):
    camera = home.numbers["Garage camera"]
    home.check("Garage camera", 23)
    home.place.owner.patch(f"/network/devices/{camera}/doors", json={"on_purpose": ["telnet"]})
    assert bell(home) == []
    home.place.owner.patch(f"/network/devices/{camera}/doors", json={"on_purpose": []})
    assert len(bell(home)) == 1
    home.place.owner.post("/network/devices/answers", json={"ids": [camera], "answer": "not_mine"})
    assert bell(home) == []
    home.place.owner.post("/network/devices/answers", json={"ids": [camera], "answer": "mine"})
    home.check("Garage camera", 80)
    assert bell(home) == []


# -----------------------------------------
# The same lists in three programs
# -----------------------------------------

def test_the_checker_the_server_and_the_page_know_the_same_doors():
    import typing

    sys.path.insert(0, str(BACKEND_DIR.parent / "agent"))
    try:
        from checker import network_doors as on_the_mac, network_run
    finally:
        sys.path.pop(0)
    assert set(on_the_mac.DOORS) == set(network_doors.DOORS)
    assert set(network_run._SAYABLE_ABOUT_DOORS) == set(typing.get_args(network_api.DoorProblem))
    kinds = set(network_doors.DOORS.values())
    assert network_doors.NOT_COUNTED < kinds and set(reminders._DOORS) == kinds - network_doors.NOT_COUNTED
    words = (BACKEND_DIR.parent / "frontend" / "src" / "data" / "networkDoors.ts").read_text(encoding="utf-8")
    assert set(re.findall(r"^  (\w+): \{$", words, re.M)) == kinds
