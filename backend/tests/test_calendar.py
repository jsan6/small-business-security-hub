"""The security calendar: off until asked for, for owners, and it doesn't nag."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app import calendar_api, models
from tests.test_network import places  # noqa: F401

TODAY = models.utc_now().date()
DAY = timedelta(days=1)


def bell(client, on=TODAY):
    return [item for item in client.get(f"/reminders?today={on}").json()["items"] if item["kind"] == "calendar"]


def move(home, key, next_on):
    with home.db() as db:
        db.scalar(select(models.CalendarItem).where(models.CalendarItem.key == key)).next_on = next_on
        db.commit()


def dates(client):
    return {item["key"]: item["next_on"] for item in client.get("/calendar").json()["items"]}


@pytest.fixture
def home(places):  # noqa: F811
    place = places("a")
    assert place.owner.get("/calendar").json() == {"on": False, "items": []} and bell(place.owner) == []
    assert place.owner.post("/calendar").json()["on"] is True
    return place


def test_turning_it_on_rings_for_nothing_today_and_not_all_at_once(home):
    assert bell(home.owner) == []
    assert len(set(dates(home.owner).values())) == len(calendar_api.ITEMS) == 4
    before = dates(home.owner)
    move(home, "backup", TODAY + 3 * DAY)
    assert dates(home.owner.post("/calendar") and home.owner) == {**before, "backup": str(TODAY + 3 * DAY)}  # again changes nothing


def test_due_done_and_next_time(home):
    move(home, "router", TODAY)
    (item,) = bell(home.owner)
    assert item["title"] == "Look for a router update" and item["severity"] == "info" and item["page"] == "Guides"
    after = home.owner.patch("/calendar/router", json={"done": True}).json()["items"]
    assert next(one for one in after if one["key"] == "router") == {
        "key": "router", "every_days": 91, "next_on": str(TODAY + 91 * DAY), "done_on": str(TODAY)}
    assert bell(home.owner) == []
    assert "done: Look for a router update" in home.owner.get("/audit").text


def test_another_day(home):
    move(home, "access", TODAY)
    assert home.owner.patch("/calendar/access", json={"next_on": str(TODAY + 10 * DAY)}).status_code == 200
    assert bell(home.owner) == [] and dates(home.owner)["access"] == str(TODAY + 10 * DAY)
    for wrong in ({}, {"done": True, "next_on": str(TODAY)}, {"done": False}, {"next_on": str(TODAY - 2 * DAY)}, {"next_on": str(TODAY + 400 * DAY)}):
        assert home.owner.patch("/calendar/access", json=wrong).status_code == 422, wrong
    assert home.owner.patch("/calendar/something", json={"done": True}).status_code == 422


def test_it_goes_quiet_by_itself_and_never_piles_up(home):
    for key in calendar_api.ITEMS:
        move(home, key, TODAY - calendar_api.REMINDED_FOR - DAY)
    assert bell(home.owner) == [] and len(dates(home.owner)) == 4
    move(home, "backup", TODAY - 29 * DAY)
    assert len(bell(home.owner)) == 1


def test_snooze_and_dismiss_work(home):
    move(home, "backup", TODAY)
    (item,) = bell(home.owner)
    assert home.owner.post("/reminders/snooze", json={"key": item["key"], "until": str(TODAY + 7 * DAY), "today": str(TODAY)}).status_code == 204
    assert bell(home.owner) == []


def test_members_arent_told(home):
    move(home, "backup", TODAY)
    member = home.member()
    assert bell(member) == [] and member.get("/calendar").status_code == 403
    assert member.patch("/calendar/backup", json={"done": True}).status_code == 403


def test_another_workspace_has_its_own(home, places):  # noqa: F811
    other = places("b").owner
    assert other.get("/calendar").json()["on"] is False
    assert other.patch("/calendar/backup", json={"done": True}).status_code == 404
    other.post("/calendar")
    assert other.delete("/calendar").status_code == 204
    assert home.owner.get("/calendar").json()["on"] is True


def test_off_is_off(home):
    move(home, "backup", TODAY)
    assert home.owner.delete("/calendar").status_code == 204
    assert bell(home.owner) == [] and home.owner.get("/calendar").json() == {"on": False, "items": []}
