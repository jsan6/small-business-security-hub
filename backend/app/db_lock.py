"""One running copy of the site per SQLite database, and none during a migration.

While the site runs it holds a lock on a small file next to the database
(security_hub.db.lock). `manage apply-migrations` takes the same lock, so it
can't change the database under a running site, and the site can't start in
the middle of an upgrade.

The lock belongs to the process, not to the file: the operating system drops
it when the process ends, however it ends. So the file staying behind after a
crash or a power cut means nothing, and it's never deleted (deleting it could
let two processes lock two different files of the same name).
"""

import os
import shutil
import subprocess
import threading
from contextlib import contextmanager
from pathlib import Path


class DatabaseInUse(Exception):
    """Another process is using the database. The message is for the person."""


_guard = threading.Lock()
_held: dict[Path, list[int]] = {}  # lock file -> [file descriptor, holders in this process]


def lock_file(database: Path) -> Path:
    database = database.resolve()
    return database.with_name(database.name + ".lock")


def _try_lock(descriptor: int) -> bool:
    """Lock without waiting. False if another process has it; other problems raise OSError."""
    if os.name == "nt":
        import msvcrt

        try:
            msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
        except PermissionError:
            return False
        return True

    import fcntl

    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


@contextmanager
def hold(database: Path, *, share_in_process: bool = True):
    """Hold the database's lock, or raise DatabaseInUse.

    Within one process the site may take it more than once (share_in_process);
    a migration may not.
    """
    path = lock_file(database)
    in_use = DatabaseInUse(f"Security Hub is already running on {database}. Stop it first (Ctrl+C in its window).")

    with _guard:
        if path in _held:
            if not share_in_process:
                raise in_use
            _held[path][1] += 1
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            descriptor = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
            try:
                if not _try_lock(descriptor):
                    raise in_use
            except BaseException:
                os.close(descriptor)
                raise
            _held[path] = [descriptor, 1]
    try:
        yield
    finally:
        with _guard:
            _held[path][1] -= 1
            if _held[path][1] == 0:
                os.close(_held.pop(path)[0])  # closing the file releases the lock


def held_only_here(database: Path) -> bool:
    """This process holds the lock, once."""
    with _guard:
        return _held.get(lock_file(database), [None, 0])[1] == 1


def refuse_if_open_elsewhere(database: Path) -> None:
    """A second check, for a server started from code older than the lock.

    Asks lsof which processes have the database open. Windows has no lsof, so
    there only the lock applies.
    """
    lsof = shutil.which("lsof") or ("/usr/sbin/lsof" if os.path.exists("/usr/sbin/lsof") else None)
    if lsof is None:
        return
    found = subprocess.run([lsof, "-t", "--", str(database)], capture_output=True, text=True, timeout=60)
    others = sorted({int(pid) for pid in found.stdout.split()} - {os.getpid()})
    if others:
        raise DatabaseInUse(
            f"Another program has {database} open (process {', '.join(map(str, others))}). "
            "If it's Security Hub, stop it first (Ctrl+C in its window)."
        )
