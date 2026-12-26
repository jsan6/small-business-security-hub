"""Usage counts: what's counted, that nothing else is stored, and that only
the server's admin sees them, as totals across workspaces."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import sessionmaker

from app import auth, backup, devices, manage, mobile_checks, models, tenancy, usage
from app.database import get_db
from app.main import app
from app.security import login_limiter
from tests.conftest import CSRF_HEADERS
from tests.test_devices import REPORT

PASSWORD = "a long and unusual passphrase"
LIMITERS = (login_limiter, auth.signup_limiter, devices.pairing_limiter, usage.usage_limiter)


def account(letter: str, profile: str) -> dict:
    return {
        "name": f"Owner {letter}", "email": f"owner.{letter.lower()}@example.com",
        "password": PASSWORD, "profile": profile,
    }


def new_client():
    return TestClient(app, headers=CSRF_HEADERS)


@pytest.fixture
def server(tmp_path, monkeypatch):
    """Workspace A (the admin's, personal) and workspace B (business, with a member)."""
    path = tmp_path / "usage.db"
    backup.upgrade_file(path)
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    Session = sessionmaker(bind=engine, autoflush=False)

    def isolated_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    monkeypatch.setenv("SECURITY_HUB_HOSTED", "1")
    monkeypatch.setenv("SIGNUP_MODE", "open")  # these tests sign up freely
    monkeypatch.setattr(manage, "SessionLocal", Session)
    app.dependency_overrides[get_db] = isolated_db
    for limiter in LIMITERS:
        limiter.reset()
    try:
        with new_client() as admin, new_client() as owner, new_client() as member:
            assert admin.post("/auth/signup", json=account("A", "personal")).status_code == 201
            assert manage.set_admin("owner.a@example.com", True) == 0
            assert owner.post("/auth/signup", json=account("B", "business")).status_code == 201
            owner.post("/users", json={
                "name": "Member B", "email": "member.b@example.com", "temporary_password": "temporary pass 123",
            })
            member.post("/auth/login", json={"email": "member.b@example.com", "password": "temporary pass 123"})
            member.post("/auth/change-password", json={
                "current_password": "temporary pass 123", "new_password": "member own password",
            })
            yield {"admin": admin, "owner": owner, "member": member, "Session": Session}
    finally:
        app.dependency_overrides.pop(get_db, None)
        for limiter in LIMITERS:
            limiter.reset()
        engine.dispose()


def workspace_of(server, email: str) -> int:
    with server["Session"]() as db, tenancy.unscoped(db):
        return db.scalar(select(models.User.workspace_id).where(models.User.email == email))


def events(server) -> list[tuple[str, int]]:
    """(event, workspace_id) for every stored event, oldest first."""
    with server["Session"]() as db, tenancy.unscoped(db):
        return [(e.event, e.workspace_id) for e in db.scalars(select(models.UsageEvent).order_by(models.UsageEvent.id))]


def names(server) -> list[str]:
    return [event for event, _ in events(server)]


def totals(client) -> dict:
    response = client.get("/admin/usage")
    assert response.status_code == 200, response.text
    return {item["event"]: item for item in response.json()["events"]}


def answers(kind="iphone"):
    return {check.id: "done" for check in mobile_checks.checks_for(kind)}


# -----------------------------------------
# What's counted
# -----------------------------------------

def test_each_counted_action_is_recorded_once_for_its_workspace(server):
    owner = server["owner"]
    assert owner.post("/assets", json={"name": "Office laptop", "asset_type": "Laptop"}).status_code == 201

    code = owner.post("/devices/pairing-codes").json()["code"]
    with new_client() as device:
        assert device.post("/devices/pair", json={"code": code, "report": REPORT}).status_code == 201

    phone = owner.post("/mobile-devices", json={"name": "Work iPhone", "kind": "iphone"}).json()
    assert owner.post(f"/mobile-devices/{phone['id']}/checks", json={"answers": answers()}).status_code == 201

    task = owner.post("/remediation", json={"title": "Turn on MFA"}).json()
    owner.patch(f"/remediation/{task['id']}", json={"status": "done"})

    control = owner.post("/assessments", json={"control_key": "AC-01", "title": "MFA", "status": "not_in_place"}).json()
    owner.patch(f"/assessments/{control['id']}", json={"status": "in_place"})

    b = workspace_of(server, "owner.b@example.com")
    assert events(server) == [
        ("asset_added", b), ("computer_paired", b), ("phone_added", b),
        ("phone_check_finished", b), ("task_done", b), ("control_in_place", b),
    ]


def test_only_real_changes_count(server):
    owner = server["owner"]
    # Created already done or in place: counted once.
    done = owner.post("/remediation", json={"title": "Done already", "status": "done"}).json()
    control = owner.post("/assessments", json={"control_key": "AC-02", "title": "x", "status": "in_place"}).json()
    # Saving again without a change isn't a new one.
    assert owner.patch(f"/remediation/{done['id']}", json={"status": "done", "description": "still done"}).status_code == 200
    task = owner.post("/remediation", json={"title": "Open"}).json()
    owner.patch(f"/remediation/{task['id']}", json={"status": "in_progress"})
    assert owner.patch(f"/assessments/{control['id']}", json={"status": "in_place", "notes": "still"}).status_code == 200
    assert names(server) == ["task_done", "control_in_place"]
    # Moved away and back: that's a second move.
    owner.patch(f"/assessments/{control['id']}", json={"status": "needs_improvement"})
    owner.patch(f"/assessments/{control['id']}", json={"status": "in_place"})
    assert names(server).count("control_in_place") == 2


def test_a_failed_request_counts_nothing(server):
    owner = server["owner"]
    assert owner.post("/assets", json={"name": ""}).status_code == 422
    assert owner.patch("/remediation/9999", json={"status": "done"}).status_code == 404
    with new_client() as device:
        assert device.post("/devices/pair", json={"code": "AAAA-AAAA", "report": REPORT}).status_code == 400
    assert events(server) == []


def test_the_browser_can_send_its_three_events(server):
    member = server["member"]
    for event in ("guide_started", "phone_check_started", "phone_check_started", "guide_finished"):
        assert member.post("/usage", json={"event": event}).status_code == 204
    assert names(server) == ["guide_started", "phone_check_started", "phone_check_started", "guide_finished"]


def test_the_guide_counts_once_per_workspace(server):
    for client in (server["owner"], server["member"], server["owner"]):
        client.post("/usage", json={"event": "guide_started"})
        client.post("/usage", json={"event": "guide_finished"})
    server["admin"].post("/usage", json={"event": "guide_started"})
    counted = totals(server["admin"])
    assert (counted["guide_started"]["total"], counted["guide_started"]["workspaces"]) == (2, 2)
    assert (counted["guide_finished"]["total"], counted["guide_finished"]["workspaces"]) == (1, 1)


@pytest.mark.parametrize("body", [
    {"event": "asset_added"},          # the server counts these itself
    {"event": "task_done"},
    {"event": "anything"},
    {"event": "guide_started", "page": "Devices"},  # nothing else is accepted
    {"event": "guide_started", "user_id": 1},
    {},
])
def test_the_browser_cant_send_anything_else(server, body):
    assert server["member"].post("/usage", json=body).status_code == 422
    assert events(server) == []


def test_signed_out_visitors_cant_send_events(server):
    with new_client() as visitor:
        assert visitor.post("/usage", json={"event": "guide_started"}).status_code == 401
    assert events(server) == []


def test_the_browser_events_are_limited_per_person(server):
    codes = [server["member"].post("/usage", json={"event": "phone_check_started"}).status_code for _ in range(61)]
    assert codes[:60] == [204] * 60 and codes[60] == 429
    assert len(events(server)) == 60


def test_nothing_but_the_event_and_time_is_stored(server):
    columns = {column.name for column in models.UsageEvent.__table__.columns}
    assert columns == {"id", "workspace_id", "event", "created_at"}


# -----------------------------------------
# Reading them: the admin only, as totals
# -----------------------------------------

def test_owners_members_and_visitors_cant_see_usage(server):
    for client in (server["owner"], server["member"]):
        assert client.get("/admin/usage").status_code == 404
    with new_client() as visitor:
        assert visitor.get("/admin/usage").status_code == 401


def test_the_admin_sees_totals_recent_counts_and_weekly_trends(server):
    owner, admin = server["owner"], server["admin"]
    for name in ("Laptop", "Desktop", "Tablet"):
        owner.post("/assets", json={"name": f"Secret {name}", "asset_type": "Laptop"})
    admin.post("/assets", json={"name": "Admin laptop", "asset_type": "Laptop"})
    # One of B's was 20 days ago, one 100 days ago.
    with server["Session"]() as db, tenancy.unscoped(db):
        first, second = db.scalars(select(models.UsageEvent.id).order_by(models.UsageEvent.id).limit(2)).all()
        now = models.utc_now()
        db.execute(update(models.UsageEvent).where(models.UsageEvent.id == first).values(created_at=now - timedelta(days=100)))
        db.execute(update(models.UsageEvent).where(models.UsageEvent.id == second).values(created_at=now - timedelta(days=20)))
        db.commit()

    body = admin.get("/admin/usage").json()
    assets = {item["event"]: item for item in body["events"]}["asset_added"]
    assert (assets["total"], assets["workspaces"]) == (4, 2)
    assert (assets["last_7_days"], assets["last_30_days"]) == (2, 3)
    assert len(body["week_starts"]) == 8 and len(assets["weekly"]) == 8
    assert assets["weekly"][-1] == 2 and assets["weekly"][-3] == 1 and sum(assets["weekly"]) == 3

    # Every event is listed, even with nothing counted yet.
    assert [item["event"] for item in body["events"]] == list(usage.EVENTS)
    assert all(item["total"] == 0 for item in body["events"] if item["event"] != "asset_added")


def test_the_admin_never_sees_a_workspaces_records(server):
    owner = server["owner"]
    owner.patch("/workspace", json={"name": "Acme Ltd"})
    owner.post("/assets", json={"name": "Secret laptop", "asset_type": "Laptop"})
    owner.post("/mobile-devices", json={"name": "Secret iPhone", "kind": "iphone"})
    text = server["admin"].get("/admin/usage").text
    for secret in ("Acme", "Secret", "owner.b", "member.b", "workspace_id"):
        assert secret not in text


def test_usage_events_belong_to_their_workspace(server):
    """Scoped like the rest of a workspace's data, so they go with it when it's deleted."""
    assert models.UsageEvent in tenancy.SCOPED_MODELS
    server["owner"].post("/assets", json={"name": "Laptop", "asset_type": "Laptop"})
    a = workspace_of(server, "owner.a@example.com")
    b = workspace_of(server, "owner.b@example.com")
    for workspace, expected in ((a, []), (b, ["asset_added"])):
        with server["Session"]() as db:
            tenancy.use_workspace(db, workspace)
            assert [e.event for e in db.scalars(select(models.UsageEvent))] == expected
