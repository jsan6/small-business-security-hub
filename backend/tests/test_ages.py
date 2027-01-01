"""Ages at 8:30 PM in New York, when the date there is a day behind the date in UTC."""

from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy.orm import Session

from app import ages, email_summaries, mobile_api, mobile_checks, models, reminders, score
from tests.conftest import in_new_workspace
from tests.databases import new_database

EVENING = datetime(2026, 12, 29, 1, 30, tzinfo=timezone.utc)
LOCAL_DATE = date(2026, 12, 28)


@pytest.fixture
def db():
    engine = new_database()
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


# -----------------------------------------
# A shared server in UTC, in the evening in New York
# -----------------------------------------

def test_a_task_due_today_doesnt_lower_the_score_early_on_a_shared_server(db, owner, monkeypatch):
    monkeypatch.setenv("SECURITY_HUB_HOSTED", "1")
    db.add(models.ControlAssessment(control_key="AC-01", title="t", status="in_place"))
    db.add(models.RemediationAction(title="Due today", priority="low", status="todo", due_date=LOCAL_DATE))
    db.flush()
    assert score.compute(db, now=EVENING).overdue_actions == 0
    # The day has ended everywhere at noon UTC. Then it's overdue for everyone.
    noon = datetime(2026, 12, 29, 12, tzinfo=timezone.utc)
    assert score.compute(db, now=noon - timedelta(minutes=1)).overdue_actions == 0
    assert score.compute(db, now=noon).overdue_actions == 1


def test_at_home_the_computers_own_date_counts(monkeypatch):
    monkeypatch.delenv("SECURITY_HUB_HOSTED", raising=False)
    just_after_midnight = datetime(2026, 12, 29, 0, 1).astimezone()  # wherever this computer is
    assert ages.shared_today(just_after_midnight) == date(2026, 12, 29)
    assert ages.shared_today() in (date.today(), date.today() - timedelta(days=1))  # midnight may pass in between


def test_the_months_last_evening_counts_for_that_month(db, owner):
    """8:30 PM on December 31 in New York is already January in UTC."""
    db.add(models.ScoreSnapshot(score=50, controls_points=1, risks_points=1, actions_points=1,
                                recorded_at=datetime(2027, 1, 1, 1, 30, tzinfo=timezone.utc)))
    db.flush()
    new_year = date(2027, 1, 1)
    morning = datetime(2027, 1, 1, 14, tzinfo=timezone.utc)

    def ready(offset):
        found = reminders.current(db, owner, new_year, morning, timedelta(hours=offset))
        return any(item["kind"] == "wrapped" for item in found)

    assert ready(-5)
    assert not ready(0) and not ready(1)  # in London and Paris it was already January


def test_the_weekly_email_uses_the_persons_clock_too(db, owner):
    """Monday, February 1 in New York. The only history is from the evening before, their January."""
    db.add(models.ScoreSnapshot(score=50, controls_points=1, risks_points=1, actions_points=1,
                                recorded_at=datetime(2027, 2, 1, 1, 30, tzinfo=timezone.utc)))
    db.flush()
    morning = datetime(2027, 2, 1, 14, tzinfo=timezone.utc)

    def says_so(zone):
        pref = models.EmailPreference(user_id=owner.id, time_zone=zone)
        label = email_summaries.KIND_LABELS["wrapped"][0]
        summary = email_summaries.build(db, owner, pref, morning)
        return any(line.label == label for section in summary.sections for line in section[3])

    assert says_so("America/New_York")
    assert not says_so("Europe/Paris")
