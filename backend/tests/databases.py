"""Databases for the tests: SQLite files, or PostgreSQL when TEST_DATABASE_URL is set.

Every database here is new and thrown away afterwards. On PostgreSQL,
TEST_DATABASE_URL only says which server to use: the tests make databases of
their own there (sh_test_...) and never write to the one it names.
"""

import atexit
import os
import shutil
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest
from sqlalchemy import DateTime, bindparam, create_engine, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.pool import NullPool

SERVER_URL = os.environ.get("TEST_DATABASE_URL", "")
ON_POSTGRESQL = bool(SERVER_URL)
if ON_POSTGRESQL:
    _server = make_url(SERVER_URL)
    if _server.get_backend_name() != "postgresql" or "test" not in (_server.database or ""):
        raise pytest.UsageError(
            "TEST_DATABASE_URL must be a PostgreSQL database with \"test\" in its name, "
            "for example postgresql+psycopg://security_hub_test@localhost/security_hub_test"
        )

# Set by conftest.py: run the tests with encryption switched on.
ENCRYPTED = os.environ.get("TEST_ENCRYPTED") == "1"
KEY_IN_USE: tuple[int, str, str] | None = None  # version, label, fingerprint

_folder = Path(tempfile.mkdtemp(prefix="security_hub_tests_"))
_prefix = f"sh_test_{os.getpid()}_{uuid.uuid4().hex[:6]}"
_made: list[str] = []  # PostgreSQL databases to drop at the end
_template: str | None = None


def _on_server(*statements: str) -> None:
    server = create_engine(_server, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    with server.connect() as connection:
        for statement in statements:
            connection.exec_driver_sql(statement)


@atexit.register
def _clean_up() -> None:
    shutil.rmtree(_folder, ignore_errors=True)
    if _made:
        # Close our own leftover connections, then drop. Not WITH (FORCE): that
        # fails when PostgreSQL's own clean-up worker is looking at the database.
        _on_server(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            f"WHERE datname LIKE '{_prefix}%%' AND usename = current_user",
            *(f'DROP DATABASE "{name}"' for name in _made),
        )


def blank_url(template: str | None = None) -> str:
    """The address of a new database with no tables, or of a copy of a template."""
    if not ON_POSTGRESQL:
        path = _folder / f"{uuid.uuid4().hex}.db"
        if template:
            shutil.copyfile(make_url(template).database, path)
        return f"sqlite:///{path}"

    name = f"{_prefix}_{len(_made)}"
    copy_of = make_url(template).database if template else "template0"
    _on_server(f'CREATE DATABASE "{name}" TEMPLATE "{copy_of}"')
    _made.append(name)
    # Thrown away anyway, so don't wait for the disk on every commit.
    # And in a time zone other than UTC, so a time that isn't converted shows up
    # on every computer (CI's server is in UTC, a Mac's is in local time).
    _on_server(
        f'ALTER DATABASE "{name}" SET synchronous_commit = off',
        f'ALTER DATABASE "{name}" SET timezone = \'America/New_York\'',
    )
    return _server.set(database=name).render_as_string(hide_password=False)


def open_database(url: str) -> Engine:
    return create_engine(url, connect_args={} if ON_POSTGRESQL else {"check_same_thread": False})


def switch_on(engine: Engine) -> None:
    """With TEST_ENCRYPTED=1, say which key is in use, which is what turns encryption on."""
    if KEY_IN_USE is None:
        return
    with engine.begin() as connection:
        connection.execute(
            text("INSERT INTO encryption_keys (version, label, fingerprint, created_at) VALUES (:v, :l, :f, :t)")
            .bindparams(bindparam("t", type_=DateTime(timezone=True))),
            dict(zip("vlf", KEY_IN_USE), t=datetime.now(timezone.utc)),
        )


def switch_off(engine: Engine) -> None:
    if KEY_IN_USE is not None:
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM encryption_keys"))


def blank_database() -> Engine:
    """A new database with no tables, for tests that run the migrations themselves."""
    return open_database(blank_url())


def new_database() -> Engine:
    """A new, empty, fully migrated database.

    The migrations run once per test process; each database is a copy of that.
    """
    global _template
    if _template is None:
        from alembic import command

        from tests.conftest import alembic_config

        url = blank_url()
        engine = open_database(url)
        with engine.begin() as connection:
            config = alembic_config()
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
        switch_on(engine)
        engine.dispose()
        _template = url
    return open_database(blank_url(_template))


# For tests about databases from before encryption, or without it. They always run in the ordinary run.
encryption_off_only = pytest.mark.skipif(ENCRYPTED, reason="About encryption being off; the ordinary run covers this")

# For files that test the SQLite-only tools (backups, restore, the lock file).
sqlite_only = pytest.mark.skipif(ON_POSTGRESQL, reason="SQLite files only; the SQLite run covers this")
