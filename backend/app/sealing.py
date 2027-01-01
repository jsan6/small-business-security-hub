"""Encrypting the few values a stolen database mustn't give away (step 7).

Always on: the newest migration encrypts what was there and names the key in
the table encryption_keys, and a new database gets its key before it's made.
If that table ever names no key, something is wrong, so nothing is saved
readable instead: the site won't start, and saving one of these values fails.

What's covered: two-step secrets, device reports' checks, phone check answers
(and their copies in the audit log), domain check results, and what someone
answered in "I think I got hacked".

How: AES-256-GCM from the `cryptography` package, with a new random 96-bit nonce
every time. A stored value looks like this:

    shd1.<key version>.<nonce and encrypted value, base64>

The version, table, column and record number are authenticated with it, so a
value that's been changed, or copied to another place, is refused. So is a
plain value once encryption is on: otherwise someone who can write to the
database could swap in a two-step secret of their own.

models.py keeps each value in a "..._stored" attribute, exactly as in the
database. The normal attribute (report.checks) opens it, and raises Unreadable
if it can't. Every place that reads one must handle that. Saving is done here,
by the events at the end of this file.
"""

import base64
import binascii
import hashlib
import hmac
import json
import logging
import re
import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import event, inspect, select
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Session, object_session

from . import data_key

logger = logging.getLogger("security_hub")

MARK = "shd1."
NONCE_BYTES = 12
# What a new record holds until its number is known, moments later in the same transaction.
_WAITING = "shd1.waiting"

CANT_BE_READ = "can't be read"


class SealingError(RuntimeError):
    """A value couldn't be encrypted, so it wasn't saved. Never holds the value."""


class Unreadable(Exception):
    """A stored value can't be opened. Says where and why, never what."""


# -----------------------------------------
# One value
# -----------------------------------------

def is_sealed(stored) -> bool:
    return isinstance(stored, str) and stored.startswith(MARK)


def _place(version: int, table: str, column: str, record: int) -> bytes:
    # A JSON list, so no two different places can look the same.
    return json.dumps(["shd1", version, table, column, record]).encode()


def seal(value, key: data_key.DataKey, table: str, column: str, record: int) -> str:
    plain = json.dumps(value, ensure_ascii=False, allow_nan=False).encode()
    nonce = secrets.token_bytes(NONCE_BYTES)
    sealed = AESGCM(key.material).encrypt(nonce, plain, _place(key.version, table, column, record))
    return f"{MARK}{key.version}.{base64.urlsafe_b64encode(nonce + sealed).decode()}"


def unseal(stored: str, keys: dict[int, data_key.DataKey], table: str, column: str, record: int):
    where = f"{table}.{column}, record {record}"
    version_text, _, body = stored.removeprefix(MARK).partition(".")
    if not (version_text.isascii() and version_text.isdigit() and body):
        raise Unreadable(f"{where}: damaged")
    version = int(version_text[:9])
    key = keys.get(version)
    if key is None:
        raise Unreadable(f"{where}: needs version {version} of the data key, which isn't here")
    try:
        raw = base64.b64decode(body, altchars=b"-_", validate=True)
        plain = AESGCM(key.material).decrypt(raw[:NONCE_BYTES], raw[NONCE_BYTES:], _place(version, table, column, record))
        return json.loads(plain)
    except (InvalidTag, ValueError, binascii.Error):
        # ValueError: too short, or not the JSON we wrote. "from None" keeps the content out of tracebacks.
        raise Unreadable(f"{where}: the key is wrong, or the value was changed or moved") from None


# -----------------------------------------
# The keys this copy has
# -----------------------------------------

_keys: list[data_key.DataKey] | None = None


def _here() -> list[data_key.DataKey]:
    """Every key here. Read once, so the site keeps working if a file goes away while it runs."""
    global _keys
    if _keys is None:
        found, problems = data_key.available()
        for problem in problems:
            logger.error("%s", problem)  # its words never include the key
        if not found:
            return []
        _keys = found
    return _keys


def keys(connection=None) -> dict[int, data_key.DataKey]:
    """By version, for this database.

    Two computers can each have a version 1, and after a move both can be
    here. The database's own list says which one it means.
    """
    found: dict[int, data_key.DataKey] = {}
    unclear = False
    for key in _here():
        unclear |= key.version in found
        found.setdefault(key.version, key)
    if unclear and connection is not None:
        by_fingerprint = {(key.version, key.fingerprint): key for key in _here()}
        for row in listed(connection):
            if key := by_fingerprint.get((row.version, row.fingerprint)):
                found[row.version] = key
    return found


def forget_keys() -> None:
    """Read the key again next time."""
    global _keys
    _keys = None


# -----------------------------------------
# Is it on?
# -----------------------------------------

def listed(connection) -> list:
    """Every key this database has ever used, oldest first."""
    from . import models

    table = models.EncryptionKey.__table__
    return connection.execute(select(table).order_by(table.c.version)).all()


def in_use(connection, *, hold: bool = False):
    """The row in encryption_keys for the key new values are encrypted with. None should never happen.

    Takes a session or a connection. hold: don't let the key be changed until
    this transaction ends (PostgreSQL; on SQLite the site is stopped for that).
    """
    from . import models

    table = models.EncryptionKey.__table__
    query = (
        select(table).where(table.c.retired_at.is_(None), table.c.lost_at.is_(None))
        .order_by(table.c.version.desc()).limit(1)
    )
    return connection.execute(query.with_for_update(read=True) if hold else query).first()


def _key_for_saving(connection) -> data_key.DataKey:
    """Never falls back to plain text."""
    row = in_use(connection, hold=True)
    if row is None:
        raise SealingError("Nothing was saved: this database should be encrypted, but it doesn't say with which key.")
    key = keys(connection).get(row.version)
    if key is None or key.fingerprint != row.fingerprint:
        raise SealingError(
            f"Nothing was saved: this needs the data key with fingerprint {row.fingerprint}, and it isn't here."
        )
    return key


NOT_ON = (
    "This database should be encrypted, but it doesn't say with which key, so something else may have changed it. "
    "Security Hub won't start, because what you save next wouldn't be protected. Nothing was changed. "
    "Restore your newest good backup: python -m app.manage restore <file>"
)


def why_not_ready(db: Session) -> str | None:
    """Why the site mustn't start: encryption isn't on, or the right key isn't here."""
    row = in_use(db)
    if row is None:
        return NOT_ON
    found, _ = data_key.available()
    if any((key.version, key.fingerprint) == (row.version, row.fingerprint) for key in found):
        return None
    needed = f"This database is encrypted with the data key whose fingerprint is {row.fingerprint}."
    if data_key.from_environment() or data_key.hosted():
        what_to_do = f"Put your saved copy of that key in {data_key.KEY_VARIABLE}, then start again."
    else:
        what_to_do = f"Put your saved copy back with: {data_key.FOUND_COMMAND}"
    what_to_do += f" If it's gone for good: {data_key.LOST_COMMAND}. Your data hasn't been changed."
    try:
        key = data_key.load()
    except data_key.DataKeyError as error:
        return f"{needed} {error} {what_to_do}"
    return f"{needed} The one here is a different key ({key.fingerprint}). {what_to_do}"


def start_notes(db: Session) -> list[str]:
    """What the person starting the site should know about their keys."""
    rows = listed(db)
    current = in_use(db)
    if current is None:
        return []
    notes = []
    if any(row.version != current.version and row.retired_at is None and row.lost_at is None for row in rows):
        notes.append(f"NOTE: Changing the data key isn't finished. Everything still works. To finish, stop the site and run: {data_key.CHANGE_COMMAND}")
    elif (newest := max((key.version for key in _here()), default=0)) > max(row.version for row in rows):
        notes.append(f"NOTE: This data uses an older data key (version {current.version}; you have version {newest}). To change to the newer one, stop the site and run: {data_key.CHANGE_COMMAND}")
    if lost := [row.fingerprint for row in rows if row.lost_at is not None]:
        notes.append(f"NOTE: Some data needs a lost key ({', '.join(lost)}). If you find it: {data_key.FOUND_COMMAND}")
    return notes


# -----------------------------------------
# On the models
# -----------------------------------------

def _whole(value):
    return value


def open_stored(connection, stored, table: str, column: str, record: int):
    """A stored value, opened. None stays None."""
    if stored is None:
        return None
    if not is_sealed(stored):
        raise Unreadable(f"{table}.{column}, record {record}: it isn't encrypted, and should be")
    return unseal(stored, keys(connection), table, column, record)


def log_unreadable(error: Unreadable) -> None:
    logger.warning("A stored value can't be read. %s", error)


def sealed_property(column: str) -> hybrid_property:
    """The readable side of `<column>_stored`. In queries it's the stored column itself."""
    stored = f"{column}_stored"

    def read(self):
        value = getattr(self, stored)
        if inspect(self).attrs[stored].history.has_changes():
            return value  # just set, not saved yet
        return open_stored(object_session(self), value, self.__tablename__, column, self.id)

    def write(self, value):
        setattr(self, stored, value)

    return hybrid_property(read, fset=write, expr=lambda cls: getattr(cls, stored))


# -----------------------------------------
# Phone answers in the audit log
# -----------------------------------------

# The one kind of audit entry with something to protect inside `changes`.
AUDIT_ACTION = "device.phone_check"
AUDIT_FIELD = "answers"


def open_changes(connection, action: str, changes: dict | None, record: int) -> dict | None:
    """An audit entry's changes. Never raises: the rest of the entry is still worth showing."""
    if action != AUDIT_ACTION or not changes or AUDIT_FIELD not in changes:
        return changes
    try:
        opened = open_stored(connection, changes[AUDIT_FIELD], "audit_events", "changes.answers", record)
    except Unreadable as error:
        log_unreadable(error)
        opened = [None, CANT_BE_READ]
    return {**changes, AUDIT_FIELD: opened}


# -----------------------------------------
# Dismissed reminders
# -----------------------------------------

# Named after a hash of which checks failed, which breaches are new, or which apps may have a weakness. There are few enough that
# someone with the database could try every combination, so the key is mixed in.
_NAMES_CHECKS = re.compile(r"(device:\d+:failing|phone:\d+:fix|breach:\d+:new|apps:\d+:may):([0-9a-f]{16})")


def hide_reminder(key: data_key.DataKey, name: str) -> str:
    """A reminder's name as it's stored: the same name and key always give the same."""
    if (match := _NAMES_CHECKS.fullmatch(name)) is None:
        return name
    mixed = hmac.new(key.material, b"security-hub reminder 1 " + match[2].encode(), hashlib.sha256)
    return f"{match[1]}:{mixed.hexdigest()[:16]}"


def reminder_names(connection):
    """Hides the names of one list of reminders. The key is looked up once, and only if there's a name to hide."""
    key = None

    def hide(name: str) -> str:
        nonlocal key
        if key is None:
            row = in_use(connection)
            found = keys(connection).get(row.version) if row else None
            if found is None or found.fingerprint != row.fingerprint:
                raise SealingError("The data key isn't here.")
            key = found
        return hide_reminder(key, name)

    return hide


# -----------------------------------------
# Whole rows (the workspace download)
# -----------------------------------------

SEALED_COLUMNS = {
    "users": ("two_step_secret",),
    "network_devices": ("seen",),  # what a scan found: hardware addresses, names, announcements
    "network_people": ("name",),
    "server_door_checks": ("results",),
    "network_door_checks": ("results",),  # which doors are open
    "device_reports": ("checks",),
    "mobile_checks": ("answers",),
    "domain_scans": ("results",),
    "bad_days": ("answers",),
    "online_accounts": ("details",),
    "breach_watches": ("details",),
    "guide_progress": ("details",),
    "device_apps": ("apps",),
    "leavings": ("details",),
}


def open_row(connection, table: str, row: dict) -> dict:
    """A row read straight from the table, with its encrypted values opened."""
    opened = dict(row)
    for column in SEALED_COLUMNS.get(table, ()):
        if column in opened:
            try:
                opened[column] = open_stored(connection, opened[column], table, column, opened["id"])
            except Unreadable as error:
                log_unreadable(error)
                opened[column] = CANT_BE_READ
    if table == "audit_events" and "changes" in opened:
        opened["changes"] = open_changes(connection, opened["action"], opened["changes"], opened["id"])
    return opened


# -----------------------------------------
# Saving
# -----------------------------------------

def _seal_when_saved(model, column: str, only_part: str | None = None, only_when=lambda item: True) -> None:
    """Encrypt `column` whenever a `model` is saved.

    only_part: encrypt just this entry of a dictionary.
    """
    stored = f"{column}_stored"
    table = model.__table__
    place = f"{column}.{only_part}" if only_part else column

    def split(value):
        """(what to encrypt, how to put the result back), or None if there's nothing to encrypt."""
        if only_part is None:
            return None if value is None or is_sealed(value) else (value, _whole)
        part = (value or {}).get(only_part)
        if part is None or is_sealed(part):
            return None
        return part, lambda sealed: {**value, only_part: sealed}

    def ready(connection, item):
        if not only_when(item):
            return None
        found = split(getattr(item, stored))
        if found is None:
            return None
        return _key_for_saving(connection), *found

    @event.listens_for(model, "before_insert")
    def hold_back(_mapper, connection, item):
        if (found := ready(connection, item)) is None:
            return
        key, value, put_back = found
        item.__dict__[f"_{column}_to_seal"] = (key, value, put_back)
        setattr(item, stored, put_back(_WAITING))

    @event.listens_for(model, "after_insert")
    def seal_new(_mapper, connection, item):
        if (held := item.__dict__.pop(f"_{column}_to_seal", None)) is None:
            return
        key, value, put_back = held
        final = put_back(seal(value, key, table.name, place, item.id))
        connection.execute(table.update().where(table.c.id == item.id).values({column: final}))
        item.__dict__[stored] = final  # what's in the database now; nothing left to save

    @event.listens_for(model, "before_update")
    def seal_changed(_mapper, connection, item):
        if not inspect(item).attrs[stored].history.has_changes():
            return
        if (found := ready(connection, item)) is not None:
            key, value, put_back = found
            setattr(item, stored, put_back(seal(value, key, table.name, place, item.id)))


def register(models) -> None:
    """Called at the end of models.py."""
    _seal_when_saved(models.NetworkDevice, "seen")
    _seal_when_saved(models.NetworkPerson, "name")
    _seal_when_saved(models.NetworkDoorCheck, "results")
    _seal_when_saved(models.ServerDoorCheck, "results")
    _seal_when_saved(models.User, "two_step_secret")
    _seal_when_saved(models.DeviceReport, "checks")
    _seal_when_saved(models.MobileCheck, "answers")
    _seal_when_saved(models.DomainScan, "results")
    _seal_when_saved(models.BadDay, "answers")
    _seal_when_saved(models.OnlineAccount, "details")
    _seal_when_saved(models.BreachWatch, "details")
    _seal_when_saved(models.GuideProgress, "details")
    _seal_when_saved(models.DeviceApps, "apps")
    _seal_when_saved(models.Leaving, "details")
    _seal_when_saved(models.AuditEvent, "changes", AUDIT_FIELD, lambda item: item.action == AUDIT_ACTION)
