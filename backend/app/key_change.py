"""Changing the data key, going on without a lost one, and bringing it back.

Behind python -m app.manage key rotate | lost | found (see key_commands.py).
Nothing here ever deletes a value or a key.

encryption_keys lists every key this database has used:

    in use      the newest that's neither retired nor lost; new values use it
    unfinished  an older one that's neither: values are still being moved off it
    retired     nothing needs it any more, except backups from before the change
    lost        values made with it can't be read until it's found

A change of key adds the new key's row, then encrypts the values again a few
at a time. Every value says which key made it, so all of them can be read
throughout, and stopping anywhere is safe: the next run carries on.
"""

from dataclasses import dataclass, field

from sqlalchemy import insert, select, text, update
from sqlalchemy.engine import Connection, Engine

from . import data_key, models, sealing
from .data_key import DataKey, DataKeyError

BATCH = 200

_KEYS = models.EncryptionKey.__table__

# What each encrypted column is called when counting for a person: (one, several).
NAMES = {
    "users": ("two-step sign-in", "two-step sign-ins"),
    "bad_days": ("saved “I think I got hacked” list", "saved “I think I got hacked” lists"),
    "device_apps": ("computer’s app versions", "computers’ app versions"),
    "leavings": ("leaving checklist", "leaving checklists"),
    "guide_progress": ("guide someone is following", "guides people are following"),
    "breach_watches": ("address watched for data breaches", "addresses watched for data breaches"),
    "online_accounts": ("account on the Accounts page", "accounts on the Accounts page"),
    "device_reports": ("computer report", "computer reports"),
    "mobile_checks": ("phone check", "phone checks"),
    "domain_scans": ("domain check result", "domain check results"),
    "network_devices": ("network device", "network devices"),
    "network_people": ("name on the Network page", "names on the Network page"),
    "server_door_checks": ("result of checking a server's doors", "results of checking servers' doors"),
    "network_door_checks": ("result of checking a device's doors", "results of checking devices' doors"),
    "audit_events": ("phone check in the audit log", "phone checks in the audit log"),
}


def is_here(row) -> bool:
    found, _ = data_key.available()
    return any((key.version, key.fingerprint) == (row.version, row.fingerprint) for key in found)


def open_rows(connection: Connection) -> list:
    """The key in use, and any older one that values are still being moved off."""
    return [row for row in sealing.listed(connection) if row.retired_at is None and row.lost_at is None]


def next_version(engine: Engine) -> int:
    with engine.connect() as connection:
        used = [row.version for row in sealing.listed(connection)]
    return max([*used, *(key.version for key in data_key.available()[0])], default=0) + 1


# -----------------------------------------
# The encrypted values
# -----------------------------------------

def _places():
    """(table, column, the one entry inside it or None)"""
    tables = models.Base.metadata.tables
    for name, columns in sealing.SEALED_COLUMNS.items():
        for column in columns:
            yield tables[name], tables[name].c[column], None
    audit = tables["audit_events"]
    yield audit, audit.c.changes, sealing.AUDIT_FIELD


def _batches(engine: Engine, table, column, part):
    """(connection, [(record number, whole stored value, encrypted value)]), each batch in its own transaction."""
    after = 0
    while True:
        query = select(table.c.id, column).where(table.c.id > after, column.is_not(None)).order_by(table.c.id).limit(BATCH)
        if part is not None:
            query = query.where(table.c.action == sealing.AUDIT_ACTION)
        with engine.begin() as connection:
            rows = connection.execute(query.with_for_update()).all()
            if not rows:
                return
            after = rows[-1].id
            yield connection, [
                (number, whole, whole if part is None else whole.get(part))
                for number, whole in rows if whole is not None
            ]


def version_of(stored) -> int | None:
    """Which key made a stored value, or None if it isn't an encrypted value."""
    if not sealing.is_sealed(stored):
        return None
    number = stored.removeprefix(sealing.MARK).partition(".")[0]
    return int(number[:9]) if number.isascii() and number.isdigit() else None


def count(engine: Engine, versions: set[int]) -> dict[str, int]:
    """How many values, by table, were made with any of these keys."""
    found = {}
    for table, column, part in _places():
        number = sum(
            version_of(stored) in versions
            for _connection, items in _batches(engine, table, column, part) for _id, _whole, stored in items
        )
        if number:
            found[table.name] = number
    return found


def describe(counts: dict[str, int]) -> list[str]:
    return [f"{number:,} {NAMES[table][number != 1]}" for table, number in counts.items()]


@dataclass
class Moved:
    """What encrypting everything with the key in use came to."""
    changed: int = 0
    already: int = 0
    needs_lost_key: int = 0
    damaged: list[str] = field(default_factory=list)  # where, never what


def move_everything(engine: Engine) -> Moved:
    """Encrypt every value with the key in use. Can be stopped and run again."""
    result = Moved()
    sealing.forget_keys()
    for table, column, part in _places():
        place = column.name if part is None else f"{column.name}.{part}"
        for connection, items in _batches(engine, table, column, part):
            row = sealing.in_use(connection)
            keys = sealing.keys(connection)
            key = keys.get(row.version)
            if key is None or key.fingerprint != row.fingerprint:
                raise DataKeyError(f"The data key with fingerprint {row.fingerprint} isn't here.")
            for number, whole, stored in items:
                if stored is None:
                    continue
                version = version_of(stored)
                if version == key.version:
                    result.already += 1
                    continue
                if version is not None and version not in keys:
                    result.needs_lost_key += 1
                    continue
                try:
                    value = sealing.open_stored(connection, stored, table.name, place, number)
                except sealing.Unreadable as error:
                    result.damaged.append(str(error))  # left exactly as it is
                    continue
                sealed = sealing.seal(value, key, table.name, place, number)
                if sealing.unseal(sealed, {key.version: key}, table.name, place, number) != value:
                    raise DataKeyError("A value didn't read back the same, so it wasn't changed.")
                new = sealed if part is None else {**whole, part: sealed}
                connection.execute(update(table).where(table.c.id == number).values({column.name: new}))
                result.changed += 1
    return result


# -----------------------------------------
# The list of keys
# -----------------------------------------

def _hold_list(connection: Connection) -> None:
    """Wait until nobody is halfway through saving with the key in use, and make new ones wait.

    PostgreSQL only: on SQLite the site is stopped (key_commands.py).
    """
    if connection.dialect.name == "postgresql":
        connection.execute(text("LOCK TABLE encryption_keys IN EXCLUSIVE MODE"))


def _add(connection: Connection, key: DataKey) -> None:
    connection.execute(insert(_KEYS).values(
        version=key.version, label=key.label, fingerprint=key.fingerprint, created_at=models.utc_now()))


def _set(connection: Connection, row, **values) -> None:
    connection.execute(update(_KEYS).where(_KEYS.c.id == row.id).values(**values))


def start_using(engine: Engine, key: DataKey) -> None:
    """From here on, new values are encrypted with this key."""
    with engine.begin() as connection:
        _hold_list(connection)
        if any(row.version >= key.version for row in sealing.listed(connection)):
            raise DataKeyError(f"The new key must have a higher version than any used before, not {key.version}.")
        _add(connection, key)


def finish(engine: Engine) -> Moved:
    """Move everything to the key in use, then retire the older ones."""
    result = move_everything(engine)
    with engine.begin() as connection:
        _hold_list(connection)
        current = sealing.in_use(connection)
        for row in open_rows(connection):
            # Not one whose key is missing: its values couldn't be moved.
            if row.version != current.version and is_here(row):
                _set(connection, row, retired_at=models.utc_now())
    return result


def go_on_without(engine: Engine, key: DataKey) -> None:
    """Mark the missing keys as lost, and use this new one from now on. Deletes nothing."""
    with engine.begin() as connection:
        _hold_list(connection)
        if any(row.version >= key.version for row in sealing.listed(connection)):
            raise DataKeyError(f"The new key must have a higher version than any used before, not {key.version}.")
        for row in open_rows(connection):
            if not is_here(row):
                _set(connection, row, lost_at=models.utc_now())
        _add(connection, key)


def bring_back(engine: Engine) -> Moved:
    """Lost keys that are here again: read their values, and move them to the key in use."""
    with engine.begin() as connection:
        _hold_list(connection)
        for row in sealing.listed(connection):
            if row.lost_at is not None and is_here(row):
                _set(connection, row, lost_at=None)
    return finish(engine)
