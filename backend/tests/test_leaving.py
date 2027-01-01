"""The leaving checklist: for owners of a business, complete before it's finished, and discreet."""

import json

import pytest
from sqlalchemy import select, text

from app import leaving, models, sealing
from tests.test_network import places  # noqa: F401

LAST = "Robin Made-up"


@pytest.fixture
def work(places):  # noqa: F811
    place = places("a")
    assert place.owner.patch("/workspace", json={"profile": "business"}).status_code == 200
    return place


def person(place, name=LAST, email="robin@example.com"):
    made = place.owner.post("/users", json={"name": name, "email": email, "temporary_password": "temporary pass 123"})
    assert made.status_code == 201, made.text
    return made.json()["id"]


def begin(place, **who):
    made = place.owner.post("/leaving", json=who)
    assert made.status_code == 201, made.text
    return made.json()


def do(place, number, **change):
    return place.owner.patch(f"/leaving/{number}", json=change)


def all_steps(place, number):
    for step in leaving.STEPS:
        assert do(place, number, step=step, state="done").status_code == 200


def test_from_start_to_finish(work):
    robin = person(work)
    work.owner.post("/online-accounts", json={"kind": "bank", "name": "Payroll portal", "user_id": robin})
    work.owner.post("/mobile-devices", json={"name": "Robin's phone", "kind": "iphone", "owner_user_id": robin})
    item = begin(work, user_id=robin)
    assert (item["name"], item["can_sign_in"], item["steps"], item["finished_at"]) == (LAST, True, {}, None)
    assert item["accounts"] == ["Payroll portal"] and item["phones"] == ["Robin's phone"]
    assert robin not in [one["id"] for one in work.owner.get("/leaving").json()["people"]]

    after = do(work, item["id"], step="email", state="done").json()
    assert after["steps"]["email"] == {"state": "done", "on": str(models.utc_now().date())}
    assert do(work, item["id"], step="email", state="open").json()["steps"] == {}
    assert do(work, item["id"], step="doors", state="not_needed").json()["steps"]["doors"]["state"] == "not_needed"

    all_steps(work, item["id"])
    refused = do(work, item["id"], finished=True)
    assert refused.status_code == 409 and "Turn off their sign-in" in refused.json()["detail"]
    assert work.owner.patch(f"/users/{robin}", json={"is_active": False}).status_code == 200
    assert do(work, item["id"], finished=True).json()["finished_at"]
    assert do(work, item["id"], step="email", state="open").status_code == 409  # finished: open it again first
    assert do(work, item["id"], finished=False).json()["finished_at"] is None


def test_whats_still_open_is_named(work):
    item = begin(work, name=" Sam from the shop ")
    assert item["name"] == "Sam from the shop" and item["can_sign_in"] is None and item["user_id"] is None
    for step in leaving.STEPS[:-1]:
        do(work, item["id"], step=step, state="done")
    refused = do(work, item["id"], finished=True)
    assert refused.status_code == 409 and refused.json()["detail"] == "Still open: Tell the others."
    do(work, item["id"], step=leaving.STEPS[-1], state="not_needed")
    assert do(work, item["id"], finished=True).status_code == 200


def test_the_list_outlives_the_account(work):
    robin = person(work)
    item = begin(work, user_id=robin)
    assert work.owner.delete(f"/users/{robin}").status_code == 204
    (left,) = work.owner.get("/leaving").json()["items"]
    assert (left["name"], left["user_id"], left["can_sign_in"]) == (LAST, None, False)
    all_steps(work, item["id"])
    assert do(work, item["id"], finished=True).status_code == 200


def test_one_open_list_per_person(work):
    robin = person(work)
    first = begin(work, user_id=robin)
    assert work.owner.post("/leaving", json={"user_id": robin}).status_code == 409
    all_steps(work, first["id"])
    work.owner.patch(f"/users/{robin}", json={"is_active": False})
    do(work, first["id"], finished=True)
    begin(work, user_id=robin)
    assert do(work, first["id"], finished=False).status_code == 409


def test_what_isnt_allowed(work, monkeypatch):
    me = work.owner.get("/auth/me").json()["id"]
    assert work.owner.post("/leaving", json={"user_id": me}).status_code == 422
    assert work.owner.post("/leaving", json={"user_id": 999999}).status_code == 404
    item = begin(work, name="Sam")
    for body in ({}, {"name": " "}, {"name": "x" * 121}, {"name": "Sam", "user_id": me}, {"name": "Sam", "password": "x"}):
        assert work.owner.post("/leaving", json=body).status_code == 422, body
    for body in ({}, {"step": "email"}, {"state": "done"}, {"step": "other", "state": "done"}, {"step": "email", "state": "done", "finished": True}):
        assert do(work, item["id"], **body).status_code == 422, body
    monkeypatch.setattr(leaving, "MOST", 1)
    assert work.owner.post("/leaving", json={"name": "Kim"}).status_code == 422
    assert work.owner.delete(f"/leaving/{item['id']}").status_code == 204
    assert work.owner.get("/leaving").json()["items"] == []


def test_only_owners_and_only_a_business(work):
    item = begin(work, name="Sam")
    member = work.member()
    assert member.get("/leaving").status_code == 403
    assert member.post("/leaving", json={"name": "Kim"}).status_code == 403
    assert member.patch(f"/leaving/{item['id']}", json={"finished": True}).status_code == 403
    assert member.delete(f"/leaving/{item['id']}").status_code == 403
    work.owner.patch("/workspace", json={"profile": "personal"})
    assert work.owner.get("/leaving").status_code == 404
    assert work.owner.post("/leaving", json={"name": "Kim"}).status_code == 404


def test_another_workspace_cant_see_or_touch_it(places):  # noqa: F811
    a, b = places("a"), places("b")
    for place in (a, b):
        place.owner.patch("/workspace", json={"profile": "business"})
    robin = person(a)
    item = begin(a, user_id=robin)
    assert b.owner.get("/leaving").json() == {"items": [], "people": []}
    assert do(b, item["id"], step="email", state="done").status_code == 404
    assert b.owner.delete(f"/leaving/{item['id']}").status_code == 404
    assert b.owner.post("/leaving", json={"user_id": robin}).status_code == 404


def test_who_is_leaving_is_encrypted_and_not_in_the_log(work):
    member = work.member()
    robin = person(work)
    item = begin(work, user_id=robin)
    do(work, item["id"], step="money", state="done")
    begin(work, name="Sam Made-up")
    with work.db() as db:
        stored = [str(value) for value in db.execute(text("SELECT details FROM leavings")).scalars()]
        events = list(db.scalars(select(models.AuditEvent).where(models.AuditEvent.action.like("leaving.%"))))
        said = json.dumps([[event.action, event.summary, event.changes, event.entity_id] for event in events])
    assert all(sealing.MARK in value and "Made-up" not in value for value in stored) and len(stored) == 2
    assert "Made-up" not in said and f"Leaving checklist {item['id']}, done: Bank and payments" in said
    shown = member.get("/audit?category=leaving")
    assert "Made-up" not in shown.text
