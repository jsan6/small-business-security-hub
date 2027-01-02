"""Deleting a workspace, leaving one, downloading your data, and the public
privacy facts.

Two workspaces, A and B, each with data in every table. A is deleted (or one
of its members leaves); B must be exactly as it was.
"""

import json
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app import auth, backup, deletion, devices, domains_api, invites, manage, models, tenancy
from app.database import get_db
from app.feedback import feedback_limiter
from app.main import app
from app.security import login_limiter
from tests.conftest import CSRF_HEADERS
from tests.databases import new_database
from tests.test_devices import REPORT
from tests.test_isolation import PASSWORD, NoNetwork, _fill

LIMITERS = (
    login_limiter, auth.signup_limiter, devices.pairing_limiter, invites.invite_limiter,
    feedback_limiter, deletion.confirm_limiter,
)
SECRETS = ("password_hash", "token_hash", "code_hash", "unsubscribe_hashes")


def new_client():
    return TestClient(app, headers=CSRF_HEADERS)


def _seed_the_rest(Session, workspace_id: int, user_id: int, domain_id: int, phone_id: int) -> None:
    """Rows for the tables the API can't fill without a network or a clock."""
    now = datetime.now(timezone.utc)
    with Session() as db:
        tenancy.use_workspace(db, workspace_id)
        db.add_all([
            models.ReminderState(user_id=user_id, key="review:1", dismissed=True),
            models.PageCount(week=now.date(), name="reports", times=3),
            models.ScoreSnapshot(score=50, controls_points=10, risks_points=10, actions_points=10),
            models.EmailPreference(user_id=user_id, weekly_summary=True, time_zone="UTC", unsubscribe_hashes=["x"]),
            models.DomainScan(domain_id=domain_id, kind="verified", results={"checks": []}),
            models.MobileCheck(mobile_device_id=phone_id, done=1, not_done=0, answers={"find_my": "done"}),
            models.NetworkHome(agreed_at=now, agreed_by_user_id=user_id),
            models.NetworkMac(device_id=db.scalar(select(models.Device.id)), checked_in_at=now, state="home", checker_version="0.4.0", stop=False),
            models.NetworkScan(asked_at=now, asked_by_user_id=user_id, this_is_home=True, state="done"),
            models.NetworkPerson(name="Kids"),
            models.CertificateWatch(domain_id=domain_id),
            models.Leaving(user_id=user_id, details={"name": "Made-up name", "had_sign_in": True, "steps": {}}),
            models.CalendarItem(key="backup", next_on=now.date()),
            models.GuideProgress(user_id=user_id, guide="credit_freeze", details={"done": {"equifax": "2026-12-01"}}),
            models.BreachWatch(user_id=user_id, details={"address": "made.up@example.com", "breaches": []}),
            models.HelperLink(code_expires_at=now, helper_user_id=user_id, confirmed_at=now),
            models.OnlineAccount(user_id=user_id, details={"kind": "bank", "name": "Made-up bank"}),
            models.NetworkScore(score=72, checked=5),
            models.NetworkDevice(seen={"names": ["Kitchen TV"]}, is_router=False, starting=True, first_seen_at=now, last_seen_at=now),
        ])
        db.flush()
        db.add(models.ServerDoorCheck(domain_id=domain_id, agreed_by_user_id=user_id, results={"open": [5432]}))
        db.add(models.NetworkDoorCheck(
            device_id=db.scalar(select(models.NetworkDevice.id)), agreed_by_user_id=user_id, state="done", results={"open": [23]}))
        db.commit()


@pytest.fixture
def world(monkeypatch):
    """A (personal owner who is also the admin, plus a member) and B, on a database of their own."""
    engine = new_database()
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
    app.dependency_overrides[domains_api.get_domain_network] = NoNetwork
    for limiter in LIMITERS:
        limiter.reset()
    try:
        with new_client() as a, new_client() as b, new_client() as a_member:
            data = {"A": _fill(a, "A"), "B": _fill(b, "B")}
            assert manage.set_admin("owner.a@example.com", True) == 0
            assert a_member.post("/auth/login", json={
                "email": data["A"]["member_email"], "password": "temporary pass 123",
            }).status_code == 200
            assert a_member.post("/auth/change-password", json={
                "current_password": "temporary pass 123", "new_password": PASSWORD,
            }).status_code == 200
            for client in (a, b, a_member):
                assert client.post("/feedback", json={"message": "hello", "page": "Overview"}).status_code == 201
                assert client.put("/bad-day", json={"happened": ["money"], "accounts": [], "marks": {}}).status_code == 200
            link = a.post("/admin/signup-links", json={"label": "secret-A link"})
            assert link.status_code == 201

            ids = {}
            with Session() as db, tenancy.unscoped(db):
                for letter in ("A", "B"):
                    owner = db.scalar(select(models.User).where(models.User.email == f"owner.{letter.lower()}@example.com"))
                    ids[letter] = owner.workspace_id
                    _seed_the_rest(Session, owner.workspace_id, owner.id, data[letter]["domain"], data[letter]["phone"])
            yield {"a": a, "b": b, "a_member": a_member, "data": data, "ids": ids, "Session": Session}
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(domains_api.get_domain_network, None)
        for limiter in LIMITERS:
            limiter.reset()
        engine.dispose()


def user_ids(Session, workspace_id: int) -> list[int]:
    with Session() as db, tenancy.unscoped(db):
        return list(db.scalars(select(models.User.id).where(models.User.workspace_id == workspace_id)))


def rows_for(Session, workspace_id: int, users: list[int] | None = None) -> dict[str, int]:
    """Rows per workspace table, plus the rows outside workspaces that belong to it.

    Pass the workspace's account ids from before a deletion: afterwards there
    are no accounts left to find sessions and sign-up links through.
    """
    if users is None:
        users = user_ids(Session, workspace_id)
    with Session() as db, tenancy.unscoped(db):
        counts = {
            model.__table__.name: db.scalar(
                select(func.count()).select_from(model).where(model.workspace_id == workspace_id)
            )
            for model in tenancy.SCOPED_MODELS
        }
        counts["workspaces"] = db.scalar(select(func.count()).select_from(models.Workspace).where(models.Workspace.id == workspace_id))
        counts["feedback"] = db.scalar(select(func.count()).select_from(models.Feedback).where(models.Feedback.workspace_id == workspace_id))
        counts["user_sessions"] = db.scalar(select(func.count()).select_from(models.UserSession).where(models.UserSession.user_id.in_(users)))
        counts["signup_links"] = db.scalar(select(func.count()).select_from(models.SignupLink).where(models.SignupLink.created_by_user_id.in_(users)))
        counts["sign_ins_by_account"] = db.scalar(select(func.count()).select_from(models.LoginEvent).where(models.LoginEvent.user_id.in_(users)))
    return counts


def delete_a(world, name=None, password=PASSWORD):
    name = name if name is not None else world["a"].get("/workspace/deletion").json()["confirm_name"]
    return world["a"].post("/workspace/delete", json={"confirm_name": name, "password": password})


# -----------------------------------------
# Who can delete, and confirming it
# -----------------------------------------

def test_every_table_has_rows_before_deleting(world):
    """So the "everything is gone" checks below aren't vacuous."""
    empty = [table for table, count in rows_for(world["Session"], world["ids"]["A"]).items() if not count]
    assert empty == []


def test_members_and_visitors_cant_delete(world):
    member = world["a_member"]
    assert member.get("/workspace/deletion").status_code == 403
    assert member.post("/workspace/export", json={"password": PASSWORD}).status_code == 403
    assert member.post("/workspace/delete", json={"confirm_name": "secret-A workspace", "password": PASSWORD}).status_code == 403
    with new_client() as visitor:
        assert visitor.get("/workspace/deletion").status_code == 401
        assert visitor.post("/workspace/delete", json={"confirm_name": "x", "password": "x"}).status_code == 401
    assert rows_for(world["Session"], world["ids"]["A"])["users"] == 2


def test_the_owner_sees_what_will_be_deleted(world):
    page = world["a"].get("/workspace/deletion").json()
    assert page["confirm_name"] == "secret-A workspace"
    assert page["you_are_admin"] is True
    assert [(m["email"], m["role"]) for m in page["members"]] == [
        ("owner.a@example.com", "owner"), ("member.a@example.com", "member"),
    ]
    counts = {item["key"]: item["count"] for item in page["counts"]}
    assert counts["assets"] == 1 and counts["computers"] == 1 and counts["phones"] == 1
    assert counts["network_devices"] == 1
    assert counts["audit_events"] > 0 and counts["sign_ins"] > 0
    assert "secret-B" not in json.dumps(page)


def test_an_unnamed_workspace_is_confirmed_with_the_name_the_app_shows(world):
    with world["Session"]() as db:
        tenancy.use_workspace(db, world["ids"]["A"])
        db.execute(models.WorkspaceSettings.__table__.update().values(name=None, profile="personal"))
        db.commit()
    assert world["a"].get("/workspace/deletion").json()["confirm_name"] == "Personal"


@pytest.mark.parametrize("typed", ["", "secret-a workspace", "secret-A", "secret-A workspace!", "secret-B workspace"])
def test_the_name_must_match_exactly(world, typed):
    response = delete_a(world, name=typed)
    assert response.status_code == 422
    assert '"secret-A workspace"' in response.json()["detail"]
    assert rows_for(world["Session"], world["ids"]["A"])["users"] == 2


def test_a_wrong_password_is_refused_and_limited(world):
    codes = [delete_a(world, password="not my password").status_code for _ in range(6)]
    assert codes[:5] == [400] * 5 and codes[5] == 429
    # Even the right password waits now.
    assert delete_a(world).status_code == 429
    assert rows_for(world["Session"], world["ids"]["A"])["users"] == 2


def test_the_admin_cant_delete_someone_elses_workspace(world):
    """Every route acts on your own workspace: B's name doesn't reach B."""
    before = rows_for(world["Session"], world["ids"]["B"])
    assert delete_a(world, name="secret-B workspace").status_code == 422
    assert rows_for(world["Session"], world["ids"]["B"]) == before
    # No route takes a workspace to delete: there's nothing to point at B with.
    paths = app.openapi()["paths"]
    assert "/workspace/delete" in paths
    assert not [path for path in paths if "workspace" in path and "{" in path]


# -----------------------------------------
# Deleting
# -----------------------------------------

def test_deleting_removes_everything_and_leaves_the_other_workspace_alone(world):
    b_before = rows_for(world["Session"], world["ids"]["B"])
    a_users = user_ids(world["Session"], world["ids"]["A"])
    # Every kind of row is there to be deleted, including the ones found through accounts.
    assert all(rows_for(world["Session"], world["ids"]["A"], a_users).values())
    # A sign-up link that outlives its creator would lose its link to A, so look it up by id.
    with world["Session"]() as db, tenancy.unscoped(db):
        a_links = list(db.scalars(select(models.SignupLink.id).where(models.SignupLink.created_by_user_id.in_(a_users))))
    response = delete_a(world)
    assert response.status_code == 204
    assert "session=" in response.headers.get("set-cookie", "") and "Max-Age=0" in response.headers["set-cookie"]

    a_after = rows_for(world["Session"], world["ids"]["A"], a_users)
    assert {table: count for table, count in a_after.items() if count} == {}
    with world["Session"]() as db, tenancy.unscoped(db):
        assert db.scalar(select(func.count()).select_from(models.SignupLink).where(models.SignupLink.id.in_(a_links))) == 0
    assert rows_for(world["Session"], world["ids"]["B"]) == b_before
    # B's things still work.
    b = world["b"]
    assert b.get("/assets").json()["total"] == 1
    assert "secret-B laptop" in b.get("/assets").text


def test_nobody_from_the_deleted_workspace_can_get_back_in(world):
    a, member = world["a"], world["a_member"]
    assert delete_a(world).status_code == 204
    # Old sessions stopped working (the member never signed out).
    assert member.get("/auth/me").status_code == 401
    assert a.get("/auth/me").status_code == 401
    # Nor can anyone sign in again.
    with new_client() as c:
        for email in ("owner.a@example.com", "member.a@example.com"):
            assert c.post("/auth/login", json={"email": email, "password": PASSWORD}).status_code == 401
        # The computer's token and the invite are dead too.
        report = c.post("/devices/reports", json=REPORT, headers={"Authorization": f"Bearer {world['data']['A']['token']}"})
        assert report.status_code == 401
        assert c.post("/invites/check", json={"token": world["data"]["A"]["invite_token"]}).status_code == 400


def test_only_a_minimal_record_is_kept(world):
    assert delete_a(world).status_code == 204
    with world["Session"]() as db:
        records = db.scalars(select(models.DeletedWorkspace)).all()
        assert [(r.workspace_id, r.method) for r in records] == [(world["ids"]["A"], "owner")]
        assert records[0].deleted_at is not None
        columns = {column.name for column in models.DeletedWorkspace.__table__.columns}
        assert columns == {"id", "workspace_id", "deleted_at", "method"}


def test_the_admin_record_survives_but_the_admin_flag_goes_with_the_account(world):
    assert delete_a(world).status_code == 204
    with world["Session"]() as db, tenancy.unscoped(db):
        assert db.scalar(select(func.count()).select_from(models.User).where(models.User.is_admin.is_(True))) == 0


# -----------------------------------------
# Downloading your data
# -----------------------------------------

def test_the_owner_can_download_the_whole_workspace(world):
    response = world["a"].post("/workspace/export", json={"password": PASSWORD})
    assert response.status_code == 200
    assert "attachment" in response.headers["content-disposition"]
    data = response.json()
    text = json.dumps(data)
    assert data["format"] == "security-hub-export/1"
    assert "secret-A laptop" in text and "member.a@example.com" in text and "secret-A iPhone" in text
    assert "secret-B" not in text and "owner.b@example.com" not in text
    for secret in SECRETS:
        assert secret not in text
    assert data["tables"]["feedback"] and data["tables"]["usage_events"]
    # It's noted in the workspace's audit log.
    actions = [e["action"] for e in world["a"].get("/audit").json()["items"]]
    assert "user.workspace_export" in actions


def test_anyone_can_download_their_own_account(world):
    response = world["a_member"].post("/account/export", json={"password": PASSWORD})
    assert response.status_code == 200
    text = response.text
    assert "member.a@example.com" in text
    assert "owner.a@example.com" not in text and "secret-A laptop" not in text
    for secret in SECRETS:
        assert secret not in text


def test_the_downloads_are_easy_to_read(world):
    for client, path in ((world["a"], "/workspace/export"), (world["a_member"], "/account/export")):
        response = client.post(path, json={"password": PASSWORD})
        assert response.headers["content-type"].startswith("application/json")
        # One item per line, indented, rather than everything on one line.
        assert response.text.startswith('{\n  "format": ')
        assert '\n    "' in response.text
        assert json.loads(response.text) == response.json()


# -----------------------------------------
# Leaving
# -----------------------------------------

def test_a_member_can_leave_and_only_their_account_goes(world):
    member = world["a_member"]
    before = rows_for(world["Session"], world["ids"]["A"])
    member_id = member.get("/auth/me").json()["id"]
    theirs_before = rows_for(world["Session"], world["ids"]["A"], [member_id])
    assert theirs_before["user_sessions"] and theirs_before["sign_ins_by_account"]
    assert member.post("/account/leave", json={"password": "wrong password"}).status_code == 400
    response = member.post("/account/leave", json={"password": PASSWORD})
    assert response.status_code == 204
    assert "Max-Age=0" in response.headers["set-cookie"]

    after = rows_for(world["Session"], world["ids"]["A"])
    assert after["users"] == before["users"] - 1
    assert after["assets"] == before["assets"] and after["workspaces"] == 1
    # Their own history goes with them.
    theirs = rows_for(world["Session"], world["ids"]["A"], [member_id])
    assert theirs["user_sessions"] == theirs["sign_ins_by_account"] == 0
    with world["Session"]() as db, tenancy.unscoped(db):
        assert db.scalar(select(func.count()).select_from(models.Feedback).where(models.Feedback.user_id == member_id)) == 0
    assert member.get("/auth/me").status_code == 401
    with new_client() as c:
        assert c.post("/auth/login", json={"email": "member.a@example.com", "password": PASSWORD}).status_code == 401
    # The owner still has their workspace, and its history says who left.
    events = world["a"].get("/audit").json()["items"]
    left = [e for e in events if e["action"] == "user.left"]
    assert len(left) == 1 and "member.a@example.com" in left[0]["summary"]


def test_owners_cant_leave(world):
    response = world["a"].post("/account/leave", json={"password": PASSWORD})
    assert response.status_code == 403
    assert rows_for(world["Session"], world["ids"]["A"])["users"] == 2


# -----------------------------------------
# From the command line
# -----------------------------------------

def test_the_command_line_deletes_after_the_name_is_typed(world, monkeypatch, capsys):
    b_before = rows_for(world["Session"], world["ids"]["B"])
    monkeypatch.setattr("builtins.input", lambda _prompt: "wrong name")
    assert manage.main(["delete-workspace", "member.a@example.com"]) == 1
    assert rows_for(world["Session"], world["ids"]["A"])["users"] == 2

    monkeypatch.setattr("builtins.input", lambda _prompt: "secret-A workspace")
    assert manage.main(["delete-workspace", "member.a@example.com"]) == 0
    out = capsys.readouterr().out
    assert "owner.a@example.com (owner)" in out and 'Deleted workspace "secret-A workspace"' in out
    assert {t: c for t, c in rows_for(world["Session"], world["ids"]["A"]).items() if c} == {}
    assert rows_for(world["Session"], world["ids"]["B"]) == b_before
    with world["Session"]() as db:
        assert db.scalar(select(models.DeletedWorkspace.method)) == "command line"


# -----------------------------------------
# The privacy page's facts
# -----------------------------------------

def test_privacy_facts_are_public_and_come_from_the_code(monkeypatch):
    from app import login_events, mobile_api
    from app.security import SESSION_LIFETIME

    monkeypatch.delenv("PRIVACY_CONTACT_EMAIL", raising=False)
    with new_client() as visitor:
        facts = visitor.get("/privacy").json()
        assert facts["contact_email"] is None
        assert facts["sign_in_records_days"] == login_events.RETENTION.days == 90
        assert facts["unknown_sign_in_days"] == login_events.UNKNOWN_ACCOUNT_RETENTION.days == 30
        assert facts["session_days"] == SESSION_LIFETIME.days
        assert facts["reports_kept_per_computer"] == devices.REPORTS_KEPT_PER_DEVICE
        assert facts["checks_kept_per_phone"] == mobile_api.CHECKS_KEPT_PER_DEVICE
        assert facts["network_device_days"] == 90 and facts["network_scans_kept"] == 50
        assert facts["network_score_days"] == 400
        assert facts["backups"]["daily_kept"] == backup.auto_keep()
        monkeypatch.setenv("PRIVACY_CONTACT_EMAIL", " privacy@example.com ")
        monkeypatch.setenv("EMAIL_MODE", "smtp")
        facts = visitor.get("/privacy").json()
        assert facts["contact_email"] == "privacy@example.com" and facts["email_sending"] is True


@pytest.mark.parametrize(("setting", "fact"), [
    ("SECURITY_HUB_MAKER_LIST", "downloads_maker_list"), ("SECURITY_HUB_WEAKNESS_LIST", "downloads_weakness_list"),
])
def test_the_privacy_page_says_which_public_lists_are_downloaded(monkeypatch, setting, fact):
    monkeypatch.delenv("SECURITY_HUB_MAKER_LIST", raising=False)
    monkeypatch.setenv("SECURITY_HUB_WEAKNESS_LIST", "off")
    with new_client() as visitor:
        facts = visitor.get("/privacy").json()
        assert facts["downloads_maker_list"] is False and facts["downloads_weakness_list"] is False
        monkeypatch.setenv(setting, "on")
        facts = visitor.get("/privacy").json()
        assert [name for name in ("downloads_maker_list", "downloads_weakness_list") if facts[name]] == [fact]
        # Without any settings: only the one whose terms allow it.
        monkeypatch.delenv("SECURITY_HUB_MAKER_LIST", raising=False)
        monkeypatch.delenv("SECURITY_HUB_WEAKNESS_LIST")
        facts = visitor.get("/privacy").json()
        assert facts["downloads_maker_list"] is False and facts["downloads_weakness_list"] is True


def test_the_privacy_address_serves_the_app(tmp_path):
    from app.web import create_app

    (tmp_path / "index.html").write_text("<!doctype html><title>Security Hub</title>")
    # Not "with": that would start the server's hourly job, which this doesn't need.
    web = TestClient(create_app(tmp_path, auto_backup=False))
    page = web.get("/privacy")
    assert page.status_code == 200 and "Security Hub" in page.text
    assert "Content-Security-Policy" in page.headers
