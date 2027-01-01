"""Code and database must be at the same version, whichever way the database is used.

An older database is upgraded only by `manage apply-migrations`. A newer one is
refused, so that old code never reads or writes data it doesn't understand,
such as encrypted values. The same on SQLite and PostgreSQL.
"""

import argparse
import re
import sqlite3
import stat

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app import backup, key_commands, manage, migrate_assets, migration_tools, serve
from app import web  # noqa: F401  (imported before any test swaps the database it would keep)
from app.main import app
from tests.databases import blank_database, new_database, sqlite_only

PREVIOUS = migration_tools._newest_and_previous()[1]
NEWER = "ffffffffffff"  # a version this code has never heard of

SAYS = {"older": "apply-migrations|take a snapshot", "newer": "newer version of Security Hub"}


def set_version(engine, version):
    with engine.begin() as connection:
        connection.execute(text("UPDATE alembic_version SET version_num = :version"), {"version": version})


def everything(engine):
    """The version and every record, to show nothing changed."""
    from app import models

    with engine.connect() as connection:
        found = {table.name: connection.execute(text(f'SELECT * FROM "{table.name}" ORDER BY 1')).all()
                 for table in models.Base.metadata.sorted_tables}
        return connection.execute(text("SELECT version_num FROM alembic_version")).all(), found


@pytest.fixture(params=["older", "newer"])
def other_version(request, tmp_path, monkeypatch):
    """A database this code doesn't match, as the app's own."""
    engine = new_database()
    set_version(engine, PREVIOUS if request.param == "older" else NEWER)
    monkeypatch.setattr(backup, "engine", engine)
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "backups"))
    before = everything(engine)
    yield request.param
    assert everything(engine) == before
    engine.dispose()


def matches(kind, said):
    return re.search(SAYS[kind], said) is not None


# -----------------------------------------
# Starting
# -----------------------------------------

def test_the_normal_start_refuses(other_version, tmp_path, monkeypatch, capsys):
    (tmp_path / "index.html").write_text("<p>hi</p>")
    monkeypatch.setenv("FRONTEND_DIST", str(tmp_path))
    monkeypatch.setattr("uvicorn.run", lambda *a, **k: pytest.fail("the site started"))
    assert serve.main(["--no-browser", "--port", "0"]) == 1
    said = capsys.readouterr().err
    assert said.startswith("Can't start: ") and matches(other_version, said)


def test_the_developer_start_refuses(other_version):
    with pytest.raises(backup.BackupError) as refused:
        with TestClient(app):  # uvicorn app.main:app
            pytest.fail("the API started")
    assert matches(other_version, str(refused.value))


def test_both_start_on_the_right_version(monkeypatch):
    engine = new_database()
    monkeypatch.setattr(backup, "engine", engine)
    assert backup.version_problem() is None and backup.prepare_database() == []
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
    engine.dispose()


# -----------------------------------------
# Commands
# -----------------------------------------

def _choices(parser):
    return next((a.choices for a in parser._actions if isinstance(a, argparse._SubParsersAction)), {})


def every_command():
    for name, parser in _choices(manage._parser()).items():
        for part in _choices(parser) or [None]:
            yield f"{name} {part}" if part else name


# A command that isn't in this list must be refused. Think before adding one.
# "key found" and "key lost" are for having the key before the update that needs it: see
# test_the_keys_file_can_be_put_right, and the same with real commands in test_key_change.py.
ALLOWED = {"backup", "list-backups", "restore", "test-migration", "apply-migrations",
           "key copy", "key check", "key found", "key lost",
           "key for-server",  # never opens the database: test_data_key.py
           "rehearse-encryption",  # only reads the real one: test_rehearsal.py
           "show-emails", "set-email-login", "forget-email-login"}  # never open the database: test_sending_email.py


def test_the_list_of_commands_is_real():
    assert manage.ANY_VERSION == ALLOWED
    assert ALLOWED < set(every_command())


@pytest.mark.parametrize("command", sorted(set(every_command()) - ALLOWED))
def test_commands_that_use_the_data_refuse(other_version, command, monkeypatch, capsys):
    def used(*_args, **_kwargs):
        pytest.fail("it used the database")

    monkeypatch.setattr(manage, "SessionLocal", used)
    monkeypatch.setattr(key_commands, "SessionLocal", used)
    monkeypatch.setattr(key_commands, "engine", None)
    needs_email = {"reset-password", "make-admin", "remove-admin", "disable-two-step", "delete-workspace", "test-email",
                   "set-email"}
    arguments = command.split() + (["sam@example.com"] if command in needs_email else [])
    arguments += ["new@example.com"] if command == "set-email" else []
    assert manage.main(arguments) == 1
    assert matches(other_version, capsys.readouterr().err)


@pytest.mark.parametrize("command", ["key found", "key lost"])
def test_the_keys_file_can_be_put_right(other_version, command, monkeypatch, capsys, tmp_path):
    """Only the file. They never use the database (other_version checks that it hasn't changed)."""
    from app import data_key, db_lock

    monkeypatch.delenv(data_key.KEY_VARIABLE)
    monkeypatch.setenv(data_key.FILE_VARIABLE, str(tmp_path / "data.key"))
    monkeypatch.setattr(data_key, "_skip_in_time_machine", lambda path: None)
    saved = data_key.new_key("mac")
    monkeypatch.setattr(key_commands, "_pasted", lambda: saved)
    monkeypatch.setattr(key_commands, "SessionLocal", lambda: pytest.fail("it used the database"))
    monkeypatch.setattr(key_commands, "engine", None)
    monkeypatch.setattr(db_lock, "hold", lambda *a, **k: pytest.fail("it held the database"))
    code = manage.main(command.split())
    said = "".join(capsys.readouterr())
    assert matches(other_version, said)
    if command == "key found":
        assert code == 0 and data_key.load() == saved
    else:  # the copy here is encrypted, so only code that matches it may give up its key
        assert code == 1 and not data_key.key_path().exists()


def test_the_old_assets_script_only_touches_databases_from_before_migrations(other_version, monkeypatch):
    monkeypatch.setattr(migrate_assets, "engine", backup.engine)
    with pytest.raises(RuntimeError, match="from before migrations, and yours has them"):
        migrate_assets.migrate_assets()


# -----------------------------------------
# Backup and restore still work (SQLite)
# -----------------------------------------

@sqlite_only
def test_a_backup_can_still_be_made(other_version, capsys, monkeypatch):
    monkeypatch.setattr(manage, "SessionLocal", lambda: pytest.fail("it wrote to the database"))
    assert manage.main(["backup"]) == 0
    assert "isn't in its audit log" in capsys.readouterr().out
    [made] = backup.list_backups()
    assert backup.read_revision(made.path) == backup.read_revision(backup.database_path())
    assert manage.main(["list-backups"]) == 0


@sqlite_only
@pytest.mark.parametrize("version", ["older", "newer", "from before encryption_keys"])
def test_a_backup_can_still_be_restored(version, tmp_path, monkeypatch, capsys):
    """How to get back to a version that matches, for example after changing your mind about an upgrade."""
    engine = new_database()
    monkeypatch.setattr(backup, "engine", engine)
    monkeypatch.setattr(backup, "SessionLocal", sessionmaker(bind=engine, autoflush=False))
    monkeypatch.setattr(manage, "SessionLocal", backup.SessionLocal)
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "backups"))
    with engine.begin() as connection:
        connection.execute(text("INSERT INTO workspaces (id, created_at) VALUES (1, '2026-12-01 00:00:00')"))
        connection.execute(text(
            "INSERT INTO users (id, workspace_id, email, name, password_hash, role, is_active, "
            "must_change_password, is_admin, created_at) "
            "VALUES (1, 1, 'sam@example.com', 'Sam', 'x', 'owner', 1, 0, 0, '2026-12-01 00:00:00')"))
    good = backup.create_backup("manual")

    with engine.begin() as connection:
        connection.execute(text("UPDATE users SET name = 'Changed'"))
        if version == "from before encryption_keys":
            connection.execute(text("DROP TABLE encryption_keys"))
    set_version(engine, NEWER if version == "newer" else PREVIOUS)
    assert backup.version_problem() is not None

    assert manage.main(["restore", str(good.path), "--yes"]) == 0, capsys.readouterr().err
    assert backup.version_problem() is None
    with engine.connect() as connection:
        assert connection.execute(text("SELECT name FROM users")).scalars().all() == ["Sam"]
        assert connection.execute(text("SELECT action FROM audit_events")).scalars().all() == ["backup.restore"]
    engine.dispose()


# -----------------------------------------
# A new database
# -----------------------------------------

@sqlite_only
@pytest.mark.parametrize("exists", [False, True])
def test_a_new_database_is_still_created(tmp_path, monkeypatch, exists):
    path = tmp_path / "new" / "security_hub.db"
    if exists:  # an empty file, as sqlite3 leaves when something only opens it
        path.parent.mkdir()
        path.touch(mode=0o600)
    engine = create_engine(f"sqlite:///{path}")
    monkeypatch.setattr(backup, "engine", engine)
    assert "Starting Security Hub" in backup.version_problem()  # what a command says before the first start

    assert backup.prepare_database() == [f"Created a new database at {path.resolve()}"]
    assert backup.version_problem() is None
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    engine.dispose()


def test_a_command_never_makes_a_database(monkeypatch, capsys):
    engine = blank_database()
    monkeypatch.setattr(backup, "engine", engine)
    assert manage.main(["list-users"]) == 1
    assert "no database" in (said := capsys.readouterr().err) or "is empty" in said
    engine.dispose()


@sqlite_only
def test_tables_without_a_version_are_refused(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE assets (id INTEGER)")
    connection.close()
    engine = create_engine(f"sqlite:///{path}")
    monkeypatch.setattr(backup, "engine", engine)
    assert "before database migrations were added" in backup.version_problem()
    with pytest.raises(backup.BackupError, match="before database migrations"):
        backup.prepare_database()
    engine.dispose()
