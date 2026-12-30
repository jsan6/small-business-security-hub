import os
import sqlite3
from pathlib import Path

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent

# Anchored to backend/, so the app finds the same database whichever folder
# it is started from (start.py runs from the project root).
DEFAULT_DATABASE_URL = f"sqlite:///{BACKEND_DIR / 'security_hub.db'}"


def with_driver(url: str) -> str:
    """Hosting providers write postgres:// or postgresql://, without naming the driver we install."""
    scheme, separator, rest = url.partition("://")
    return f"postgresql+psycopg://{rest}" if separator and scheme in ("postgres", "postgresql") else url


def engine_options(url: str) -> dict:
    if url.startswith("sqlite"):
        return {"connect_args": {"check_same_thread": False}}
    # A hosted database closes idle connections. Check each one before using it, and replace a dead one.
    return {"pool_pre_ping": True}


DATABASE_URL = with_driver(os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL))
engine = create_engine(DATABASE_URL, **engine_options(DATABASE_URL))
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


# -----------------------------------------
# The same behaviour on SQLite and PostgreSQL
# -----------------------------------------

class NullCharacterError(ValueError):
    """Text with a null character, which PostgreSQL can't store. main.py answers 422."""

    message = "The text contains a hidden character that can't be saved. Retype it, or paste it as plain text."


def _has_null_character(value) -> bool:
    """True for such text, or a row or list of rows with some in it."""
    if isinstance(value, str):
        return "\x00" in value
    if isinstance(value, dict):
        value = value.values()
    elif not isinstance(value, (list, tuple)):
        return False
    return any(_has_null_character(item) for item in value)


@event.listens_for(Engine, "before_cursor_execute")
def _refuse_null_characters(_connection, _cursor, _statement, parameters, _context, _executemany):
    if _has_null_character(parameters):
        raise NullCharacterError(NullCharacterError.message)


@event.listens_for(Engine, "connect")
def _ignore_case_in_every_alphabet(connection, _record):
    """SQLite's own lower() only knows A to Z, so a search for "é" would miss "É"."""
    if isinstance(connection, sqlite3.Connection):
        connection.create_function(
            "lower", 1, lambda value: None if value is None else str(value).lower(), deterministic=True
        )


@event.listens_for(Engine, "checkout")
def _enforce_links(connection, _record, _proxy):
    """PostgreSQL always refuses a row that points to one that doesn't exist. SQLite only does if asked,
    each time a connection is opened. Set on every use, because migrations turn it off (alembic/env.py)."""
    if isinstance(connection, sqlite3.Connection):
        connection.execute("PRAGMA foreign_keys = ON")


class Base(DeclarativeBase):
    pass

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# -----------------------------------------
# One at a time
# -----------------------------------------

# What to wait for. The numbers only have to differ from each other.
FIRST_ACCOUNT = 1
WORKSPACE_OWNERS = 2


def one_at_a_time(db: Session, what: int, which: int = 0) -> None:
    """Wait until no other request is doing this, then hold it until commit or rollback.

    For a rule about several rows ("only one first account", "at least one
    owner") that a single UPDATE can't check. Read what the rule needs after
    calling this: anything read before may be out of date.
    """
    connection = db.connection()
    if connection.dialect.name == "postgresql":
        connection.execute(text("SELECT pg_advisory_xact_lock(:what, :which)"), {"what": what, "which": which})
    elif not connection.connection.dbapi_connection.in_transaction:
        # SQLite: be the one writer from now on, instead of from the first write.
        connection.exec_driver_sql("BEGIN IMMEDIATE")


def contains(column, text: str):
    """The column has exactly this text somewhere in it, ignoring capitals.

    In LIKE, % means "anything" and _ "any one character". Here they're only
    themselves, so searching for "50%" or "web_1" finds just that.
    """
    for special in ("/", "%", "_"):  # "/" first: it's what marks the other two
        text = text.replace(special, f"/{special}")
    return column.ilike(f"%{text}%", escape="/")
