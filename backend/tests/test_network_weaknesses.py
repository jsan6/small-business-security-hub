"""Known weaknesses: what matches, what never does, and that it's only ever "may".

A small made-up list in the shape of the public one. No real makers or models.
"""

import asyncio
import json
import os
from datetime import date, datetime, timedelta, timezone

import pytest

from app import data_key, email_summaries, models, network, network_score, tenancy, weaknesses, web
from app.database import BACKEND_DIR
from tests.test_network import ROUTER, THIS_MAC, by_name, home, places, thing  # noqa: F401
from tests.test_network_alerts import TODAY, summary_for
from tests.test_network_score import device, part


def entry(number, maker, product, text="", added="2026-11-02", **more):
    return {
        "cveID": f"CVE-2026-{number}", "vendorProject": maker, "product": product, "vulnerabilityName": f"{maker} {product} Made-Up Vulnerability",
        "dateAdded": added, "shortDescription": text, "requiredAction": "Apply updates", "dueDate": added, "notes": "", **more,
    }


SAMPLE = [
    entry(10001, "Examplecam", "X100 Camera", "Examplecam X100 and X200-B contain a made-up vulnerability."),
    entry(10002, "Examplecam", "X100 Camera", added="2026-12-01"),
    entry(10003, "Example-Link", "Multiple Routers", "Example-Link Arch C7 routers contain a made-up vulnerability."),
    entry(10004, "Othermaker", "X100"),
    entry(10005, "Examplecam", "Cloud Service", "Used over wifi6 and 5GHz."),
]


def save(folder, items=SAMPLE, when=None):
    (folder / "weaknesses.json").write_text(json.dumps({"title": "made up", "vulnerabilities": items}))
    if when:
        os.utime(folder / "weaknesses.json", (when, when))


@pytest.fixture
def folder(monkeypatch, tmp_path):
    monkeypatch.setenv("SECURITY_HUB_LISTS_DIR", str(tmp_path))
    monkeypatch.delenv("SECURITY_HUB_WEAKNESS_LIST", raising=False)
    weaknesses.forget()
    yield tmp_path
    weaknesses.forget()


@pytest.fixture
def listed(folder):
    save(folder)
    return folder


def ids(maker, model):
    found = weaknesses.check(maker, model)
    return None if found is None else [item["id"][-5:] for item in found]


# -----------------------------------------
# Matching
# -----------------------------------------

@pytest.mark.parametrize("maker, model, expected", [
    ("Examplecam", "X100", ["10002", "10001"]),                    # newest first
    ("Examplecam Technologies", "Garden Cam x100", ["10002", "10001"]),
    ("Examplecam", "X-100", ["10002", "10001"]),
    ("Examplecam", "X200B", ["10001"]),
    ("Examplecam", "X100P", []), ("Examplecam", "X1000", []),     # another model
    ("ExampleLink", "Arch C7", ["10003"]), ("Example-Link", "Beam C7", []), ("Example-Link", "C7", None),
    ("Thirdmaker", "X100", []),                                    # another maker's
    ("Examplecam", "Outdoor camera", None), ("Examplecam", None, None), (None, "X100", None), ("", "X100", None), ("!!", "X100", None),
    ("Apple", "Box11,1", None), ("Google LLC", "GX100", None),      # the list names their systems, not their models
    ("Examplecam", "Cam wifi6 5GHz", None),                        # a standard isn't a model
])
def test_the_same_maker_and_the_models_own_code(listed, maker, model, expected):
    assert ids(maker, model) == expected


@pytest.mark.parametrize("kind, compared", [("camera", True), ("router", True), ("computer", False), ("phone", False), ("tablet", False)])
def test_computers_and_phones_arent_compared_by_model(listed, kind, compared):
    assert (weaknesses.for_device(kind, "Examplecam", "X100", None) is not None) is compared


def test_without_a_list_nothing_is_compared(folder):
    assert ids("Examplecam", "X100") is None and weaknesses.list_date() is None
    (folder / "weaknesses.json").write_text("<html>Not today</html>")
    assert ids("Examplecam", "X100") is None and weaknesses.list_date() is None


def test_odd_entries_are_left_out_and_text_is_tidied(folder):
    save(folder, [
        "text", {}, {**SAMPLE[0], "cveID": "CVE-2026-1<script>"}, {**SAMPLE[0], "dateAdded": "soon"}, {**SAMPLE[0], "vendorProject": None},
        {**SAMPLE[0], "vulnerabilityName": "Line\none\x00 " + "x" * 500, "product": ["X100"]},
    ])
    [found] = weaknesses.check("Examplecam", "X100")
    assert found["name"].startswith("Line one x") and len(found["name"]) == 200


# -----------------------------------------
# Getting the list
# -----------------------------------------

def test_its_downloaded_unless_its_turned_off_or_misspelled(folder, monkeypatch):
    asked = []  # counted, because update() never lets an error out
    fetch = lambda url: asked.append(url) or b""  # noqa: E731

    monkeypatch.setenv("SECURITY_HUB_MAKER_LIST", "on")  # the other list's setting
    for setting in ("off", " OFF ", "no", "0", "of"):
        monkeypatch.setenv("SECURITY_HUB_WEAKNESS_LIST", setting)
        assert weaknesses.LIST.downloading() is False and weaknesses.update(fetch) is False
    assert asked == []
    for setting in (None, "", "on", " On "):
        monkeypatch.delenv("SECURITY_HUB_WEAKNESS_LIST", raising=False)
        if setting is not None:
            monkeypatch.setenv("SECURITY_HUB_WEAKNESS_LIST", setting)
        assert weaknesses.LIST.downloading() is True
    weaknesses.update(fetch)
    assert asked == [weaknesses.LIST_URL]


@pytest.mark.parametrize("agreed, apps, downloads", [(True, False, 1), (False, True, 1), (False, False, 0)])
def test_only_when_someone_here_uses_the_network_page_or_sends_app_versions(monkeypatch, agreed, apps, downloads):
    asked = []
    monkeypatch.setattr(web.weaknesses, "update", lambda: asked.append(1))
    monkeypatch.setattr(web.network, "anyone_agreed", lambda: agreed)
    monkeypatch.setattr(web.app_watch, "anyone_uses", lambda: apps)

    async def one_hour():
        task = asyncio.create_task(web._hourly_tasks(False))
        for _ in range(200):
            await asyncio.sleep(0.02)
            if done:
                break
        task.cancel()

    done = []
    monkeypatch.setattr(web.email_summaries, "send_due", lambda: done.append(1))  # the last thing each hour
    asyncio.run(one_hour())
    assert done and len(asked) == downloads


def test_anyone_agreed_counts_every_workspace_but_only_those_that_agreed(home, monkeypatch):  # noqa: F811
    monkeypatch.setattr("app.database.SessionLocal", home.Session)
    assert network.anyone_agreed() is False
    home.agree()
    assert network.anyone_agreed() is True
    with home.Session() as db, tenancy.unscoped(db):
        db.execute(models.NetworkHome.__table__.update().values(agreed_at=None))
        db.commit()
    assert network.anyone_agreed() is False


def test_its_kept_outside_the_folder_with_the_code(monkeypatch):
    monkeypatch.delenv("SECURITY_HUB_LISTS_DIR", raising=False)
    monkeypatch.delenv(data_key.FILE_VARIABLE, raising=False)
    assert weaknesses.LIST.path.name == "weaknesses.json" and weaknesses.LIST.path.parent.parent == data_key.key_path().parent
    assert BACKEND_DIR.parent not in weaknesses.LIST.path.parents


def test_at_most_once_a_day_and_nothing_about_you_is_sent(folder, monkeypatch):
    monkeypatch.setenv("SECURITY_HUB_WEAKNESS_LIST", "on")
    asked = []

    def fetch(url):
        asked.append(url)
        return json.dumps({"vulnerabilities": [entry(20000 + n, "Examplecam", f"Y{n:04}") for n in range(600)]}).encode()

    start, day = 1_000_000.0, 24 * 3600
    assert weaknesses.update(fetch, now=start) is True and ids("Examplecam", "Y0007") == ["20007"]
    assert weaknesses.update(fetch, now=start + day - 1) is False
    assert weaknesses.update(fetch, now=start + day + 1) is True
    assert asked == [weaknesses.LIST_URL] * 2  # the same address each time: no device's details in it


@pytest.mark.parametrize("body", [b"<html>Not today</html>", b"[]", json.dumps({"vulnerabilities": SAMPLE}).encode()])
def test_a_bad_download_keeps_the_old_list(listed, monkeypatch, body):
    monkeypatch.setenv("SECURITY_HUB_WEAKNESS_LIST", "on")
    os.utime(listed / "weaknesses.json", (1, 1))
    before = (listed / "weaknesses.json").read_bytes()
    assert weaknesses.update(lambda url: body, now=1_000_000.0) is False
    assert (listed / "weaknesses.json").read_bytes() == before


# -----------------------------------------
# On the page
# -----------------------------------------

CAMERA = thing(30, names=["Garden Cam"], details={"maker": "Examplecam", "model": "X100"})
FINE = thing(31, names=["Hall Cam"], details={"maker": "Examplecam", "model": "Z900"})
SILENT = thing(32, names=["Den TV"])


@pytest.fixture
def seen(home):  # noqa: F811
    """A page with all three marked as yours. The list goes where the places fixture points."""
    from pathlib import Path
    save(Path(os.environ["SECURITY_HUB_LISTS_DIR"]))
    weaknesses.forget()
    page = home.scan(ROUTER, THIS_MAC, CAMERA, FINE, SILENT)
    assert all(item["weaknesses"] is None for item in page["devices"] if item["answer"] != "mine")  # yours first
    ask = [by_name(page, name)["id"] for name in ("Garden Cam", "Hall Cam", "Den TV")]
    home.owner.post("/network/devices/answers", json={"ids": ask, "answer": "mine"})
    yield home
    weaknesses.forget()


def bell(place):
    items = place.owner.get("/reminders", params={"today": TODAY.isoformat()}).json()["items"]
    return [item for item in items if item["kind"] == "network_weakness"]


def test_may_be_affected_nothing_found_and_not_compared_are_three_things(seen):
    page = seen.page()
    camera = by_name(page, "Garden Cam")["weaknesses"]
    assert [item["id"] for item in camera["found"]] == ["CVE-2026-10002", "CVE-2026-10001"]
    assert camera["count"] == 2 and camera["settled"] is False
    assert by_name(page, "Hall Cam")["weaknesses"] == {"found": [], "count": 0, "settled": False}
    assert by_name(page, "Den TV")["weaknesses"] is None
    # Only the two that could be compared count.
    known = part(page["score"], "weaknesses")
    assert (known["points"], known["of"], known["checks"][0]["done"], known["checks"][0]["of"]) == (15, 20, 1, 2)  # "may" costs half
    assert page["score"]["weakness_list"] == date.today().isoformat()


def test_updating_it_settles_it_until_something_newer_is_listed(seen):
    camera = by_name(seen.page(), "Garden Cam")
    change = lambda steps: seen.owner.patch(f"/network/devices/{camera['id']}", json={"steps": steps}).json()  # noqa: E731
    page = change({"known": True})
    assert by_name(page, "Garden Cam")["weaknesses"]["settled"] is True
    assert part(page["score"], "weaknesses")["points"] == 20 and bell(seen) == []
    # Next week another one is listed.
    from pathlib import Path
    later = (datetime.now(timezone.utc).date() + timedelta(days=7)).isoformat()
    save(Path(os.environ["SECURITY_HUB_LISTS_DIR"]), [*SAMPLE, entry(10009, "Examplecam", "X100", added=later)], when=5_000_000)
    assert by_name(seen.page(), "Garden Cam")["weaknesses"]["settled"] is False
    assert [item["key"].split(":")[-1] for item in bell(seen)] == ["CVE-2026-10009"]
    # Undone: open again.
    save(Path(os.environ["SECURITY_HUB_LISTS_DIR"]))
    assert by_name(change({"known": False}), "Garden Cam")["weaknesses"]["settled"] is False


def test_updating_again_counts_from_that_day(seen):
    camera = by_name(seen.page(), "Garden Cam")
    from app import models
    with seen.db() as db:
        db.get(models.NetworkDevice, camera["id"]).steps = {"known": "2026-01-01", "update": "2026-01-01"}
        db.commit()
    assert by_name(seen.page(), "Garden Cam")["weaknesses"]["settled"] is False
    page = seen.owner.patch(f"/network/devices/{camera['id']}", json={"steps": {"known": True}}).json()
    assert by_name(page, "Garden Cam")["weaknesses"]["settled"] is True


def test_one_reminder_per_device_for_owners_and_never_repeated(seen):
    [item] = bell(seen)
    assert item["title"] == "Update Garden Cam: its model may have a known weakness" and item["page"] == "Network"
    member = seen.member()
    assert not [x for x in member.get("/reminders").json()["items"] if x["kind"] == "network_weakness"]
    assert seen.owner.post("/reminders/dismiss", json={"key": item["key"]}).status_code == 204
    seen.scan(ROUTER, THIS_MAC, CAMERA, FINE)
    assert bell(seen) == []


def test_only_ever_may(seen):
    said = json.dumps([by_name(seen.page(), "Garden Cam")["weaknesses"], bell(seen)]).lower()
    assert "may have" in said
    for claim in ("is affected", "is vulnerable", "has a known", "hacked", "was attacked"):
        assert claim not in said


def test_the_email_counts_it_without_a_name(seen):
    text = email_summaries._text(summary_for(seen), base_url="http://x", unsubscribe_url="http://x/u", to="o@example.com", title="T", intro="")
    assert "1  device on your network to update" in text
    for private in ("Garden", "X100", "Examplecam", "CVE"):
        assert private not in text


# -----------------------------------------
# In the score
# -----------------------------------------

def test_the_fix_is_worth_exactly_what_it_says():
    weak = {"found": [{"id": "CVE-2026-10001"}], "count": 1, "settled": False}
    devices = [{**device(1, steps=["update", "password"]), "weaknesses": weak}, {**device(2, steps=["update", "password"]), "weaknesses": None}]
    answers = {"admin_password": "yes", "updates": "yes"}
    before = network_score.work_out(answers, devices)
    [fix] = before["fixes"]
    assert fix["key"] == "known" and fix["device"]["id"] == 1
    devices[0]["weaknesses"] = {**weak, "settled": True}
    after = network_score.work_out(answers, devices)
    assert after["score"] - before["score"] == fix["gain"] > 0 and after["fixes"] == []
    # Taken out of the list altogether, or never compared: neither for nor against.
    devices[0]["weaknesses"] = None
    assert part(network_score.work_out(answers, devices), "weaknesses")["points"] is None
