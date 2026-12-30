"""“I think I got hacked”: signing out everywhere else, and what Security Hub noticed (app/bad_day.py)."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app import bad_day, models, tenancy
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
