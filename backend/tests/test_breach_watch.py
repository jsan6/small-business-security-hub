"""Breach alerts: off unless switched on, only with a yes, only your own, and only ever a stand-in server here."""

import json
import logging
import threading
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import unquote, urlsplit

import pytest
from sqlalchemy import select, text

from app import breach_watch, database, models, sealing, web
from tests.test_network import PASSWORD, Place, places  # noqa: F401

KEY = "0123456789abcdef0123456789abcdef"
SHOP = {"Name": "MadeUpShop", "Title": "Made-up Shop", "Domain": "shop.example.com", "BreachDate": "2026-11-02",
        "Description": "<b>HTML</b>", "DataClasses": ["Email addresses", "Passwords"], "IsVerified": True}
CLUB = {**SHOP, "Name": "MadeUpClub", "Title": "Made-up Club", "BreachDate": "2025-01-05"}


class StandIn:
    """Answers like Have I Been Pwned's documented API, on this computer."""

    def __init__(self):
        self.breaches: dict[str, list[dict]] = {}
        self.status = None
        self.body = None
        self.asked: list[tuple[str, dict]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                address = unquote(urlsplit(self.path).path.rsplit("/", 1)[1])
                outer.asked.append((self.path, dict(self.headers)))
                found = outer.breaches.get(address)
                status = outer.status or (200 if found else 404)
                body = outer.body if outer.body is not None else json.dumps(found).encode() if found else b""
                self.send_response(status)
                if status == 302:
                    self.send_header("Location", "/somewhere-else")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_args):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def site(monkeypatch):
    stand_in = StandIn()
    monkeypatch.setenv("BREACH_ALERTS", "on")
    monkeypatch.setenv("HIBP_API_KEY", KEY)
    monkeypatch.setenv("BREACH_ALERTS_TEST_URL", stand_in.url)
    monkeypatch.setattr(breach_watch, "SPACING_SECONDS", 0)
    monkeypatch.setattr(breach_watch.logger, "disabled", False)  # running migrations in a test turns loggers off
    yield stand_in
    stand_in.stop()


@pytest.fixture
def home(places, monkeypatch) -> Place:  # noqa: F811
    place = places("a")
    monkeypatch.setattr(database, "SessionLocal", place.Session)
    return place


def watch(client, address="pat@example.com", **more):
    return client.post("/breach-watch", json={"address": address, "agreed": True, **more})


def page(client):
    return client.get("/breach-watch").json()


def a_day_later(home):
    with home.db() as db:
        for row in db.scalars(select(models.BreachWatch)):
            row.checked_at = row.checked_at and row.checked_at - timedelta(hours=25)
        db.commit()


def bell(client):
    return [item for item in client.get("/reminders").json()["items"] if item["kind"] == "breach"]


@pytest.mark.parametrize("settings", [{}, {"BREACH_ALERTS": "on"}, {"HIBP_API_KEY": KEY}, {"BREACH_ALERTS": "on", "HIBP_API_KEY": "short"}])
def test_off_means_nothing_is_kept_or_sent(home, site, monkeypatch, settings):
    monkeypatch.delenv("BREACH_ALERTS")
    monkeypatch.delenv("HIBP_API_KEY")
    for name, value in settings.items():
        monkeypatch.setenv(name, value)
    assert page(home.owner) == {"on": False, "most": 5, "watches": []}
    assert watch(home.owner).status_code == 409
    assert breach_watch.run_due() == 0 and site.asked == []
    assert home.owner.get("/privacy").json()["breach_alerts"] is False
    assert (breach_watch.startup_warning() is not None) == ("BREACH_ALERTS" in settings)


def test_switching_it_off_stops_the_checks_of_addresses_already_watched(home, site, monkeypatch):
    watch(home.owner)
    a_day_later(home)
    site.asked.clear()
    monkeypatch.setenv("BREACH_ALERTS", "off")
    assert breach_watch.run_due() == 0 and site.asked == []
    assert home.owner.delete(f"/breach-watch/{page(home.owner)['watches'][0]['id']}").status_code == 204  # stopping always works


def test_without_a_yes_nothing_is_kept_or_sent(home, site):
    for body in ({"address": "pat@example.com"}, {"address": "pat@example.com", "agreed": False}, {"address": "pat@example.com", "agreed": None}):
        assert home.owner.post("/breach-watch", json=body).status_code == 422
    assert page(home.owner)["watches"] == [] and site.asked == []


def test_only_the_address_is_sent_and_the_answer_is_shown(home, site):
    site.breaches["pat+news@example.com"] = [SHOP]
    assert watch(home.owner, " Pat+News@example.com ").status_code == 201
    ((path, headers),) = site.asked
    assert path == "/api/v3/breachedaccount/pat%2Bnews%40example.com?truncateResponse=false&IncludeUnverified=false"
    headers = {name.lower(): value for name, value in headers.items()}
    assert set(headers) == {"host", "accept-encoding", "hibp-api-key", "user-agent", "accept"}
    assert (headers["hibp-api-key"], headers["user-agent"]) == (KEY, "SecurityHub-BreachAlerts")
    (shown,) = page(home.owner)["watches"]
    assert shown["address"] == "pat+news@example.com" and shown["checked_at"]
    assert shown["breaches"] == [{"name": "MadeUpShop", "title": "Made-up Shop", "domain": "shop.example.com", "date": "2026-11-02",
                                  "leaked": ["Email addresses", "Passwords"], "new": False}]


def test_only_a_newer_breach_rings_and_only_until_its_seen(home, site):
    site.breaches["pat@example.com"] = [CLUB]
    watch(home.owner)
    assert bell(home.owner) == []  # known before they started
    a_day_later(home)
    site.breaches["pat@example.com"] = [CLUB, SHOP]
    assert breach_watch.run_due() == 1
    (reminder,) = bell(home.owner)
    assert (reminder["title"], reminder["page"], reminder["severity"]) == ("Your email appeared in a new data breach", "Online accounts", "urgent")
    assert "Made-up Shop" in reminder["detail"] and "Club" not in reminder["detail"] and "Shop" not in reminder["key"]
    (shown,) = page(home.owner)["watches"]
    assert [(one["name"], one["new"]) for one in shown["breaches"]] == [("MadeUpShop", True), ("MadeUpClub", False)]
    a_day_later(home)
    assert breach_watch.run_due() == 1 and len(bell(home.owner)) == 1  # still not seen
    assert home.owner.patch(f"/breach-watch/{shown['id']}", json={"seen": True}).status_code == 200
    a_day_later(home)
    assert breach_watch.run_due() == 1 and bell(home.owner) == []


def test_dismissing_one_doesnt_hide_the_next_breach(home, site):
    watch(home.owner)
    a_day_later(home)
    site.breaches["pat@example.com"] = [SHOP]
    breach_watch.run_due()
    (first,) = bell(home.owner)
    assert home.owner.post("/reminders/dismiss", json={"key": first["key"]}).status_code in (200, 204)
    assert bell(home.owner) == []
    a_day_later(home)
    site.breaches["pat@example.com"] = [SHOP, CLUB]
    breach_watch.run_due()
    assert len(bell(home.owner)) == 1


def test_at_most_once_a_day(home, site):
    watch(home.owner)
    assert len(site.asked) == 1
    assert breach_watch.run_due() == 0 and len(site.asked) == 1


def test_nobody_else_sees_it_also_not_an_owner(home, site):
    sam = home.member()
    site.breaches["sam@example.com"] = []
    made = watch(sam, "sam@example.com").json()
    a_day_later(home)
    site.breaches["sam@example.com"] = [SHOP]
    breach_watch.run_due()
    assert len(bell(sam)) == 1 and bell(home.owner) == []
    assert page(home.owner)["watches"] == []
    url = f"/breach-watch/{made['id']}"
    assert [home.owner.patch(url, json={"seen": True}).status_code, home.owner.delete(url).status_code] == [404, 404]
    for path in ("/workspace/export", "/account/export"):
        answer = home.owner.post(path, json={"password": PASSWORD})
        assert answer.status_code == 200 and "sam@example.com" not in json.dumps(answer.json()["tables"].get("breach_watches", [])) and "MadeUpShop" not in answer.text
    assert "MadeUpShop" in sam.post("/account/export", json={"password": PASSWORD}).text


def test_it_goes_when_they_stop_or_leave(home, site):
    sam = home.member()
    number = watch(sam, "sam@example.com").json()["id"]
    assert sam.delete(f"/breach-watch/{number}").status_code == 204 and page(sam)["watches"] == []
    watch(sam, "sam@example.com")
    assert home.owner.delete(f"/users/{sam.get('/auth/me').json()['id']}").status_code in (200, 204)
    with home.db() as db:
        assert db.execute(text("SELECT count(*) FROM breach_watches")).scalar() == 0


def test_a_few_addresses_and_each_once(home, site):
    for number in range(5):
        assert watch(home.owner, f"pat{number}@example.com").status_code == 201
    assert watch(home.owner, "pat9@example.com").status_code == 409
    home.owner.delete(f"/breach-watch/{page(home.owner)['watches'][0]['id']}")
    assert watch(home.owner, "PAT1@example.com").status_code == 409


@pytest.mark.parametrize("address", ["pat", "pat@example", "a b@example.com", "pat@example.com/../x", "pat@exam?ple.com", "pat@example.com\n", "@example.com", "x" * 250 + "@example.com"])
def test_only_something_like_an_address(home, site, address):
    answer = watch(home.owner, address)
    if address.strip() == "pat@example.com":
        assert answer.status_code == 201
    else:
        assert answer.status_code == 422 and site.asked == []


@pytest.mark.parametrize(("status", "body"), [
    (401, b"Access denied"), (403, b""), (500, b"oops"), (503, b"<html>"), (302, b""), (200, b"not json"), (200, b'{"a": 1}'), (200, b"x" * (breach_watch.MAX_REPLY_BYTES + 5)),
])
def test_a_bad_answer_changes_nothing_and_says_nothing_private(home, site, caplog, status, body):
    caplog.set_level(logging.DEBUG)
    site.breaches["pat@example.com"] = [SHOP]
    watch(home.owner)
    before = page(home.owner)["watches"]
    a_day_later(home)
    site.asked.clear()
    site.status, site.body = status, body
    assert breach_watch.run_due() == 0
    assert len(site.asked) == 1  # a redirect isn't followed
    assert page(home.owner)["watches"][0]["breaches"] == before[0]["breaches"]
    assert "got no answer" in caplog.text and "pat@" not in caplog.text and "pat%40" not in caplog.text and KEY not in caplog.text


def test_when_the_limit_is_reached_it_stops_until_later(home, site):
    for number in range(3):
        watch(home.owner, f"pat{number}@example.com")
    a_day_later(home)
    site.asked.clear()
    site.status = 429
    assert breach_watch.run_due() == 0 and len(site.asked) == 1
    site.status = None
    assert breach_watch.run_due() == 3


def test_no_server_at_all(home, site, caplog):
    site.stop()
    assert watch(home.owner).status_code == 201
    assert page(home.owner)["watches"][0]["checked_at"] is None
    assert "got no answer" in caplog.text and "pat@" not in caplog.text


def test_it_waits_between_two_questions(home, site, monkeypatch):
    for number in range(3):
        watch(home.owner, f"pat{number}@example.com")
    a_day_later(home)
    monkeypatch.setattr(breach_watch, "SPACING_SECONDS", 6.5)
    waits = []
    assert breach_watch.run_due(pause=waits.append) == 3
    assert len(waits) == 3 and all(5 < wait <= 6.5 for wait in waits)


def test_odd_answers_are_cleaned():
    odd = [{"Name": "A\x00\u202eB", "Title": None, "DataClasses": "no", "BreachDate": "soon"}, {"Title": "no name"}, 7,
           {**SHOP, "IsFabricated": True}, {**SHOP, "IsRetired": True}]
    assert breach_watch.parse(json.dumps(odd).encode()) == [{"name": "A B", "title": "A B", "domain": "", "date": None, "leaked": []}]


def test_the_stand_in_can_only_be_this_computer(monkeypatch):
    for url in ("http://example.com", "https://127.0.0.1", "http://127.0.0.1.example.com:80", "http://localhost:80", ""):
        monkeypatch.setenv("BREACH_ALERTS_TEST_URL", url)
        assert breach_watch._site()[1:] == ("haveibeenpwned.com", None)


def test_the_database_and_audit_log_say_neither_address_nor_breach(home, site):
    site.breaches["pat@example.com"] = [SHOP]
    watch(home.owner)
    with home.db() as db:
        row = json.dumps([dict(item) for item in db.execute(text("SELECT * FROM breach_watches")).mappings()], default=str)
        log = [(event.action, event.summary, str(event.changes)) for event in db.scalars(select(models.AuditEvent)) if "breach" in event.action]
    assert sealing.MARK in row and "pat@" not in row and "Shop" not in row
    assert len(log) == 1 and "pat@" not in str(log)


def test_the_hourly_job_runs_it():
    import inspect

    assert "breach_watch.run_due" in inspect.getsource(web._hourly_tasks)
