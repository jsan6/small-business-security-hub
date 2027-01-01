"""App update watch: which apps are looked at, and that it's only ever "may".

Made-up reports, and a small made-up list in the shape of the public one.
"""

import ast
import copy
from datetime import date, timedelta

import pytest
from sqlalchemy import delete, func, select, text

from app import app_watch, models
from tests.conftest import BACKEND_DIR, make_client, owner_db
from tests.test_devices import REPORT, fresh_limiter, listed, pair, upload  # noqa: F401
from tests.test_network_weaknesses import entry, folder, save  # noqa: F401

TODAY = models.utc_now().date()
DAY = timedelta(days=1)
# Someone of this file's own: the files share a database, in an order that differs per run.
MEMBER = {"name": "Ada Member", "email": "ada.apps@example.com", "temporary_password": "temporary pass 123"}
MEMBER_PASSWORD = "ada's own long passphrase"


@pytest.fixture(autouse=True)
def no_apps_yet(client):
    """The tests share one workspace."""
    with owner_db() as db:
        db.execute(delete(models.DeviceApps))
        db.commit()


def report(*apps, **more):
    made = copy.deepcopy(REPORT)
    made["apps"] = [{"key": key, "version": version} for key, version in apps]
    made.update(more)
    return made


def chrome(number=20001, days=0, product="Chromium V8", maker="Google"):
    made = entry(number, maker, product, added=(TODAY + days * DAY).isoformat())
    return {**made, "cveID": f"CVE-{TODAY.year}-{number}"}  # not one that gets old


def seen_since(device_id, when):
    """As if these versions had been there since then."""
    with owner_db() as db:
        row = db.scalar(select(models.DeviceApps).where(models.DeviceApps.device_id == device_id))
        row.apps = {key: {**about, "since": when.isoformat()} for key, about in row.apps.items()}
        db.commit()


def may(client, device_id):
    return {app["key"]: app["may"] and app["may"]["id"][-5:] for app in listed(client, device_id)["apps"]["apps"]}


def bell(client, today=TODAY):
    found = client.get("/reminders", params={"today": today.isoformat()})
    assert found.status_code == 200, found.text
    return [item for item in found.json()["items"] if item["kind"] == "app_weakness"]


def test_the_checker_and_the_server_know_the_same_apps():
    source = (BACKEND_DIR.parent / "agent" / "checker" / "apps.py").read_text()
    theirs = next(ast.literal_eval(node.value) for node in ast.parse(source).body
                  if isinstance(node, ast.Assign) and node.targets[0].id == "APPS")
    assert [key for key, _ in theirs] == list(app_watch.APPS)


def test_an_older_checker_keeps_working(client, folder):  # noqa: F811
    device_id, token = pair(client)
    assert listed(client, device_id)["apps"] is None
    assert upload(token).status_code == 201
    assert listed(client, device_id)["apps"] is None and bell(client) == []
    with owner_db() as db:
        assert db.scalar(select(func.count()).select_from(models.DeviceApps).where(models.DeviceApps.device_id == device_id)) == 0


def test_a_report_without_apps_keeps_the_last_ones_and_an_empty_one_doesnt(client, folder):  # noqa: F811
    device_id, token = pair(client, report(("chrome", "150.0.1")))
    upload(token)  # its checker couldn't look this time
    assert [app["version"] for app in listed(client, device_id)["apps"]["apps"]] == ["150.0.1"]
    upload(token, report())
    assert listed(client, device_id)["apps"]["apps"] == []


def test_only_something_listed_after_this_version_came(client, folder):  # noqa: F811
    device_id, token = pair(client, report(("chrome", "150.0.1"), ("firefox", "140.0")))
    save(folder, [chrome(1 + 20000, days=-1), chrome(20002, days=0)])
    assert may(client, device_id) == {"chrome": None, "firefox": None}  # before, or the same day: nothing said
    seen_since(device_id, TODAY - 5 * DAY)
    assert may(client, device_id) == {"chrome": "20002", "firefox": None}  # the newest one

    upload(token, report(("chrome", "150.0.1"), ("firefox", "140.0")))
    assert may(client, device_id)["chrome"] == "20002"  # the same version: still the same answer
    upload(token, report(("chrome", "150.0.2"), ("firefox", "140.0")))
    assert may(client, device_id)["chrome"] is None
    apps = {app["key"]: app["since"] for app in listed(client, device_id)["apps"]["apps"]}
    assert apps == {"chrome": TODAY.isoformat(), "firefox": (TODAY - 5 * DAY).isoformat()}


@pytest.mark.parametrize("title, expected", [
    ("Microsoft Office Outlook Made-Up Vulnerability", {"outlook"}), ("Microsoft Office Word Made-Up Vulnerability", {"word"}),
    ("Microsoft Office Publisher Made-Up Vulnerability", set()), ("Microsoft Office Made-Up Vulnerability", {"word", "outlook"}),
])
def test_an_office_weakness_is_about_the_app_its_title_names(client, folder, title, expected):  # noqa: F811
    save(folder, [{**chrome(product="Office", maker="Microsoft"), "vulnerabilityName": title}])
    device_id, _ = pair(client, report(("word", "16.1"), ("outlook", "16.1")))
    seen_since(device_id, TODAY - DAY)
    assert {key for key, found in may(client, device_id).items() if found} == expected


@pytest.mark.parametrize("years, said", [(0, True), (1, True), (2, False), (16, False)])
def test_a_weakness_that_was_already_years_old_when_listed_is_left_out(client, folder, years, said):  # noqa: F811
    old = chrome()
    old["cveID"] = f"CVE-{TODAY.year - years}-30001"
    save(folder, [old])
    device_id, _ = pair(client, report(("chrome", "150.0.1")))
    seen_since(device_id, TODAY - DAY)
    assert may(client, device_id) == {"chrome": "30001" if said else None}


def test_what_may_be_affected_comes_first(client, folder):  # noqa: F811
    save(folder, [chrome()])
    device_id, _ = pair(client, report(("acrobat", "26.1"), ("vivaldi", "8.1")))
    seen_since(device_id, TODAY - DAY)
    assert list(may(client, device_id)) == ["vivaldi", "acrobat"]


@pytest.mark.parametrize("maker, product, expected", [
    ("Google", "Chromium V8", {"chrome", "edge"}),
    ("Google", "Skia", {"chrome", "edge"}),
    ("Google", "Chrome for Android", set()),
    ("Google", "Pixel", set()),
    ("Microsoft", "Edge and Internet Explorer", {"edge"}),
    ("Microsoft", "Office", {"word", "outlook"}),
    ("Microsoft", "Word", {"word"}),
    ("Microsoft", "Office Outlook", {"outlook"}),
    ("Microsoft", "WordPad", set()),
    ("Microsoft", "Windows", set()),
    ("Microsoft", "SharePoint Office Server", set()),
    ("Mozilla", "Firefox and Thunderbird", {"firefox", "thunderbird"}),
    ("Mozilla", "Firefox", {"firefox"}),
    ("Adobe", "Acrobat and Reader", {"acrobat_reader"}),
    ("Adobe", "ColdFusion", set()),
    ("Meta Platforms", "WhatsApp", {"whatsapp"}),
    ("Othermaker", "Chromium V8", set()),
])
def test_which_apps_an_entry_is_about(client, folder, maker, product, expected):  # noqa: F811
    save(folder, [chrome(product=product, maker=maker)])
    device_id, _ = pair(client, report(*((key, "1.0") for key in
                                        ("chrome", "edge", "firefox", "thunderbird", "word", "outlook", "acrobat_reader", "whatsapp"))))
    seen_since(device_id, TODAY - DAY)
    assert {key for key, found in may(client, device_id).items() if found} == expected


def test_without_the_list_nothing_is_said(client, folder):  # noqa: F811
    device_id, _ = pair(client, report(("chrome", "150.0.1")))
    seen_since(device_id, TODAY - 30 * DAY)
    apps = listed(client, device_id)["apps"]
    assert apps["list_date"] is None and apps["apps"][0]["may"] is None
    save(folder, [])
    assert listed(client, device_id)["apps"]["list_date"] is not None


def test_an_app_this_server_doesnt_know_is_left_out(client, folder):  # noqa: F811
    device_id, _ = pair(client, report(("chrome", "150.0.1"), ("something_new", "1.0")))
    assert list(may(client, device_id)) == ["chrome"]


@pytest.mark.parametrize("app", [
    {"key": "chrome", "version": "<b>1</b>"}, {"key": "Chrome!", "version": "1.0"}, {"key": "chrome", "version": "1" * 41},
    {"key": "chrome"}, {"key": "chrome", "version": "1.0", "path": "/Users/someone"},
])
def test_odd_reports_are_refused(client, app):
    _, token = pair(client)
    assert upload(token, {**REPORT, "apps": [app]}).status_code == 422


def test_its_stored_encrypted(client):
    device_id, _ = pair(client, report(("chrome", "150.0.77777")))
    with owner_db() as db:
        raw = db.execute(text("SELECT apps FROM device_apps WHERE device_id = :id"), {"id": device_id}).scalar_one()
    assert "chrome" not in str(raw) and "77777" not in str(raw)


def test_removing_the_device_removes_them(client):
    device_id, _ = pair(client, report(("chrome", "150.0.1")))
    assert client.delete(f"/devices/{device_id}").status_code == 204
    with owner_db() as db:
        assert db.scalar(select(func.count()).select_from(models.DeviceApps).where(models.DeviceApps.device_id == device_id)) == 0


def test_the_bell_waits_three_days_and_then_says_may(client, folder):  # noqa: F811
    def listing(*entries):
        save(folder, list(entries))
        app_watch.weaknesses.forget()

    device_id, token = pair(client, report(("chrome", "150.0.1"), ("edge", "150.0.1")))
    seen_since(device_id, TODAY - 9 * DAY)
    listing(chrome(days=-2))
    assert may(client, device_id)["chrome"] == "20001"  # the page says it at once
    assert bell(client) == []
    listing(chrome(days=-3))
    found, = bell(client)
    assert found["title"].endswith(": update Google Chrome, Microsoft Edge") and "may be affected" in found["detail"]
    assert found["severity"] == "warning" and found["page"] == "Devices"

    listing(chrome(days=-4), chrome(20009, days=-3))
    again, = bell(client)
    assert again["key"] != found["key"]  # hiding the first one doesn't hide something newer

    upload(token, report(("chrome", "150.0.2"), ("edge", "150.0.2")))
    assert bell(client) == []


def test_only_owners_get_the_reminder(client, folder):  # noqa: F811
    save(folder, [chrome(days=-5)])
    device_id, _ = pair(client, report(("chrome", "150.0.1")))
    seen_since(device_id, TODAY - 9 * DAY)
    assert len(bell(client)) == 1
    assert client.post("/users", json=MEMBER).status_code == 201
    with make_client() as someone:
        someone.post("/auth/login", json={"email": MEMBER["email"], "password": MEMBER["temporary_password"]})
        changed = someone.post("/auth/change-password", json={"current_password": MEMBER["temporary_password"], "new_password": MEMBER_PASSWORD})
        assert changed.status_code == 200, changed.text
        assert bell(someone) == []


def test_the_list_is_only_fetched_once_it_is_needed(client):
    assert app_watch.anyone_uses() is False
    device_id, _ = pair(client, report(("chrome", "150.0.1")))
    assert app_watch.anyone_uses() is True
    client.delete(f"/devices/{device_id}")
    assert app_watch.anyone_uses() is False
