"""What would raise the score: the promised number is the one you get when you really do it."""

import random
from dataclasses import replace
from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app import models, score, score_up
from tests.test_devices import REPORT
from tests.test_next_step import account, assess, home  # noqa: F401  (a fixture)
from tests.test_network import Place, places  # noqa: F401

LATE = (date.today() - timedelta(days=10)).isoformat()


def overview(client) -> dict:
    answer = client.get("/overview")
    assert answer.status_code == 200, answer.text
    return answer.json()


def phone(client, name="Made-up phone", left=3) -> int:
    number = client.post("/mobile-devices", json={"name": name, "kind": "iphone"}).json()["id"]
    check(client, number, left)
    return number


def check(client, number, left=0):
    answers = {item["id"]: "done" for item in client.get("/mobile-devices/checks").json()["iphone"]}
    for key in list(answers)[:left]:
        answers[key] = "not_yet"
    assert client.post(f"/mobile-devices/{number}/checks", json={"answers": answers}).status_code in (200, 201)


def task(client, title="Made-up to-do") -> int:
    return client.post("/remediation", json={"title": title, "priority": "low", "status": "todo", "due_date": LATE}).json()["id"]


def risk(client, title="Made-up risk", much="high") -> int:
    return client.post("/risks", json={"title": title, "description": "x", "likelihood": much, "impact": much, "status": "open"}).json()["id"]


def finish(home: Place, thing: dict, made: dict) -> None:
    """Do it, the way a person would."""
    client, kind = home.owner, thing["kind"]
    if kind in ("control", "question"):
        assess(client, thing["control"], "in_place")
    elif kind == "account":
        assert client.patch(f"/online-accounts/{made[thing['name']]}", json={"two_step": "app"}).status_code == 200
    elif kind == "late":
        assert client.patch(f"/remediation/{made[thing['name']]}", json={"status": "done"}).status_code == 200
    elif kind == "risk":
        assert client.patch(f"/risks/{made[thing['name']]}", json={"status": "mitigated"}).status_code == 200
    elif kind == "phone":
        check(client, made[thing["name"]])
    elif kind == "computer":
        good = [{**one, "status": "pass"} if one["status"] == "fail" else one for one in REPORT["checks"]]
        answer = home.mac("/devices/reports", {**REPORT, "checks": good, "summary": {"pass": 2, "fail": 0, "unknown": 1}})
        assert answer.status_code in (200, 201), answer.text


def test_doing_them_gives_exactly_that_score_until_nothing_is_left(home):  # noqa: F811
    """Every kind, one round after another: after each round the score is what the page said it would be."""
    client = home.owner
    assess(client, "PA-01", "not_in_place")
    assess(client, "PA-02", "needs_improvement")
    made = {name: account(client, name=name) for name in ("Shop one", "Shop two", "Shop three")}
    made |= {"Made-up phone": phone(client), "Late one": task(client, "Late one"), "Late two": task(client, "Late two")}
    made |= {"Big risk": risk(client, "Big risk"), "Small risk": risk(client, "Small risk", "low")}
    kinds = set()
    for _ in range(40):
        page = overview(client)
        if not page["up"]["things"]:
            break
        assert page["score"]["score"] + sum(thing["gain"] for thing in page["up"]["things"]) == page["up"]["score"]
        assert all(thing["gain"] > 0 for thing in page["up"]["things"]) and len(page["up"]["things"]) <= 3
        for thing in page["up"]["things"]:
            kinds.add(thing["kind"])
            finish(home, thing, made)
        assert overview(client)["score"]["score"] == page["up"]["score"]
    assert kinds == {"account", "phone", "computer", "late", "risk", "control", "question"}
    assert overview(client)["score"]["score"] >= 99


def test_no_score_no_promise(home):  # noqa: F811
    page = overview(home.owner)
    assert page["score"] is None and page["up"] is None


def test_your_email_comes_before_an_account_that_adds_as_much(home):  # noqa: F811
    client = home.owner
    for key in score.PERSONAL_CONTROL_KEYS:
        assess(client, key, "in_place")
    account(client, name="Shop", importance="high")
    account(client, name="Mail", kind="email", importance="high")
    account(client, name="Other shop", importance="high")
    assert [thing["name"] for thing in overview(client)["up"]["things"] if thing["kind"] == "account"][0] == "Mail"


def test_a_member_is_only_told_what_is_theirs(home):  # noqa: F811
    """Never that somebody else's account has no two-step sign-in."""
    client, member = home.owner, home.member()
    for key in score.PERSONAL_CONTROL_KEYS:
        assess(client, key, "in_place")
    for name in ("PRIVATE one", "PRIVATE two", "PRIVATE three"):
        account(client, name=name)
    phone(client, "PRIVATE phone")
    mine = phone(member, "My phone", left=6)
    theirs = member.get("/overview")
    assert "PRIVATE" not in theirs.text and "Study Mac" not in theirs.text
    assert [(thing["kind"], thing["name"]) for thing in theirs.json()["up"]["things"]] == [("phone", "My phone")]
    check(member, mine)
    assert overview(member)["up"]["things"] == []
    assert {thing["kind"] for thing in overview(client)["up"]["things"]} <= {"account", "computer", "phone"}


def test_all_done_offers_nothing_and_says_so(home):  # noqa: F811
    client = home.owner
    for key in score.PERSONAL_CONTROL_KEYS:
        assess(client, key, "in_place")
    good = [{**one, "status": "pass"} for one in REPORT["checks"]]
    home.mac("/devices/reports", {**REPORT, "checks": good, "summary": {"pass": 3, "fail": 0, "unknown": 0}})
    assert overview(client)["up"] == {"score": 100, "things": []}


def test_a_question_somebody_added_has_its_own_title(home):  # noqa: F811
    client = home.owner
    for key in score.PERSONAL_CONTROL_KEYS:
        assess(client, key, "in_place")
    assess(client, "MY-01", "not_in_place", "Shred old letters")
    found = overview(client)["up"]["things"]
    assert ("control", "MY-01", "Shred old letters") in [(thing["kind"], thing["control"], thing["name"]) for thing in found]


@pytest.mark.parametrize("seed", range(20))
def test_any_home_the_number_is_the_real_scoring(home, seed):  # noqa: F811
    """Made-up facts of every size: what's promised is what work_out() says with exactly those things done."""
    dice = random.Random(seed)
    known = score.Facts(
        controls={key: dice.choice(["in_place", "needs_improvement", "not_in_place", "not_assessed", "not_applicable"])
                  for key in score.PERSONAL_CONTROL_KEYS} | {"PA-01": "in_place"},
        computers={}, phones={}, phones_stale=0, network=dice.choice([None, dice.randint(0, 100)]), accounts={}, risks={}, overdue=frozenset())
    with home.db() as db:
        found = score_up.best(db, db.scalar(select(models.User).where(models.User.email == "owner.a@example.com")), known)
    now = score.work_out(known).score
    after = replace(known, controls={**known.controls, **{thing["control"]: "in_place" for thing in found["things"]}})
    assert found["score"] == score.work_out(after).score >= now
    assert found["things"] or now == score.work_out(replace(known, controls={
        key: status if status == "not_applicable" else "in_place" for key, status in known.controls.items()})).score or not any(
        score.work_out(replace(known, controls={**known.controls, key: "in_place"})).score > now
        for key, status in known.controls.items() if status != "not_applicable")
