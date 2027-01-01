"""The online accounts' part of the security score: what counts, and that it gives nothing away."""

from datetime import date

import pytest
from sqlalchemy import delete, select

from app import account_score, models, online_accounts, score
from tests.conftest import owner_db
from tests.test_network import Place, places  # noqa: F401
from tests.test_wrapped import at, db, engine, november, snap  # noqa: F401

GOOD = {"importance": "normal", "two_step": "app", "recovery": "yes", "codes_saved": "yes"}


def of(*changes):
    return account_score.work_out([{**GOOD, **change} for change in changes])


@pytest.fixture
def home(places) -> Place:  # noqa: F811
    place = places("a")
    with place.db() as session:
        session.add(models.ControlAssessment(control_key="AC-01", title="MFA", status="in_place", evidence_status="not_provided"))
        session.commit()
    return place


def add(client, name="Made-up", **more):
    answer = client.post("/online-accounts", json={"kind": "bank", "name": name, **more})
    assert answer.status_code == 201, answer.text
    return answer.json()["id"]


def current(client):
    return client.get("/overview").json()["score"]


def test_each_answer_is_worth_what_the_guide_says():
    assert of({}, {}, {}) == 100
    assert of(*[{"two_step": "no", "recovery": "no"}] * 3) == 0
    for kind, points in {"app": 5, "key": 5, "text": 3.8, "on": 3.8, "email": 3.5}.items():
        assert of(*[{"two_step": kind}] * 3) == round(20 * points), kind
    assert of(*[{"recovery": "no"}] * 3) == of(*[{"codes_saved": "no"}] * 3) == 80
    assert set(account_score.TWO_STEP) | {"unknown"} == set(online_accounts.TwoStep.__args__)
    assert set(account_score.WEIGHT) == set(online_accounts.Importance.__args__)


def test_not_checked_yet_never_costs_anything():
    assert of({}, {}, {}, {"two_step": "unknown", "recovery": "unknown", "codes_saved": "unknown"}) == 100
    assert of({}, {}, {"recovery": "unknown", "codes_saved": "unknown"}) == 100
    # Codes that don't exist without two-step sign-in aren't held against anyone twice.
    assert of({}, {}, {"two_step": "no", "codes_saved": "no"}) == of({}, {}, {"two_step": "no", "codes_saved": "unknown"}) == 79


def test_important_accounts_weigh_more():
    bad = {"two_step": "no", "recovery": "no"}
    assert of({}, {}, {**bad, "importance": "high"}) < of({}, {}, bad) < of({}, {}, {**bad, "importance": "low"})


def test_no_number_until_three_are_answered():
    assert of() is None and of({}, {}) is None
    assert of({}, {}, {"two_step": "unknown"}) is None
    assert of({}, {}, {"two_step": "no"}) is not None


def test_a_tenth_counts_and_only_controls_makes_room(home):
    for _ in range(2):
        add(home.owner, two_step="app", recovery="yes", codes_saved="yes")
    before = current(home.owner)
    assert (before["accounts_points"], before["accounts_max"]) == (None, 0)
    third = add(home.owner, two_step="app", recovery="yes", codes_saved="yes")
    after = current(home.owner)
    assert (after["accounts_points"], after["accounts_max"], after["controls_max"]) == (10, 10, before["controls_max"] - 10)
    assert after["score"] == sum(after[f"{part}_points"] or 0 for part in ("controls", "devices", "network", "accounts", "risks", "actions"))
    home.owner.patch(f"/online-accounts/{third}", json={"two_step": "no"})
    assert current(home.owner)["accounts_points"] == 8
    home.owner.delete(f"/online-accounts/{third}")
    assert current(home.owner) == before


def test_each_change_is_in_the_history_without_anyone_opening_the_overview(client):
    with owner_db() as session:  # other tests share this workspace
        session.execute(delete(models.ScoreSnapshot))
        session.commit()
    client.post("/assessments", json={"control_key": "DV-01", "title": "Updates", "status": "in_place"})
    for _ in range(3):
        number = add(client, two_step="app", recovery="yes", codes_saved="yes")
    client.patch(f"/online-accounts/{number}", json={"two_step": "no"})
    client.delete(f"/online-accounts/{number}")
    with owner_db() as session:
        kept = [one.accounts_points for one in session.scalars(select(models.ScoreSnapshot).order_by(models.ScoreSnapshot.id))]
    assert kept == [None, 10, 8, None]


def test_everyone_sees_the_same_points_and_nothing_more(home):
    sam = home.member()
    for two_step in ("app", "no", "text"):
        add(home.owner, name="Owner bank", two_step=two_step)
    mine, theirs = current(home.owner), current(sam)
    assert mine == theirs and mine["accounts_points"] is not None
    assert {key for key in theirs if "account" in key} == {"accounts_points", "accounts_max"}
    assert sam.get("/online-accounts").json()["accounts"] == []


def test_another_workspace_doesnt_move_yours(home, places):  # noqa: F811
    b = places("b")
    before = current(home.owner)
    for _ in range(3):
        add(b.owner, two_step="no")
    assert current(home.owner) == before


def test_wrapped_says_when_accounts_joined(db):  # noqa: F811
    snap(db, at(10, 1), 40, 20, 15, devices_points=15)
    for when, controls in ((at(11, 12), 32), (at(11, 20), 33)):
        snap(db, when, controls, 20, 15, devices_points=15, accounts_points=10)
    month = november(db)
    assert month["accounts_joined_on"] == date(2026, 11, 12) and month["network_joined_on"] is None
    assert month["biggest_win"] == {"kind": "score_rise", "rise": 1, "part": "controls", "on": date(2026, 11, 20)}
    assert (month["end_parts"]["accounts_points"], month["end_parts"]["accounts_max"], month["end_parts"]["controls_max"]) == (10, 10, 35)


def test_every_combination_adds_up_to_100():
    for combination in range(8):
        most = score.maxes(*(bool(combination & bit) for bit in (1, 2, 4)))
        assert sum(most.values()) == 100 and min(most.values()) >= 0
    assert score.maxes(True, True, True)["controls"] == 25
