"""Why the score changed: taken from what was saved in the same moment, and nothing is guessed."""
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app import models
from app.score import history
from app.score_story import reasons
from tests.test_network import Place, places  # noqa: F401


@pytest.fixture
def place(places) -> Place:  # noqa: F811
    return places("a")


@pytest.fixture
def client(place):
    return place.owner


def last(client):
    """The reasons for the newest change."""
    return client.get("/overview").json()["history"][-1]["why"]


def answer(client, key="AC-01", title="Admin accounts use two-step sign-in", status="in_place"):
    made = client.post("/assessments", json={"control_key": key, "title": title, "status": status, "evidence_status": "customer_reported"})
    assert made.status_code in (200, 201), made.text
    return made.json()


def one(part, gain, did, name=None, control=None, status=None):
    return {"part": part, "gain": gain, "did": did, "name": name, "control": control, "status": status}


def test_an_answer_a_risk_and_a_task(client):
    answer(client, status="not_in_place")
    client.get("/overview")
    answer(client, key="AC-02", title="Staff: all of them", status="in_place")
    (why,) = last(client)
    assert why["part"] == "controls" and why["gain"] > 0
    assert (why["did"], why["control"], why["name"], why["status"]) == ("create", "AC-02", "Staff: all of them", "in_place")

    risk = client.post("/risks", json={"title": 'The "old" laptop', "description": "d", "likelihood": "high", "impact": "high"}).json()
    assert last(client) == [one("risks", -10, "create", 'The "old" laptop', status="open")]
    client.patch(f"/risks/{risk['id']}", json={"status": "mitigated"})
    assert last(client) == [one("risks", 10, "update", 'The "old" laptop', status="mitigated")]

    yesterday = (date.today() - timedelta(days=2)).isoformat()
    task = client.post("/remediation", json={"title": "Call the bank", "due_date": yesterday}).json()
    assert last(client) == [one("actions", -5, "create", "Call the bank", status="todo")]
    client.patch(f"/remediation/{task['id']}", json={"status": "done"})
    assert last(client) == [one("actions", 5, "update", "Call the bank", status="done")]


def test_something_deleted_is_not_named_again(client):
    answer(client)
    last(client)
    risk = client.post("/risks", json={"title": "A private matter", "description": "d", "likelihood": "high", "impact": "high"}).json()
    last(client)
    client.delete(f"/risks/{risk['id']}")
    assert last(client) == [one("risks", 10, "delete")]


def test_a_day_that_went_by_made_a_task_late(client, place):
    answer(client)
    client.post("/remediation", json={"title": "Call the bank", "due_date": (date.today() + timedelta(days=30)).isoformat()})
    client.get("/overview")
    with place.db() as db:
        # As if it was made long ago, and its date has just passed.
        for event in db.scalars(select(models.AuditEvent)):
            event.occurred_at -= timedelta(hours=1)
        for point in db.scalars(select(models.ScoreSnapshot)):
            point.recorded_at -= timedelta(hours=1)
        db.scalars(select(models.RemediationAction)).one().due_date = date.today() - timedelta(days=3)
        db.commit()
    assert last(client) == [one("actions", -5, "late")]


def test_the_other_checklist(client):
    answer(client, status="not_in_place")
    answer(client, key="PA-01", title="Email", status="in_place")
    last(client)
    client.patch("/workspace", json={"profile": "personal"})
    (why,) = last(client)
    assert (why["part"], why["did"], why["name"]) == ("controls", "switched", None)


def test_devices_the_network_and_accounts_are_never_named(client, place):
    answer(client)
    last(client)
    now = datetime.now(timezone.utc)
    with place.db() as db:
        base = db.scalars(select(models.ScoreSnapshot).order_by(models.ScoreSnapshot.id.desc())).first()
        whole = dict(score=50, controls_points=base.controls_points, risks_points=20, actions_points=15)
        for minutes, (devices, network, accounts) in enumerate([(None, None, None), (10, None, None), (14, None, None), (14, 5, 5), (14, 4, 7)], 1):
            db.add(models.ScoreSnapshot(recorded_at=now + timedelta(minutes=minutes), devices_points=devices, network_points=network, accounts_points=accounts, **whole))
        db.commit()
        points = history(db, 30)
        found = reasons(db, points)
        said = [found[point.id] for point in points[-4:]]
    assert said == [
        [one("devices", 0, "joined")],
        [one("devices", 4, None)],
        [one("network", 0, "joined"), one("accounts", 0, "joined")],
        [one("accounts", 2, None), one("network", -1, None)],
    ]


def test_another_workspaces_log_is_never_read(places):  # noqa: F811
    mine, other = places("a").owner, places("b").owner
    answer(mine)
    answer(other, title="Somebody else's")
    last(mine), last(other)
    risk = {"description": "d", "likelihood": "high", "impact": "high"}
    mine.post("/risks", json={"title": "Mine", **risk})
    other.post("/risks", json={"title": "Somebody else's risk", **risk})
    assert last(mine) == [one("risks", -10, "create", "Mine", status="open")]
    assert "Somebody" not in mine.get("/overview").text


def test_no_history_and_one_point(client):
    assert client.get("/overview").json()["history"] == []
    answer(client)
    assert [point["why"] for point in client.get("/overview").json()["history"]] == [[]]
