"""Stops a bare `alembic upgrade` or `alembic downgrade` from changing the real database.

alembic/env.py calls this before any migration runs. The real database is the
default one (database.DEFAULT_DATABASE_URL). What counts is the file actually
open, so reaching it through DATABASE_URL or a symlink changes nothing. Any
other SQLite file, and a brand-new one with no tables, is unaffected.

On PostgreSQL there's no telling which database is the real one, so all of
them need the flag that says you have a snapshot (postgresql.py).
"""

import os

from alembic.util import CommandError
from sqlalchemy.engine import make_url

from . import database, postgresql

BACKUP_FLAG = "i-have-a-backup"
# Set in Config.attributes by backup.upgrade_file, once a verified backup exists.
BACKED_UP = "database_backed_up"


def open_file(connection) -> str:
    """The database file a SQLite connection really has open ("" for in-memory)."""
    rows = connection.exec_driver_sql("PRAGMA database_list").all()
    return next(row[2] for row in rows if row[1] == "main")


def is_real_database(connection) -> bool:
    if connection.dialect.name != "sqlite":
        return False
    real = make_url(database.DEFAULT_DATABASE_URL).database
    opened = open_file(connection)
    return bool(opened) and os.path.exists(real) and os.path.samefile(opened, real)


def _has_data_tables(connection) -> bool:
    return connection.exec_driver_sql(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' "
        "AND name NOT LIKE 'sqlite_%' AND name != 'alembic_version' LIMIT 1"
    ).first() is not None


def check(connection, migration_context, config, x_arguments: dict) -> None:
    """Raise CommandError if this Alembic command mustn't run on this database."""
    # Alembic names the work "upgrade" or "downgrade"; stamp, current, check
    # and revision have other names. Looking at the command, not its steps,
    # refuses it even when there'd be nothing to do.
    work = getattr(migration_context.opts.get("fn"), "__name__", "")
    if work not in ("upgrade", "downgrade"):
        return
    if connection.dialect.name == "postgresql":
        postgresql.check_allowed(work, x_arguments)
        return
    if not is_real_database(connection):
        return

    if work == "downgrade":
        if x_arguments.get(BACKUP_FLAG) != "yes":
            raise CommandError(
                "Refused: this would downgrade your real database "
                f"({open_file(connection)}), which can delete data. Nothing was changed. "
                "To test a migration, run: python -m app.manage test-migration. "
                "If you really mean it and have a backup, run: "
                f"alembic -x {BACKUP_FLAG}=yes downgrade ..."
            )
    elif _has_data_tables(connection) and not config.attributes.get(BACKED_UP):
        raise CommandError(
            "Refused: this would upgrade your real database "
            f"({open_file(connection)}) without a backup. Nothing was changed. "
            "Run this instead, which backs it up first: python -m app.manage apply-migrations"
        )
