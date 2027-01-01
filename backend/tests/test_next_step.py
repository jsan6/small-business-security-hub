"""The Overview's one next step: the order that's written down, for the right person, and nothing they may not see."""

import re
from datetime import date, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select

from app import models, next_step, reminders, schemas
from tests.test_network import ROUTER, THIS_MAC, Place, places, thing  # noqa: F401

ORDER = Path(__file__).resolve().parents[2] / "docs" / "next-step-order.md"
TODAY = date.today()


@pytest.fixture
def home(places) -> Place:  # noqa: F811
    place = places("a")
    place.owner.patch("/workspace", json={"profile": "personal"})
    return place


def ask(client):
    answer = client.get("/next-step", params={"today": TODAY.isoformat()})
    assert answer.status_code == 200, answer.text
    return answer.json()


def everything(client):
    page = ask(client)
    return [page["step"], *page["more"]] if page["step"] else []


def found(place, client_user="owner.a@example.com"):
    """All of them, also those the page only counts."""
    with place.db() as db:
        user = db.scalar(select(models.User).where(models.User.email == client_user))
        return next_step.steps(db, user, TODAY)


def account(client, **more):
    answer = client.post("/online-accounts", json={"kind": "shopping", "name": "Made-up Shop", "two_step": "no", **more})
    assert answer.status_code == 201, answer.text
    return answer.json()["id"]


def assess(client, key, status, title="Something"):
    answer = client.post("/assessments", json={"control_key": key, "title": title, "status": status, "evidence_status": "not_provided"})
    assert answer.status_code in (200, 201), answer.text


def not_mine(client, number):
    answer = client.post("/network/devices/answers", json={"ids": [number], "answer": "not_mine"})
    assert answer.status_code in (200, 204), answer.text


# -----------------------------------------
# The order
# -----------------------------------------

def test_the_written_order_is_the_order():
    rows = re.findall(r"^\| (\d+) \| `(\w+)` \|", ORDER.read_text(), re.M)
    assert rows == [(str(number), level) for number, level in enumerate(next_step.LEVELS, 1)]


def test_every_kind_of_reminder_has_a_place():
    kinds = set(schemas.ReminderRead.model_fields["kind"].annotation.__args__)
    assert kinds == set(next_step.OF_KIND) | next_step.NOT_A_STEP
    assert not set(next_step.OF_KIND) & next_step.NOT_A_STEP


def test_one_situation_of_every_level_and_then_one_less_each_time(home, monkeypatch):
    """Everything at once. Solve what's shown, and the next level takes its place."""
    owner = home.owner
    found_things = home.scan(ROUTER, THIS_MAC, thing(30, names=["Den TV"]))
    stranger = next(d for d in found_things["devices"] if d["name"] == "Den TV")["id"]
    not_mine(owner, stranger)
    owner.patch("/network", json={"answers": {"admin_password": "no"}})
    account(owner, kind="email", name="Made-up Mail")
    task = owner.post("/remediation", json={"title": "Old task", "priority": "high", "due_date": (TODAY - timedelta(days=3)).isoformat()}).json()
    assess(owner, "PA-02", "not_in_place")

    def remind(kind, severity):
        return {"key": f"made-up:{kind}", "kind": kind, "severity": severity, "title": kind, "detail": "", "page": "Devices", "on": None}

    given = [remind("backup", "warning"), remind("app_weakness", "warning"), remind("new_sign_in", "urgent"), remind("calendar", "info")]
    real = reminders.visible
    monkeypatch.setattr(reminders, "visible", lambda *a, **k: (
        [item for item in real(*a, **k)[0] if item["kind"] == "task_overdue"] + given, 0))

    def level():
        return found(home)[0]["level"]

    assert level() == "now"
    given.pop(2)
    assert level() == "open"  # the stranger on the network
    for step in ("block", "wifi_password", "reconnect"):
        owner.patch(f"/network/devices/{stranger}", json={"steps": {step: True}})
    assert level() == "accounts"  # a device has reported, so "first" doesn't come up: tested below
    owner.patch(f"/online-accounts/{owner.get('/online-accounts').json()['accounts'][0]['id']}", json={"two_step": "app"})
    assert level() == "router"
    owner.patch("/network", json={"answers": {"admin_password": "yes"}})
    assert level() == "late"
    owner.delete(f"/remediation/{task['id']}")
    assert level() == "repair"
    given.pop(1)
    assert level() == "gaps"
    assess(owner, "PA-02", "in_place")
    assert level() == "questions"
    monkeypatch.setitem(next_step.score.BASELINES, "personal", ("PA-02",))
    assert level() == "soon"
    given.pop(0)
    assert level() == "small"
    given.clear()
    assert found(home) == [] and ask(owner) == {"step": None, "more": [], "left": 0}


def test_a_first_device_comes_before_accounts_and_questions(home):
    account(home.owner, kind="email")
    with home.db() as db:
        db.delete(db.scalar(select(models.Device)))
        db.commit()
    assert everything(home.owner)[0]["key"] == "step:first-device"
    assert [step["level"] for step in found(home)][:2] == ["first", "accounts"]
    phone = home.owner.post("/mobile-devices", json={"kind": "iphone", "name": "Made-up phone"})
    assert phone.status_code == 201, phone.text
    assert "step:first-device" not in [step["key"] for step in found(home)]


def test_your_email_comes_before_the_accounts_it_can_reset(home):
    account(home.owner, name="Made-up Bank", kind="bank", importance="high")
    account(home.owner, name="Made-up Mail", kind="email", importance="low")
    account(home.owner, name="Made-up Shop")
    titles = [step["title"] for step in found(home) if step["level"] == "accounts"]
    assert titles == ["Turn on two-step sign-in for Made-up Mail", "Turn on two-step sign-in", "Turn on two-step sign-in for Made-up Bank"]
    assert [step["level"] for step in found(home) if step["title"].endswith("Made-up Shop")] == ["small"]


@pytest.mark.parametrize(("profile", "mine", "other"), [("personal", "PA-03", "AC-02"), ("business", "AC-02", "PA-03")])
def test_a_household_and_a_business_each_get_their_own_checklist(home, profile, mine, other):
    for key in (mine, other):
        assess(home.owner, key, "not_in_place")
    home.owner.patch("/workspace", json={"profile": profile})
    assert [step["control"] for step in found(home) if step["level"] == "gaps"] == [mine]


def test_a_gap_with_a_plan_isnt_suggested_again(home):
    assess(home.owner, "PA-03", "needs_improvement")
    assess(home.owner, "PA-04", "not_in_place")
    assert [step["control"] for step in found(home) if step["level"] == "gaps"] == ["PA-04", "PA-03"]
    home.owner.post("/remediation", json={"title": "Plan", "priority": "low", "control_key": "PA-04"})
    assert [step["control"] for step in found(home) if step["level"] == "gaps"] == ["PA-03"]


# -----------------------------------------
# Who sees what, and putting it away
# -----------------------------------------

def test_a_member_gets_nothing_about_the_network_computers_or_someone_elses_accounts(home):
    page = home.scan(ROUTER, THIS_MAC, thing(30, names=["Den TV"]))
    stranger = next(d for d in page["devices"] if d["name"] == "Den TV")["id"]
    not_mine(home.owner, stranger)
    home.owner.patch("/network", json={"answers": {"admin_password": "no"}})
    account(home.owner, name="Owner’s secret shop", kind="email")
    sam = home.member()
    account(sam, name="Sam’s own mail", kind="email")

    assert {"network_not_mine", "router"} <= {step["kind"] for step in found(home)}
    mine = found(home, "m@example.com")
    assert not [step for step in mine if step["page"] in ("Network", "Domain check")]
    assert not {"network_not_mine", "router", "network_start", "device_failing", "device_quiet"} & {step["kind"] for step in mine}
    assert "secret shop" not in str(mine) and "Den TV" not in str(mine)
    assert [step["title"] for step in mine if step["kind"] == "account_two_step"] == ["Turn on two-step sign-in for Sam’s own mail"]
    # And the other way round: an owner sees Sam's account on the list, but isn't told to change it.
    assert "Sam’s own mail" not in str(found(home))


def test_another_workspace_changes_nothing(places):  # noqa: F811
    a, b = places("a"), places("b")
    account(b.owner, name="B’s mail", kind="email")
    assert "B’s mail" in str(ask(b.owner)) and "B’s mail" not in str(ask(a.owner))


def test_not_now_puts_it_away_for_this_person_until_then(home):
    account(home.owner, kind="email", name="Made-up Mail")
    first = ask(home.owner)["step"]
    assert first["kind"] == "account_two_step"
    until = TODAY + timedelta(days=7)
    answer = home.owner.post("/reminders/snooze", json={"key": first["key"], "until": until.isoformat(), "today": TODAY.isoformat()})
    assert answer.status_code == 204, answer.text
    assert first["key"] not in [step["key"] for step in found(home)]
    with home.db() as db:
        user = db.scalar(select(models.User).where(models.User.email == "owner.a@example.com"))
        assert first["key"] in [step["key"] for step in next_step.steps(db, user, until)]


def test_what_the_bell_put_away_stays_away(home):
    key = next(step["key"] for step in found(home) if step["kind"] == "two_step_off")
    home.owner.post("/reminders/dismiss", json={"key": key})
    assert key not in [step["key"] for step in found(home)]


def test_every_key_can_be_put_away(home):
    """The snooze button takes only simple keys, so every step has to have one."""
    home.scan(ROUTER, THIS_MAC)
    home.owner.patch("/network", json={"answers": {"admin_password": "no", "updates": "no", "wifi_security": "no"}})
    account(home.owner)
    assess(home.owner, "PA-03", "not_in_place")
    assess(home.owner, "MY OWN ITEM", "not_in_place")
    steps = found(home)
    assert len(steps) > 6 and len({step["key"] for step in steps}) == len(steps)
    for step in steps:
        schemas.ReminderKey(key=step["key"])


def test_it_shows_five_more_and_counts_the_rest(home):
    for number in range(9):
        account(home.owner, kind="email", name=f"Mail {number}")
    page = ask(home.owner)
    assert len(page["more"]) == 5 and page["left"] == len(found(home)) - 6 > 0


def test_asking_changes_nothing(home):
    with home.db() as db:
        before = [(table.name, db.execute(table.select()).all()) for table in models.Base.metadata.sorted_tables if table.name != "sessions"]
    ask(home.owner)
    with home.db() as db:
        after = [(table.name, db.execute(table.select()).all()) for table in models.Base.metadata.sorted_tables if table.name != "sessions"]
    assert before == after
