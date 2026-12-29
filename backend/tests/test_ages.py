"""Ages at 8:30 PM in New York, when the date there is a day behind the date in UTC."""

from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import ages, backup, mobile_api, mobile_checks, models, reminders, score
from tests.conftest import in_new_workspace

EVENING = datetime(2026, 12, 29, 1, 30, tzinfo=timezone.utc)
LOCAL_DATE = date(2026, 12, 28)


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "ages.db"
    backup.upgrade_file(path)
    engine = create_engine(f"sqlite:///{path}")
    with Session(engine) as session:
        in_new_workspace(session)
        yield session
    engine.dispose()


@pytest.fixture
def owner(db):
    user = models.User(email="sam@example.com", name="Sam", password_hash="x", role="owner")
    db.add(user)
    db.flush()
    return user


def ago(**time):
    return EVENING - timedelta(**time)


def test_whole_days_that_really_passed():
    assert ages.days_old(ago(days=91), EVENING) == 91
    assert ages.days_old(ago(days=90, hours=23), EVENING) == 90
    assert ages.days_old(ago(days=91).replace(tzinfo=None), EVENING) == 91  # as SQLite returns it
    assert not ages.older_than(ago(days=90, hours=23), 90, EVENING)
    assert ages.older_than(ago(days=91), 90, EVENING)


def test_a_risk_reminder_isnt_a_day_late_in_the_evening(db, owner):
    for title, days in (("Old", 91), ("Not yet", 90)):
        db.add(models.Risk(title=title, description="d", likelihood="low", impact="low",
                           status="open", updated_at=ago(days=days)))
    db.flush()
    found = [item for item in reminders.current(db, owner, LOCAL_DATE, EVENING) if item["kind"] == "risk_stale"]
    assert [item["title"] for item in found] == ["Review risk: Old"]
    assert "not updated in 91 days" in found[0]["detail"]


def test_a_checklist_reminder_isnt_a_day_late_in_the_evening(db, owner):
    for key, days in (("AC-01", 366), ("DV-01", 365)):
        db.add(models.ControlAssessment(control_key=key, title=key, status="in_place",
                                        evidence_status="not_provided", assessed_at=ago(days=days)))
    db.flush()
    found = [item for item in reminders.current(db, owner, LOCAL_DATE, EVENING) if item["kind"] == "checklist_review"]
    assert [item["title"] for item in found] == ["1 checklist answer over a year old"]


@pytest.mark.parametrize("age, recheck, stale", [
    (timedelta(days=90, hours=23), False, False),
    (timedelta(days=91), True, False),
    (timedelta(days=180, hours=23), True, False),
    (timedelta(days=181), True, True),
])
def test_devices_page_reminder_and_score_agree_about_a_phone(db, owner, monkeypatch, age, recheck, stale):
    monkeypatch.setattr(ages, "datetime", type("Clock", (), {"now": staticmethod(lambda tz: EVENING)}))
    db.add(models.ControlAssessment(control_key="AC-01", title="MFA", status="in_place",
                                    evidence_status="not_provided", assessed_at=ago(days=1)))
    phone = models.MobileDevice(name="Phone", kind="iphone")
    db.add(phone)
    db.flush()
    answers = {check.id: "done" for check in mobile_checks.checks_for("iphone")}
    db.add(models.MobileCheck(mobile_device_id=phone.id, done=len(answers), not_done=0,
                              answers=answers, checked_at=EVENING - age))
    db.flush()

    page = mobile_api._read(db, phone, owner)
    reminded = any(item["kind"] == "phone_recheck" for item in reminders.current(db, owner, LOCAL_DATE, EVENING))
    result = score.compute(db, LOCAL_DATE)

    assert (page["recheck_due"], reminded) == (recheck, recheck)
    assert (page["stale"], result.self_checks_stale == 1) == (stale, stale)
