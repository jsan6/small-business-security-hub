"""The demo's made-up household and business (see frontend/src/demo/).

  python -m tests.demo_data      makes frontend/src/demo/home.json and business.json again

The demo has no server and no database. What it shows is recorded here, once: this fills
a database of its own with made-up people through the real API, as if five weeks went by,
and writes down what the server answers. tests/test_demo_data.py does the same and checks
that the recording still has the shape of the real answers.

Every name, address and device is invented.
"""

import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import tests.conftest  # noqa: F401  (a throwaway database and key, before app is imported)

from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app import auth, devices, main
from app.database import get_db
from app.security import login_limiter
from tests.databases import new_database

FOLDER = Path(__file__).resolve().parents[2] / "frontend" / "src" / "demo"
TODAY = datetime(2027, 1, 1, 15, 0, tzinfo=timezone.utc)
BROWSER = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36"
HEADERS = {"X-Requested-With": "SecurityHub"}
PASSWORD = "a long and unusual passphrase"  # only in a database that's thrown away

# Everything an owner's pages ask for. What isn't here has no answer in the demo.
RECORDED = [
    "/workspace", "/dashboard", "/overview?days=365", "/assets?limit=100", "/risks", "/assessments", "/remediation", "/next-step", "/reminders",
    "/devices", "/mobile-devices", "/mobile-devices/checks", "/domains", "/online-accounts", "/network", "/guides", "/calendar", "/leaving",
    "/helpers", "/helping", "/breach-watch", "/users", "/invites", "/sign-ins", "/audit", "/wrapped?month=2026-12", "/questionnaire", "/bad-day",
    "/bad-day/noticed", "/bad-day/who-knows", "/auth/two-step", "/auth/email", "/auth/sign-ins", "/auth/password-warning", "/email/settings",
    "/workspace/deletion", "/usage/pages",
]


class _Clock:
    """Lets five weeks go by in a second: every module of the app reads the time from here."""

    def __init__(self):
        clock = self
        clock.now = TODAY

        class Kind(type):
            def __instancecheck__(cls, one):
                return isinstance(one, datetime)

        class Datetime(datetime, metaclass=Kind):
            @classmethod
            def now(cls, tz=None):
                return clock.now.astimezone(tz) if tz else clock.now.replace(tzinfo=None)

        self.changed = [module for name, module in list(sys.modules.items()) if name.startswith("app.") and getattr(module, "datetime", None) is datetime]
        for module in self.changed:
            module.datetime = Datetime

    def days_ago(self, days, hour=18):
        self.now = TODAY - timedelta(days=days, hours=TODAY.hour - hour) if days else TODAY

    def stop(self):
        for module in self.changed:
            module.datetime = datetime


TITLES = {
    "disk_encryption": ("Disk encryption (FileVault)", "FileVault is on."), "firewall": ("Firewall", "The firewall is on."),
    "automatic_updates": ("Automatic updates", "All four settings are on."), "xprotect": ("Malware protection (XProtect)", "XProtect is there and recent."),
    "screen_lock": ("Screen lock", "It asks for a password at once."), "os_supported": ("Still gets security updates", "macOS 27 still gets them."),
    "time_machine": ("Backups (Time Machine)", "The last backup was yesterday."),
}
FAILED = {
    "firewall": ("The firewall is off.", "Open System Settings → Network → Firewall, and turn it on."),
    "time_machine": ("No backup disk is set up.", "Open System Settings → General → Time Machine, and add a backup disk."),
}


def _report(model, when, failing=(), apps=()):
    checks = [{
        "id": key, "title": title, "status": "fail" if key in failing else "pass",
        "evidence": FAILED[key][0] if key in failing else good, "fix": FAILED[key][1] if key in failing else None,
    } for key, (title, good) in TITLES.items()]
    return {
        "checker_version": "0.6.0", "collected_at": when.isoformat(), "platform": "macos",
        "device": {"model": model, "os_name": "macOS", "os_version": "27.2"},
        "summary": {"pass": len(checks) - len(failing), "fail": len(failing), "unknown": 0}, "checks": checks, "apps": list(apps),
    }


def _thing(number, name, services=(), details=None, **more):
    return {
        "hardware": f"00:00:5e:00:53:{number:02x}", "addresses": [f"192.168.7.{number}"], "ipv6": False, "router": False, "this_mac": False,
        "names": [name] if name else [], "services": list(services), "details": details or {}, "behind": [], **more,
    }


class Maker:
    def __init__(self, profile: str):
        self.home = profile == "personal"
        self.clock = _Clock()
        self.owner = TestClient(main.app, headers={**HEADERS, "User-Agent": BROWSER}, client=("203.0.113.7", 50000))
        self.profile = profile

    def call(self, method, path, body=None, client=None):
        answer = (client or self.owner).request(method, path, json=body)
        assert answer.status_code < 400, f"{method} {path}: {answer.status_code} {answer.text[:300]}"
        return answer.json() if answer.content else None

    def computer(self, name, failing, apps):
        code = self.call("POST", "/devices/pairing-codes")["code"]
        made = self.call("POST", "/devices/pair", {"code": code, "report": _report("MacBook Air", self.clock.now, failing, apps)})
        self.call("PATCH", f"/devices/{made['device_id']}", {"name": name})
        return made["device_id"], TestClient(main.app, headers={**HEADERS, "Authorization": f"Bearer {made['token']}"})

    def answer(self, key, status):
        title = next(one["title"] for one in CHECKLIST if one["key"] == key)
        return self.call("POST", "/assessments", {"control_key": key, "title": title, "status": status, "evidence_status": "customer_reported"})

    def phone(self, name, kind, not_yet=()):
        made = self.call("POST", "/mobile-devices", {"name": name, "kind": kind})
        questions = [one["id"] for one in self.call("GET", "/mobile-devices/checks")[kind]]
        self.call("POST", f"/mobile-devices/{made['id']}/checks", {"answers": {one: "not_yet" if one in not_yet else "done" for one in questions}, "os_version": None})

    def scan(self, mac, things):
        scan = self.call("POST", "/network/check-in", {"checker_version": "0.6.0", "state": "home"}, mac)["scan"]
        for stage in ("found", "done"):
            self.call("POST", f"/network/scans/{scan['id']}", {"stage": stage, "devices": things}, mac)

    def five_weeks(self):
        call, home = self.call, self.home
        email_address = "alex@rivera.example" if home else "jamie@cornerbakery.example"

        def go(days):
            if days < 35:
                call("GET", "/overview")  # writes down the score of the days before
            self.clock.days_ago(days)
            if days < 35:  # nobody stays signed in for five weeks
                call("POST", "/auth/login", {"email": email_address, "password": PASSWORD})

        go(35)
        call("POST", "/auth/signup", {
            "name": "Alex Rivera" if home else "Jamie Park", "email": email_address,
            "password": PASSWORD, "profile": self.profile, "country": "US",
        })
        call("PATCH", "/workspace", {"name": "The Riveras" if home else "Corner Bakery"})
        first = {"PA-01": "not_in_place", "PD-02": "in_place", "PB-01": "needs_improvement"} if home else {
            "AC-02": "needs_improvement", "DV-01": "in_place", "DP-01": "not_in_place"}
        answers = {key: self.answer(key, status)["id"] for key, status in first.items()}
        number, mac = self.computer("Family Mac" if home else "Office Mac", ("firewall", "time_machine"), [{"key": "chrome", "version": "150.0.1"}, {"key": "word", "version": "16.99"}])
        go(33)
        token = call("POST", "/invites", {"role": "member"})["token"]
        call("POST", "/invites/accept", {"token": token, "name": "Sam Rivera" if home else "Lee Ortiz", "email": "sam@rivera.example" if home else "lee@cornerbakery.example", "password": PASSWORD}, TestClient(main.app, headers={**HEADERS, "User-Agent": BROWSER}, client=("203.0.113.8", 50000)))
        for name, kind, matters in ([("Family Mac", "Laptop", "high"), ("Alex's phone", "Phone", "high"), ("Living room TV", "TV", "low")] if home else
                                    [("Office Mac", "Laptop", "high"), ("Till tablet", "Tablet", "high"), ("Receipt printer", "Printer", "low")]):
            call("POST", "/assets", {"name": name, "asset_type": kind, "criticality": matters})
        go(30)
        self.phone("Alex's phone" if home else "Till tablet", "iphone" if home else "android", ("backup",))
        self.phone("Sam's phone" if home else "Delivery phone", "android" if home else "iphone", ("up_to_date", "backup"))
        email = {"kind": "email", "sign_in": "alex@rivera.example" if home else "hello@cornerbakery.example", "importance": "high", "recovery": "yes", "codes_saved": "no"}
        mail = call("POST", "/online-accounts", {**email, "name": "Family email" if home else "Bakery email", "two_step": "no"})
        for one in ({"kind": "bank", "name": "Example Bank", "importance": "high", "two_step": "text", "recovery": "yes"},
                    {"kind": "carrier", "name": "Example Mobile", "importance": "high", "two_step": "app", "number_lock": "no"}):
            call("POST", "/online-accounts", one)
        go(26)
        risk = call("POST", "/risks", {"title": "Photos are only on one computer" if home else "The recipes are only on one computer", "description": "If it breaks, they’re gone.", "likelihood": "medium", "impact": "high"})
        task = call("POST", "/remediation", {"title": "Set up a backup disk", "priority": "high", "owner": "Alex" if home else "Jamie", "due_date": (self.clock.now + timedelta(days=12)).date().isoformat(), "risk_id": risk["id"]})
        go(21)
        mail = next(one for one in call("GET", "/online-accounts")["accounts"] if one["kind"] == "email")
        call("PATCH", f"/online-accounts/{mail['id']}", {"two_step": "app", "reviewed": True})
        first_one = "PA-01" if home else "AC-02"
        call("PATCH", f"/assessments/{answers[first_one]}", {"status": "in_place"})
        go(16)
        call("POST", "/devices/reports", _report("MacBook Air", self.clock.now, ("time_machine",), [{"key": "chrome", "version": "150.0.1"}, {"key": "word", "version": "16.99"}]), mac)
        go(13)
        call("POST", "/network/agree", {"this_is_mine": True, "device_id": number})
        things = [
            _thing(1, "HomeWiFi router" if home else "Bakery router", details={"maker": "Example Networks", "kind": "InternetGatewayDevice"}, router=True),
            _thing(20, "Family Mac" if home else "Office Mac", ["_companion-link._tcp"], {"model": "Mac14,2"}, this_mac=True),
            _thing(21, "Alex's phone" if home else "Till tablet", ["_apple-mobdev2._tcp"] if home else []),
            _thing(22, "Living room TV" if home else "Receipt printer", ["_googlecast._tcp"] if home else ["_ipp._tcp"], {"maker": "Example"}),
            _thing(23, "Kitchen speaker" if home else "Shop speaker", ["_sonos._tcp"]),
            _thing(24, "Front door camera" if home else "Back door camera", [], {"maker": "Sample Home"}),
        ]
        self.scan(mac, things)
        known = [one["id"] for one in call("GET", "/network")["devices"]]
        call("POST", "/network/devices/answers", {"ids": known, "answer": "mine"})
        go(9)
        for key, status in ({"PA-03": "needs_improvement", "PD-01": "in_place", "PS-01": "in_place", "PS-02": "in_place"} if home else
                            {"AC-01": "in_place", "AC-03": "needs_improvement", "EM-01": "in_place", "IR-01": "not_in_place"}).items():
            self.answer(key, status)
        call("PUT", "/guides/new_phone", {"done": ["backup", "copy", "codes", "lock"], "remind_on": None})
        call("POST", "/calendar")
        go(6)
        call("POST", "/remediation", {"title": "Change the router’s admin password", "priority": "medium", "owner": "Sam" if home else "Lee", "due_date": (self.clock.now + timedelta(days=14)).date().isoformat()})
        go(4)
        call("POST", "/devices/reports", _report("MacBook Air", self.clock.now, (), [{"key": "chrome", "version": "151.0"}, {"key": "word", "version": "16.99"}]), mac)
        call("PATCH", f"/remediation/{task['id']}", {"status": "done"})
        call("PATCH", f"/risks/{risk['id']}", {"status": "mitigated"})
        go(1)
        call("POST", "/network/scans", {})
        self.scan(mac, [*things, _thing(31, None)])
        go(0)
        call("POST", "/devices/reports", _report("MacBook Air", self.clock.now - timedelta(hours=2), (), [{"key": "chrome", "version": "151.0"}, {"key": "word", "version": "16.99"}]), mac)

    def record(self):
        day = TODAY.date().isoformat()
        answers = {}
        for path in RECORDED:
            asked = f"{path}{'&' if '?' in path else '?'}today={day}&utc_offset_minutes=0" if path in ("/next-step", "/reminders") else path
            got = self.owner.get(asked)
            if got.status_code == 404:
                continue  # not for this kind of workspace
            assert got.status_code == 200, f"{asked}: {got.status_code} {got.text[:200]}"
            answers[path.split("?")[0]] = got.json()
        status = self.owner.get("/auth/status").json()
        answers["/auth/status"] = {"user": status["user"]}
        return answers


CHECKLIST: list[dict] = []


def _checklist():
    """The checklist's titles are in the browser's code."""
    text = (FOLDER.parent / "data" / "controls.ts").read_text()
    return [{"key": key, "title": title} for key, title in re.findall(r"key: '([A-Z]{2}-\d\d)',\s+title: '([^']+)'", text)]


def make(profile: str) -> dict:
    """A database of its own, filled, read and thrown away."""
    CHECKLIST[:] = _checklist()
    engine = new_database()
    session = sessionmaker(bind=engine, autoflush=False)

    def own_db():
        with session() as db:
            yield db

    before = main.app.dependency_overrides.get(get_db)
    main.app.dependency_overrides[get_db] = own_db
    for limiter in (login_limiter, auth.signup_limiter, devices.pairing_limiter):
        limiter.reset()
    maker = Maker(profile)
    try:
        maker.five_weeks()
        return maker.record()
    finally:
        maker.clock.stop()
        if before is None:
            main.app.dependency_overrides.pop(get_db, None)
        else:
            main.app.dependency_overrides[get_db] = before
        engine.dispose()


if __name__ == "__main__":
    import os

    from tests.conftest import _hash_passwords_cheaply

    _hash_passwords_cheaply()
    os.environ.update(SIGNUP_MODE="open", SECURITY_HUB_HOSTED="1")
    FOLDER.mkdir(exist_ok=True)
    for name, profile in (("home", "personal"), ("business", "business")):
        text = json.dumps(make(profile), ensure_ascii=False, indent=1)
        (FOLDER / f"{name}.json").write_text(text + "\n")
        print(name, len(text))
