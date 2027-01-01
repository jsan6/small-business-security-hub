import os
import re
import shutil
import sqlite3
import stat
from datetime import datetime, timedelta, timezone

import pytest
from alembic import command
from sqlalchemy import create_engine, select

from app import backup, migration_tools, models
from tests.conftest import TEST_OWNER, make_client, owner_db, sign_in_owner
from tests.databases import answer, sqlite_only

pytestmark = sqlite_only

OLDER_REVISION = "44a56801da91"  # users and sessions, before audit events


@pytest.fixture(autouse=True)
def backup_dir(tmp_path, monkeypatch):
    directory = tmp_path / "backups"
    monkeypatch.setenv("BACKUP_DIR", str(directory))
    return directory


PASSWORD_AGAIN = {"password": TEST_OWNER["password"]}


def allowed(client):
    """The header a restore needs, after the password again (tests/test_backup_password.py)."""
    given = client.post("/backups/restore/permission", json=PASSWORD_AGAIN)
    assert given.status_code == 200, given.text
    return {"X-Restore-Permission": given.json()["permission"]}


def audit_actions(client, category="backup"):
    return [event["action"] for event in client.get("/audit", params={"category": category}).json()["items"]]


def make_file_at(path, revision):
    """A copy of the test database, migrated down to an older schema."""
    shutil.copyfile(backup.database_path(), path)
    file_engine = create_engine(f"sqlite:///{path}")
    try:
        with file_engine.begin() as connection:
            config = backup._alembic_config()
            config.attributes["connection"] = connection
            command.downgrade(config, revision)
    finally:
        file_engine.dispose()


def test_create_list_and_download(client, backup_dir):
    response = client.post("/backups")
    assert response.status_code == 201, response.text
    made = response.json()
    assert made["kind"] == "manual" and made["before_encryption"] is False
    assert made["name"].startswith("security-hub-manual-")

    path = backup_dir / made["name"]
    assert path.read_bytes().startswith(backup.SQLITE_HEADER)
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600

    with sqlite3.connect(path) as copy:
        assert copy.execute("SELECT COUNT(*) FROM users").fetchone()[0] >= 1

    status = client.get("/backups").json()
    assert re.fullmatch(r"[0-9A-F]{4}(-[0-9A-F]{4}){3}", status["encryption_fingerprint"])
    assert "SHKEY" not in str(status)
    assert status["supported"] is True
    assert status["directory"] == str(backup_dir.resolve())
    assert [item["name"] for item in status["backups"]] == [made["name"]]
    assert status["last_backup_at"].endswith("Z")

    download = client.post(f"/backups/{made['name']}/download", json=PASSWORD_AGAIN)
    assert download.status_code == 200
    assert download.content.startswith(backup.SQLITE_HEADER)
    assert made["name"] in download.headers["content-disposition"]
    assert download.headers["cache-control"] == "no-store"

    actions = audit_actions(client)
    assert "backup.create" in actions and "backup.download" in actions


@pytest.mark.parametrize("name", ["../security_hub.db", "..%2Fsecurity_hub.db", "notes.txt", "security-hub-manual-1.db"])
def test_download_only_serves_backups(client, name):
    assert client.post(f"/backups/{name}/download", json=PASSWORD_AGAIN).status_code == 404


def test_backups_are_owner_only(client):
    client.post("/users", json={
        "name": "Backup Member", "email": "backup.member@example.com",
        "temporary_password": "temporary pass 123",
    })
    with make_client() as member:
        member.post("/auth/login", json={"email": "backup.member@example.com", "password": "temporary pass 123"})
        member.post("/auth/change-password", json={
            "current_password": "temporary pass 123", "new_password": "member own passphrase",
        })
        assert member.get("/backups").status_code == 403
        assert member.post("/backups").status_code == 403
        assert member.post("/backups/restore", content=b"x").status_code == 403


@pytest.mark.parametrize("hosted", ["", "1"])
def test_the_app_is_told_whether_backups_are_offered(client, monkeypatch, hosted):
    """On a shared server the frontend mustn't even ask for /backups, which is 404 there."""
    monkeypatch.setenv("SECURITY_HUB_HOSTED", hosted)
    assert client.get("/auth/me").json()["server_hosted"] is bool(hosted)
    assert client.get("/auth/status").json()["user"]["server_hosted"] is bool(hosted)
    assert client.get("/backups").status_code == (404 if hosted else 200)


def test_restore_replaces_data_and_signs_everyone_out(client, backup_dir):
    with owner_db() as db:  # an emailed code that was waiting when the backup was made mustn't work again
        db.add(models.EmailCode(purpose="confirm", user_id=db.scalar(select(models.User.id)), tries_left=5,
                                expires_at=models.utc_now() + timedelta(days=1)))
        db.commit()
    made = client.post("/backups").json()
    client.post("/risks", json={"title": "Added after the backup", "description": "d"})

    with make_client() as other:
        sign_in_owner(other)
        backup_file = (backup_dir / made["name"]).read_bytes()
        response = other.post(
            "/backups/restore",
            params={"filename": "my-backup.db"},
            content=backup_file,
            headers={"Content-Type": "application/octet-stream", **allowed(other)},
        )
        assert response.status_code == 200, response.text
        safety = response.json()["previous_data_backup"]
        assert safety.startswith("security-hub-pre-restore-")
        assert (backup_dir / safety).exists()

        # Everyone, including the person who restored, has to sign in again.
        assert other.get("/auth/me").status_code == 401
    assert client.get("/risks").status_code == 401

    sign_in_owner(client)
    with owner_db() as db:
        assert db.scalar(select(models.EmailCode)) is None
    titles = [risk["title"] for risk in client.get("/risks").json()]
    assert "Added after the backup" not in titles

    restore_event = client.get("/audit", params={"category": "backup"}).json()["items"][0]
    assert restore_event["action"] == "backup.restore"
    assert restore_event["actor_email"] == TEST_OWNER["email"]
    assert '"my-backup.db"' in restore_event["summary"]
    assert safety in restore_event["summary"]

    # The replaced data is still available in the pre-restore backup.
    with sqlite3.connect(backup_dir / safety) as previous:
        rows = previous.execute("SELECT title FROM risks WHERE title = 'Added after the backup'").fetchall()
    assert rows


def test_restore_upgrades_an_older_backup(client, tmp_path):
    older = tmp_path / "older.db"
    make_file_at(older, OLDER_REVISION)

    response = client.post("/backups/restore", content=older.read_bytes(), headers=allowed(client))
    assert response.status_code == 200, response.text

    sign_in_owner(client)
    assert client.get("/audit").status_code == 200  # audit_events exists again
    with sqlite3.connect(backup.database_path()) as live:
        assert live.execute("SELECT version_num FROM alembic_version").fetchone()[0] == backup.head_revision()


def test_restore_rejects_bad_files(client, tmp_path, monkeypatch):
    permission = allowed(client)

    def restore(content):
        return client.post("/backups/restore", content=content, headers=permission)

    assert restore(b"").status_code == 400
    garbage = restore(b"this is not a database")
    assert garbage.status_code == 400
    assert garbage.json()["detail"] == "This file isn't a Security Hub backup."

    other_db = tmp_path / "other.db"
    with sqlite3.connect(other_db) as connection:
        connection.execute("CREATE TABLE notes (text TEXT)")
    assert restore(other_db.read_bytes()).json()["detail"] == "This file isn't a Security Hub backup."

    newer = tmp_path / "newer.db"
    shutil.copyfile(backup.database_path(), newer)
    with sqlite3.connect(newer) as connection:
        connection.execute("UPDATE alembic_version SET version_num = 'ffffffffffff'")
    assert "newer version" in restore(newer.read_bytes()).json()["detail"]

    no_owner = tmp_path / "no-owner.db"
    shutil.copyfile(backup.database_path(), no_owner)
    with sqlite3.connect(no_owner) as connection:
        connection.execute("UPDATE users SET is_active = 0 WHERE role = 'owner'")
    assert "no active owner" in restore(no_owner.read_bytes()).json()["detail"]

    monkeypatch.setattr(backup, "MAX_RESTORE_BYTES", 10)
    assert restore(b"x" * 11).status_code == 413

    # None of that changed anything, and the session still works.
    assert client.get("/auth/me").status_code == 200


def test_automatic_backups_run_daily_and_are_pruned(backup_dir, monkeypatch):
    monkeypatch.setenv("BACKUP_KEEP", "3")

    first = backup.ensure_recent_backup()
    assert first is not None and first.kind == "auto"
    assert backup.ensure_recent_backup() is None  # less than a day old

    # Pretend older automatic backups exist.
    for days in range(1, 6):
        stamp = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y%m%d-%H%M%S")
        shutil.copyfile(first.path, backup_dir / f"security-hub-auto-{stamp}.db")
    backup.create_backup("manual")
    backup.prune("auto")

    autos = [info for info in backup.list_backups() if info.kind == "auto"]
    assert len(autos) == 3
    assert autos[0].name == first.name  # the newest are kept
    assert any(info.kind == "manual" for info in backup.list_backups())


def test_backups_in_the_same_second_get_unique_names():
    names = {backup.create_backup("manual").name for _ in range(3)}
    assert len(names) == 3


def test_prepare_database_refuses_an_older_database(tmp_path, monkeypatch):
    older = tmp_path / "data" / "security_hub.db"
    older.parent.mkdir()
    make_file_at(older, OLDER_REVISION)

    file_engine = create_engine(f"sqlite:///{older}")
    monkeypatch.setattr(backup, "engine", file_engine)
    monkeypatch.delenv("BACKUP_DIR")
    try:
        before = older.read_bytes()
        with pytest.raises(backup.BackupError, match=f"{OLDER_REVISION} -> .*apply-migrations"):
            backup.prepare_database()
        assert older.read_bytes() == before and backup.list_backups() == []

        # Upgrading is this command's job. It backs up first, next to the database.
        assert migration_tools.apply_migrations(ask=answer) == 0
        assert [info.kind for info in backup.list_backups()] == ["pre-upgrade"]
        assert backup.backup_dir() == (older.parent / "backups").resolve()

        with sqlite3.connect(older) as connection:
            assert connection.execute("SELECT version_num FROM alembic_version").fetchone()[0] == backup.head_revision()

        assert backup.prepare_database() == []  # already current: nothing to do
    finally:
        file_engine.dispose()


def test_prepare_database_creates_a_new_database(tmp_path, monkeypatch):
    fresh = tmp_path / "new" / "security_hub.db"
    file_engine = create_engine(f"sqlite:///{fresh}")
    monkeypatch.setattr(backup, "engine", file_engine)
    try:
        notes = backup.prepare_database()
        assert notes == [f"Created a new database at {fresh.resolve()}"]
        if os.name == "posix":
            assert stat.S_IMODE(fresh.stat().st_mode) == 0o600
        with sqlite3.connect(fresh) as connection:
            assert connection.execute("SELECT version_num FROM alembic_version").fetchone()[0] == backup.head_revision()
    finally:
        file_engine.dispose()


def test_cli_backup_and_restore(client, capsys):
    from app import manage

    assert manage.main(["backup"]) == 0
    saved = backup.latest("manual")
    assert saved is not None and str(saved.path) in capsys.readouterr().out

    client.post("/risks", json={"title": "Made before CLI restore", "description": "d"})
    assert manage.main(["restore", str(saved.path), "--yes"]) == 0

    sign_in_owner(client)
    assert "Made before CLI restore" not in [risk["title"] for risk in client.get("/risks").json()]
    event = client.get("/audit", params={"category": "backup"}).json()["items"][0]
    assert event["action"] == "backup.restore"
    assert event["user_agent"] == "command line (app.manage)"


def test_single_app_serves_frontend_and_api(tmp_path):
    from fastapi.testclient import TestClient

    from app.web import create_app

    (tmp_path / "index.html").write_text("<!doctype html><title>Security Hub</title>")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app-abc123.js").write_text("console.log(1)")

    with TestClient(create_app(tmp_path, auto_backup=False)) as web:
        page = web.get("/")
        assert page.status_code == 200 and "Security Hub" in page.text
        assert page.headers["cache-control"] == "no-cache"
        assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
        assert page.headers["x-content-type-options"] == "nosniff"

        assert "immutable" in web.get("/assets/app-abc123.js").headers["cache-control"]
        # A file from before an update is gone, and a browser mustn't remember that for a year.
        gone = web.get("/assets/app-before.js")
        assert gone.status_code == 404 and gone.headers["cache-control"] == "no-cache"

        health = web.get("/api/health")
        assert health.json()["status"] == "ok"
        assert health.headers["cache-control"] == "no-store"

        assert web.get("/api/docs").status_code == 404
        assert web.get("/api/openapi.json").status_code == 404
        assert web.get("/api/auth/status").status_code == 200

    with TestClient(create_app(tmp_path, auto_backup=False, api_docs=True)) as web:
        assert web.get("/api/openapi.json").status_code == 200


def test_x_forwarded_for_is_ignored_without_a_proxy():
    """serve.py turns proxy headers off unless --forwarded-allow-ips is given."""
    from app import serve

    args = serve._parse_args([])
    assert args.forwarded_allow_ips is None
    assert args.host == "127.0.0.1"


@pytest.mark.parametrize("newer, older", [("manual", "pre-upgrade"), ("pre-upgrade", "manual")])
def test_two_kinds_of_backup_made_in_the_same_second_are_listed_newest_first(backup_dir, newer, older):
    paths = {kind: backup_dir / f"security-hub-{kind}-29990101-120000.db" for kind in (newer, older)}
    backup_dir.mkdir(exist_ok=True)
    try:
        for number, kind in enumerate((older, newer)):
            paths[kind].write_bytes(b"x")
            os.utime(paths[kind], ns=(10 ** 18 + number, 10 ** 18 + number))
        assert [info.kind for info in backup.list_backups()][:2] == [newer, older]
    finally:
        for path in paths.values():
            path.unlink(missing_ok=True)
