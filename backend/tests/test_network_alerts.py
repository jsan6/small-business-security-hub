"""New devices in the bell and the weekly email, and the network's part of the overall score."""

from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app import email_summaries, models, network, score
from tests.conftest import owner_db
from tests.test_network import MAC_HW, ROUTER, THIS_MAC, by_name, home, places, thing  # noqa: F401


TODAY = date.today()


def owner_of(db):
    return db.scalar(select(models.User).where(models.User.role == "owner"))


def bell(place, client=None):
    items = (client or place.owner).get("/reminders", params={"today": TODAY.isoformat()}).json()["items"]
    return [item for item in items if item["kind"] == "network_new"]


@pytest.fixture
def settled(home):  # noqa: F811
    """The first day is over: what's found from now on is new."""
    home.scan(ROUTER, THIS_MAC, thing(30, names=["Den TV"]))
    home.later(days=2)
    return home


# -----------------------------------------
# The bell
# -----------------------------------------

def test_the_starting_list_isnt_news(home):  # noqa: F811
    home.scan(ROUTER, THIS_MAC, *(thing(n) for n in range(30, 40)))
    assert bell(home) == []


def test_one_reminder_for_each_new_device_until_you_answer(settled):
    page = settled.scan(ROUTER, THIS_MAC, thing(30, names=["Den TV"]), thing(31, names=["Porch Cam"]), thing(32, names=["Pat's Tablet"]))
    found = bell(settled)
    assert [item["key"] for item in found] == [f"network:device:{by_name(page, name)['id']}:new" for name in ("Porch Cam", "Pat's Tablet")]
    first = found[0]
    assert first["title"] == "New device on the office network: do you recognize it?"
    assert first["detail"].startswith("Porch Cam, first seen ") and first["page"] == "Network" and first["severity"] == "warning"
    settled.owner.patch("/workspace", json={"profile": "personal"})
    assert bell(settled)[0]["title"] == "New device on your Wi-Fi: do you recognize it?"

    # Any answer settles it, "not sure" too: the page asks again by itself.
    for name, answer in (("Porch Cam", "mine"), ("Pat's Tablet", "not_sure")):
        settled.owner.post("/network/devices/answers", json={"ids": [by_name(page, name)["id"]], "answer": answer})
    assert bell(settled) == []
    settled.later(days=20)
    assert bell(settled) == []


def test_dismissed_means_never_again(settled):
    new = thing(31, names=["Porch Cam"])
    settled.scan(ROUTER, THIS_MAC, new)
    [item] = bell(settled)
    assert settled.owner.post("/reminders/dismiss", json={"key": item["key"]}).status_code == 204
    assert bell(settled) == []
    # Seen again, away, back with another address and name: still the same device.
    for found in ([ROUTER, new], [ROUTER], [ROUTER, {**new, "addresses": ["192.168.7.99"], "names": ["Porch Camera"]}]):
        settled.scan(*found)
        assert bell(settled) == []


def test_not_for_what_cant_be_recognized_or_is_known(settled):
    def behind(number, *names):
        return {"address": f"192.168.7.{number}", "names": list(names), "services": [], "details": {}}

    # Behind an extender, one that says no name has only an address, which moves from device to device.
    extender = thing(50, names=["Hall Extender"], addresses=["192.168.7.50", "192.168.7.60", "192.168.7.61"],
                     behind=[behind(60), behind(61, "Pat's Laptop")])
    page = settled.scan(ROUTER, THIS_MAC, extender)
    assert sum(item["through"] is not None for item in page["devices"]) == 2
    assert sorted(item["detail"].split(",")[0] for item in bell(settled)) == ["Hall Extender", "Pat's Laptop"]
    # A computer with the checker on it is known already.
    with settled.db() as db:
        db.scalar(select(models.NetworkDevice).where(models.NetworkDevice.id == by_name(page, "Hall Extender")["id"])).computer_id = settled.device_id
        db.commit()
    assert [item["detail"].split(",")[0] for item in bell(settled)] == ["Pat's Laptop"]


def test_only_owners_only_here_and_only_while_its_on(places):  # noqa: F811
    a, b = places("a"), places("b")
    for place in (a, b):
        place.scan(ROUTER, THIS_MAC)
        place.later(days=2)
    a.scan(ROUTER, THIS_MAC, thing(31, names=["Porch Cam"]))
    assert len(bell(a)) == 1 and bell(b) == []
    assert bell(a, a.member()) == []
    a.owner.delete("/network")
    assert bell(a) == []


# -----------------------------------------
# The weekly email
# -----------------------------------------

def summary_for(place, user=None):
    with place.db() as db:
        user = user or owner_of(db)
        pref = models.EmailPreference(user_id=user.id, time_zone="UTC")
        return email_summaries.build(db, user, pref, datetime.now(timezone.utc))


def test_the_email_counts_and_never_names(settled):
    settled.scan(ROUTER, THIS_MAC, thing(31, names=["Porch Cam"]), thing(32, names=["Pat's Tablet"]))
    settled.owner.patch("/network", json={"answers": {"admin_password": "yes", "updates": "yes"}})
    summary = summary_for(settled)
    text = email_summaries._text(summary, base_url="http://x", unsubscribe_url="http://x/u", to="o@example.com", title="T", intro="")
    html = email_summaries._html(summary, base_url="http://x", unsubscribe_url="http://x/u", to="o@example.com", title="T", intro="", preheader="")
    assert "2  new devices on your network" in text
    shown = settled.page()["score"]["score"]
    assert summary.network == shown and f"Network score: {shown} / 100" in text and f"<strong>{shown}</strong> / 100" in html
    for private in ("Porch", "Tablet", "192.168", MAC_HW, "00:00:5e"):
        assert private not in text and private not in html


def test_the_emails_network_line_is_for_owners_and_compares_with_last_week(settled):
    settled.owner.patch("/network", json={"answers": {"admin_password": "no", "updates": "yes"}})
    before = summary_for(settled)
    assert before.network is not None and before.network_change is None
    with settled.db() as db:
        for row in db.scalars(select(models.NetworkScore)):
            row.recorded_at -= timedelta(days=8)
        db.commit()
    settled.owner.patch("/network", json={"answers": {"admin_password": "yes"}})
    after = summary_for(settled)
    assert after.network_change == after.network - before.network > 0
    settled.member()
    with settled.db() as db:
        member = db.scalar(select(models.User).where(models.User.role == "member"))
        assert summary_for(settled, member).network is None


# -----------------------------------------
# Its part of the overall score
# -----------------------------------------

def test_the_most_each_part_can_be_worth():
    parts = ("controls", "devices", "network", "risks", "actions")
    worth = {(d, n): tuple(score.maxes(d, n, False)[part] for part in parts) for d in (False, True) for n in (False, True)}
    assert worth == {
        (False, False): (60, 0, 0, 25, 15), (True, False): (45, 20, 0, 20, 15),
        (False, True): (50, 0, 10, 25, 15), (True, True): (35, 20, 10, 20, 15),
    }
    assert all(sum(most) == 100 for most in worth.values())


def test_a_tenth_of_the_network_score_and_nothing_without_one(home):  # noqa: F811
    with home.db() as db:
        db.add(models.ControlAssessment(control_key="AC-01", title="MFA", status="in_place", evidence_status="not_provided"))
        db.commit()
    current = lambda: home.owner.get("/overview").json()["score"]  # noqa: E731
    before = current()
    assert before["network_points"] is None and before["network_max"] == 0
    home.scan(ROUTER, THIS_MAC)
    assert current() == before  # too little is known for a number
    home.owner.patch("/network", json={"answers": {"admin_password": "yes", "updates": "no", "guest": "no"}})
    after = current()
    own = home.page()["score"]["score"]
    assert after["network_score"] == own and after["network_points"] == round(own / 10) and after["network_max"] == 10
    assert after["controls_max"] == before["controls_max"] - 10
    assert (after["risks_points"], after["actions_points"], after["devices_points"]) == (
        before["risks_points"], before["actions_points"], before["devices_points"])
    assert after["score"] == sum(after[f"{part}_points"] or 0 for part in ("controls", "devices", "network", "risks", "actions"))


def test_a_new_device_counts_as_soon_as_the_scan_ends(settled):
    settled.owner.patch("/network", json={"answers": dict.fromkeys(("admin_password", "updates", "wifi_security", "guest"), "yes")})
    latest = lambda: next(iter(settled.db().scalars(select(models.NetworkScore).order_by(models.NetworkScore.id.desc()))))  # noqa: E731
    before = latest().score
    settled.later(minutes=6)
    settled.owner.post("/network/scans", json={})
    scan = settled.check_in()["scan"]
    settled.send(scan["id"], "done", [ROUTER, THIS_MAC, thing(30, names=["Den TV"]), *(thing(n) for n in range(40, 60))])
    assert latest().score < before  # nobody opened the page


def test_another_workspace_doesnt_move_yours(places):  # noqa: F811
    a, b = places("a"), places("b")
    with a.db() as db:
        db.add(models.ControlAssessment(control_key="AC-01", title="MFA", status="in_place", evidence_status="not_provided"))
        db.commit()
    before = a.owner.get("/overview").json()["score"]
    b.scan(ROUTER, THIS_MAC)
    b.owner.patch("/network", json={"answers": {"admin_password": "yes", "updates": "yes"}})
    assert b.page()["score"]["score"] is not None
    assert a.owner.get("/overview").json()["score"] == before


def test_the_history_follows_by_itself(client):
    client.post("/assessments", json={"control_key": "DV-01", "title": "Updates", "status": "in_place"})

    def last():
        with owner_db() as db:
            return db.scalar(select(models.ScoreSnapshot).order_by(models.ScoreSnapshot.id.desc()).limit(1))

    assert last().network_points is None
    with owner_db() as db:
        db.add(models.NetworkScore(score=62, checked=5))
        db.commit()
    assert last().network_points == 6
    with owner_db() as db:
        network.turn_off(db)
        db.commit()
    assert last().network_points is None
