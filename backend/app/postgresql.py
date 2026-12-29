"""What a hosted copy on PostgreSQL needs, and a SQLite file at home doesn't.

The site never upgrades a PostgreSQL database itself: with several servers and
no backup of its own, starting up is the wrong moment. It refuses to start
until someone has taken a snapshot and run the upgrade (docs/deploy.md).
"""

from alembic.runtime.migration import MigrationContext
from alembic.util import CommandError
from sqlalchemy import inspect

SNAPSHOT_FLAG = "i-have-a-snapshot"
UPGRADE = f"alembic -x {SNAPSHOT_FLAG}=yes upgrade head"
STEPS = 'Follow "Upgrading the database" in docs/deploy.md'

# Any number, as long as nothing else on the database uses it (database.py uses small ones).
_UPGRADE_LOCK = 7_305_411_926


def why_not_ready(engine, head: str, known: set[str]) -> str | None:
    """What to do before the site can start on this database, or None if it's ready."""
    with engine.connect() as connection:
        found = MigrationContext.configure(connection).get_current_heads()
        empty = not inspect(connection).get_table_names()
    if found == (head,):
        return None
    if empty:
        return f"This PostgreSQL database is empty. Set it up first, from backend/: {UPGRADE}"
    if not found:
        return "This PostgreSQL database has tables, but not Security Hub's. Check DATABASE_URL."
    if not set(found) <= known:
        return "This database was upgraded by a newer version of Security Hub. Update Security Hub first."
    return (
        f"The database needs upgrading ({', '.join(found)} -> {head}), and Security Hub doesn't do that itself "
        f"on PostgreSQL. {STEPS}: take a snapshot, then run, from backend/: {UPGRADE}"
    )


def check_allowed(work: str, x_arguments: dict) -> None:
    """Refuse a bare `alembic upgrade` or `downgrade`. For alembic/env.py, through migration_guard."""
    if x_arguments.get(SNAPSHOT_FLAG) == "yes":
        return
    loss = ", which can delete data" if work == "downgrade" else ""
    raise CommandError(
        f"Refused: this would {work} a PostgreSQL database{loss}. Nothing was changed. "
        f"{STEPS} first. Once you have a snapshot, add: -x {SNAPSHOT_FLAG}=yes"
    )


def wait_for_other_upgrades(connection) -> None:
    """Hold the upgrade lock until this transaction ends. A second upgrade waits, then has nothing to do."""
    connection.exec_driver_sql(f"SELECT pg_advisory_xact_lock({_UPGRADE_LOCK})")


def advance_ids(connection) -> list[str]:
    """Move each table's id counter past the ids already there. Returns the tables that needed it.

    PostgreSQL only counts ids it gave out itself. After rows are added with
    their ids (a migration, or data copied in), the next new row would get an
    id that's taken. Counters only ever go forward, so no id is reused.
    """
    moved = []
    quote = connection.dialect.identifier_preparer.quote
    for table in inspect(connection).get_table_names():
        columns = {column["name"] for column in inspect(connection).get_columns(table)}
        if "id" not in columns:
            continue
        counter = connection.exec_driver_sql("SELECT pg_get_serial_sequence(%s, 'id')", (quote(table),)).scalar()
        if counter is None:  # not a number, like user_sessions
            continue
        highest = connection.exec_driver_sql(f"SELECT max(id) FROM {quote(table)}").scalar()
        last, used = connection.exec_driver_sql(f"SELECT last_value, is_called FROM {counter}").one()
        if highest is not None and highest >= (last + 1 if used else last):
            connection.exec_driver_sql("SELECT setval(%s, %s)", (counter, highest))
            moved.append(table)
    return moved
