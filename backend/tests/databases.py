"""Databases for the tests: SQLite files, or PostgreSQL when TEST_DATABASE_URL is set.

Every database here is new and thrown away afterwards. On PostgreSQL,
TEST_DATABASE_URL only says which server to use: the tests make databases of
their own there (sh_test_...) and never write to the one it names.
"""

import atexit
import itertools
import os
import shutil
import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import SQLAlchemyError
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

# TEST_ENCRYPTED=1: run the tests on databases whose data key has been changed since
# encryption was switched on. Every database is encrypted either way (conftest.py makes the keys).
KEY_CHANGED = os.environ.get("TEST_ENCRYPTED") == "1"
NEW_KEY = None  # the key it was changed to

_folder = Path(tempfile.mkdtemp(prefix="security_hub_tests_"))
_prefix = f"sh_test_{os.getpid()}_{uuid.uuid4().hex[:6]}"
_made: list[str] = []  # PostgreSQL databases that are still to be dropped
_numbers = itertools.count()
_template: str | None = None


def _on_server(*statements: str) -> None:
    server = create_engine(_server, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    with server.connect() as connection:
        for statement in statements:
            connection.exec_driver_sql(statement)


def _drop(names: list[str]) -> None:
    if names:
        # Close our own leftover connections, then drop. Not WITH (FORCE): that
        # fails when PostgreSQL's own clean-up worker is looking at the database.
        listed = ", ".join(f"'{name}'" for name in names)
        _on_server(
            f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname IN ({listed}) AND usename = current_user",
            *(f'DROP DATABASE IF EXISTS "{name}"' for name in names),
        )


@atexit.register
def _clean_up() -> None:
    shutil.rmtree(_folder, ignore_errors=True)
    _drop(_made)


@contextmanager
def dropped_afterwards():
    """Drops the PostgreSQL databases made inside it. CI keeps them in memory, which runs full if they all stay."""
    before = set(_made)
    yield
    template = make_url(_template).database if _template else None
    done = [name for name in _made if name not in before and name != template]
    try:
        _drop(done)
    except SQLAlchemyError as problem:  # not this test's fault: what's still there goes at the end
        print(f"A test database couldn't be dropped yet: {type(problem).__name__}")
        return
    _made[:] = [name for name in _made if name not in done]


def blank_url(template: str | None = None) -> str:
    """The address of a new database with no tables, or of a copy of a template."""
    if not ON_POSTGRESQL:
        path = _folder / f"{uuid.uuid4().hex}.db"
        if template:
            shutil.copyfile(make_url(template).database, path)
        return f"sqlite:///{path}"

    name = f"{_prefix}_{next(_numbers)}"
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


def change_key(engine: Engine) -> None:
    """With TEST_ENCRYPTED=1, change the key the way the app does."""
    if KEY_CHANGED:
        from app import key_change

        key_change.start_using(engine, NEW_KEY)
        key_change.finish(engine)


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
        change_key(engine)
        engine.dispose()
        _template = url
    return open_database(blank_url(_template))


def answer(question: str) -> str:
    """What someone who has their key types when apply-migrations asks. Fails on any other question."""
    from app import data_key

    if question == "Type the last 4 characters of your key's fingerprint: ":
        return data_key.load().fingerprint[-4:]
    assert question == "Apply to the real database? (yes/no) ", question
    return "yes"


# For files that test the SQLite-only tools (backups, restore, the lock file).
sqlite_only = pytest.mark.skipif(ON_POSTGRESQL, reason="SQLite files only; the SQLite run covers this")
