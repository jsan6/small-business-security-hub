"""“I think I got hacked”: signing out everywhere else, what Security Hub noticed, and saved progress (app/bad_day.py)."""

import json
from datetime import timedelta

import pytest
from sqlalchemy import select, text, update

from app import bad_day, database, models, sealing, tenancy
from tests.test_email_codes import PASSWORD, Session, browser, change, post  # noqa: F401
from tests.test_password_reset import EMAIL, fresh_limits, idle, olive, sign_in, stranger, turn_on_two_step  # noqa: F401

TOLD = "Your Security Hub account was signed out on other devices"
SAM = {"name": "Sam", "email": "sam@example.com", "temporary_password": "temporary pass 123"}


@pytest.fixture(autouse=True)
def fresh():
    bad_day.sign_out_limiter.reset()
    yield
    bad_day.sign_out_limiter.reset()


@pytest.fixture
def sam(olive):  # noqa: F811
    """Someone else in the same workspace."""
    assert olive.post("/users", json=SAM).status_code == 201
    with browser() as client:
        assert sign_in(client, SAM["temporary_password"], SAM["email"]).status_code == 200
        changed = client.post("/auth/change-password", json={"current_password": SAM["temporary_password"], "new_password": PASSWORD})
        assert changed.status_code == 200
        yield client


def sign_out(client):
    return client.post("/auth/sign-out-others")


# -----------------------------------------
# Sign out everywhere else
# -----------------------------------------

def test_it_ends_the_others_and_keeps_this_browser(olive, stranger, sam):  # noqa: F811
    assert sign_in(stranger, PASSWORD).status_code == 200

    answer = sign_out(olive)

    assert (answer.status_code, answer.json()) == (200, {"signed_out": 1})
    assert olive.get("/auth/me").status_code == 200
    assert stranger.get("/auth/me").status_code == 401
    assert sam.get("/auth/me").status_code == 200  # someone else's sessions aren't touched
    assert sign_out(olive).json() == {"signed_out": 0}


def test_it_changes_nothing_about_signing_in(olive, stranger):  # noqa: F811
    _key, recovery = turn_on_two_step(olive)
    sign_out(olive)
    assert sign_in(stranger, PASSWORD).json() == {"two_step_required": True}
    assert stranger.post("/auth/login/two-step", json={"code": recovery[0]}).status_code == 200


def test_it_is_audited_and_emailed_without_the_address_of_anyone(olive, post):  # noqa: F811
    sign_out(olive)
    idle()
    message = post.sent[-1]
    assert (message["Subject"], message["To"]) == (TOLD, EMAIL)
    text = message.get_content()
    assert "http" not in text and "testclient" not in text
    assert "auth.sign_out_others" in [entry["action"] for entry in olive.get("/audit").json()["items"]]


def test_an_address_that_isnt_confirmed_gets_no_email(olive, post, Session):  # noqa: F811
    change(Session, models.User, email_confirmed_at=None)
    sent = len(post.sent)
    assert sign_out(olive).status_code == 200
    idle()
    assert len(post.sent) == sent


def test_at_most_five_an_hour(olive, stranger):  # noqa: F811
    assert [sign_out(olive).status_code for _ in range(5)] == [200] * 5
    sign_in(stranger, PASSWORD)
    refused = sign_out(olive)
    assert refused.status_code == 429 and int(refused.headers["retry-after"]) > 0
    assert stranger.get("/auth/me").status_code == 200  # it really did nothing


def test_both_need_you_to_be_signed_in(stranger):  # noqa: F811
    assert sign_out(stranger).status_code == 401
    assert stranger.get("/bad-day/noticed").status_code == 401


# -----------------------------------------
# What Security Hub noticed
# -----------------------------------------

def add_events(Session, email, *events):  # noqa: F811
    with Session() as db, tenancy.unscoped(db):
        user = db.scalar(select(models.User).where(models.User.email == email))
        for event in events:
            days = event.pop("days_ago", 1)
            db.add(models.LoginEvent(user_id=user.id, workspace_id=user.workspace_id, device_type="phone",
                                     occurred_at=models.utc_now() - timedelta(days=days), **event))
        db.commit()


def test_it_counts_this_persons_last_30_days(olive, Session):  # noqa: F811
    before = olive.get("/bad-day/noticed").json()
    add_events(
        Session, EMAIL,
        {"outcome": "success", "new_device": True, "browser": "Safari", "os": "iOS"},
        {"outcome": "wrong_password"}, {"outcome": "rate_limited"}, {"outcome": "wrong_code"},
        {"outcome": "success", "new_device": True, "browser": "Old one", "days_ago": 31},
        {"outcome": "wrong_password", "days_ago": 31},
    )
    seen = olive.get("/bad-day/noticed").json()

    assert seen["days"] == 30
    assert [event["browser"] for event in seen["new_devices"]][:1] == ["Safari"]
    assert len(seen["new_devices"]) == len(before["new_devices"]) + 1
    assert seen["wrong_passwords"] == before["wrong_passwords"] + 2
    assert seen["wrong_codes"] == before["wrong_codes"] + 1


def test_changes_say_whether_you_made_them(olive, sam):  # noqa: F811
    turn_on_two_step(olive)
    assert [(c["action"], c["by_you"]) for c in olive.get("/bad-day/noticed").json()["changes"]] == [("auth.two_step_on", True)]

    [member] = [person for person in olive.get("/users").json() if person["email"] == SAM["email"]]
    assert [(c["action"], c["by_you"]) for c in sam.get("/bad-day/noticed").json()["changes"]] == [("auth.password_change", True)]
    assert olive.post(f"/users/{member['id']}/reset-password", json={"temporary_password": "another temporary 456"}).status_code == 200
    with browser() as again:
        sign_in(again, "another temporary 456", SAM["email"])
        again.post("/auth/change-password", json={"current_password": "another temporary 456", "new_password": PASSWORD + "!"})
        changes = [(c["action"], c["by_you"]) for c in again.get("/bad-day/noticed").json()["changes"]]
    assert ("user.password_reset", False) in changes


def test_an_owner_sees_nothing_of_anyone_elses(olive, sam, Session):  # noqa: F811
    mine = olive.get("/bad-day/noticed").json()
    add_events(Session, SAM["email"], {"outcome": "success", "new_device": True, "browser": "Sam's"}, {"outcome": "wrong_password"})
    [member] = [person for person in olive.get("/users").json() if person["email"] == SAM["email"]]
    added = olive.post("/mobile-devices", json={"name": "Sam's phone", "kind": "iphone", "owner_user_id": member["id"]})
    assert added.status_code == 201, added.text

    assert olive.get("/bad-day/noticed").json() == mine
    theirs = sam.get("/bad-day/noticed").json()
    assert "Sam's" in [event["browser"] for event in theirs["new_devices"]]
    assert theirs["devices"] == [{"name": "Sam's phone", "kind": "phone", "to_fix": None, "checked_at": None}]


def test_devices_say_when_they_were_last_checked(olive, Session):  # noqa: F811
    with Session() as db, tenancy.unscoped(db):
        user = db.scalar(select(models.User).where(models.User.email == EMAIL))
        now = models.utc_now()
        for name, reported in {"Desk Mac": now - timedelta(days=12), "New Mac": None}.items():
            device = models.Device(workspace_id=user.workspace_id, name=name, platform="macos", model="Mac", os_name="macOS",
                                   os_version="26", token_hash=name, paired_by_user_id=user.id, last_report_at=reported)
            db.add(device)
            db.flush()
            for failed in (4, 2) if reported else ():
                db.add(models.DeviceReport(workspace_id=user.workspace_id, device_id=device.id, received_at=reported,
                                           collected_at=reported, checker_version="1", os_version="26",
                                           passed=1, failed=failed, unknown=0, checks_stored=[]))
        db.commit()

    desk, new = olive.get("/bad-day/noticed").json()["devices"]
    assert (desk["name"], desk["kind"], desk["to_fix"]) == ("Desk Mac", "computer", 2)  # the newest report
    assert desk["checked_at"] is not None
    assert (new["name"], new["to_fix"], new["checked_at"]) == ("New Mac", None, None)


# -----------------------------------------
# Saved progress
# -----------------------------------------

MONEY = {"happened": ["money", "email"], "accounts": ["google"], "can_sign_in": "no", "in_us": True,
         "marks": {"bank-call": "done", "money-notes": "skipped"}}


def save(client, **changes):
    return client.put("/bad-day", json={**MONEY, **changes})


def test_it_carries_on_where_you_stopped_on_another_device(olive, stranger):  # noqa: F811
    assert olive.get("/bad-day").json() is None
    saved = save(olive)
    assert saved.status_code == 200
    sign_in(stranger, PASSWORD)
    there = stranger.get("/bad-day").json()
    assert there == saved.json()
    assert there["finished_at"] is None and there["unreadable"] is False
    assert {step: mark["as"] for step, mark in there["answers"]["marks"].items()} == MONEY["marks"]
    assert there["answers"]["happened"] == MONEY["happened"]


def test_a_step_keeps_the_time_it_was_done(olive, monkeypatch):  # noqa: F811
    first = save(olive).json()["answers"]["marks"]
    later = models.utc_now() + timedelta(hours=2)
    monkeypatch.setattr(models, "utc_now", lambda: later)
    second = save(olive, marks={"bank-call": "done", "money-notes": "done"}, finished=True).json()
    marks = second["answers"]["marks"]
    assert marks["bank-call"] == first["bank-call"]
    assert marks["money-notes"]["as"] == "done" and marks["money-notes"]["at"] > first["money-notes"]["at"]
    assert second["finished_at"] is not None and second["started_at"] < second["changed_at"]
    assert save(olive).json()["finished_at"] is None  # carrying on again


def test_nobody_else_sees_it_owners_included(olive, sam):  # noqa: F811
    assert save(sam).status_code == 200
    assert olive.get("/bad-day").json() is None
    assert olive.delete("/bad-day").status_code == 204  # only ever their own
    assert sam.get("/bad-day").json()["answers"] is not None

    def download(who, path):
        got = who.post(path, json={"password": PASSWORD})
        assert got.status_code == 200, path  # a refusal would say nothing about what's in it
        return got.text

    everything = download(olive, "/workspace/export")
    assert "bad_day" not in everything and "bank-call" not in everything
    found_at = {path: olive.get(path).text for path in ("/audit", "/overview", "/users")}
    found_at |= {path: download(olive, path) for path in ("/audit/export.csv", "/account/export")}
    for path, found in found_at.items():
        assert "bank-call" not in found and "bad_day" not in found.replace('"bad_days": []', ""), path

    assert "bank-call" not in olive.get("/reminders").text  # what it may say is tested below

    assert "bank-call" in download(sam, "/account/export")  # it is in their own download


def test_starting_isnt_in_the_audit_log(olive):  # noqa: F811
    """At home, an owner could be the person someone is afraid of."""
    before = olive.get("/audit").json()["items"]
    save(olive)
    olive.delete("/bad-day")
    assert olive.get("/audit").json()["items"] == before


def test_the_answers_are_encrypted(olive, Session):  # noqa: F811
    save(olive)
    with Session() as db:
        [row] = db.execute(text("SELECT * FROM bad_days")).mappings()
        assert sealing.is_sealed(json.loads(row["answers"]) if isinstance(row["answers"], str) and row["answers"][0] == '"' else row["answers"])
        assert "bank-call" not in str(dict(row)) and "money" not in str(dict(row))


def test_if_it_cant_be_read_it_says_so_and_can_be_started_again(olive, Session):  # noqa: F811
    save(olive)
    change(Session, models.BadDay, answers_stored="shd1.1.AAAA")
    broken = olive.get("/bad-day").json()
    assert broken["unreadable"] is True and broken["answers"] is None
    assert olive.delete("/bad-day").status_code == 204
    assert save(olive).json()["unreadable"] is False


@pytest.mark.parametrize("wrong", [
    {"note": "my password is hunter2"},
    {"happened": ["my password is hunter2"]},
    {"accounts": ["hunter2"]},
    {"marks": {"My password is hunter2": "done"}},
    {"marks": {"bank-call": "hunter2"}},
    {"marks": {"bank-call-" + "x" * 40: "done"}},
])
def test_theres_nowhere_to_type_a_secret(olive, wrong):  # noqa: F811
    assert save(olive, **wrong).status_code == 422
    assert olive.get("/bad-day").json() is None


def test_it_is_gone_after_30_days_and_not_before(olive, sam, Session, monkeypatch):  # noqa: F811
    monkeypatch.setattr(database, "SessionLocal", Session)
    save(olive)
    save(sam)

    def left():
        with Session() as db, tenancy.unscoped(db):
            return len(db.scalars(select(models.BadDay.id)).all())

    def age(email, **ago):
        with Session() as db, tenancy.unscoped(db):
            user_id = db.scalar(select(models.User.id).where(models.User.email == email))
            db.execute(update(models.BadDay).where(models.BadDay.user_id == user_id).values(changed_at=models.utc_now() - timedelta(**ago)))
            db.commit()

    age(EMAIL, days=29, hours=23)
    age(SAM["email"], days=30, minutes=1)
    assert sam.get("/bad-day").json() is None  # even before the hourly job
    assert (left(), bad_day.clean_up(), left()) == (2, 1, 1)
    assert olive.get("/bad-day").json() is not None


def test_starting_again_after_30_days_is_a_new_one(olive, Session):  # noqa: F811
    old = save(olive).json()
    change(Session, models.BadDay, started_at=models.utc_now() - timedelta(days=40), changed_at=models.utc_now() - timedelta(days=31))
    new = save(olive, marks={}).json()
    assert new["answers"]["marks"] == {} and new["started_at"] >= old["started_at"]


def test_removing_someone_removes_it(olive, sam, Session):  # noqa: F811
    save(sam)
    [member] = [person for person in olive.get("/users").json() if person["email"] == SAM["email"]]
    assert olive.delete(f"/users/{member['id']}").status_code == 204
    with Session() as db, tenancy.unscoped(db):
        assert db.scalars(select(models.BadDay.id)).all() == []


def test_saving_needs_you_signed_in_and_from_the_app(olive, stranger):  # noqa: F811
    assert save(stranger).status_code == 401
    assert stranger.get("/bad-day").status_code == 401
    olive.headers.pop("X-Requested-With")
    assert save(olive).status_code == 403


# -----------------------------------------
# What an owner is told
# -----------------------------------------

def told(owner):
    return [item for item in owner.get("/reminders").json()["items"] if item["kind"] == "bad_day"]


def at_home(olive):
    assert olive.patch("/workspace", json={"profile": "personal"}).status_code == 200


def test_at_work_the_owner_sees_three_facts_and_the_person_is_told_so_first(olive, sam):  # noqa: F811
    assert sam.get("/bad-day/who-knows").json() == {"names": ["Olive"], "choice": "always"}
    assert told(olive) == []
    assert save(sam, tell_owner=False).json()["owner_told"] is True  # at work it isn't a choice

    [started] = told(olive)
    assert started["title"] == "Sam started “I think I got hacked”" and started["severity"] == "urgent"
    save(sam, finished=True)
    [finished] = told(olive)
    assert finished["title"] == "Sam finished “I think I got hacked”"
    assert finished["key"] != started["key"]  # so it shows even if the first was dismissed
    for item in (started, finished):
        for answer in ("bank", "money", "google", "email"):
            assert answer not in json.dumps(item).lower()
    assert told(sam) == []
    sam.delete("/bad-day")
    assert told(olive) == []


def test_at_home_the_person_decides_and_nothing_is_chosen_for_them(olive, sam):  # noqa: F811
    at_home(olive)
    assert sam.get("/bad-day/who-knows").json() == {"names": ["Olive"], "choice": "ask"}
    assert save(sam).status_code == 422  # never decided in silence
    assert sam.get("/bad-day").json() is None

    assert save(sam, tell_owner=False).json()["owner_told"] is False
    assert told(olive) == []
    save(sam, tell_owner=True)  # a stray later value doesn't undo a "no"
    assert told(olive) == []

    sam.delete("/bad-day")
    assert save(sam, tell_owner=True).json()["owner_told"] is True
    assert len(told(olive)) == 1


def test_switching_to_a_business_doesnt_reveal_a_no(olive, sam):  # noqa: F811
    at_home(olive)
    save(sam, tell_owner=False)
    olive.patch("/workspace", json={"profile": "business"})
    save(sam)
    assert told(olive) == []


def test_the_only_owner_isnt_reported_to_anyone(olive, sam):  # noqa: F811
    assert olive.get("/bad-day/who-knows").json() == {"names": [], "choice": "nobody"}
    assert save(olive).json()["owner_told"] is False
    assert told(olive) == [] and told(sam) == []


def test_members_arent_told_about_each_other(olive, sam):  # noqa: F811
    save(sam)
    kim = {"name": "Kim", "email": "kim@example.com", "temporary_password": "temporary pass 456"}
    olive.post("/users", json=kim)
    with browser() as client:
        sign_in(client, kim["temporary_password"], kim["email"])
        client.post("/auth/change-password", json={"current_password": kim["temporary_password"], "new_password": PASSWORD})
        assert client.get("/bad-day/who-knows").json()["names"] == ["Olive"]
        assert told(client) == []


def test_another_workspaces_owner_isnt_told(olive, sam, stranger):  # noqa: F811
    save(sam)
    other = {"name": "Other", "email": "other@example.com", "password": PASSWORD, "profile": "business"}
    assert stranger.post("/auth/signup", json=other).status_code == 201
    assert told(stranger) == [] and stranger.get("/bad-day/who-knows").json()["names"] == []
    assert len(told(olive)) == 1
