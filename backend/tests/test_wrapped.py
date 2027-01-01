"""Security Wrapped (app/wrapped.py): a month's figures, worked out from stored data.

Most tests build a month directly on a database of their own with backdated
snapshots, actions and audit events, so the figures are exact. The route tests
check sign-in, input and that only summary figures leave the server, and the
isolation tests check one workspace's month never includes another's.
"""

from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app import auth, devices, models, reminders, tenancy, wrapped
from app.database import get_db
from app.main import app
from app.security import login_limiter
from tests.conftest import CSRF_HEADERS, in_new_workspace, make_client
from tests.databases import new_database

NOW = datetime(2026, 12, 21, 15, 0, tzinfo=timezone.utc)
UTC = timedelta(0)


def at(month: int, day: int, hour: int = 12, minute: int = 0, year: int = 2026) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=timezone.utc)


def november(db, offset=UTC) -> dict:
    return wrapped.build(db, wrapped.Month(2026, 11, offset, NOW))


@pytest.fixture
def engine():
    engine = new_database()
    yield engine
    engine.dispose()


@pytest.fixture
def db(engine):
    with Session(engine) as session:
        in_new_workspace(session)
        yield session


def snap(db, when, controls, risks, actions, devices_points=None, network_points=None, accounts_points=None):
    db.add(models.ScoreSnapshot(
        recorded_at=when, controls_points=controls, risks_points=risks, actions_points=actions,
        devices_points=devices_points, network_points=network_points, accounts_points=accounts_points,
        score=controls + risks + actions + (devices_points or 0) + (network_points or 0) + (accounts_points or 0),
    ))
    db.flush()


def event(db, when, action, entity_id, changes, actor=None):
    db.add(models.AuditEvent(
        occurred_at=when, action=action, entity_type=action.split(".")[0], entity_id=str(entity_id),
        summary="synthetic", changes=changes, actor_user_id=actor.id if actor else None,
        actor_email=actor.email if actor else None, ip_address="203.0.113.9", user_agent="synthetic agent",
    ))
    db.flush()


def done_action(db, completed_at):
    db.add(models.RemediationAction(title="Fix", status="done", priority="medium", completed_at=completed_at))
    db.flush()


def person(db, name, active=True):
    user = models.User(email=f"{name.lower()}@example.com", name=name, password_hash="x", role="member", is_active=active)
    db.add(user)
    db.flush()
    return user


# -----------------------------------------
# The figures
# -----------------------------------------

def test_a_busy_month(db):
    snap(db, at(10, 20), 30, 15, 10)     # 55 when November began, with an action overdue
    snap(db, at(11, 3), 30, 15, 15)      # 60: nothing overdue from Nov 3 (a rise of 5)
    snap(db, at(11, 10), 40, 15, 15)     # 70: the biggest rise, from controls
    snap(db, at(11, 20), 40, 20, 15)     # 75
    snap(db, at(12, 2), 50, 25, 15)      # December: not counted

    done_action(db, at(11, 5))
    done_action(db, at(10, 30))
    done_action(db, at(12, 2))

    risk = models.Risk(title="Phishing", description="d", likelihood="high", impact="high", status="mitigated")
    db.add(risk)
    db.flush()
    event(db, at(11, 12), "risk.update", risk.id, {"status": ["open", "mitigated"]})
    event(db, at(11, 13), "risk.update", risk.id, {"title": ["Phish", "Phishing"]})
    event(db, at(10, 2), "risk.update", 99, {"status": ["open", "mitigated"]})

    second = models.ControlAssessment(control_key="AC-02", title="Passwords", status="in_place",
                                      evidence_status="not_provided", assessed_at=at(11, 9))
    db.add(second)
    db.flush()
    event(db, at(11, 8), "assessment.create", 1, {"control_key": [None, "AC-01"], "status": [None, "in_place"]})
    event(db, at(11, 9), "assessment.update", second.id, {"status": ["needs_improvement", "in_place"]})
    event(db, at(11, 15), "assessment.create", 3, {"control_key": [None, "ac-01"], "status": [None, "in_place"]})

    sam, alex, gone = person(db, "Sam"), person(db, "Alex"), person(db, "Gone", active=False)
    for actor in (sam, sam, alex, gone, None):
        event(db, at(11, 18), "remediation.update", 5, {"status": ["todo", "done"]}, actor)
    event(db, at(11, 19), "remediation.update", 5, {"status": ["done", "todo"]}, alex)

    month = november(db)
    assert month["quiet"] is False
    assert (month["score_start"], month["score_end"]) == (55, 75)
    assert month["actions_completed"] == 1
    assert month["risks_mitigated"] == 1
    assert month["controls_in_place"] == 2           # AC-01 twice counts once
    assert month["biggest_win"] == {"kind": "score_rise", "rise": 10, "part": "controls", "on": date(2026, 11, 10)}
    assert (month["clear_days"], month["scored_days"]) == (28, 30)
    assert month["top_closers"] == [{"name": "Sam", "closed": 2}, {"name": "Alex", "closed": 1}]
    assert month["end_parts"] == {
        "score": 75, "controls_points": 40, "risks_points": 20, "actions_points": 15, "devices_points": None, "network_points": None, "accounts_points": None,
        "controls_max": 60, "risks_max": 25, "actions_max": 15, "devices_max": 0, "network_max": 0, "accounts_max": 0,
    }
    assert month["devices_joined_on"] is None
    assert month["complete"] is True and month["through"] == date(2026, 11, 30)


def test_a_quiet_month_is_not_an_error(db):
    # Nothing at all yet.
    empty = november(db)
    assert empty["quiet"] is True
    assert empty["score_start"] is None and empty["score_end"] is None and empty["end_parts"] is None
    assert (empty["clear_days"], empty["scored_days"]) == (0, 0)
    assert empty["biggest_win"] is None and empty["top_closers"] == []

    # A score from before, and nothing changed in November: it held.
    snap(db, at(9, 14), 40, 20, 15)
    held = november(db)
    assert held["quiet"] is True
    assert held["score_start"] == held["score_end"] == 75
    assert (held["clear_days"], held["scored_days"]) == (30, 30)
    assert held["actions_completed"] == held["risks_mitigated"] == held["controls_in_place"] == 0


def test_a_month_crossing_the_device_scoring_switch(db):
    snap(db, at(10, 1), 42, 20, 10)                       # 72 on the 3-part scale, one action overdue
    snap(db, at(11, 12), 34, 15, 15, devices_points=18)   # devices join: 82 on the 4-part scale
    snap(db, at(11, 20), 38, 15, 15, devices_points=18)   # 86: a real rise, from controls

    month = november(db)
    assert month["devices_joined_on"] == date(2026, 11, 12)
    assert (month["score_start"], month["score_end"]) == (72, 86)
    # The jump when the scale changed isn't counted as a win.
    assert month["biggest_win"] == {"kind": "score_rise", "rise": 4, "part": "controls", "on": date(2026, 11, 20)}
    assert month["end_parts"]["controls_max"] == 45 and month["end_parts"]["devices_max"] == 20
    # Follow-through is out of 15 on both scales: clear from Nov 12.
    assert (month["clear_days"], month["scored_days"]) == (19, 30)


def test_a_month_the_network_joins_the_score(db):
    snap(db, at(10, 1), 40, 20, 15, devices_points=15)                       # 90
    snap(db, at(11, 12), 32, 20, 15, devices_points=15, network_points=10)   # 92 on a new scale: not a win
    snap(db, at(11, 20), 33, 20, 15, devices_points=15, network_points=10)   # 93: this is
    month = november(db)
    assert month["network_joined_on"] == date(2026, 11, 12) and month["devices_joined_on"] is None
    assert month["biggest_win"] == {"kind": "score_rise", "rise": 1, "part": "controls", "on": date(2026, 11, 20)}
    end = month["end_parts"]
    assert (end["network_points"], end["network_max"], end["controls_max"]) == (10, 10, 35)
    assert sum(end[f"{part}_max"] for part in ("controls", "devices", "network", "risks", "actions")) == 100
    # And a rise in the network's own part is named as one.
    snap(db, at(11, 25), 33, 20, 15, devices_points=15, network_points=4)
    snap(db, at(11, 28), 33, 20, 15, devices_points=15, network_points=9)
    assert november(db)["biggest_win"]["part"] == "network"


def test_devices_joining_with_the_first_score_is_not_a_switch(db):
    snap(db, at(11, 5), 34, 15, 15, devices_points=18)
    assert november(db)["devices_joined_on"] is None


def test_without_a_rise_the_win_is_the_most_serious_risk_mitigated(db):
    snap(db, at(10, 1), 40, 20, 15)
    risks = []
    for title, likelihood, impact in [("Low one", "low", "low"), ("Big one", "high", "high"), ("Middle", "medium", "medium")]:
        item = models.Risk(title=title, description="d", likelihood=likelihood, impact=impact, status="mitigated")
        db.add(item)
        db.flush()
        risks.append(item)
        event(db, at(11, 4), "risk.update", item.id, {"status": ["in_progress", "mitigated"]})

    month = november(db)
    assert month["risks_mitigated"] == 3
    assert month["biggest_win"] == {"kind": "risk_mitigated", "title": "Big one", "level": "critical"}


def test_months_follow_the_persons_calendar(db):
    done_action(db, at(11, 30, 23, 30))   # Dec 1 for someone an hour ahead of UTC
    done_action(db, at(10, 31, 23, 30))   # Nov 1 for them

    assert november(db)["actions_completed"] == 1
    assert november(db, timedelta(hours=1))["actions_completed"] == 1
    assert november(db, timedelta(hours=-1))["actions_completed"] == 1
    ahead = wrapped.build(db, wrapped.Month(2026, 12, timedelta(hours=1), NOW))
    assert ahead["actions_completed"] == 1 and ahead["complete"] is False


def test_the_current_month_counts_up_to_today(db):
    snap(db, at(12, 1), 40, 20, 15)
    december = wrapped.build(db, wrapped.Month(2026, 12, UTC, NOW))
    assert december["complete"] is False
    assert december["through"] == date(2026, 12, 21)
    assert december["scored_days"] == 21


def test_top_closers_are_for_businesses_only(db):
    sam = person(db, "Sam")
    event(db, at(11, 18), "remediation.update", 5, {"status": ["todo", "done"]}, sam)
    assert november(db)["top_closers"] == [{"name": "Sam", "closed": 1}]

    db.add(models.WorkspaceSettings(profile="personal"))
    db.flush()
    month = november(db)
    assert month["profile"] == "personal" and month["top_closers"] == []


def device(db, name, paired_at):
    item = models.Device(name=name, platform="macos", model="MacBook Air", os_name="macOS", os_version="27.2.1",
                         token_hash=name.ljust(64, "0")[:64], paired_at=paired_at)
    db.add(item)
    db.flush()
    return item


def reports(db, item, first: datetime, count: int, skip=()):
    for n in range(count):
        when = first + timedelta(days=n)
        if when.date() in skip:
            continue
        db.add(models.DeviceReport(device_id=item.id, received_at=when, collected_at=when, checker_version="0.1.0",
                                   os_version="27.2.1", passed=1, failed=0, unknown=0, checks=[]))
    db.flush()


def test_devices_that_reported_every_day(db):
    reports(db, device(db, "Steady", at(10, 1)), at(10, 25), 40)
    reports(db, device(db, "Missed a day", at(10, 1)), at(10, 25), 40, skip={date(2026, 11, 15)})
    reports(db, device(db, "New this month", at(11, 25, 9)), at(11, 25, 10), 6)
    reports(db, device(db, "Not yet paired", at(12, 3)), at(12, 3), 3)
    # 90 reports kept, the oldest after Nov 1: whether it reported early in the month isn't known.
    reports(db, device(db, "Trimmed", at(1, 1)), at(11, 10), devices.REPORTS_KEPT_PER_DEVICE)

    assert november(db)["devices"] == {"steady": 2, "tracked": 3, "not_enough_history": 1}


# -----------------------------------------
# The reminder
# -----------------------------------------

def test_the_reminder_shows_in_the_first_week_once_there_is_history(db):
    sam = person(db, "Sam")
    assert reminders._wrapped(db, date(2027, 1, 3)) == []   # nothing to look back on yet

    snap(db, at(12, 10), 40, 20, 15)
    items = [item for item in reminders.current(db, sam, date(2027, 1, 3)) if item["kind"] == "wrapped"]
    assert len(items) == 1
    item = items[0]
    assert item["key"] == "wrapped:2026-12" and item["page"] == "Wrapped" and item["severity"] == "info"
    assert item["title"] == "Your December in security is ready"
    assert reminders._wrapped(db, date(2027, 1, 7)) != []
    assert reminders._wrapped(db, date(2027, 1, 8)) == []
    # History only from this month: nothing to look back on for last month.
    assert reminders._wrapped(db, date(2026, 12, 2)) == []


# -----------------------------------------
# The route
# -----------------------------------------

def server_today() -> date:
    # The server's date (UTC), unless it's told otherwise. Here it can already be tomorrow, or next month.
    return datetime.now(timezone.utc).date()


def this_month() -> str:
    return server_today().strftime("%Y-%m")


def test_wrapped_needs_sign_in():
    with make_client() as anonymous:
        assert anonymous.get("/wrapped", params={"month": this_month()}).status_code == 401


def test_wrapped_input_is_checked(client):
    for month in ("2026-13", "2026-1", "nov", "", "2026-11-01"):
        assert client.get("/wrapped", params={"month": month}).status_code == 422, month
    next_year = f"{server_today().year + 1}-01"
    assert client.get("/wrapped", params={"month": next_year}).status_code == 422
    assert client.get("/wrapped", params={"month": this_month(), "utc_offset_minutes": 15 * 60}).status_code == 422
    assert client.get("/wrapped").status_code == 422


def test_members_see_summary_figures_only(client):
    client.post("/users", json={
        "name": "Wrapped Member", "email": "wrapped.member@example.com", "temporary_password": "temporary pass 123",
    })
    risk = client.post("/risks", json={"title": "Wrapped risk", "description": "d", "likelihood": "high", "impact": "high"}).json()
    client.patch(f"/risks/{risk['id']}", json={"status": "mitigated"})
    try:
        with make_client() as member:
            member.post("/auth/login", json={"email": "wrapped.member@example.com", "password": "temporary pass 123"})
            member.post("/auth/change-password", json={
                "current_password": "temporary pass 123", "new_password": "member own passphrase",
            })
            response = member.get("/wrapped", params={"month": this_month()})
            assert response.status_code == 200, response.text
            body = response.json()
            assert body["risks_mitigated"] >= 1
            assert set(body) == {
                "month", "first_month", "complete", "through", "profile", "quiet", "score_start", "score_end",
                "end_parts", "devices_joined_on", "network_joined_on", "accounts_joined_on", "actions_completed", "risks_mitigated", "controls_in_place",
                "biggest_win", "clear_days", "scored_days", "devices", "top_closers",
            }
            # Never raw audit entries: no emails, addresses or browser details.
            for raw in ("@example.com", "testclient", "127.0.0.1", "actor", "ip_address", "user_agent", "summary"):
                assert raw not in response.text
    finally:
        client.delete(f"/risks/{risk['id']}")


# -----------------------------------------
# Isolation
# -----------------------------------------

def test_one_workspaces_month_never_includes_anothers(engine):
    with Session(engine) as a, Session(engine) as b:
        in_new_workspace(a)
        a.commit()
        in_new_workspace(b)
        b.commit()

        snap(a, at(10, 1), 30, 15, 15)
        a.commit()

        snap(b, at(10, 1), 10, 5, 0)
        snap(b, at(11, 10), 60, 25, 15)
        done_action(b, at(11, 5))
        secret = person(b, "Secret B person")
        event(b, at(11, 6), "risk.update", 1, {"status": ["open", "mitigated"]}, secret)
        event(b, at(11, 6), "remediation.update", 2, {"status": ["todo", "done"]}, secret)
        b.commit()

        mine = november(a)
        assert mine["quiet"] is True
        assert (mine["score_start"], mine["score_end"]) == (60, 60)
        assert mine["actions_completed"] == mine["risks_mitigated"] == 0
        assert mine["top_closers"] == [] and mine["biggest_win"] is None
        assert "Secret B" not in repr(mine)

        theirs = november(b)
        assert theirs["actions_completed"] == 1 and theirs["risks_mitigated"] == 1
        assert theirs["top_closers"] == [{"name": "Secret B person", "closed": 1}]

        # With no workspace at all, nothing is read (fail closed).
        with Session(engine) as nobody, pytest.raises(tenancy.IsolationError):
            november(nobody)


def test_isolation_through_the_api():
    """Two customers signed up on a hosted server: each sees only their own month."""
    engine = new_database()

    def isolated_db():
        with Session(engine) as db:
            yield db

    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("SECURITY_HUB_HOSTED", "1")
        patch.setenv("SIGNUP_MODE", "open")  # these tests sign up freely
        app.dependency_overrides[get_db] = isolated_db
        for limiter in (login_limiter, auth.signup_limiter):
            limiter.reset()
        try:
            with TestClient(app, headers=CSRF_HEADERS) as a, TestClient(app, headers=CSRF_HEADERS) as b:
                for client, letter in ((a, "A"), (b, "B")):
                    assert client.post("/auth/signup", json={
                        "name": f"Owner {letter}", "email": f"owner.{letter.lower()}@example.com",
                        "password": "a long and unusual passphrase",
                    }).status_code == 201

                # Only B is busy this month.
                b.post("/assessments", json={"control_key": "AC-01", "title": "secret-B MFA", "status": "in_place"})
                risk = b.post("/risks", json={"title": "secret-B risk", "description": "d", "likelihood": "high", "impact": "high"}).json()
                b.patch(f"/risks/{risk['id']}", json={"status": "mitigated"})
                task = b.post("/remediation", json={"title": "secret-B fix"}).json()
                b.patch(f"/remediation/{task['id']}", json={"status": "done"})

                theirs = b.get("/wrapped", params={"month": this_month()}).json()
                assert theirs["risks_mitigated"] == 1 and theirs["actions_completed"] == 1
                assert theirs["controls_in_place"] == 1
                assert theirs["top_closers"] == [{"name": "Owner B", "closed": 1}]

                response = a.get("/wrapped", params={"month": this_month()})
                assert response.status_code == 200
                mine = response.json()
                assert mine["risks_mitigated"] == mine["actions_completed"] == mine["controls_in_place"] == 0
                assert mine["score_end"] is None and mine["top_closers"] == []
                assert "secret-B" not in response.text and "Owner B" not in response.text
        finally:
            app.dependency_overrides.pop(get_db, None)
            for limiter in (login_limiter, auth.signup_limiter):
                limiter.reset()
            engine.dispose()
