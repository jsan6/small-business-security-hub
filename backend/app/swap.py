"""Changing a SQLite database all at once: work on a copy, check it, then swap it in.

Editing the real file can't be both "all or nothing" and thorough: VACUUM,
which clears out old values, can't run inside a transaction. So the real file
isn't touched at all until a finished copy takes its place, in one rename. The
computer can stop anywhere: the database is then the old one or the new one,
never something in between.

    copy -> change -> rebuild (VACUUM) -> check -> same owner, private
         -> force to disk -> rename -> force the folder to disk

The site must be stopped throughout (site_stopped). The caller makes the backup.
"""

import os
import re
import secrets
import socket
import sqlite3
import stat
from contextlib import contextmanager
from pathlib import Path

from . import backup, db_lock

SITE_PORT = 8000  # app.serve's default

# What a working copy is called, next to the database: .security_hub.db.changing-1a2b3c4d
# SQLite may put a -journal (or -wal and -shm) file beside it.
_MARK = ".changing-"


class SwapRefused(RuntimeError):
    """It isn't safe to change the database now. Nothing was changed. The message is for the person."""


# -----------------------------------------
# The site must be stopped
# -----------------------------------------

def _refuse_if_port_in_use() -> None:
    for address in ("127.0.0.1", "::1"):
        try:
            socket.create_connection((address, SITE_PORT), timeout=2).close()
        except OSError:
            continue
        raise SwapRefused(
            f"Something is running on port {SITE_PORT}, which is where Security Hub runs. Stop it first. Nothing was changed."
        )


@contextmanager
def site_stopped(real: Path, *, private_copy: bool = False):
    """Hold the database's lock, so the site can't run or start meanwhile.

    private_copy: for a rehearsal. The site may run, because `real` isn't its
    database. Refuses to believe that about the database this copy uses.
    """
    _really_a_copy(real, private_copy)
    with db_lock.hold(real, share_in_process=False):
        db_lock.refuse_if_open_elsewhere(real)
        if not private_copy:
            _refuse_if_port_in_use()
        yield


def _really_a_copy(path: Path, private_copy: bool) -> None:
    used = backup.database_path() if backup.supported() else None
    if private_copy and used is not None and used.exists() and path.samefile(used):
        raise RuntimeError("that's the site's own database, not a copy")


# -----------------------------------------
# Working copies
# -----------------------------------------

def _new_copy_path(real: Path) -> Path:
    return real.with_name(f".{real.name}{_MARK}{secrets.token_hex(4)}")


def _is_working_copy(path: Path, real: Path) -> bool:
    """Only a name made by _new_copy_path, right next to the database. Never a link, a folder or the database."""
    name = re.compile(rf"\.{re.escape(real.name)}{re.escape(_MARK)}[0-9a-f]{{8}}(-journal|-wal|-shm)?")
    return (
        path.parent == real.parent
        and name.fullmatch(path.name) is not None
        and not path.is_symlink()
        and path.is_file()
        and not (real.exists() and path.samefile(real))
    )


def remove_leftovers(real: Path) -> list[Path]:
    """Delete working copies a stopped run left behind. Call it only while holding the lock."""
    removed = []
    for path in sorted(real.parent.iterdir()):
        if _is_working_copy(path, real):
            path.unlink()
            removed.append(path)
    return removed


# -----------------------------------------
# The steps
# -----------------------------------------

def _unfinished(path: Path) -> list[str]:
    """Files beside a database holding work that isn't in it yet. An empty one means nothing: reading can leave it."""
    beside = [path.with_name(path.name + ending) for ending in ("-journal", "-wal")]
    return [item.name for item in beside if item.exists() and item.stat().st_size]


def _settle(real: Path) -> None:
    """Let SQLite finish or undo what a crash interrupted, so the file is complete on its own.

    A leftover -journal or -wal belongs to the old file. Beside a new one of
    the same name, SQLite would apply it there and ruin it.
    """
    if _unfinished(real):
        connection = sqlite3.connect(real)
        try:
            connection.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
            connection.execute("BEGIN IMMEDIATE")  # takes back a half-finished change
            connection.rollback()
        finally:
            connection.close()
    if left := _unfinished(real):
        raise SwapRefused(f"The database has unfinished work in {', '.join(left)}. Nothing was changed.")


def _copy(real: Path, copy: Path) -> None:
    os.close(os.open(copy, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))  # private from the first moment
    backup._copy_database(real, copy)


def _rebuild(copy: Path) -> None:
    """Write the whole file afresh, so nothing that was changed or deleted is still in it."""
    connection = sqlite3.connect(copy, isolation_level=None)
    try:
        connection.execute("VACUUM")
    finally:
        connection.close()


def _broken_links(path: Path) -> int:
    connection = sqlite3.connect(backup._sqlite_uri(path, "ro"), uri=True)
    try:
        return len(connection.execute("PRAGMA foreign_key_check").fetchall())
    finally:
        connection.close()


def _check(real: Path, copy: Path) -> None:
    connection = sqlite3.connect(backup._sqlite_uri(copy, "ro"), uri=True)
    try:
        if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise RuntimeError("the changed copy is damaged")
    finally:
        connection.close()
    if _broken_links(copy) > _broken_links(real):
        raise RuntimeError("the change broke links between records")
    if left := _unfinished(copy):
        raise RuntimeError(f"the changed copy isn't finished ({', '.join(left)})")


def _same_owner_and_private(real: Path, copy: Path) -> None:
    """The real file's owner and permissions, but never readable by other accounts."""
    wanted, found = real.stat(), copy.stat()
    if hasattr(os, "chown") and (wanted.st_uid, wanted.st_gid) != (found.st_uid, found.st_gid):
        os.chown(copy, wanted.st_uid, wanted.st_gid)
    os.chmod(copy, stat.S_IMODE(wanted.st_mode) & 0o700)


def _force_to_disk(path: Path) -> None:
    """Wait until it's really stored, not only on its way. Works for a folder too, except on Windows."""
    descriptor = os.open(path, os.O_RDONLY if os.name != "nt" else os.O_RDWR)
    try:
        try:
            import fcntl

            fcntl.fcntl(descriptor, fcntl.F_FULLFSYNC)  # Mac: plain fsync stops at the disk's own memory
        except (ImportError, AttributeError, OSError):
            os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _force_folder_to_disk(folder: Path) -> None:
    if os.name != "nt":  # Windows can't, and doesn't need it
        _force_to_disk(folder)


def _put_in_place(copy: Path, real: Path) -> None:
    os.replace(copy, real)


def change(real: Path, work, check=lambda copy: None, *, private_copy: bool = False) -> None:
    """Replace the database with a changed copy of itself.

    work(copy) makes the change. check(copy) looks at the finished file, and
    raises to refuse it. Whatever goes wrong before the rename, `real` is
    exactly as it was, and the copy is deleted.
    """
    _really_a_copy(real, private_copy)
    if not db_lock.held_only_here(real):
        raise RuntimeError("swap.change needs site_stopped()")
    remove_leftovers(real)
    _settle(real)
    before = backup.checksum(real)
    copy = _new_copy_path(real)
    try:
        _copy(real, copy)
        work(copy)
        _rebuild(copy)
        _check(real, copy)
        check(copy)
        _same_owner_and_private(real, copy)
        _force_to_disk(copy)

        # Again, right before it counts: checking the copy can take a while.
        db_lock.refuse_if_open_elsewhere(real)
        if not private_copy:
            _refuse_if_port_in_use()
        _settle(real)
        if backup.checksum(real) != before:
            raise SwapRefused("The database was changed by something else meanwhile, so it was left alone.")
        _put_in_place(copy, real)
    finally:
        remove_leftovers(real)
    _force_folder_to_disk(real.parent)
