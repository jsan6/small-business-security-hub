"""Links between records: neither database keeps a row that points to one that's gone."""

import pytest
from alembic import command
from sqlalchemy import func, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import backup, devices, models, tenancy
from app.database import Base, SessionLocal, engine
from tests.conftest import alembic_config, make_client, owner_db
from tests.databases import blank_database, new_database, sqlite_only
from tests.test_devices import REPORT


def broken_links(connection) -> list[str]:
    """Every link in the database that points to nothing."""
    look, found = inspect(connection), []
    for table in look.get_table_names():
        for link in look.get_foreign_keys(table):
            (column,), parent, (key,) = link["constrained_columns"], link["referred_table"], link["referred_columns"]
            lost = connection.execute(text(
                f'SELECT count(*) FROM "{table}" c WHERE c."{column}" IS NOT NULL '
                f'AND NOT EXISTS (SELECT 1 FROM "{parent}" p WHERE p."{key}" = c."{column}")'
            )).scalar()
            if lost:
                found.append(f"{table}.{column}: {lost}")
    return found


def rows(model, **where) -> int:
    with SessionLocal() as db, tenancy.unscoped(db):
        return db.scalar(select(func.count()).select_from(model).filter_by(**where))


@pytest.mark.parametrize("bad", [
    lambda: models.UserSession(id="s" * 64, user_id=987654, expires_at=models.utc_now(), created_at=models.utc_now(),
                               last_seen_at=models.utc_now()),
    lambda: models.RecoveryCode(user_id=987654, code_hash="h"),
    lambda: models.RemediationAction(title="x", priority="low", status="todo", risk_id=987654),
    lambda: models.MobileCheck(mobile_device_id=987654, answers={}, done=0, not_done=0),
])
def test_a_row_that_points_to_nothing_is_refused(client, bad):
    with owner_db() as db:
        db.add(bad())
        with pytest.raises(IntegrityError):
            db.commit()


def test_every_connection_enforces_links(client):
    """Including one that a migration has just used."""
    command.upgrade(alembic_config(), "head")
    own = new_database()
    for each in (engine, own):
        for _ in range(3):
            with each.connect() as connection, pytest.raises(IntegrityError):
                connection.execute(text("INSERT INTO recovery_codes (user_id, code_hash, created_at) "
                                        "VALUES (987654, 'h', '2026-12-01')"))
    own.dispose()


def test_deleting_through_the_site_leaves_nothing_behind(client):
    devices.pairing_limiter.reset()
    # Someone with their own everything.
    member = client.post("/users", json={"name": "Mo", "email": "mo.links@example.com", "role": "member",
                                         "temporary_password": "correct horse battery"}).json()["id"]
    phone = client.post("/mobile-devices", json={"name": "Mo's", "kind": "iphone", "owner_user_id": member}).json()["id"]
    now = models.utc_now()
    with owner_db() as db:
        db.add_all([
            models.UserSession(id="m" * 64, user_id=member, expires_at=now, created_at=now, last_seen_at=now),
            models.RecoveryCode(user_id=member, code_hash="h"),
            models.EmailCode(user_id=member, purpose="confirm", expires_at=now, tries_left=5),
            models.LoginEvent(user_id=member, occurred_at=now, outcome="success"),
            models.EmailPreference(user_id=member, weekly_summary=False, time_zone="UTC", unsubscribe_hashes=[]),
            models.ReminderState(user_id=member, key="k"),
            models.MobileCheck(mobile_device_id=phone, checked_by_user_id=member, answers={}, done=0, not_done=0),
        ])
        db.commit()
    code = client.post("/devices/pairing-codes").json()["code"]
    computer = client.post("/devices/pair", json={"code": code, "report": REPORT}).json()["device_id"]
    risk = client.post("/risks", json={"title": "R", "description": "d", "likelihood": "low", "impact": "low"}).json()["id"]
    task = client.post("/remediation", json={"title": "T", "risk_id": risk}).json()["id"]

    assert client.delete(f"/users/{member}").status_code == 204
    kept = next(p for p in client.get("/mobile-devices").json() if p["id"] == phone)
    assert kept["owner_user_id"] is None and rows(models.MobileCheck, mobile_device_id=phone) == 1

    assert client.delete(f"/mobile-devices/{phone}").status_code == 204
    assert client.delete(f"/devices/{computer}").status_code == 204
    assert client.delete(f"/risks/{risk}").status_code == 204
    assert next(t for t in client.get("/remediation").json() if t["id"] == task)["risk_id"] is None

    for model in (models.RecoveryCode, models.EmailCode, models.EmailPreference, models.ReminderState):
        assert rows(model, user_id=member) == 0
    assert rows(models.DeviceReport, device_id=computer) == rows(models.MobileCheck, mobile_device_id=phone) == 0
    with engine.connect() as connection:
        assert broken_links(connection) == []


def test_deleting_a_workspace_leaves_nothing_behind(monkeypatch):
    monkeypatch.setenv("SIGNUP_MODE", "open")
    monkeypatch.setenv("SECURITY_HUB_HOSTED", "1")
    password = "a long and unusual passphrase"
    with make_client() as other:
        joined = other.post("/auth/signup", json={"name": "Bo", "email": "bo.links@example.com", "password": password,
                                                  "profile": "personal"})
        assert joined.status_code == 201, joined.text
        with SessionLocal() as db, tenancy.unscoped(db):
            workspace = db.get(models.User, joined.json()["id"]).workspace_id
        risk = other.post("/risks", json={"title": "R", "description": "d", "likelihood": "low", "impact": "low"}).json()["id"]
        other.post("/remediation", json={"title": "T", "risk_id": risk})
        other.post("/mobile-devices", json={"name": "P", "kind": "iphone"})
        code = other.post("/devices/pairing-codes").json()["code"]
        assert other.post("/devices/pair", json={"code": code, "report": REPORT}).status_code == 201
        name = other.get("/workspace/deletion").json()["confirm_name"]
        gone = other.post("/workspace/delete", json={"confirm_name": name, "password": password})
        assert gone.status_code == 204, gone.text
    with engine.connect() as connection:
        for table in Base.metadata.sorted_tables:
            if "workspace_id" in table.c and table.name != "deleted_workspaces":
                assert connection.execute(select(func.count()).where(table.c.workspace_id == workspace)).scalar() == 0, table
        assert broken_links(connection) == []


# -----------------------------------------
# Migrations on SQLite rebuild tables, so links must be off while they run
# -----------------------------------------

def _migrate(engine, revision, down=False):
    with engine.begin() as connection:
        config = alembic_config()
        config.attributes["connection"] = connection
        (command.downgrade if down else command.upgrade)(config, revision)


def test_migrations_keep_what_belongs_to_a_rebuilt_table():
    """Going below cbfe084630cf rebuilds the users table; people must stay signed in."""
    own = blank_database()
    _migrate(own, "head")
    now = models.utc_now()
    with Session(own) as db:
        workspace = models.Workspace()
        db.add(workspace)
        db.flush()
        tenancy.use_workspace(db, workspace.id)
        user = models.User(email="a@example.com", name="A", password_hash="x", role="owner")
        db.add(user)
        db.flush()
        db.add(models.UserSession(id="s" * 64, user_id=user.id, expires_at=now, created_at=now, last_seen_at=now))
        db.add(models.LoginEvent(user_id=user.id, occurred_at=now, outcome="success"))
        db.commit()

    for revision, down in (("5fb7f3e8cdcb", True), ("head", False)):
        _migrate(own, revision, down)
        with own.connect() as connection:
            for table in ("users", "user_sessions", "login_events"):
                assert connection.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 1, (revision, table)
            assert broken_links(connection) == []
    own.dispose()


@sqlite_only
def test_a_migration_refuses_to_start_if_links_are_still_enforced():
    own = blank_database()
    with own.connect() as connection:
        connection.execute(text("CREATE TABLE t (id int)"))
        connection.execute(text("INSERT INTO t VALUES (1)"))  # from here on, SQLite ignores the setting
        config = alembic_config()
        config.attributes["connection"] = connection
        with pytest.raises(RuntimeError, match="Nothing was changed"):
            command.upgrade(config, "head")
        assert "users" not in inspect(connection).get_table_names()
    own.dispose()


@sqlite_only
def test_a_migration_run_from_the_command_line_is_saved(tmp_path):
    import os
    import subprocess
    import sys

    from tests.conftest import BACKEND_DIR

    path = tmp_path / "cli.db"
    done = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND_DIR, timeout=60,
                          env={**os.environ, "DATABASE_URL": f"sqlite:///{path}"}, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert backup.read_revision(path) == backup.head_revision()
