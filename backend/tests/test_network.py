"""The Network page's server side: agreeing, scans, matching, and keeping it private.

Every address, name and maker here is made up. Two workspaces, each with its
own Mac, on a database of their own.
"""

import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update
from sqlalchemy.orm import sessionmaker

from app import auth, checker_download, devices, key_change, makers, models, network, network_api, network_doors, sealing, tenancy
from app.database import get_db
from app.main import app
from app.security import login_limiter
from tests.conftest import CSRF_HEADERS
from tests.databases import new_database
from tests.test_devices import REPORT

PASSWORD = "a long and unusual passphrase"
ROUTER_HW = "00:00:5e:00:53:01"
MAC_HW = "00:00:5e:00:53:20"


class Place:
    """One workspace: its owner, a member, and a Mac with its token."""

    def __init__(self, session, letter: str):
        self.Session = session
        self.owner = TestClient(app, headers=CSRF_HEADERS)
        assert self.owner.post("/auth/signup", json={
            "name": f"Owner {letter}", "email": f"owner.{letter}@example.com", "password": PASSWORD,
        }).status_code == 201
        self.device_id, self.token = self.pair("Study Mac")
        with session() as db, tenancy.unscoped(db):
            self.workspace = db.scalar(select(models.Device.workspace_id).where(models.Device.id == self.device_id))

    def pair(self, model, platform="macos"):
        code = self.owner.post("/devices/pairing-codes").json()["code"]
        report = {**REPORT, "platform": platform, "device": {**REPORT["device"], "model": model}}
        paired = TestClient(app, headers=CSRF_HEADERS).post("/devices/pair", json={"code": code, "report": report}).json()
        return paired["device_id"], paired["token"]

    def member(self, role="member", email="m@example.com"):
        self.owner.post("/users", json={"name": role[0].upper(), "email": email, "temporary_password": "temporary pass 123", "role": role})
        client = TestClient(app, headers=CSRF_HEADERS)
        assert client.post("/auth/login", json={"email": email, "password": "temporary pass 123"}).status_code == 200
        client.post("/auth/change-password", json={"current_password": "temporary pass 123", "new_password": PASSWORD})
        return client

    def viewer(self):
        return self.member("viewer", "v@example.com")

    def db(self):
        db = self.Session()
        tenancy.use_workspace(db, self.workspace)
        return db

    # The Mac
    def mac(self, path, body, token=None):
        return TestClient(app, headers={**CSRF_HEADERS, "Authorization": f"Bearer {token or self.token}"}).post(path, json=body)

    def check_in(self, state="home", token=None):
        answer = self.mac("/network/check-in", {"checker_version": "0.4.0", "state": state}, token)
        assert answer.status_code == 200, answer.text
        return answer.json()

    def send(self, scan_id, stage="done", found=(), **more):
        return self.mac(f"/network/scans/{scan_id}", {"stage": stage, "devices": list(found), **more})

    # The owner
    def agree(self):
        answer = self.owner.post("/network/agree", json={"this_is_mine": True, "device_id": self.device_id})
        assert answer.status_code == 200, answer.text
        return answer.json()

    def page(self):
        return self.owner.get("/network").json()

    def scan(self, *found):
        """Ask, pick up and finish a scan, as if the last one was long ago."""
        self.later(minutes=6)
        if self.page()["agreed_at"] is None:
            self.agree()
        else:
            assert self.owner.post("/network/scans", json={}).status_code == 200
        scan = self.check_in()["scan"]
        assert self.send(scan["id"], "found", found).status_code == 204
        assert self.send(scan["id"], "done", found).status_code == 204
        return self.page()

    def later(self, **ago):
        """Move everything that has happened into the past."""
        ago = timedelta(**ago)
        with self.db() as db:
            for model, names in (
                (models.NetworkHome, ("agreed_at", "asked_at", "first_scan_at")), (models.NetworkMac, ("checked_in_at",)),
                (models.NetworkScan, ("asked_at", "started_at", "finished_at")),
                (models.NetworkDevice, ("first_seen_at", "last_seen_at")),
            ):
                for row in db.scalars(select(model)):
                    for name in names:
                        if getattr(row, name) is not None:
                            setattr(row, name, getattr(row, name) - ago)
            db.commit()


def thing(number, *, hardware=None, names=(), services=(), details=None, **more):
    return {
        "hardware": hardware or f"00:00:5e:00:54:{number:02x}", "addresses": [f"192.168.7.{number}"], "ipv6": False,
        "router": False, "this_mac": False, "names": list(names), "services": list(services), "details": details or {},
        "behind": [], **more,
    }


ROUTER = thing(1, hardware=ROUTER_HW, router=True, names=["HomeWiFi router"])
THIS_MAC = thing(20, hardware=MAC_HW, this_mac=True, names=["Study Mac"])


@pytest.fixture
def places(monkeypatch, tmp_path):
    engine = new_database()
    session = sessionmaker(bind=engine, autoflush=False)

    def own_db():
        with session() as db:
            yield db

    monkeypatch.setenv("SECURITY_HUB_HOSTED", "1")
    monkeypatch.setenv("SIGNUP_MODE", "open")
    monkeypatch.setenv("SECURITY_HUB_LISTS_DIR", str(tmp_path))
    makers.forget()
    monkeypatch.setitem(app.dependency_overrides, get_db, own_db)
    for limiter in (login_limiter, auth.signup_limiter, devices.pairing_limiter):
        limiter.reset()
    yield lambda letter: Place(session, letter)
    for limiter in (login_limiter, auth.signup_limiter, devices.pairing_limiter):
        limiter.reset()
    makers.forget()
    engine.dispose()


@pytest.fixture
def home(places):
    return places("a")


def by_name(page, name):
    return next(item for item in page["devices"] if item["name"] == name)


# -----------------------------------------
# Nothing without agreeing
# -----------------------------------------

def test_nothing_is_scanned_until_an_owner_agrees(home):
    assert home.check_in() == {"scan": None}
    assert home.check_in("no_home_yet") == {"scan": None}
    page = home.page()
    assert page["agreed_at"] is None and page["devices"] == [] and page["macs"][0]["listening"] is True
    assert home.owner.post("/network/scans", json={}).status_code == 409
    assert home.owner.patch("/network", json={"answers": {"guest": "yes"}}).status_code == 409
    assert home.owner.post("/network/devices/answers", json={"ids": [1], "answer": "mine"}).status_code == 409


def test_without_a_yes_on_record_nothing_else_counts(home):
    """Even if everything else is in place."""
    home.agree()
    home.later(minutes=6)
    with home.db() as db:
        db.execute(update(models.NetworkHome).values(agreed_at=None))
        db.commit()
    assert home.check_in() == {"scan": None} and home.page()["devices"] == []
    assert home.owner.post("/network/scans", json={}).status_code == 409


@pytest.mark.parametrize("body", [
    {}, {"device_id": 1}, {"this_is_mine": False, "device_id": 1}, {"this_is_mine": "yes", "device_id": 1}, {"this_is_mine": True},
])
def test_the_box_has_to_be_ticked(home, body):
    assert home.owner.post("/network/agree", json=body).status_code == 422
    assert home.page()["agreed_at"] is None


def test_agreeing_is_in_the_audit_log_and_starts_the_first_scan(home):
    page = home.agree()
    assert page["scan"]["state"] == "waiting" and page["scan"]["this_is_home"] is True
    entry = next(item for item in home.owner.get("/audit").json()["items"] if item["action"] == "network.agree")
    assert entry["actor_email"] == "owner.a@example.com" and "agreed to scan it" in entry["summary"] and entry["occurred_at"]
    scan = home.check_in("no_home_yet")["scan"]
    assert scan == {"id": page["scan"]["id"], "this_is_home": True}
    assert home.check_in() == {"scan": None}  # given out once


def test_only_owners(home):
    member = home.member()
    for method, path, body in (
        ("GET", "/network", None), ("POST", "/network/agree", {"this_is_mine": True, "device_id": home.device_id}),
        ("POST", "/network/scans", {}), ("PATCH", "/network", {}), ("DELETE", "/network", None),
        ("POST", "/network/devices/answers", {"ids": [1], "answer": "mine"}), ("PATCH", "/network/devices/1", {}),
        ("POST", "/network/devices/1/join", {"into": 2}), ("POST", "/network/devices/assets", {"ids": [1]}),
    ):
        assert member.request(method, path, json=body).status_code == 403, path
        assert TestClient(app, headers=CSRF_HEADERS).request(method, path, json=body).status_code == 401, path


# -----------------------------------------
# Scan now
# -----------------------------------------

def test_every_route_is_for_owners_or_a_paired_mac():
    """Also the ones that don't exist yet."""
    def needs(dependant):
        yield dependant.call
        for item in dependant.dependencies:
            yield from needs(item)

    for_a_mac = {"/network/check-in", "/network/scans/{scan_id}", "/network/doors/{check_id}"}
    routes = {(next(iter(route.methods)), route.path): set(needs(route.dependant)) for route in network_api.router.routes}
    assert len(routes) >= 11 and for_a_mac <= {path for _, path in routes}
    for (method, path), calls in routes.items():
        wanted = devices.device_from_token if path in for_a_mac else auth.require_owner
        assert wanted in calls, f"{method} {path}"


def test_a_macs_routes_need_its_token(home):
    scan = home.agree()["scan"]["id"]
    for token in ("shd_wrong", "", "x"):
        for path, body in (("/network/check-in", {"checker_version": "0.4.0", "state": "home"}),
                           (f"/network/scans/{scan}", {"stage": "done", "devices": []}),
                           ("/network/doors/1", {"stage": "done", "answered": True})):
            assert home.mac(path, body, token or "none").status_code == 401
    # Being signed in isn't the same as being the Mac.
    assert home.owner.post("/network/check-in", json={"checker_version": "0.4.0", "state": "home"}).status_code == 401
    assert home.page()["scan"]["state"] == "waiting"


def test_at_most_one_scan_every_five_minutes(home):
    home.agree()
    again = home.owner.post("/network/scans", json={})
    assert again.status_code == 429 and 290 <= int(again.headers["Retry-After"]) <= 300
    assert home.owner.post("/network/agree", json={"this_is_mine": True, "device_id": home.device_id}).status_code == 429
    home.later(seconds=290)
    assert home.owner.post("/network/scans", json={}).status_code == 429
    assert 1 <= home.page()["ask_again_in"] <= 10
    home.later(seconds=11)
    assert home.owner.post("/network/scans", json={}).status_code == 200


def test_turning_it_off_and_on_does_not_get_around_the_five_minutes(home):
    home.agree()
    assert home.owner.delete("/network").status_code == 204
    assert home.owner.post("/network/agree", json={"this_is_mine": True, "device_id": home.device_id}).status_code == 429


def test_two_clicks_at_the_same_moment_count_once(home):
    home.agree()
    home.later(minutes=6)
    with home.db() as one, home.db() as two:
        first, second = network.home(one), network.home(two)
        now = models.utc_now()
        assert network.ask(one, first, None, now, False) is not None
        one.commit()
        assert network.ask(two, second, None, now, False) is None


@pytest.mark.parametrize("problem, free", [
    ("not_home", True), ("vpn", True), ("offline", True), ("router_unknown", True), ("too_soon", True),
    ("no_permission", False), ("moved", False),
])
def test_a_scan_that_never_started_can_be_tried_again_at_once(home, problem, free):
    home.agree()
    scan = home.check_in()["scan"]["id"]
    assert home.send(scan, "problem", problem=problem).status_code == 204
    page = home.page()
    assert (page["scan"]["state"], page["scan"]["problem"]) == ("problem", problem)
    assert (page["ask_again_in"] == 0) is free
    assert home.owner.post("/network/scans", json={"this_is_home": True}).status_code == (200 if free else 429)


def test_a_request_nobody_picks_up_runs_out(home):
    """So "this is my home network" can't be used an hour later in a café."""
    home.agree()
    home.later(minutes=11)
    assert home.check_in() == {"scan": None}
    page = home.page()
    assert (page["scan"]["state"], page["scan"]["problem"]) == ("problem", "no_answer")


def test_a_scan_that_never_ends_runs_out(home):
    home.agree()
    scan = home.check_in()["scan"]["id"]
    home.later(minutes=6)
    assert home.page()["scan"]["problem"] == "no_answer"
    assert home.send(scan, "done", [ROUTER]).status_code == 409 and home.page()["devices"] == []


def test_macos_asking_for_permission_shows_on_the_page(home):
    home.agree()
    scan = home.check_in()["scan"]["id"]
    assert home.send(scan, "asking").status_code == 204
    assert (home.page()["scan"]["state"], home.page()["scan"]["problem"]) == ("running", "asking")
    home.send(scan, "found", [ROUTER])
    assert home.page()["scan"]["problem"] is None


def test_only_the_chosen_mac_is_asked(home):
    other, other_token = home.pair("Kitchen Mac")
    home.agree()
    assert home.check_in(token=other_token) == {"scan": None}
    scan = home.check_in()["scan"]["id"]
    assert home.mac(f"/network/scans/{scan}", {"stage": "done", "devices": [ROUTER]}, other_token).status_code == 409
    assert home.page()["devices"] == []
    # Nor for the scans that happen by themselves.
    assert home.send(scan, "done", [ROUTER]).status_code == 204
    home.later(hours=7)
    assert home.check_in(token=other_token) == {"scan": None} and home.page()["scan"]["id"] == scan
    assert home.owner.patch("/network", json={"device_id": other}).json()["device_id"] == other
    assert home.check_in() == {"scan": None} and home.check_in(token=other_token)["scan"]


def test_a_windows_pc_cannot_be_chosen(home):
    # The checker for Windows can't scan yet; the page says so.
    with home.db() as db:
        db.execute(update(models.Device).values(platform="windows"))
        db.commit()
    assert home.owner.post("/network/agree", json={"this_is_mine": True, "device_id": home.device_id}).status_code == 404
    page = home.page()
    assert page["macs"] == [] and page["windows_computers"] == 1


def test_scans_by_themselves(home):
    home.scan(ROUTER, THIS_MAC)
    assert home.check_in() == {"scan": None}
    home.later(hours=6)
    assert home.check_in("not_home") == {"scan": None}   # only at home
    scan = home.check_in()["scan"]
    assert scan["this_is_home"] is False
    assert home.page()["scan"]["by_itself"] is True


def test_more_often_on_the_first_day_if_something_is_missing(home):
    home.scan(ROUTER, THIS_MAC)
    assert home.page()["looking_again"] is False
    # As many as you said: nothing to look for.
    assert home.owner.patch("/network", json={"answers": {"count": 2}}).json()["looking_again"] is False
    page = home.owner.patch("/network", json={"answers": {"count": 9}}).json()
    assert page["looking_again"] is True
    home.later(hours=2)
    assert home.check_in()["scan"] is not None
    home.later(days=2)
    home.check_in()
    home.later(hours=2, minutes=10)
    assert home.check_in() == {"scan": None}
    assert home.page()["looking_again"] is False


def test_no_scan_by_itself_before_the_first_one_worked(home):
    home.agree()
    home.send(home.check_in()["scan"]["id"], "problem", problem="no_permission")
    home.later(days=1)
    assert home.check_in() == {"scan": None}


# -----------------------------------------
# What may be sent
# -----------------------------------------

@pytest.mark.parametrize("change", [
    {"wifi_name": "HomeWiFi"}, {"hardware": "not-an-address"}, {"hardware": "00:00:5E:00:54:07"}, {"addresses": []},
    {"addresses": ["8.8.4.4"]}, {"addresses": ["127.0.0.1"]}, {"addresses": ["169.254.1.1"]}, {"addresses": ["::1"]},
    {"names": ["x" * 81]}, {"names": ["a\nb"]}, {"names": ["n"] * 6}, {"names": [""]},
    {"services": ["anything"]}, {"details": {"serial": "1"}}, {"details": {"model": "x" * 81}},
    {"behind": [{"address": "8.8.4.4", "names": [], "services": [], "details": {}}]},
    {"behind": [{"address": "192.168.7.9", "names": [], "services": [], "details": {}, "extra": 1}]},
])
def test_anything_unexpected_is_refused(home, change):
    home.agree()
    scan = home.check_in()["scan"]["id"]
    assert home.send(scan, "done", [{**thing(7), **change}]).status_code == 422
    assert home.page()["devices"] == [] and home.page()["scan"]["state"] == "running"


@pytest.mark.parametrize("body", [
    {"stage": "problem"}, {"stage": "done", "problem": "vpn"}, {"stage": "problem", "problem": "somewhere"},
    {"stage": "asking", "devices": [ROUTER]}, {"stage": "done", "devices": [ROUTER, ROUTER]},
    {"stage": "done", "devices": [ROUTER, thing(2, router=True)]}, {"stage": "done", "devices": [thing(n % 200 + 2) for n in range(255)]},
])
def test_results_that_make_no_sense_are_refused(home, body):
    home.agree()
    assert home.mac(f"/network/scans/{home.check_in()['scan']['id']}", body).status_code == 422


def test_never_more_than_a_home_network_can_hold(home):
    def extender(number, hidden):
        return thing(number, behind=[
            {"address": f"192.168.7.{n % 254 + 1}", "names": [], "services": [], "details": {}} for n in range(hidden)])

    home.agree()
    scan = home.check_in()["scan"]["id"]
    assert home.send(scan, "found", [extender(3, 254), extender(4, 253)]).status_code == 422
    assert home.page()["devices"] == []
    assert home.send(scan, "found", [extender(3, 254), *(thing(n) for n in range(4, 255))]).status_code == 204


# -----------------------------------------
# Private
# -----------------------------------------

def test_names_and_addresses_are_encrypted_in_the_database(home):
    page = home.scan(ROUTER, thing(30, names=["SECRET-NAME"], details={"model": "SECRET-MODEL"}, services=["_ipp._tcp"]))
    home.owner.patch(f"/network/devices/{by_name(page, 'SECRET-NAME')['id']}", json={"name": "SECRET-MINE"})
    shown = by_name(home.page(), "SECRET-MINE")
    assert shown["announced_names"] == ["SECRET-NAME"]
    for answer in ("not_mine", "mine"):
        home.owner.post("/network/devices/answers", json={"ids": [shown["id"]], "answer": answer})
    twin = next(item for item in home.page()["devices"] if item["is_router"])
    home.owner.post(f"/network/devices/{shown['id']}/join", json={"into": twin["id"]})
    with home.db() as db:
        stored = {
            table: json.dumps([[str(value) for value in row] for row in db.execute(text(f"SELECT * FROM {table}"))])
            for table in ("network_homes", "network_macs", "network_scans", "network_devices", "audit_events")
        }
    assert "shd1." in stored["network_devices"]
    for table, content in stored.items():
        for secret in ("SECRET", ROUTER_HW, "00:00:5e", "00005e", "192.168.7", "HomeWiFi", "_ipp"):
            assert secret not in content, (table, secret)


def test_simple_names_for_people_are_encrypted_too(home):
    with home.db() as db:
        db.add(models.NetworkPerson(name="SECRET-KID"))
        db.commit()
        assert db.scalar(select(models.NetworkPerson)).name == "SECRET-KID"
        stored = db.execute(text("SELECT name FROM network_people")).scalar_one()
        assert "shd1." in stored and "SECRET" not in stored


def person(page, name):
    return next(({"kind": item["kind"], "id": item["id"]} for item in page["people"] if item["name"] == name), None)


def test_whose_is_it(home):
    page = home.scan(ROUTER, thing(30, names=["Kim's phone"]), thing(31, names=["Den TV"]))
    phone, tv = by_name(page, "Kim's phone")["id"], by_name(page, "Den TV")["id"]
    assert [(item["kind"], item["name"]) for item in page["people"]] == [("member", "Owner a")]
    assert by_name(page, "Den TV")["whose"] is None

    # A new name, with devices for it straight away.
    page = home.owner.post("/network/people", json={"name": "  The   Kids ", "ids": [phone, tv]}).json()
    kids = person(page, "The Kids")
    assert kids["kind"] == "name" and by_name(page, "Den TV")["whose"] == by_name(page, "Kim's phone")["whose"] == kids

    # A member instead: one or the other, never both.
    me = person(page, "Owner a")
    page = home.owner.post("/network/devices/people", json={"ids": [phone], "whose": me}).json()
    assert by_name(page, "Kim's phone")["whose"] == me and by_name(page, "Den TV")["whose"] == kids
    with home.db() as db:
        row = db.get(models.NetworkDevice, phone)
        assert row.user_id == me["id"] and row.person_id is None
    page = home.owner.post("/network/devices/people", json={"ids": [phone], "whose": kids}).json()
    assert by_name(page, "Kim's phone")["whose"] == kids
    page = home.owner.post("/network/devices/people", json={"ids": [phone], "whose": None}).json()
    assert by_name(page, "Kim's phone")["whose"] is None

    # Another name for them; and taking it away leaves the devices.
    page = home.owner.patch(f"/network/people/{kids['id']}", json={"name": "the kids"}).json()
    assert person(page, "the kids") == kids
    page = home.owner.delete(f"/network/people/{kids['id']}").json()
    assert person(page, "the kids") is None and by_name(page, "Den TV")["whose"] is None and len(page["devices"]) == 3


def test_names_on_the_list_are_different_and_not_endless(home, monkeypatch):
    home.scan(ROUTER)
    kids = person(home.owner.post("/network/people", json={"name": "Kids"}).json(), "Kids")["id"]
    guests = person(home.owner.post("/network/people", json={"name": "Guests"}).json(), "Guests")["id"]
    for name in ("KIDS", "owner A"):
        assert home.owner.post("/network/people", json={"name": name}).status_code == 409
        assert home.owner.patch(f"/network/people/{guests}", json={"name": name}).status_code == 409
    for name in ("", "   ", "x" * 81, "a\nb"):
        assert home.owner.post("/network/people", json={"name": name}).status_code == 422, name
    assert home.owner.post("/network/people", json={"name": "Den", "ids": [999]}).status_code == 404
    assert home.owner.delete("/network/people/999").status_code == 404
    assert home.owner.post("/network/devices/people", json={"ids": [1], "whose": {"kind": "name", "id": 999}}).status_code == 404
    assert len(home.page()["people"]) == 3
    monkeypatch.setattr(network, "MOST_NAMES", 2)
    assert home.owner.post("/network/people", json={"name": "Den"}).status_code == 409
    assert home.owner.delete(f"/network/people/{kids}").status_code == 200
    assert home.owner.post("/network/people", json={"name": "Den"}).status_code == 200


def test_when_a_member_leaves_their_devices_are_nobodys(home):
    page = home.scan(ROUTER, thing(30, names=["Den TV"]))
    home.member()
    member = person(home.page(), "M")
    number = by_name(page, "Den TV")["id"]
    page = home.owner.post("/network/devices/people", json={"ids": [number], "whose": member}).json()
    assert by_name(page, "Den TV")["whose"] == member
    assert home.owner.delete(f"/users/{member['id']}").status_code == 204
    page = home.page()
    assert by_name(page, "Den TV")["whose"] is None and person(page, "M") is None


def test_turning_it_off_forgets_the_names_too(home):
    page = home.scan(ROUTER)
    home.owner.post("/network/people", json={"name": "Kids", "ids": [page["devices"][0]["id"]]})
    assert home.owner.delete("/network").status_code == 204
    assert home.page()["people"] == []
    with home.db() as db:
        assert db.scalars(select(models.NetworkPerson)).all() == []


def test_changing_the_data_key_knows_what_to_call_them():
    assert {*sealing.SEALED_COLUMNS, "audit_events"} == set(key_change.NAMES)


def test_another_workspace_sees_and_changes_nothing(places):
    a, b = places("a"), places("b")
    page = b.scan(ROUTER, thing(30, names=["secret-B printer"]))
    theirs = by_name(page, "secret-B printer")["id"]
    assert a.page()["devices"] == [] and a.page()["agreed_at"] is None and a.page()["scan"] is None
    a.scan(ROUTER, thing(31, names=["A printer"]))
    mine = by_name(a.page(), "A printer")["id"]
    assert "secret-B" not in a.owner.get("/network").text

    kid = person(b.owner.post("/network/people", json={"name": "secret-B kid", "ids": [theirs]}).json(), "secret-B kid")
    them = person(b.page(), "Owner b")
    assert [item["name"] for item in a.page()["people"]] == ["Owner a"]
    for method, path, body in (
        ("POST", "/network/devices/people", {"ids": [mine, theirs], "whose": None}),
        ("POST", "/network/devices/people", {"ids": [mine], "whose": kid}), ("POST", "/network/devices/people", {"ids": [mine], "whose": them}),
        ("POST", "/network/people", {"name": "Taken", "ids": [theirs]}), ("PATCH", f"/network/people/{kid['id']}", {"name": "Taken"}),
        ("DELETE", f"/network/people/{kid['id']}", None),
        ("PATCH", f"/network/devices/{theirs}", {"name": "taken"}), ("PATCH", f"/network/devices/{mine}", {"computer_id": b.device_id}),
        ("POST", "/network/devices/answers", {"ids": [mine, theirs], "answer": "not_mine"}),
        ("POST", f"/network/devices/{theirs}/join", {"into": mine}), ("POST", f"/network/devices/{mine}/join", {"into": theirs}),
        ("PATCH", "/network", {"device_id": b.device_id}), ("POST", "/network/devices/assets", {"ids": [mine, theirs]}),
    ):
        assert a.owner.request(method, path, json=body).status_code == 404, (method, path)
    assert by_name(b.page(), "secret-B printer")["answer"] is None
    assert by_name(b.page(), "secret-B printer")["whose"] == kid == person(b.page(), "secret-B kid")
    assert by_name(a.page(), "A printer")["whose"] is None and len(a.page()["people"]) == 1
    assert by_name(a.page(), "A printer")["answer"] is None  # all or nothing
    assert a.owner.get("/assets").json()["total"] == 0

    # A's Mac can't answer for B's scan.
    b.later(minutes=6)
    b.owner.post("/network/scans", json={})
    scan = b.check_in()["scan"]["id"]
    assert a.send(scan, "done", [thing(66)]).status_code == 409
    assert b.page()["scan"]["state"] == "running"
    # Turning A off leaves B alone.
    a.owner.delete("/network")
    assert len(b.page()["devices"]) == 2


def test_it_can_all_be_read_in_the_download_and_goes_with_the_workspace(home):
    home.scan(ROUTER, thing(30, names=["Den printer"]))
    exported = home.owner.post("/workspace/export", json={"password": PASSWORD}).json()["tables"]
    assert "Den printer" in json.dumps(exported["network_devices"]) and exported["network_homes"] and exported["network_macs"]


def test_a_missing_key_is_said_and_nothing_breaks(home, monkeypatch):
    home.scan(ROUTER, thing(30, names=["Den printer"]))
    home.owner.post("/network/people", json={"name": "Kids"})

    def unreadable(*_args, **_kwargs):
        raise sealing.Unreadable("no key")
    monkeypatch.setattr(sealing, "open_stored", unreadable)
    page = home.page()
    assert [item["unreadable"] for item in page["devices"]] == [True, True]
    number = page["devices"][1]["id"]
    assert home.owner.patch(f"/network/devices/{number}", json={"name": "x"}).status_code == 409
    assert [item["name"] for item in page["people"]] == ["Owner a", None]
    assert home.owner.post("/network/people", json={"name": "Den"}).status_code == 200
    assert home.owner.post("/network/devices/answers", json={"ids": [number], "answer": "mine"}).status_code == 200


# -----------------------------------------
# The same device again
# -----------------------------------------

def test_devices_are_recognized_and_keep_what_you_said(home):
    page = home.scan(ROUTER, THIS_MAC, thing(30, names=["Den printer"], services=["_ipp._tcp"], details={"model": "Jet 1"}))
    assert (page["scan"]["found"], page["scan"]["new"]) == (3, 3)
    printer = by_name(page, "Den printer")["id"]
    home.owner.post("/network/devices/answers", json={"ids": [printer], "answer": "mine"})
    # Another address on the network, and it says nothing this time.
    page = home.scan(ROUTER, THIS_MAC, thing(77, hardware=thing(30)["hardware"]))
    assert (page["scan"]["found"], page["scan"]["new"]) == (3, 0) and len(page["devices"]) == 3
    kept = by_name(page, "Den printer")
    assert (kept["id"], kept["answer"], kept["model"], kept["kind"]) == (printer, "mine", "Jet 1", "printer")
    assert kept["addresses"] == ["192.168.7.77"]


def test_the_router_and_this_mac_are_known_from_the_start(home):
    page = home.scan(ROUTER, THIS_MAC, thing(30))
    router, mac, other = page["devices"]
    assert router["is_router"] and router["kind"] == "router" and router["answer"] == "mine"
    assert mac["computer"] == {"id": home.device_id, "name": "Study Mac"} and mac["answer"] == "mine"
    assert other["answer"] is None and other["kind"] == "unknown"


def test_a_new_router_replaces_the_old_one(home):
    home.scan(ROUTER)
    page = home.scan(thing(1, router=True, hardware="00:00:5e:00:53:99", names=["New router"]))
    assert [item["name"] for item in page["devices"] if item["is_router"]] == ["New router"]
    assert by_name(page, "HomeWiFi router")["here"] is False


def behind(address, *names):
    return {"address": f"192.168.7.{address}", "names": list(names), "services": [], "details": {}}


def test_devices_behind_an_extender(home):
    extender = "00:00:5e:00:55:01"

    def scan(*hidden):
        return home.scan(ROUTER, thing(50, hardware=extender, addresses=["192.168.7.50", "192.168.7.51", "192.168.7.52"], behind=list(hidden)))

    page = scan(behind(50), behind(51, "Porch speaker"), behind(52))
    assert len(page["devices"]) == 5
    assert next(item for item in page["devices"] if item["stands_for"])["kind"] == "extender"
    speaker = by_name(page, "Porch speaker")
    assert speaker["through"] == extender and speaker["hardware"] is None

    # The speaker has another address, and something else took its old one.
    page = scan(behind(50), behind(51, "Tablet"), behind(53, "Porch speaker"))
    assert by_name(page, "Porch speaker")["id"] == speaker["id"]
    assert by_name(page, "Tablet")["id"] != speaker["id"]
    assert sum(item["here"] for item in page["devices"]) == 5
    # A name that arrives later belongs to the one already at that address.
    page = scan(behind(50, "Lamp"), behind(51, "Tablet"), behind(53, "Porch speaker"))
    assert len(page["devices"]) == 6


def test_the_first_list_has_no_names_yet_and_makes_no_doubles(home):
    home.agree()
    scan = home.check_in()["scan"]["id"]
    shape = dict(hardware="00:00:5e:00:55:01", addresses=["192.168.7.50", "192.168.7.51", "192.168.7.52"])
    home.send(scan, "found", [ROUTER, thing(50, **shape, behind=[behind(50), behind(51), behind(52)])])
    assert home.page()["scan"]["state"] == "running" and len(home.page()["devices"]) == 5
    home.send(scan, "done", [ROUTER, thing(50, **shape, behind=[behind(50, "A"), behind(51, "B"), behind(52)])])
    page = home.page()
    assert len(page["devices"]) == 5 and page["scan"]["new"] == 5 and by_name(page, "A") and by_name(page, "B")


def test_same_device_as(home):
    page = home.scan(ROUTER, thing(30, hardware="02:00:5e:00:00:30", names=["Kim's phone"]))
    old = by_name(page, "Kim's phone")["id"]
    home.owner.post("/network/devices/answers", json={"ids": [old], "answer": "mine"})
    new_look = thing(31, hardware="02:00:5e:00:00:31", names=["Kim's phone"])
    page = home.scan(ROUTER, new_look)
    twin = next(item for item in page["devices"] if item["here"] and item["name"] == "Kim's phone")
    assert twin["maybe_same"] == {"id": old, "name": "Kim's phone"} and twin["answer"] is None  # suggested, never assumed
    page = home.owner.post(f"/network/devices/{twin['id']}/join", json={"into": old}).json()
    assert len(page["devices"]) == 2 and by_name(page, "Kim's phone")["answer"] == "mine"
    # Both addresses are the same device from now on, whichever it uses.
    for again in (new_look, thing(30, hardware="02:00:5e:00:00:30"), new_look):
        page = home.scan(ROUTER, again)
        assert len(page["devices"]) == 2 and by_name(page, "Kim's phone")["id"] == old
    assert home.owner.post(f"/network/devices/{old}/join", json={"into": old}).status_code == 422


def test_not_seen_for_ninety_days(home):
    page = home.scan(ROUTER, thing(30, names=["Old phone"]))
    home.later(days=89)
    assert len(home.scan(ROUTER)["devices"]) == 2
    home.later(days=2)
    page = home.scan(ROUTER)
    assert [item["name"] for item in page["devices"]] == ["HomeWiFi router"]


def test_forgotten_also_when_nothing_scans_any_more(home, monkeypatch):
    home.scan(ROUTER, thing(30))
    home.later(days=91)
    monkeypatch.setattr("app.database.SessionLocal", home.Session)
    network.forget_old_everywhere()
    assert home.page()["devices"] == []


def test_there_is_a_limit_on_how_many_are_kept(home, monkeypatch):
    monkeypatch.setattr(network, "MOST_DEVICES", 5)
    page = home.scan(ROUTER, *(thing(number) for number in range(30, 40)))
    assert len(page["devices"]) == 5


def test_what_is_new_after_the_first_day(home):
    page = home.scan(ROUTER, thing(30))
    assert all(item["starting"] for item in page["devices"])
    home.later(days=2)
    page = home.scan(ROUTER, thing(30), thing(31, names=["New one"]))
    assert [item["name"] for item in page["devices"] if not item["starting"]] == ["New one"] and page["scan"]["new"] == 1


# -----------------------------------------
# Answers and links
# -----------------------------------------

def test_bulk_answers_and_undo(home):
    page = home.scan(ROUTER, thing(30), thing(31), thing(32))
    ids = [item["id"] for item in page["devices"][1:]]
    page = home.owner.post("/network/devices/answers", json={"ids": ids, "answer": "mine"}).json()
    assert {item["answer"] for item in page["devices"]} == {"mine"}
    page = home.owner.post("/network/devices/answers", json={"ids": ids[:1], "answer": None}).json()
    assert page["devices"][1]["answer"] is None and page["devices"][1]["answered_at"] is None
    summaries = [item["summary"] for item in home.owner.get("/audit").json()["items"] if item["action"] == "network.answer"]
    assert summaries == ["Marked 1 network device as not answered", "Marked 3 network devices as recognized"]


def test_adding_it_to_your_devices_links_both(home):
    page = home.scan(ROUTER, thing(30, names=["Den printer"], services=["_ipp._tcp"]))
    printer = by_name(page, "Den printer")
    asset = home.owner.post("/assets", json={"name": "Den printer", "asset_type": "Printer"}).json()
    assert by_name(home.page(), "Den printer")["maybe"] == {"place": "asset", "id": asset["id"], "name": "Den printer"}
    page = home.owner.patch(f"/network/devices/{printer['id']}", json={"asset_id": asset["id"]}).json()
    linked = by_name(page, "Den printer")
    assert linked["asset"] == {"id": asset["id"], "name": "Den printer"} and linked["maybe"] is None
    assert linked["answer"] == "mine"
    # Deleting the asset only removes the link.
    home.owner.delete(f"/assets/{asset['id']}")
    assert by_name(home.page(), "Den printer")["asset"] is None


def test_adding_several_at_once(home):
    """What can't be told apart from something that's there is left for a person, and nothing is added twice."""
    home.owner.post("/assets", json={"name": "Den printer", "asset_type": "Printer"})
    page = home.scan(
        ROUTER, THIS_MAC, thing(30, names=["Den printer"], services=["_ipp._tcp"]), thing(31, names=["Kitchen TV"]),
        thing(32, details={"maker": "Arlo Technologies, Inc."}), thing(33, details={"maker": "Arlo Technologies, Inc."}), thing(34),
    )
    ids = [item["id"] for item in page["devices"]]
    page = home.owner.post("/network/devices/assets", json={"ids": ids}).json()
    assert {item["answer"] for item in page["devices"]} == {"mine"}
    assert {item["called"]: (item["asset"] or {}).get("name") for item in page["devices"]} == {
        "HomeWiFi router": "HomeWiFi router", "Study Mac": None, "Den printer": None, "Kitchen TV": "Kitchen TV",
        "Arlo camera": "Arlo camera 2", "Unknown device": None,
    }
    assets = {item["name"]: item["asset_type"] for item in home.owner.get("/assets").json()["items"]}
    assert assets == {
        "Den printer": "Printer", "HomeWiFi router": "Network Equipment", "Kitchen TV": "Other",
        "Arlo camera": "Other", "Arlo camera 2": "Other",
    }
    # Again adds nothing.
    assert home.owner.post("/network/devices/assets", json={"ids": ids}).status_code == 200
    assert home.owner.get("/assets").json()["total"] == 5
    assert home.owner.post("/network/devices/assets", json={"ids": [9999]}).status_code == 404
    actions = [item["action"] for item in home.owner.get("/audit", params={"category": "network"}).json()["items"]]
    assert actions[:2] == ["network.add", "network.add"]


def test_not_sure_is_asked_again_after_a_week(home):
    page = home.scan(ROUTER, thing(30))
    device = page["devices"][1]["id"]
    assert [item["ask"] for item in page["devices"]] == [False, True]
    page = home.owner.post("/network/devices/answers", json={"ids": [device], "answer": "not_sure"}).json()
    assert page["devices"][1]["ask"] is False
    with home.db() as db:
        db.execute(update(models.NetworkDevice).where(models.NetworkDevice.id == device).values(
            answered_at=models.utc_now() - timedelta(days=7, minutes=1)))
        db.commit()
    assert home.page()["devices"][1]["ask"] is True


@pytest.mark.parametrize("body, status", [
    ({"asset_id": 9999}, 404), ({"phone_id": 9999}, 404), ({"kind": "spaceship"}, 422), ({"steps": {"hack": True}}, 422),
    ({"name": "x" * 81}, 422), ({"seen": {}}, 422), ({"is_router": True}, 422),
])
def test_odd_changes_are_refused(home, body, status):
    page = home.scan(ROUTER, thing(30))
    assert home.owner.patch(f"/network/devices/{page['devices'][1]['id']}", json=body).status_code == status


def test_your_type_and_steps_are_kept(home):
    number = home.scan(ROUTER, thing(30, services=["_ipp._tcp"]))["devices"][1]["id"]

    def change(**body):
        return home.owner.patch(f"/network/devices/{number}", json=body).json()["devices"][1]

    item = change(kind="camera")
    assert (item["kind"], item["guessed_kind"], item["reason"]) == ("camera", "printer", "You chose this")
    assert change(kind=None)["kind"] == "printer"
    assert change(steps={"block": True, "wifi_password": True})["steps"] == ["block", "wifi_password"]
    assert change(steps={"block": False})["steps"] == ["wifi_password"]


def test_answers_about_the_network(home):
    home.agree()
    page = home.owner.patch("/network", json={"answers": {"router": "netgear", "count": 25, "types": ["camera", "tv"]}}).json()
    page = home.owner.patch("/network", json={"answers": {"guest": "unknown", "count": None}}).json()
    assert page["answers"] == {"router": "netgear", "types": ["camera", "tv"], "guest": "unknown"} and page["answered_at"]
    assert home.owner.patch("/network", json={"answers": {"asked": True}}).json()["answers"]["asked"] is True
    for wrong in ({"count": 0}, {"router": "x"}, {"types": ["x"]}, {"wifi_password": "x"}):
        assert home.owner.patch("/network", json={"answers": wrong}).status_code == 422


# -----------------------------------------
# Turning it off
# -----------------------------------------

def test_turning_it_off_deletes_everything_and_stops_the_mac(home):
    home.scan(ROUTER, thing(30))
    home.owner.patch("/network", json={"answers": {"count": 3}})
    assert home.owner.delete("/network").status_code == 204
    page = home.page()
    assert (page["agreed_at"], page["devices"], page["answers"], page["scan"], page["device_id"]) == (None, [], {}, None, None)
    assert page["macs"][0]["on"] is False
    with home.db() as db:
        assert not list(db.scalars(select(models.NetworkDevice))) and not list(db.scalars(select(models.NetworkScan)))
    assert home.check_in() == {"stop": True}
    assert any(item["action"] == "network.off" for item in home.owner.get("/audit").json()["items"])
    # Turned on again on the Mac: it's listening, and still nothing is scanned.
    assert home.check_in("no_home_yet") == {"scan": None}
    assert home.page()["macs"][0]["listening"] is True


def test_agreeing_again_cancels_a_stop_the_mac_never_heard(home):
    home.scan(ROUTER)
    home.owner.delete("/network")
    home.later(minutes=6)
    home.agree()
    assert home.check_in("not_home")["scan"]["this_is_home"] is True


def test_removing_the_mac_keeps_the_devices(home):
    home.scan(ROUTER, THIS_MAC)
    home.owner.delete(f"/devices/{home.device_id}")
    page = home.page()
    assert page["macs"] == [] and page["device_id"] is None and len(page["devices"]) == 2
    assert page["devices"][1]["computer"] is None
    assert home.owner.post("/network/scans", json={}).status_code == 409


def test_a_mac_that_went_quiet(home):
    home.check_in()
    assert home.page()["macs"][0]["listening"] is True
    home.later(minutes=6)
    mac = home.page()["macs"][0]
    assert mac["on"] is True and mac["listening"] is False and mac["checked_in_at"]


def test_the_command_that_turns_it_on(home):
    path = f"/devices/{home.device_id}/update-command?server=http://localhost:8000&schedule=false"
    plain, on = home.owner.get(path).json()["command"], home.owner.get(path + "&network=true").json()["command"]
    assert "--network-on" not in plain and on.count("--network-on") == 1 and "--schedule" not in on
    assert on.index("--send") < on.index("--network-on")
    new = home.owner.get("/devices/install-command?platform=macos&code=ABCD-2345&server=http://localhost:8000&network=true").json()
    assert new["command"].index("--pair") < new["command"].index("--network-on")
    windows = home.owner.get("/devices/install-command?platform=windows&code=ABCD-2345&server=http://localhost:8000&network=true")
    assert windows.status_code == 422


def test_this_checker_can_scan():
    assert checker_download.parse_version(checker_download.checker_version("macos")) >= network_doors.NEEDS_CHECKER


def test_what_the_checker_can_say_is_what_the_server_accepts():
    """The two lists are in different programs, so hold them together here."""
    import sys
    import typing

    from tests.conftest import BACKEND_DIR

    sys.path.insert(0, str(BACKEND_DIR.parent / "agent"))
    try:
        from checker import network_find, network_run, network_scan
    finally:
        sys.path.pop(0)
    sayable = set(network_run._SAYABLE)
    assert sayable == set(typing.get_args(network_api.Problem))
    assert set(typing.get_args(network_api.State)) == {network_run.HOME, network_run.NO_HOME_YET} | (
        sayable & {"not_home", "vpn", "offline", "router_unknown"})
    details = {*network_find._DETAILS.values(), "software", "kind"}
    assert details == set(typing.get_args(network_api.Detail))
    assert set(network_scan.DEVICE_FIELDS) == set(network_api.NetworkFound.model_fields)
    assert set(network_scan.BEHIND_FIELDS) == set(network_api.NetworkBehind.model_fields)


# -----------------------------------------
# One next step for each device
# -----------------------------------------

def test_steps_by_type(home):
    page = home.scan(ROUTER, THIS_MAC, thing(30, names=["Den TV"]), thing(31))
    assert by_name(page, "HomeWiFi router")["checklist"] == []
    assert by_name(page, "Den TV")["checklist"] == ["update", "password", "guest"]
    tv, unknown = by_name(page, "Den TV")["id"], page["devices"][3]["id"]
    assert page["devices"][3]["checklist"] == [] == page["devices"][1]["checklist"]
    page = home.owner.patch(f"/network/devices/{unknown}", json={"kind": "camera"}).json()
    assert page["devices"][3]["checklist"] == ["update", "password", "two_step", "guest"]
    page = home.owner.patch(f"/network/devices/{tv}", json={"steps": {"update": True, "guest": True}}).json()
    assert by_name(page, "Den TV")["steps"] == ["guest", "update"]
    page = home.owner.patch(f"/network/devices/{tv}", json={"steps": {"guest": False}}).json()
    assert by_name(page, "Den TV")["steps"] == ["update"]


def test_every_type_of_device_has_a_place():
    from app import network_steps, network_types
    elsewhere = {"router", "computer", "phone", "tablet", "watch", "other", "unknown"}
    assert set(network_steps.CHECKLISTS) | elsewhere == set(network_types.KINDS)
    assert not set(network_steps.CHECKLISTS) & elsewhere
    assert network_steps.checklist("camera", is_router=True) == ()
