"""Backups, restores and start-up migrations for the SQLite database.

Backups are complete copies of the database file, made with SQLite's online
backup API, so they are consistent even while the app is in use. They're
saved in backups/ next to the database (or BACKUP_DIR), readable only by the
account that runs the app, because they include password hashes.

File names say what made them and when (UTC):

    security-hub-auto-20261218-093000.db         daily, while the app runs
    security-hub-manual-20261218-093000.db       "Back up now" or the CLI
    security-hub-pre-upgrade-20261218-093000.db  before a schema migration
    security-hub-pre-restore-20261218-093000.db  before a restore replaces data
"""

import hashlib
import os
import re
import secrets
import shutil
import sqlite3
import tempfile
import threading
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, delete, inspect

from . import data_key, db_lock, models, postgresql, sealing
from .database import BACKEND_DIR, SessionLocal, engine

KINDS = ("auto", "manual", "pre-upgrade", "pre-restore")

# How many of each kind to keep. Automatic backups use BACKUP_KEEP (default 7).
KEEP = {"manual": 20, "pre-upgrade": 5, "pre-restore": 5}

AUTO_INTERVAL = timedelta(hours=24)

# Largest backup file accepted for a restore.
MAX_RESTORE_BYTES = 512 * 1024 * 1024

NAME_PATTERN = re.compile(
    r"^security-hub-(auto|manual|pre-upgrade|pre-restore)-(\d{8}-\d{6})(?:-(\d+))?\.db$"
)

SQLITE_HEADER = b"SQLite format 3\x00"

# Set by the app server (app.web) when it is running automatic backups.
automatic_backups_enabled = False

# One backup or restore at a time.
_lock = threading.RLock()


class BackupError(Exception):
    """A problem to show the person, in plain words."""


@dataclass(frozen=True)
class BackupInfo:
    name: str
    kind: str
    created_at: datetime
    size_bytes: int
    path: Path


# -----------------------------------------
# Locations
# -----------------------------------------

def supported() -> bool:
    database = engine.url.database
    return engine.dialect.name == "sqlite" and bool(database) and database != ":memory:"


def database_path() -> Path:
    if not supported():
        raise BackupError(
            "Built-in backups only work with a SQLite database file. "
            "Use your database server's own backup tools."
        )
    return Path(engine.url.database).resolve()


def _backup_folder() -> Path:
    """Where backups go. It may not be there yet."""
    configured = os.getenv("BACKUP_DIR")
    return Path(configured).expanduser() if configured else database_path().parent / "backups"


def backup_dir() -> Path:
    path = _backup_folder()
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path.resolve()


def auto_keep() -> int:
    try:
        return max(1, int(os.getenv("BACKUP_KEEP", "7")))
    except ValueError:
        return 7


# -----------------------------------------
# Listing
# -----------------------------------------

def _info(path: Path) -> BackupInfo | None:
    match = NAME_PATTERN.match(path.name)
    if not match or not path.is_file():
        return None

    created = datetime.strptime(match.group(2), "%Y%m%d-%H%M%S").replace(tzinfo=timezone.utc)
    return BackupInfo(path.name, match.group(1), created, path.stat().st_size, path)


def _sort_key(info: BackupInfo):
    """Names only go down to the second. For two of different kinds in the same second, the file's own time decides."""
    match = NAME_PATTERN.match(info.name)
    try:
        written = info.path.stat().st_mtime_ns
    except OSError:  # deleted a moment ago
        written = 0
    return info.created_at, int(match.group(3) or 1) if match else 0, written


def list_backups() -> list[BackupInfo]:
    """All backups, newest first. Only looks: a folder that isn't there isn't made."""
    folder = _backup_folder()
    if not folder.is_dir():
        return []
    found = (_info(path) for path in folder.resolve().iterdir())
    return sorted((info for info in found if info), key=_sort_key, reverse=True)


def latest(kind: str | None = None) -> BackupInfo | None:
    for info in list_backups():
        if kind is None or info.kind == kind:
            return info
    return None


def find_backup(name: str) -> BackupInfo:
    # Only names this module creates; this also rules out paths like ../x.
    info = _info(backup_dir() / name) if NAME_PATTERN.match(name) else None
    if info is None:
        raise BackupError("That backup doesn't exist.")
    return info


# -----------------------------------------
# Making backups
# -----------------------------------------

def _sqlite_uri(path: Path, mode: str) -> str:
    return f"{path.resolve().as_uri()}?mode={mode}"


def _open_to_read(path: Path) -> sqlite3.Connection:
    """Open a database without changing it, unless a save was cut off halfway.

    After a power cut or a crash, SQLite leaves a journal next to the file,
    and has to put the half-written part back before anyone can read it. It
    can't do that on a read-only connection, so this gives it one chance to.
    It never does so while another program is in the middle of saving.
    """
    for last in (False, True):
        connection = sqlite3.connect(_sqlite_uri(path, "ro"), uri=True)
        try:
            connection.execute("PRAGMA schema_version").fetchone()
            return connection
        except sqlite3.OperationalError as error:
            connection.close()
            if last or getattr(error, "sqlite_errorcode", None) != sqlite3.SQLITE_READONLY_ROLLBACK:
                raise
        except BaseException:
            connection.close()
            raise
        repair = sqlite3.connect(_sqlite_uri(path, "rw"), uri=True)
        try:
            repair.execute("PRAGMA schema_version").fetchone()
        finally:
            repair.close()
    raise AssertionError("not reached")


def _copy_database(source: Path, destination: Path) -> None:
    """Copy a SQLite database consistently, even while it is in use."""
    src = _open_to_read(source)
    dst = sqlite3.connect(destination)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def verify_copy(path: Path, source: Path) -> None:
    """Check that a fresh copy opens, is undamaged and is at the same version as its source."""
    try:
        connection = sqlite3.connect(_sqlite_uri(path, "ro"), uri=True)
        try:
            healthy = connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            same = healthy and _read_revision(connection) == read_revision(source)
        finally:
            connection.close()
    except sqlite3.DatabaseError:
        same = False
    if not same:
        raise BackupError(
            "The backup didn't pass its check, so it wasn't kept, and your data wasn't changed. "
            "Your disk may be full or failing, or the database damaged. Your earlier backups are still there."
        )


def create_backup(kind: str) -> BackupInfo:
    if kind not in KINDS:
        raise ValueError(f"Unknown backup kind: {kind}")

    with _lock:
        source = database_path()
        if not source.exists():
            raise BackupError("There is no database to back up yet.")

        directory = backup_dir()
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        name = f"security-hub-{kind}-{stamp}.db"
        counter = 2
        while (directory / name).exists():
            name = f"security-hub-{kind}-{stamp}-{counter}.db"
            counter += 1

        partial = directory / f".{name}.partial"
        try:
            _copy_database(source, partial)
            # Checked before it gets its name, so a bad backup is never listed
            # and never pushes out a good one. Not before a restore: that may
            # be how someone is replacing a damaged database.
            if kind != "pre-restore":
                verify_copy(partial, source)
            os.chmod(partial, 0o600)
            os.replace(partial, directory / name)
        finally:
            partial.unlink(missing_ok=True)

        prune(kind)
        info = _info(directory / name)
        assert info is not None
        return info


def way_back() -> set[str]:
    """The backup made for the last upgrade, and the newest one before it. Never pruned, whatever the limits.

    They're how to undo the upgrade. Once there's a later upgrade, its own two take over.
    """
    names = [(info.kind, info.name) for info in list_backups()]  # newest first
    for place, (kind, name) in enumerate(names):
        if kind == "pre-upgrade":
            return {name, *(other for _, other in names[place + 1:place + 2])}
    return set()


def prune(kind: str) -> None:
    keep = auto_keep() if kind == "auto" else KEEP[kind]
    kept = way_back()
    for old in [info for info in list_backups() if info.kind == kind][keep:]:
        if old.name not in kept:
            old.path.unlink(missing_ok=True)


def ensure_recent_backup() -> BackupInfo | None:
    """Make an automatic backup if the last one is more than a day old."""
    if not supported() or not database_path().exists():
        return None

    last = latest("auto")
    if last and datetime.now(timezone.utc) - last.created_at < AUTO_INTERVAL:
        return None

    return create_backup("auto")


# -----------------------------------------
# When the database itself is broken
# -----------------------------------------

def is_damage(error: BaseException) -> bool:
    """SQLite says the file isn't a database, or is damaged. Not when it's only in use, or the disk is full."""
    code = getattr(error, "sqlite_errorcode", None)
    return code is not None and code & 0xFF in (sqlite3.SQLITE_NOTADB, sqlite3.SQLITE_CORRUPT)


def _put_back() -> str:
    """How to get the data back, with the newest backup's name."""
    newest = latest()
    if newest is None:
        return f"There's no backup in {backup_dir()}. If you have a copy somewhere else: python -m app.manage restore <file>"
    when = newest.created_at.astimezone().strftime("%Y-%m-%d %H:%M")
    return f'Put your newest backup back, from {when}: python -m app.manage restore "{newest.path}"'


def _lost(path: Path) -> str | None:
    """No data, but backups of it: something happened to the file.

    Starting empty would look as if everything is gone, and after a week its
    own daily backups would have pushed out the good ones.
    """
    if not list_backups():
        return None
    return (f"There's no data in {path}, but there are backups of it in {backup_dir()}. {_put_back()}\n"
            "To really start again with nothing, move that folder somewhere else first.")


def _set_aside(path: Path) -> BackupInfo | None:
    """Make room for a restore when the database is gone or too damaged to copy. The damaged file is kept."""
    with _lock:
        kept = None
        if path.exists():
            now = datetime.now(timezone.utc)
            stamp = now.strftime("%Y%m%d-%H%M%S")
            kept = backup_dir() / f"damaged-{stamp}-{secrets.token_hex(2)}.db"  # not a name that's listed or cleared out
            kept.touch(mode=0o600, exist_ok=False)  # private before anything is in it
            shutil.copyfile(path, kept)
            path.unlink()
        for extra in ("-journal", "-wal", "-shm"):  # they belong to the old file, and would spoil the new one
            path.with_name(path.name + extra).unlink(missing_ok=True)
        path.touch(mode=0o600)
        return BackupInfo(kept.name, "damaged", now, kept.stat().st_size, kept) if kept else None


# -----------------------------------------
# Schema versions (Alembic)
# -----------------------------------------

def _alembic_config() -> Config:
    # No ini file: alembic.ini's logging setup would reconfigure (and silence)
    # the running server's loggers.
    config = Config()
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    return config


def head_revision() -> str:
    head = ScriptDirectory.from_config(_alembic_config()).get_current_head()
    assert head is not None
    return head


def known_revisions() -> set[str]:
    script = ScriptDirectory.from_config(_alembic_config())
    return {revision.revision for revision in script.walk_revisions()}


def _read_revision(connection: sqlite3.Connection) -> str | None:
    tables = _tables(connection)
    if "alembic_version" not in tables:
        return None
    row = connection.execute("SELECT version_num FROM alembic_version").fetchone()
    return row[0] if row else None


def checksum(path: Path) -> str:
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def read_revision(path: Path) -> str | None:
    connection = sqlite3.connect(_sqlite_uri(path, "ro"), uri=True)
    try:
        return _read_revision(connection)
    finally:
        connection.close()


def _tables(connection: sqlite3.Connection) -> set[str]:
    rows = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    return {row[0] for row in rows}


def upgrade_file(path: Path, revision: str = "head") -> None:
    """Bring a new database, or a copy of one, up to the current schema (or an earlier version).

    Never the real one once it has data: alembic/env.py refuses. That's
    upgraded on a copy, which then takes its place (swap.py).
    """
    _migrate(path, command.upgrade, revision)


def downgrade_file(path: Path, revision: str) -> None:
    """The other way, for a copy only."""
    _migrate(path, command.downgrade, revision)


def _migrate(path: Path, change, revision: str) -> None:
    # hide_parameters: an error mustn't show the values it was working on.
    file_engine = create_engine(f"sqlite:///{path}", hide_parameters=True)
    try:
        with file_engine.begin() as connection:
            config = _alembic_config()
            config.attributes["connection"] = connection
            change(config, revision)
    finally:
        file_engine.dispose()


def existing_revision(path: Path) -> str | None:
    """An existing database's version (None if it's empty), or BackupError if it can't be upgraded."""
    try:
        with closing(_open_to_read(path)) as connection:
            revision = _read_revision(connection)
            has_tables = bool(_tables(connection))
    except sqlite3.DatabaseError as error:
        if not is_damage(error):
            raise
        raise BackupError(f"{path} is damaged and can't be read. Nothing was changed. {_put_back()}") from None

    if revision is None and has_tables:
        raise BackupError(
            f"{path} was created before database migrations were added. "
            "See \"Upgrading a database created before Alembic\" in docs/GUIDE.md."
        )

    if revision is not None and revision not in known_revisions():
        raise BackupError(
            f"{path} was last used by a newer version of Security Hub than this one. Nothing was changed. "
            "Go back to the newer version (in a copy from GitHub: git switch main, then git pull), "
            "or restore a backup made with this one."
        )

    return revision


def names_a_key(path: Path) -> bool:
    """Whether a database or backup is encrypted. One from before encryption names no key."""
    connection = sqlite3.connect(_sqlite_uri(path, "ro"), uri=True)
    try:
        return "encryption_keys" in _tables(connection) and connection.execute(
            "SELECT 1 FROM encryption_keys WHERE retired_at IS NULL AND lost_at IS NULL").fetchone() is not None
    finally:
        connection.close()


def site_names_a_key() -> bool:
    """The same for the site's own database, whatever its version, on SQLite or PostgreSQL."""
    if supported():
        return database_path().exists() and names_a_key(database_path())
    with engine.connect() as connection:
        return inspect(connection).has_table("encryption_keys") and sealing.in_use(connection) is not None


def before_encryption(path: Path) -> bool:
    """For telling people. False if the file can't be read: restoring it says what's wrong."""
    try:
        return not names_a_key(path)
    except sqlite3.DatabaseError:
        return False


def _is_new(path: Path) -> bool:
    """No file yet, or one with nothing in it."""
    return not path.exists() or existing_revision(path) is None


def version_problem() -> str | None:
    """Why this code mustn't use the database, or None if they match. Only looks, never changes anything.

    Asked by everything that uses the database: both ways of starting the
    site, and manage.py. Code that's older than the data could misread it, or
    save something the newer code can't trust.
    """
    if engine.dialect.name == "postgresql":
        return postgresql.why_not_ready(engine, head_revision(), known_revisions())
    if not supported():  # an in-memory SQLite database
        return None

    path = database_path()
    try:
        if _is_new(path):
            return _lost(path) or f"There is no database at {path} yet. Starting Security Hub (python -m app.serve) creates it."
        revision = existing_revision(path)
    except BackupError as error:
        return str(error)
    if revision == head_revision():
        return None
    return (
        f"The database needs an update first ({revision} -> {head_revision()}). Nothing was changed. "
        "Stop here and run this, from backend/ with its environment active: "
        "python -m app.manage apply-migrations"
    )


def prepare_database() -> list[str]:
    """Check the database before the app starts, and create it the first time.

    Raises BackupError if an existing one is older or newer than this code:
    upgrading is for `manage apply-migrations`, never for starting. Returns
    notes to show the person.
    """
    if engine.dialect.name == "postgresql":
        if problem := version_problem():
            raise BackupError(problem)
        return []

    if not supported():  # an in-memory SQLite database
        _key_for_new_database()
        config = _alembic_config()
        with engine.begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
        return []

    path = database_path()
    if _is_new(path):
        if problem := _lost(path):
            raise BackupError(problem)
        notes = _key_for_new_database()
        path.parent.mkdir(parents=True, exist_ok=True)
        # Create it readable only by this account: it holds password hashes.
        path.touch(mode=0o600)
        upgrade_file(path)
        return [f"Created a new database at {path}", *notes]

    if problem := version_problem():
        raise BackupError(problem)
    return []


def _key_for_new_database() -> list[str]:
    """A new database is encrypted from the start, so its key comes first. Returns notes to show."""
    notes = data_key.prepare()
    try:
        data_key.load()
    except data_key.DataKeyError as error:
        advice = "" if data_key.hosted() or data_key.from_environment() else (
            f" If you have a saved copy: {data_key.FOUND_COMMAND}. If not, make a new one: {data_key.LOST_COMMAND}")
        raise BackupError(
            f"{error} A new database is encrypted from the start, so it needs a key. Nothing was created.{advice}"
        ) from None
    return notes


# -----------------------------------------
# Restoring
# -----------------------------------------

def validate_backup(path: Path) -> str:
    """Check that a file is a readable Security Hub backup; return its schema revision."""
    with open(path, "rb") as file:
        if file.read(len(SQLITE_HEADER)) != SQLITE_HEADER:
            raise BackupError("This file isn't a Security Hub backup.")

    try:
        connection = sqlite3.connect(_sqlite_uri(path, "ro"), uri=True)
        try:
            if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise BackupError("This backup is damaged and can't be restored.")
            if "users" not in _tables(connection):
                raise BackupError("This file isn't a Security Hub backup.")
            revision = _read_revision(connection)
        finally:
            connection.close()
    except sqlite3.DatabaseError as error:
        raise BackupError("This backup is damaged and can't be restored.") from error

    if revision is None:
        raise BackupError("This file isn't a Security Hub backup.")
    if revision not in known_revisions():
        raise BackupError(
            "This backup was made by a newer version of Security Hub. "
            "Update Security Hub, then restore it."
        )

    return revision


def _check_keys(path: Path) -> None:
    """Refuse a backup whose encrypted values couldn't be read here. One without any is fine."""
    connection = sqlite3.connect(_sqlite_uri(path, "ro"), uri=True)
    try:
        if "encryption_keys" not in _tables(connection):
            return
        needed = connection.execute(
            "SELECT version, fingerprint FROM encryption_keys WHERE retired_at IS NULL AND lost_at IS NULL"
        ).fetchall()
    finally:
        connection.close()
    here = {(key.version, key.fingerprint) for key in data_key.available()[0]}
    if missing := [fingerprint for version, fingerprint in needed if (version, fingerprint) not in here]:
        raise BackupError(
            f"This backup needs the data key with fingerprint {', '.join(missing)}, and it isn't here. "
            f"Nothing was changed. If you have a saved copy, run this first: {data_key.FOUND_COMMAND}"
        )


def _has_active_owner(path: Path) -> bool:
    connection = sqlite3.connect(_sqlite_uri(path, "ro"), uri=True)
    try:
        row = connection.execute(
            "SELECT COUNT(*) FROM users WHERE role = 'owner' AND is_active = 1"
        ).fetchone()
        return bool(row and row[0])
    finally:
        connection.close()


def _cant_encrypt_a_restore() -> str | None:
    from . import switch_on

    path = database_path()
    if path.exists() and names_a_key(path):
        try:
            data_key.load()
        except data_key.DataKeyError as error:
            return f"{error} Nothing was changed. Put your saved copy back: {data_key.FOUND_COMMAND}"
        return None
    # This is what switches encryption on here, so the key's saved copy must have been checked.
    problem = switch_on.key_problem()
    return problem and f"Nothing was changed. {problem}"


def _copy_into_database(work: Path) -> None:
    engine.dispose()
    src = sqlite3.connect(_sqlite_uri(work, "ro"), uri=True)
    dst = sqlite3.connect(database_path())
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    engine.dispose()


def _replace_broken(work: Path) -> BackupInfo | None:
    """The file itself is replaced, so a running site would go on with the old one: it has to be stopped."""
    path = database_path()
    try:
        with db_lock.hold(path, share_in_process=False):
            db_lock.refuse_if_open_elsewhere(path)
            kept = _set_aside(path)
            _copy_into_database(work)
            return kept
    except db_lock.DatabaseInUse as error:
        raise BackupError(f"The database can't be read, so its file has to be replaced. {error} Nothing was changed.") from None


def restore_backup(source: Path) -> BackupInfo | None:
    """Replace all data with a backup. Returns the backup made of the data it replaced.

    If the database is too damaged to copy, returns where the damaged file is
    kept, or None if there was no file at all. Then the site must be stopped.

    The backup is checked and brought up to the current schema on a copy
    first, so a bad file never touches the live database. One from before
    encryption is encrypted there too, with the same checks as when encryption
    was switched on. Everyone is signed out afterwards, because accounts may
    differ in the restored data.
    """
    from . import swap, switch_on  # not at the top: they need this file

    with _lock:
        revision = validate_backup(source)
        _check_keys(source)
        if switch_on.is_ahead_of(revision) and (problem := _cant_encrypt_a_restore()):
            raise BackupError(f"This backup is from before encryption, so it's encrypted as it's restored. {problem}")

        work_dir = Path(tempfile.mkdtemp(prefix=".restore-", dir=backup_dir()))
        try:
            work = work_dir / "restore.db"
            shutil.copyfile(source, work)
            upgrade = switch_on.Upgrade()
            try:
                upgrade.work(work)
                if upgrade.old is not None:
                    swap._rebuild(work)  # or the readable values would come along in the file's unused space
                upgrade.check(work)
            except (switch_on.NotProven, RuntimeError) as error:
                raise BackupError(f"This backup couldn't be changed to fit this version, so nothing was changed: {error}.") from None

            if not _has_active_owner(work):
                raise BackupError(
                    "This backup has no active owner account, so nobody could "
                    "manage Security Hub after restoring it."
                )

            try:
                safety = create_backup("pre-restore") if database_path().exists() else None
                broken = safety is None
            except sqlite3.DatabaseError as error:
                if not is_damage(error):
                    raise
                broken = True
            if broken:
                safety = _replace_broken(work)
            else:
                # Copy into the live file rather than swapping files, so open
                # connections and file permissions stay valid.
                _copy_into_database(work)

            with SessionLocal() as db:
                db.execute(delete(models.UserSession))
                db.execute(delete(models.EmailCode))  # nobody is still waiting for these
                db.commit()
            sealing.forget_keys()  # the restored data may need a key that was put back while the site ran

            return safety
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)
