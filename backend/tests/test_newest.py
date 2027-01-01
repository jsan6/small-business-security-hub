"""The newest row of each device, in one question (app/newest.py), and that pages don't ask more for more devices."""

import hashlib
import secrets
from datetime import timedelta

import pytest
from sqlalchemy import event
from sqlalchemy.orm import Session

from app import models, newest
from app.database import engine
from tests import databases
from tests.conftest import in_new_workspace, owner_db

NOW = models.utc_now()


def computer(db, name, *reports, user_id=None):
    """reports: (days ago, how many checks failed), in the order they're saved."""
    device = models.Device(name=name, platform="macos", model="Made up", os_name="macOS", os_version="27.0",
                           token_hash=secrets.token_hex(32), paired_by_user_id=user_id, last_report_at=NOW)
    db.add(device)
    db.flush()
    for days, failed in reports:
        when = NOW - timedelta(days=days)
        db.add(models.DeviceReport(
            device_id=device.id, received_at=when, collected_at=when, checker_version="0.1.0", os_version="27.0", passed=0, failed=failed,
            unknown=0, checks=[{"id": "firewall", "title": "Firewall", "status": "fail", "evidence": "Made up"}]))
        db.flush()
    return device.id


@pytest.fixture
def db():
    made = databases.new_database()
    with Session(made) as session:
        in_new_workspace(session)
        yield session
    made.dispose()


def reports(db, **more):
    return {number: row.failed for number, row in newest.of_each(db, models.DeviceReport.device_id, models.DeviceReport.received_at, **more).items()}


def test_the_newest_of_each_and_nothing_for_one_without_any(db):
    a = computer(db, "A", (5, 1), (0, 2), (3, 3))  # a late one, saved after the newest
    b = computer(db, "B", (2, 4))
    computer(db, "C")
    assert reports(db) == {a: 2, b: 4}


def test_the_last_saved_wins_at_the_same_moment(db):
    a = computer(db, "A", (1, 1), (1, 2))
    assert reports(db) == {a: 2}


def test_only_the_ones_asked_for(db):
    a, b = computer(db, "A", (1, 1)), computer(db, "B", (1, 2))
    assert reports(db, only=[b]) == {b: 2}
    assert reports(db, only=[]) == {}
    assert reports(db) == {a: 1, b: 2}


def test_never_another_workspaces(db):
    theirs = computer(db, "Theirs", (0, 1))
    db.commit()
    with Session(db.get_bind()) as other:
        in_new_workspace(other)
        mine = computer(other, "Mine", (0, 2))
        assert reports(other) == {mine: 2}
        assert reports(other, only=[theirs, mine]) == {mine: 2}


PAGES = ("/devices", "/mobile-devices", "/reminders", "/bad-day/noticed")


def questions(client, path) -> int:
    asked = []

    def count(*_):
        asked.append(1)

    event.listen(engine, "before_cursor_execute", count)
    try:
        assert client.get(path).status_code == 200
    finally:
        event.remove(engine, "before_cursor_execute", count)
    return len(asked)


def test_more_devices_dont_mean_more_questions(client):
    made = []

    def add(several: int) -> None:
        with owner_db() as db:
            owner = db.query(models.User).order_by(models.User.id).first()
            for number in range(several):
                computer(db, f"Counted {number}", (2, 1), (1, 1), user_id=owner.id)
                phone = models.MobileDevice(name=f"Counted {number}", kind="iphone", owner_user_id=owner.id)
                db.add(phone)
                db.flush()
                db.add(models.MobileCheck(mobile_device_id=phone.id, done=0, not_done=1, checked_by_user_id=owner.id, answers={"find_my": "not_yet"}))
                domain = models.Domain(name=f"counted-{len(made)}-{number}.example.com", verification_code=secrets.token_hex(8))
                db.add(domain)
                made.append(1)
            db.commit()

    add(2)
    for path in PAGES:
        questions(client, path)  # the first time may do a little more
    before = {path: questions(client, path) for path in PAGES}
    add(12)
    assert {path: questions(client, path) for path in PAGES} == before


def test_the_bells_names_dont_give_away_which_checks_failed(client):
    """They're stored when dismissed. A plain hash of so few checks could be tried one by one."""
    with owner_db() as db:
        owner = db.query(models.User).order_by(models.User.id).first()
        mac = computer(db, "Named", (0, 1))
        phone = models.MobileDevice(name="Named", kind="iphone", owner_user_id=owner.id)
        db.add(phone)
        db.flush()
        db.add(models.MobileCheck(mobile_device_id=phone.id, done=0, not_done=1, answers={"find_my": "not_yet"}))
        db.commit()
        starts = {f"device:{mac}:failing:": "firewall", f"phone:{phone.id}:fix:": "find_my"}
    keys = [item["key"] for item in client.get("/reminders").json()["items"]]
    for start, failed in starts.items():
        [name] = [key for key in keys if key.startswith(start)]
        assert name != start + hashlib.sha256(failed.encode()).hexdigest()[:16]
