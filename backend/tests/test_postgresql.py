"""Running on PostgreSQL: connecting, refusing to upgrade by itself, and the same structure as SQLite.

The tests marked postgresql_only need a real server, so CI's PostgreSQL job runs them.
"""

import os
import subprocess
import sys
import time

import pytest
from alembic import command
from alembic.util import CommandError
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session

from app import backup, database, models, postgresql, serve
from app.main import app
from tests.conftest import BACKEND_DIR, alembic_config
from tests.databases import ON_POSTGRESQL, blank_database, new_database

postgresql_only = pytest.mark.skipif(not ON_POSTGRESQL, reason="Needs a PostgreSQL server; CI's PostgreSQL job runs this")

PREVIOUS = "194db64dc380"
BEFORE_WORKSPACES = "ffe9f15eaa3c"


# -----------------------------------------
# Connecting
# -----------------------------------------

@pytest.mark.parametrize("given, used", [
    ("postgres://u:p@db.example.com:5432/hub?sslmode=require", "postgresql+psycopg://u:p@db.example.com:5432/hub?sslmode=require"),
    ("postgresql://u:p@db.example.com/hub", "postgresql+psycopg://u:p@db.example.com/hub"),
    ("postgresql+psycopg://u@localhost/hub", "postgresql+psycopg://u@localhost/hub"),
    ("sqlite:////tmp/hub.db", "sqlite:////tmp/hub.db"),
])
def test_providers_addresses_work_as_given(given, used):
    assert database.with_driver(given) == used


def test_the_app_uses_the_address_it_was_given():
    pytest.importorskip("psycopg")
    found = subprocess.run(
        [sys.executable, "-c", "from app.database import engine; print(engine.url.drivername, engine.pool._pre_ping)"],
        cwd=BACKEND_DIR, env={**os.environ, "DATABASE_URL": "postgres://nobody@localhost/none"},
        capture_output=True, text=True, timeout=60,
    )
    assert found.stdout.split() == ["postgresql+psycopg", "True"], found.stderr


@postgresql_only
def test_a_dropped_connection_is_replaced():
    url = blank_database().url.render_as_string(hide_password=False)
    engine = create_engine(url, **database.engine_options(url))
    other = create_engine(url)
    with engine.connect() as connection:
        mine = connection.execute(text("SELECT pg_backend_pid()")).scalar()
    with other.connect() as connection:  # what a provider does to an idle connection
        assert connection.execute(text("SELECT pg_terminate_backend(:mine)"), {"mine": mine}).scalar()
    time.sleep(0.2)
    with engine.connect() as connection:
        assert connection.execute(text("SELECT 1")).scalar() == 1
    engine.dispose()
    other.dispose()


# -----------------------------------------
# The site never upgrades PostgreSQL by itself
# -----------------------------------------

def migrate(engine, revision="head", down=False):
    with engine.begin() as connection:
        config = alembic_config()
        config.attributes["connection"] = connection
        (command.downgrade if down else command.upgrade)(config, revision)


def tables(engine):
    return set(inspect(engine).get_table_names())


@pytest.fixture
def blank(monkeypatch):
    engine = blank_database()
    monkeypatch.setattr(backup, "engine", engine)
    yield engine
    engine.dispose()


@postgresql_only
def test_an_empty_database_is_refused_and_left_empty(blank):
    with pytest.raises(backup.BackupError, match="is empty.*upgrade head"):
        backup.prepare_database()
    assert tables(blank) == set()


@postgresql_only
def test_a_pending_migration_is_refused_and_not_applied(blank):
    migrate(blank, PREVIOUS)
    with pytest.raises(backup.BackupError, match=f"{PREVIOUS} -> .*take a snapshot"):
        backup.prepare_database()
    with blank.connect() as connection:
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalars().all() == [PREVIOUS]

    migrate(blank)
    assert backup.prepare_database() == []


@postgresql_only
def test_unknown_databases_are_refused(blank):
    with blank.begin() as connection:
        connection.execute(text("CREATE TABLE something_else (id int)"))
    with pytest.raises(backup.BackupError, match="not Security Hub's"):
        backup.prepare_database()

    migrate(blank)
    with blank.begin() as connection:
        connection.execute(text("UPDATE alembic_version SET version_num = 'ffffffffffff'"))
    with pytest.raises(backup.BackupError, match="newer version"):
        backup.prepare_database()


@postgresql_only
def test_both_ways_of_starting_refuse(blank, monkeypatch, tmp_path, capsys):
    (tmp_path / "index.html").write_text("<p>hi</p>")
    monkeypatch.setenv("FRONTEND_DIST", str(tmp_path))
    monkeypatch.setattr("uvicorn.run", lambda *a, **k: pytest.fail("the site started"))
    assert serve.main(["--no-browser", "--port", "18765"]) == 1
    assert "Can't start: This PostgreSQL database is empty" in capsys.readouterr().err

    with pytest.raises(backup.BackupError, match="is empty"):
        with TestClient(app):  # uvicorn app.main:app
            pytest.fail("the API started")
    assert tables(blank) == set()


def alembic(engine, *arguments):
    environment = {**os.environ, "DATABASE_URL": engine.url.render_as_string(hide_password=False)}
    return subprocess.Popen(
        [sys.executable, "-m", "alembic", *arguments], cwd=BACKEND_DIR, env=environment,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )


@postgresql_only
def test_alembic_needs_the_snapshot_flag(blank):
    refused = alembic(blank, "upgrade", "head")
    assert "Refused: this would upgrade" in refused.communicate(timeout=60)[0] and refused.returncode != 0
    assert tables(blank) == set()

    allowed = alembic(blank, "-x", "i-have-a-snapshot=yes", "upgrade", "head")
    assert allowed.wait(60) == 0
    before = tables(blank)

    for flags in ([], ["-x", "i-have-a-snapshot=no"], ["-x", "i-have-a-backup=yes"]):
        refused = alembic(blank, *flags, "downgrade", "-1")
        assert "which can delete data" in refused.communicate(timeout=60)[0] and refused.returncode != 0
    assert tables(blank) == before
    assert backup.prepare_database() == []  # still at the newest version

    # Looking is always allowed.
    checks = [alembic(blank, "current"), alembic(blank, "check")]
    said = [check.communicate(timeout=60)[0] for check in checks]
    assert "(head)" in said[0] and "No new upgrade operations detected" in said[1]


@postgresql_only
def test_only_one_upgrade_at_a_time(blank):
    holder = blank.connect()
    transaction = holder.begin()
    postgresql.wait_for_other_upgrades(holder)
    upgrades = [alembic(blank, "-x", "i-have-a-snapshot=yes", "upgrade", "head") for _ in range(2)]
    try:
        waiting = text("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND NOT granted "
                       "AND database = (SELECT oid FROM pg_database WHERE datname = current_database())")
        until = time.monotonic() + 30
        while holder.execute(waiting).scalar() < 2:
            assert time.monotonic() < until, "the upgrades didn't wait"
            assert all(upgrade.poll() is None for upgrade in upgrades), "an upgrade didn't wait"
            time.sleep(0.05)
        assert "users" not in tables(blank)
    finally:
        transaction.rollback()
        holder.close()
        said = [upgrade.communicate(timeout=60)[0] for upgrade in upgrades]
    assert [upgrade.returncode for upgrade in upgrades] == [0, 0], said
    assert backup.prepare_database() == []


# -----------------------------------------
# New ids after rows that came with theirs
# -----------------------------------------

@postgresql_only
def test_new_ids_are_free_after_a_migration_that_adds_rows(blank):
    """add_workspaces gives existing data workspace 1 by hand."""
    migrate(blank, BEFORE_WORKSPACES)
    with blank.begin() as connection:
        connection.execute(text(
            "INSERT INTO users (id, email, name, password_hash, role, is_active, must_change_password, created_at) "
            "VALUES (7, 'me@example.com', 'Me', 'x', 'owner', true, false, '2026-12-01')"
        ))
    migrate(blank)
    with Session(blank) as db:
        workspace = models.Workspace()
        db.add(workspace)
        db.flush()
        user_id = db.execute(text(
            "INSERT INTO users (workspace_id, email, name, password_hash, role, is_active, must_change_password, is_admin, "
            "created_at) VALUES (1, 'b@example.com', 'B', 'x', 'member', true, false, false, '2026-12-01') RETURNING id"
        )).scalar()
        assert (workspace.id, user_id) == (2, 8)


@postgresql_only
def test_id_counters_only_go_forward():
    engine = new_database()
    add = text("INSERT INTO workspaces (created_at) VALUES ('2026-12-01') RETURNING id")
    with engine.begin() as connection:
        assert postgresql.advance_ids(connection) == []  # nothing there yet
        assert [connection.execute(add).scalar() for _ in range(3)] == [1, 2, 3]
        connection.execute(text("DELETE FROM workspaces WHERE id > 1"))
        assert postgresql.advance_ids(connection) == []
        assert connection.execute(add).scalar() == 4  # not 2 again
        connection.execute(text("INSERT INTO workspaces (id, created_at) VALUES (5, '2026-12-01'), (90, '2026-12-01')"))
        assert postgresql.advance_ids(connection) == ["workspaces"]
        assert connection.execute(add).scalar() == 91
    engine.dispose()


# -----------------------------------------
# The same structure on both
# -----------------------------------------

def structure(engine) -> dict[str, object]:
    """Every table's columns, limits, keys, links and indexes, written the same way for both databases."""
    look = inspect(engine)
    found = {}
    for table in look.get_table_names():
        for column in look.get_columns(table):
            kind = column["type"]
            found[f"{table}.{column['name']}"] = (
                kind.as_generic().__class__.__name__, getattr(kind, "length", None),
                "NULL" if column["nullable"] else "NOT NULL",
            )
            default = column["default"]
            if default is not None and "nextval" not in default:
                plain = default.split("::")[0].strip("'()")
                found[f"{table}.{column['name']} default"] = {"0": "false", "1": "true"}.get(plain, plain)
        found[f"{table} key"] = look.get_pk_constraint(table)["constrained_columns"]
        found[f"{table} links"] = sorted(
            (link["constrained_columns"], link["referred_table"], link["referred_columns"], link["options"].get("ondelete"))
            for link in look.get_foreign_keys(table)
        )
        # SQLite and PostgreSQL disagree on what's a constraint and what's its index, so join them.
        unique = {tuple(c["column_names"]) for c in look.get_unique_constraints(table)}
        unique |= {tuple(i["column_names"]) for i in look.get_indexes(table) if i["unique"]}
        found[f"{table} unique"] = sorted(unique)
        found[f"{table} indexes"] = sorted(tuple(i["column_names"]) for i in look.get_indexes(table) if not i["unique"])
        found[f"{table} checks"] = sorted(c["sqltext"] for c in look.get_check_constraints(table))
    return found


@postgresql_only
def test_sqlite_and_postgresql_have_the_same_structure(tmp_path):
    backup.upgrade_file(tmp_path / "home.db")
    home, hosted = open_sqlite(tmp_path / "home.db"), new_database()
    try:
        on_sqlite, on_postgresql = structure(home), structure(hosted)
    finally:
        home.dispose()
        hosted.dispose()
    assert len(on_sqlite) > 200
    assert {k: v for k, v in on_sqlite.items() if on_postgresql.get(k) != v} == {}
    assert on_postgresql.keys() == on_sqlite.keys()


def open_sqlite(path):
    return create_engine(f"sqlite:///{path}")


@postgresql_only
def test_the_guard_itself():
    with pytest.raises(CommandError, match="would downgrade.*can delete data"):
        postgresql.check_allowed("downgrade", {})
    postgresql.check_allowed("upgrade", {"i-have-a-snapshot": "yes"})


@postgresql_only
def test_a_tests_databases_are_dropped_and_others_stay():
    from tests import databases

    kept = new_database()
    with databases.dropped_afterwards():
        gone = new_database()
        still_open = gone.connect()  # a test that forgets to close it mustn't leave the database behind
        still_open.execute(text("SELECT 1"))
    with kept.connect() as connection:
        names = set(connection.scalars(text("SELECT datname FROM pg_database")))
    assert kept.url.database in names and gone.url.database not in names
    with new_database().connect() as connection:  # the template is still there, and no name is used twice
        assert connection.scalar(text("SELECT count(*) FROM users")) == 0
