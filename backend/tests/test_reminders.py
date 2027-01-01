import ast
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import get_args

import pytest
from sqlalchemy.orm import Session

from app import backup, email_summaries, models, reminders, schemas
from tests.conftest import in_new_workspace, make_client
from tests.databases import new_database


@pytest.fixture(autouse=True)
def no_two_step_reminders(monkeypatch):
    """They apply to everyone without two-step sign-in; test_two_step.py covers them."""
    monkeypatch.setattr(reminders, "_two_step", lambda db, user, now: [])

TODAY = date.today()
NOW = datetime.now(timezone.utc)


@pytest.fixture
def db():
    """An empty, fully migrated database of its own, so reminders are predictable."""
    engine = new_database()
    with Session(engine) as session:
        in_new_workspace(session)
        yield session
    engine.dispose()


@pytest.fixture
def sam(db):
    user = models.User(email="sam@example.com", name="Sam Rivera", password_hash="x", role="member")
    db.add(user)
    db.flush()
    return user


def action(db, title, due, owner=None, status="todo"):
    item = models.RemediationAction(title=title, due_date=due, owner=owner, status=status, priority="medium")
    db.add(item)
    db.flush()
    return item


def risk(db, title, days_ago, likelihood="medium", impact="medium", status="open"):
    item = models.Risk(title=title, description="d", likelihood=likelihood, impact=impact, status=status,
                       updated_at=NOW - timedelta(days=days_ago))
    db.add(item)
    db.flush()
    return item


def assess(db, key, days_ago, status="in_place", title=None):
    db.add(models.ControlAssessment(
        control_key=key, title=title or key, status=status, evidence_status="not_provided",
        assessed_at=NOW - timedelta(days=days_ago),
    ))
    db.flush()


def kinds(items):
    return [(item["kind"], item["title"]) for item in items]


def test_tasks_for_you_or_nobody_overdue_or_due_within_a_week(db, sam):
    overdue = action(db, "Turn on MFA", TODAY - timedelta(days=3), owner="sam rivera ")
    action(db, "Offsite backup", TODAY + timedelta(days=1), owner="SAM@example.com")
    action(db, "Label drives", TODAY)                                       # nobody's: counts
    action(db, "Someone else's", TODAY - timedelta(days=1), owner="Alex")   # not for Sam
    action(db, "Later", TODAY + timedelta(days=8), owner="Sam Rivera")      # not soon yet
    action(db, "Finished", TODAY - timedelta(days=9), owner="Sam Rivera", status="done")
    action(db, "No date", None, owner="Sam Rivera")

    items = reminders.current(db, sam, TODAY)
    assert kinds(items) == [
        ("task_overdue", "Overdue: Turn on MFA"),
        ("task_due_soon", "Due today: Label drives"),
        ("task_due_soon", "Due tomorrow: Offsite backup"),
    ]
    first = items[0]
    assert first["key"] == f"task:{overdue.id}:overdue:{overdue.due_date.isoformat()}"
    assert first["severity"] == "urgent" and first["page"] == "Remediation"
    assert "3 days ago" in first["detail"]
    assert "No owner yet" in items[1]["detail"]


def test_open_risks_not_updated_in_over_90_days(db, sam):
    critical = risk(db, "Shared admin password", 120, "high", "high")
    risk(db, "Old router", 91)
    risk(db, "Recently checked", 90)
    risk(db, "Mitigated long ago", 400, status="mitigated")

    items = reminders.current(db, sam, TODAY)
    assert kinds(items) == [
        ("risk_stale", "Review risk: Shared admin password"),
        ("risk_stale", "Review risk: Old router"),
    ]
    assert items[0]["severity"] == "urgent"   # critical and high risks are urgent
    assert items[1]["severity"] == "warning"
    assert items[0]["key"].startswith(f"risk:{critical.id}:stale:")
    assert "Critical risk, not updated in 120 days" in items[0]["detail"]


def test_a_check_up_for_answers_that_go_out_of_date(db, sam):
    assess(db, "DP-01", 90, title="Backups")               # on day 90 it isn't over 90 days old
    assess(db, "AC-01", 200, title="Admin MFA")            # not one that changes by itself
    assess(db, "DV-04", 200, status="not_assessed")
    assess(db, "NW-01", 200, status="not_applicable")
    assess(db, "PB-01", 200)                               # the other (personal) checklist
    assert reminders.current(db, sam, TODAY) == []

    assess(db, "DV-01", 100, title="Automatic updates")
    assess(db, "VC-01", 120, status="needs_improvement")
    [item] = reminders.current(db, sam, TODAY)
    assert (item["kind"], item["title"]) == ("checklist_review", "Time for a 10-minute check-up")
    assert item["detail"].startswith("2 answers from over 3 months ago")
    assert item["on"] == (NOW - timedelta(days=120)).date()

    assess(db, "AC-01", 400, title="Older")                # a newer answer to that one exists
    assert len(reminders.current(db, sam, TODAY)) == 1
    assess(db, "EM-01", 400)                               # the yearly review takes its place: one at a time
    [item] = reminders.current(db, sam, TODAY)
    assert "over a year old" in item["title"]


def test_one_reminder_for_checklist_answers_over_a_year_old(db, sam):
    assess(db, "AC-01", 400, title="Admin MFA")
    assess(db, "DV-01", 380, title="Automatic updates")
    assess(db, "DV-02", 10, title="Recent answer")
    assess(db, "DV-03", 500, status="not_assessed")       # never answered: not a review
    assess(db, "PA-01", 500)                              # the other (personal) checklist
    assess(db, "EM-01", 500, title="Old answer")
    assess(db, "EM-01", 5, title="Old answer")            # answered again since

    items = reminders.current(db, sam, TODAY)
    assert kinds(items) == [("checklist_review", "2 checklist answers over a year old")]
    assert "Admin MFA, Automatic updates." in items[0]["detail"]
    assert items[0]["page"] == "Security Assessments"


def test_backup_reminders_are_for_owners(db, sam, monkeypatch):
    monkeypatch.setattr(backup, "supported", lambda: True)
    monkeypatch.setattr(backup, "latest", lambda kind=None: None)
    assert reminders.current(db, sam, TODAY) == []           # members don't manage backups

    sam.role = "owner"
    assert kinds(reminders.current(db, sam, TODAY)) == [("backup", "Make your first backup")]

    def made(days_ago):
        return lambda kind=None: backup.BackupInfo(
            name="b.db", kind="manual", created_at=NOW - timedelta(days=days_ago), size_bytes=1, path=None,
        )

    monkeypatch.setattr(backup, "latest", made(1))
    assert reminders.current(db, sam, TODAY) == []
    monkeypatch.setattr(backup, "latest", made(5))
    items = reminders.current(db, sam, TODAY)
    assert kinds(items) == [("backup", "Time for a backup")]
    assert items[0]["detail"] == "Your last backup was 5 days ago."


def test_every_reminder_can_be_sent_and_has_words_for_the_email():
    """One missing from the response's list would break the whole bell the day it first appears."""
    tree = ast.parse(Path(reminders.__file__).read_text())
    calls = [node.args for node in ast.walk(tree) if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "_reminder"]
    kinds_made = {args[1].value for args in calls}
    pages = {args[5].value for args in calls if isinstance(args[5], ast.Constant)}
    fields = schemas.ReminderRead.model_fields
    assert len(calls) > 15 and kinds_made == set(get_args(fields["kind"].annotation))
    assert pages <= set(get_args(fields["page"].annotation))
    # These two have no words of their own: the email counts them as "other reminders".
    assert kinds_made - set(email_summaries.KIND_LABELS) == {"two_step_off", "two_step_alert"}


def test_owners_are_asked_once_a_month_whether_a_backup_is_somewhere_else(db, sam, monkeypatch):
    oldest = [20]

    def backups():
        return [backup.BackupInfo(name=f"{days}.db", kind="auto", created_at=NOW - timedelta(days=days), size_bytes=1, path=None)
                for days in (0, oldest[0])]

    def asked(today):
        return [item for item in reminders.visible(db, sam, today, NOW)[0] if item["kind"] == "backup_copy"]

    monkeypatch.setattr(backup, "supported", lambda: True)
    monkeypatch.setattr(backup, "list_backups", backups)
    assert asked(date(2026, 12, 9)) == []                     # members don't manage backups
    sam.role = "owner"
    db.commit()
    [item] = asked(date(2026, 12, 9))
    assert item["title"] == "Is there a copy of your backups somewhere else?" and item["severity"] == "info"

    reminders.dismiss(schemas.ReminderKey(key=item["key"]), db, sam)
    assert asked(date(2026, 12, 31)) == asked(date(2027, 1, 1)) == asked(date(2027, 1, 7)) == []
    assert asked(date(2027, 1, 8))                            # and again the next month

    oldest[0] = 6                                             # not in the first week of backups
    assert asked(date(2027, 1, 8)) == []
    monkeypatch.setattr(backup, "list_backups", lambda: [])   # "Make your first backup" says it already
    assert asked(date(2027, 1, 8)) == []
    oldest[0] = 20
    monkeypatch.setattr(backup, "list_backups", backups)
    monkeypatch.setattr(reminders, "backup_api_allowed", lambda db: False)  # a shared service's customers
    assert asked(date(2027, 1, 8)) == []


# -----------------------------------------
# Routes: per person dismiss, snooze and undo
# -----------------------------------------

def overdue_task_for_owner(client):
    created = client.post("/remediation", json={
        "title": "Reminder route test", "owner": "Test Owner", "priority": "high",
        "due_date": (TODAY - timedelta(days=2)).isoformat(),
    }).json()
    return f"task:{created['id']}:overdue:{created['due_date']}", created["id"]


def keys(client, today=TODAY):
    body = client.get("/reminders", params={"today": today.isoformat()}).json()
    return {item["key"] for item in body["items"]}, body["hidden"]


def test_dismiss_snooze_and_restore(client):
    key, action_id = overdue_task_for_owner(client)
    try:
        shown, hidden = keys(client)
        assert key in shown

        assert client.post("/reminders/dismiss", json={"key": key}).status_code == 204
        shown, hidden_after = keys(client)
        assert key not in shown and hidden_after == hidden + 1

        assert client.post("/reminders/restore", json={"key": key}).status_code == 204
        assert key in keys(client)[0]

        until = (TODAY + timedelta(days=2)).isoformat()
        assert client.post("/reminders/snooze", json={"key": key, "until": until}).status_code == 204
        assert key not in keys(client)[0]
        assert key not in keys(client, TODAY + timedelta(days=1))[0]
        # Back once the person's own date reaches the snooze date.
        assert key in keys(client, TODAY + timedelta(days=2))[0]

        assert client.post("/reminders/restore-all").status_code == 204
        assert key in keys(client)[0]

        # A new due date is a new reminder, even after dismissing the old one.
        client.post("/reminders/dismiss", json={"key": key})
        moved = client.patch(f"/remediation/{action_id}", json={
            "due_date": (TODAY - timedelta(days=1)).isoformat(),
        }).json()
        assert f"task:{action_id}:overdue:{moved['due_date']}" in keys(client)[0]
    finally:
        client.delete(f"/remediation/{action_id}")
        client.post("/reminders/restore-all")


def test_reminder_choices_are_per_person(client):
    key, action_id = overdue_task_for_owner(client)
    client.post("/users", json={
        "name": "Reminder Member", "email": "reminder.member@example.com",
        "temporary_password": "temporary pass 123",
    })
    try:
        client.post("/reminders/dismiss", json={"key": key})
        with make_client() as member:
            member.post("/auth/login", json={"email": "reminder.member@example.com", "password": "temporary pass 123"})
            member.post("/auth/change-password", json={
                "current_password": "temporary pass 123", "new_password": "member own passphrase",
            })
            # The task's owner is "Test Owner", so it isn't the member's task at all.
            assert key not in keys(member)[0]
            assert member.post("/reminders/restore", json={"key": key}).status_code == 204
        assert key not in keys(client)[0]   # the owner's dismissal is untouched
    finally:
        client.delete(f"/remediation/{action_id}")
        client.post("/reminders/restore-all")


def test_reminder_input_is_checked(client):
    assert client.get("/reminders", params={"today": "2001-01-01"}).status_code == 422
    assert client.post("/reminders/dismiss", json={"key": "has spaces"}).status_code == 422
    assert client.post("/reminders/dismiss", json={"key": "x" * 161}).status_code == 422
    too_far = (TODAY + timedelta(days=200)).isoformat()
    assert client.post("/reminders/snooze", json={"key": "a", "until": too_far}).status_code == 422
    past = (TODAY - timedelta(days=1)).isoformat()
    assert client.post("/reminders/snooze", json={"key": "a", "until": past}).status_code == 422


def test_snoozing_until_tomorrow_works_in_the_evening(client):
    """Their today is the server's yesterday, so their tomorrow is the server's today."""
    server = date.today()
    body = {"key": "a", "until": server.isoformat(), "today": (server - timedelta(days=1)).isoformat()}
    assert client.post("/reminders/snooze", json=body).status_code == 204
    assert client.post("/reminders/snooze", json={**body, "until": body["today"]}).status_code == 422
    # A date that can't be today anywhere is refused, so it can't stretch the limit.
    far = (server - timedelta(days=30)).isoformat()
    assert client.post("/reminders/snooze", json={**body, "today": far}).status_code == 422


def test_the_bell_uses_the_persons_clock(client):
    """The offset gets to the reminders, and one that no place has is refused."""
    assert client.get("/reminders", params={"utc_offset_minutes": -300}).status_code == 200
    assert client.get("/reminders", params={"utc_offset_minutes": 15 * 60}).status_code == 422


def test_reminders_need_sign_in():
    with make_client() as anonymous:
        assert anonymous.get("/reminders").status_code == 401
        assert anonymous.post("/reminders/dismiss", json={"key": "a"}).status_code == 401


# -----------------------------------------
# Quiet devices
# -----------------------------------------

def device(db, name, last_report_days_ago):
    item = models.Device(
        name=name, platform="macos", model="MacBook Air", os_name="macOS", os_version="27.2.1",
        token_hash=name.ljust(64, "0")[:64], paired_at=NOW - timedelta(days=30),
        last_report_at=None if last_report_days_ago is None else NOW - timedelta(days=last_report_days_ago),
    )
    db.add(item)
    db.flush()
    return item


def test_devices_that_stop_reporting_remind_owners(db, sam):
    quiet = device(db, "Old laptop", 5)
    device(db, "Daily Mac", 1)
    device(db, "Weekend Mac", 2.9)       # under 3 days: not yet
    device(db, "Never reported", None)  # paired 30 days ago, nothing since

    assert reminders.current(db, sam, TODAY) == []   # members don't manage devices

    sam.role = "owner"
    items = [item for item in reminders.current(db, sam, TODAY, NOW) if item["kind"] == "device_quiet"]
    assert [item["title"] for item in items] == [
        "Never reported hasn't reported in 30 days",
        "Old laptop hasn't reported in 5 days",
    ]
    old = items[1]
    assert old["key"] == f"device:{quiet.id}:quiet:{(NOW - timedelta(days=5)).date().isoformat()}"
    assert old["page"] == "Devices" and old["severity"] == "warning"
    assert "--schedule" in old["detail"]


def report(db, item, checks, when=NOW):
    statuses = [check[2] for check in checks]
    db.add(models.DeviceReport(
        device_id=item.id, received_at=when, collected_at=when, checker_version="0.1.0",
        os_version="27.2.1", passed=statuses.count("pass"), failed=statuses.count("fail"),
        unknown=statuses.count("unknown"),
        checks=[{"id": i, "title": t, "status": s, "evidence": "e", "fix": None} for i, t, s in checks],
    ))
    db.flush()


def failing(db, sam):
    return [item for item in reminders.current(db, sam, TODAY, NOW) if item["kind"] == "device_failing"]


def test_devices_with_failing_checks_remind_owners(db, sam):
    mac = device(db, "MacBook Neo", 0)
    report(db, mac, [("disk_encryption", "FileVault disk encryption", "fail")], when=NOW - timedelta(days=1))
    # Only the latest report counts.
    report(db, mac, [
        ("disk_encryption", "FileVault disk encryption", "pass"),
        ("firewall", "Firewall", "fail"),
        ("time_machine", "Time Machine backups", "fail"),
        ("screen_lock", "Screen lock", "unknown"),
    ])
    healthy = device(db, "Healthy Mac", 0)
    report(db, healthy, [("firewall", "Firewall", "pass")])
    device(db, "New Mac", 0)   # no report yet: nothing to say

    assert failing(db, sam) == []   # members don't manage devices

    sam.role = "owner"
    [item] = failing(db, sam)
    assert item["title"] == "MacBook Neo: 2 things to fix (Firewall, Time Machine backups)"
    assert item["severity"] == "warning" and item["page"] == "Devices"
    assert item["on"] == NOW.date()
    assert len(item["key"]) <= 160 and item["key"].startswith(f"device:{mac.id}:failing:")


def test_core_protections_failing_are_urgent_and_a_new_set_gets_a_new_key(db, sam):
    sam.role = "owner"
    mac = device(db, "MacBook Neo", 0)
    report(db, mac, [("firewall", "Firewall", "fail")], when=NOW - timedelta(hours=2))
    before = failing(db, sam)[0]

    # The same failure again keeps the key, so a dismiss sticks.
    report(db, mac, [("firewall", "Firewall", "fail")], when=NOW - timedelta(hours=1))
    assert failing(db, sam)[0]["key"] == before["key"]

    report(db, mac, [("firewall", "Firewall", "fail"), ("gatekeeper", "Gatekeeper", "fail")])
    after = failing(db, sam)[0]
    assert after["severity"] == "urgent"
    assert after["key"] != before["key"]


def test_many_failing_checks_are_summarised(db, sam):
    sam.role = "owner"
    mac = device(db, "Busy Mac", 0)
    report(db, mac, [(f"check_{n}", f"Check {n}", "fail") for n in range(5)])
    assert failing(db, sam)[0]["title"] == "Busy Mac: 5 things to fix (Check 0, Check 1, Check 2 and 2 more)"


@pytest.mark.parametrize("named", ["name", "email"])
def test_asking_someone_reaches_their_bell_and_nobody_elses(client, named):
    """What "Ask someone" on the checklist sends (AskSomeone.tsx)."""
    kim = {"email": f"kim.{named}@example.com", "name": f"Kim {named.title()}"}
    assert client.post("/users", json={**kim, "temporary_password": "temporary pass 123"}).status_code == 201
    asked = client.post("/remediation", json={
        "title": "Check: Turn on two-step sign-in", "description": "The owner asked you to look at this.", "owner": kim[named],
        "due_date": (TODAY + timedelta(days=7)).isoformat(), "priority": "medium", "status": "todo",
    })
    assert asked.status_code == 201, asked.text

    def bell(someone):
        items = someone.get("/reminders", params={"today": TODAY.isoformat()}).json()["items"]
        return [item["title"] for item in items if item["kind"] == "task_due_soon"]

    with make_client() as member:
        member.post("/auth/login", json={"email": kim["email"], "password": "temporary pass 123"})
        member.post("/auth/change-password", json={"current_password": "temporary pass 123", "new_password": "member own passphrase"})
        assert bell(member) == ["Due in 7 days: Check: Turn on two-step sign-in"]
    assert bell(client) == []
