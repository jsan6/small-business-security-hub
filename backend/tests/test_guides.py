"""Guides: progress is private, encrypted, and reminds only when asked to."""

from datetime import timedelta

import pytest
from sqlalchemy import select, text

from app import guides, models
from tests.test_network import PASSWORD, places  # noqa: F401

TODAY = models.utc_now().date()


def save(client, done=(), remind_on=None, guide="credit_freeze"):
    return client.put(f"/guides/{guide}", json={"done": list(done), "remind_on": remind_on and remind_on.isoformat()})


def bell(client):
    return [item for item in client.get(f"/reminders?today={TODAY}").json()["items"] if item["kind"] == "guide"]


@pytest.fixture
def home(places):  # noqa: F811
    return places("a")


def test_saved_and_carried_on(home):
    assert home.owner.get("/guides").json() == []
    assert save(home.owner, ["equifax"]).json()["done"] == {"equifax": TODAY.isoformat()}
    with home.db() as db:
        row = db.scalar(select(models.GuideProgress))
        row.details = {"done": {"equifax": "2026-11-02"}}
        db.commit()
    # A step keeps the day it was done, and can be taken back.
    assert save(home.owner, ["equifax", "experian"]).json()["done"] == {"equifax": "2026-11-02", "experian": TODAY.isoformat()}
    assert save(home.owner, ["experian"]).json()["done"] == {"experian": TODAY.isoformat()}
    assert len(home.owner.get("/guides").json()) == 1
    assert home.owner.delete("/guides/credit_freeze").status_code == 204 and home.owner.get("/guides").json() == []


def test_only_steps_and_dates_that_exist(home):
    assert save(home.owner, ["my password is hunter2"]).status_code == 422
    assert save(home.owner, guide="something_else").status_code == 422
    assert home.owner.put("/guides/credit_freeze", json={"done": [], "ssn": "x"}).status_code == 422
    assert save(home.owner, remind_on=TODAY - timedelta(days=2)).status_code == 422
    assert save(home.owner, remind_on=TODAY + timedelta(days=800)).status_code == 422
    assert home.owner.get("/guides").json() == []


def test_private_even_from_owners(home, places):  # noqa: F811
    member = home.member()
    save(member, ["equifax"], TODAY)
    assert home.owner.get("/guides").json() == [] and bell(home.owner) == []
    assert home.owner.delete("/guides/credit_freeze").status_code == 204
    assert member.get("/guides").json()[0]["done"]
    assert "equifax" not in home.owner.post("/workspace/export", json={"password": PASSWORD}).text
    assert "equifax" not in home.owner.get("/audit").text
    assert places("b").owner.get("/guides").json() == []


def test_encrypted(home):
    save(home.owner, ["equifax"])
    with home.db() as db:
        assert "equifax" not in str(db.execute(text("SELECT details FROM guide_progress")).all())


def test_reminds_on_the_day_and_not_forever(home):
    save(home.owner, ["equifax"], TODAY + timedelta(days=1))
    assert bell(home.owner) == []
    save(home.owner, ["equifax"], TODAY)
    (item,) = bell(home.owner)
    assert "Lift your credit freeze" in item["title"] and item["page"] == "Guides"
    with home.db() as db:
        db.scalar(select(models.GuideProgress)).remind_on = TODAY - guides.REMINDED_FOR - timedelta(days=1)
        db.commit()
    assert bell(home.owner) == []
    # An old date that's still there doesn't stop the steps from being saved.
    assert save(home.owner, ["experian"], TODAY - guides.REMINDED_FOR - timedelta(days=1)).status_code == 200
    save(home.owner, ["equifax"])
    assert bell(home.owner) == []


def test_each_guide_has_steps_and_its_own_reminder_if_it_has_one(home):
    import typing

    assert set(guides.STEPS) == set(typing.get_args(guides.Guide))
    assert set(guides.STEPS) - set(guides.REMINDERS) == {"new_phone", "we_moved"}
    save(home.owner, ["equifax"], TODAY)
    save(home.owner, ["google"], TODAY, guide="footprint")
    assert {item["title"] for item in bell(home.owner)} == {title for title, _detail in guides.REMINDERS.values()}
    assert save(home.owner, ["equifax"], guide="footprint").status_code == 422
    home.owner.delete("/guides/footprint")
    assert [one["guide"] for one in home.owner.get("/guides").json()] == ["credit_freeze"]


def test_new_phone_and_we_moved_have_ticks_but_no_reminder(home):
    for guide in ("new_phone", "we_moved"):
        assert save(home.owner, guides.STEPS[guide], guide=guide).status_code == 200
        assert save(home.owner, [guides.STEPS[guide][0]], TODAY, guide=guide).status_code == 422
        assert save(home.owner, ["equifax"], guide=guide).status_code == 422
    assert len(home.owner.get("/guides").json()) == 2
    # Nothing to say in the bell: one without words would have broken the whole bell.
    assert bell(home.owner) == []
