"""The database is replaced all at once, or not at all (app/swap.py, manage apply-migrations)."""

import errno
import os
import signal
import socket
import sqlite3
import stat
import subprocess
import sys

import pytest
from sqlalchemy import create_engine

from app import backup, database, db_lock, manage, migration_tools, swap, switch_on
from tests.conftest import BACKEND_DIR
from tests.databases import answer, sqlite_only

pytestmark = sqlite_only

OLDER = switch_on.BEFORE  # so the update is the one that encrypts, and everything since
HEAD = backup.head_revision()


def build(path):
    engine = create_engine(f"sqlite:///{path}")
    with engine.begin() as connection:
        from alembic import command

        config = backup._alembic_config()
        config.attributes["connection"] = connection
        command.upgrade(config, OLDER)
        connection.exec_driver_sql("INSERT INTO workspaces (id, created_at) VALUES (1, '2026-12-01 00:00:00')")
        connection.exec_driver_sql(
            "INSERT INTO users (id, workspace_id, email, name, password_hash, role, is_active, "
            "must_change_password, is_admin, created_at) "
            "VALUES (1, 1, 'sam@example.com', 'Sam', 'x', 'owner', 1, 0, 0, '2026-12-01 00:00:00')"
        )
    engine.dispose()
    os.chmod(path, 0o600)


@pytest.fixture
def real(tmp_path, monkeypatch):
    path = tmp_path / "data" / "security_hub.db"
    path.parent.mkdir()
    build(path)
    engine = create_engine(f"sqlite:///{path}")
    monkeypatch.setattr(database, "DEFAULT_DATABASE_URL", f"sqlite:///{path}")
    monkeypatch.setattr(backup, "engine", engine)
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "backups"))
    yield path
    engine.dispose()


def apply():
    said = []
    return migration_tools.apply_migrations(ask=answer, say=said.append), "\n".join(said)


# The start of every program below: this run's key, and no question about the battery.
ANSWER = """
from app import data_key, switch_on
switch_on.on_battery = lambda: False
answer = lambda question: data_key.load().fingerprint[-4:]
"""


def folder(real):
    """What's in the database's folder, apart from the lock file."""
    return sorted(path.name for path in real.parent.iterdir() if path != db_lock.lock_file(real))


def assert_new(real):
    assert backup.read_revision(real) == HEAD
    with sqlite3.connect(real) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert connection.execute("SELECT name FROM users").fetchall() == [("Sam",)]
    connection.close()


# -----------------------------------------
# Stopped anywhere
# -----------------------------------------

# Run in another process: apply-migrations, killed before or after one step.
KILLED = """
import os, signal, sys
from app import backup, migration_tools, swap
step, moment, port = sys.argv[1], sys.argv[2], int(sys.argv[3])
swap.SITE_PORT = port
owner = swap if hasattr(swap, step) else backup
original = getattr(owner, step)
def die():
    os.kill(os.getpid(), signal.SIGKILL)
def wrapped(*args, **kwargs):
    if step == "_copy_database" and ".changing-" not in str(args[1]):
        return original(*args, **kwargs)  # that's the backup
    if moment == "before":
        die()
    result = original(*args, **kwargs)
    die()
setattr(owner, step, wrapped)
migration_tools.apply_migrations(ask=answer)
print("NOT KILLED")
"""

STEPS = ["_settle", "_copy", "_copy_database", "upgrade_file", "_rebuild", "_check", "_same_owner_and_private",
         "_force_to_disk", "_put_in_place", "_force_folder_to_disk"]


def run(code, real, *arguments, **options):
    return subprocess.run(
        [sys.executable, "-c", ANSWER + code, *arguments], cwd=BACKEND_DIR, capture_output=True, text=True, timeout=100,
        env={**os.environ, "DATABASE_URL": f"sqlite:///{real}"}, **options,
    )


@pytest.mark.parametrize("moment", ["before", "after"])
@pytest.mark.parametrize("step", STEPS)
def test_killed_at_any_step_the_database_is_wholly_old_or_wholly_new(real, step, moment):
    before = real.read_bytes()
    killed = run(KILLED, real, step, moment, str(swap.SITE_PORT))
    assert killed.returncode == -signal.SIGKILL, killed.stdout + killed.stderr

    if (step, moment) == ("_put_in_place", "after") or step == "_force_folder_to_disk":
        assert_new(real)
    else:
        assert real.read_bytes() == before

    code, said = apply()  # and the next run finishes the job, and tidies up
    assert code == 0, said
    assert_new(real)
    assert folder(real) == [real.name]


KILLED_INSIDE = """
import os, signal, sys
import sqlite3
from app import migration_tools, swap
swap.SITE_PORT = int(sys.argv[2])
where = sys.argv[1]
connect = sqlite3.connect
class Dying(sqlite3.Connection):
    def execute(self, sql, *rest):
        if sql.startswith(where):
            self.set_progress_handler(lambda: os.kill(os.getpid(), signal.SIGKILL), 200)
        return super().execute(sql, *rest)
swap.sqlite3 = type("fake", (), {"connect": staticmethod(lambda *a, **k: connect(*a, factory=Dying, **k)), "Row": None})
migration_tools.apply_migrations(ask=answer)
print("NOT KILLED")
"""


def test_killed_in_the_middle_of_the_rebuild(real):
    before = real.read_bytes()
    killed = run(KILLED_INSIDE, real, "VACUUM", str(swap.SITE_PORT))
    assert killed.returncode == -signal.SIGKILL, killed.stdout + killed.stderr
    assert real.read_bytes() == before
    assert len(folder(real)) > 1  # it really was in the middle
    assert apply()[0] == 0
    assert_new(real)
    assert folder(real) == [real.name]


# -----------------------------------------
# Anything going wrong
# -----------------------------------------

FULL_DISK = """
import resource, sys
from app import backup, migration_tools, swap
swap.SITE_PORT = int(sys.argv[2])
owner = swap if hasattr(swap, sys.argv[1]) else backup
original = getattr(owner, sys.argv[1])
def full(*args, **kwargs):
    # From now on no file can grow past this, as on a full disk.
    resource.setrlimit(resource.RLIMIT_FSIZE, (int(sys.argv[3]), resource.RLIM_INFINITY))
    return original(*args, **kwargs)
setattr(owner, sys.argv[1], full)
sys.exit(migration_tools.apply_migrations(ask=answer))
"""


@pytest.mark.skipif(os.name == "nt", reason="needs resource limits")
@pytest.mark.parametrize("step", ["_copy", "upgrade_file", "_rebuild"])
def test_a_full_disk_changes_nothing(real, step):
    before = real.read_bytes()
    room = {"_copy": len(before) // 2, "upgrade_file": len(before) // 2, "_rebuild": 4096}[step]
    result = run(FULL_DISK, real, step, str(swap.SITE_PORT), str(room))
    assert result.returncode == 1, result.stdout + result.stderr
    assert "Your database wasn't changed" in result.stdout
    assert real.read_bytes() == before
    assert folder(real) == [real.name]


@pytest.mark.parametrize("step", ["_copy", "_rebuild", "_check", "_same_owner_and_private", "_force_to_disk", "_put_in_place"])
@pytest.mark.parametrize("error", [OSError(errno.ENOSPC, "No space left on device"), PermissionError("not allowed"), KeyboardInterrupt()])
def test_a_failed_step_changes_nothing(real, monkeypatch, step, error):
    before = real.read_bytes()

    def fail(*_args):
        raise error

    monkeypatch.setattr(swap, step, fail)
    code, said = apply()
    assert code == 1 and "Your database wasn't changed" in said
    assert real.read_bytes() == before
    assert folder(real) == [real.name]
    assert [info.kind for info in backup.list_backups()] == ["pre-upgrade"]


@pytest.mark.parametrize("call", ["chown", "chmod"])
def test_permissions_that_cant_be_copied_stop_it(real, monkeypatch, call):
    before = real.read_bytes()
    original = os.chmod

    def refuse(path, *rest, **options):
        if ".changing-" in str(path):
            raise PermissionError(errno.EPERM, "Operation not permitted")
        return original(path, *rest, **options)

    if call == "chown":  # look as if the real file had another owner
        found = os.stat(real)
        monkeypatch.setattr(swap, "_same_owner_and_private", as_if_owned_by(found.st_uid + 1))
    monkeypatch.setattr(os, call, refuse)
    code, said = apply()
    assert code == 1 and "Your database wasn't changed" in said
    assert real.read_bytes() == before and folder(real) == [real.name]


def as_if_owned_by(uid):
    original = swap._same_owner_and_private

    class Real:
        def __init__(self, path):
            self.path = path

        def stat(self):
            found = list(self.path.stat())
            found[4] = uid
            return os.stat_result(found)

    return lambda real, copy: original(Real(real), copy)


def test_the_owner_is_copied(real, monkeypatch):
    asked = []
    monkeypatch.setattr(swap, "_same_owner_and_private", as_if_owned_by(12345))
    monkeypatch.setattr(os, "chown", lambda path, uid, gid: asked.append((uid, gid)))
    assert apply()[0] == 0
    assert asked == [(12345, real.stat().st_gid)]


@pytest.mark.parametrize("mode", [0o600, 0o644])
def test_the_new_file_is_private(real, mode, monkeypatch):
    os.chmod(real, mode)
    modes = []
    original = swap._rebuild
    monkeypatch.setattr(swap, "_rebuild", lambda copy: (modes.append(stat.S_IMODE(copy.stat().st_mode)), original(copy)))
    assert apply()[0] == 0
    assert modes == [0o600]  # the copy too, from the start
    assert stat.S_IMODE(real.stat().st_mode) == 0o600
    assert real.stat().st_uid == os.getuid()


def test_a_copy_that_isnt_right_is_refused(real, monkeypatch):
    """One broken link, one damaged page, one at the wrong version."""
    before = real.read_bytes()
    upgrade = backup.upgrade_file

    def spoil(sql):
        def work(copy, *revision):
            upgrade(copy, *revision)
            if revision:
                return  # on the way there
            with sqlite3.connect(copy) as connection:
                connection.execute(sql)
            connection.close()
        return work

    for sql, why in (("DELETE FROM workspaces", "broke links"), ("UPDATE alembic_version SET version_num = 'x'", "ended at version x")):
        monkeypatch.setattr(backup, "upgrade_file", spoil(sql))
        code, said = apply()
        assert code == 1 and why in said and real.read_bytes() == before

    monkeypatch.setattr(backup, "upgrade_file", upgrade)
    rebuild = swap._rebuild

    def damage(copy):
        """The email in the index no longer matches the one in the table. Only integrity_check notices."""
        rebuild(copy)
        found = copy.read_bytes()
        assert found.count(b"sam@example.com") == 2
        start, _, end = found.rpartition(b"sam@example.com")
        copy.write_bytes(start + b"max@example.com" + end)

    monkeypatch.setattr(swap, "_rebuild", damage)
    code, said = apply()
    assert code == 1 and "the changed copy is damaged" in said
    assert real.read_bytes() == before and folder(real) == [real.name]


def test_a_change_by_something_else_meanwhile_is_never_lost(real, monkeypatch):
    original = swap._check

    def and_someone_writes(database_file, copy):
        original(database_file, copy)
        with sqlite3.connect(real) as connection:
            connection.execute("UPDATE users SET name = 'Renamed'")
        connection.close()

    monkeypatch.setattr(swap, "_check", and_someone_writes)
    code, said = apply()
    assert code == 1 and "changed by something else" in said
    with sqlite3.connect(real) as connection:
        assert connection.execute("SELECT name FROM users").fetchall() == [("Renamed",)]
    connection.close()
    assert backup.read_revision(real) == OLDER


# -----------------------------------------
# On disk, in the right order
# -----------------------------------------

def test_an_unfinished_copy_is_never_swapped_in(real, monkeypatch):
    before = real.read_bytes()
    original = swap._rebuild

    def leave_some(copy):
        original(copy)
        copy.with_name(copy.name + "-wal").write_bytes(b"not in the file yet")

    monkeypatch.setattr(swap, "_rebuild", leave_some)
    monkeypatch.setattr(swap, "_broken_links", lambda path: 0)
    assert apply()[0] == 1
    assert real.read_bytes() == before and folder(real) == [real.name]


def test_everything_is_on_disk_before_and_after_the_rename(real, monkeypatch):
    done = []
    for name in ("_force_to_disk", "_put_in_place"):
        original = getattr(swap, name)
        monkeypatch.setattr(swap, name, lambda *args, original=original, name=name: (
            done.append((name, args[0], args[0].stat().st_ino)), original(*args)))
    assert apply()[0] == 0
    (flushed, copy, same_file), (renamed, _, _), (folder_flushed, where, _) = done
    assert real.stat().st_ino == same_file  # renamed, not written over: that couldn't happen all at once
    assert (flushed, renamed, folder_flushed) == ("_force_to_disk", "_put_in_place", "_force_to_disk")
    assert ".changing-" in copy.name and where == real.parent


def test_forcing_to_disk_really_asks_the_system(real, monkeypatch):
    fcntl = pytest.importorskip("fcntl")
    asked = []
    if hasattr(fcntl, "F_FULLFSYNC"):
        monkeypatch.setattr(fcntl, "fcntl", lambda descriptor, what: asked.append(what))
        swap._force_to_disk(real.parent)
        assert asked == [fcntl.F_FULLFSYNC]
    else:
        monkeypatch.setattr(os, "fsync", lambda descriptor: asked.append("fsync"))
        swap._force_to_disk(real.parent)
        assert asked == ["fsync"]


def test_a_folder_that_cant_be_forced_to_disk_is_said_honestly(real, monkeypatch):
    def fail(_folder):
        raise OSError(errno.EIO, "Input/output error")

    monkeypatch.setattr(swap, "_force_folder_to_disk", fail)
    code, said = apply()
    assert code == 1 and "was upgraded, but" in said and "wasn't changed" not in said
    assert_new(real)


# -----------------------------------------
# Only while the site is stopped
# -----------------------------------------

@pytest.mark.parametrize("address", ["127.0.0.1", "::1"])
@pytest.mark.parametrize("when", ["at the start", "just before the swap"])
def test_anything_on_the_sites_port_stops_it(real, monkeypatch, capsys, address, when):
    before = real.read_bytes()
    monkeypatch.setattr("builtins.input", answer)
    server = socket.socket(socket.AF_INET6 if ":" in address else socket.AF_INET)
    try:
        server.bind((address, 0))
    except OSError:
        pytest.skip("no IPv6 here")
    monkeypatch.setattr(swap, "SITE_PORT", server.getsockname()[1])
    if when == "at the start":
        server.listen()
    else:
        original = swap._force_to_disk
        monkeypatch.setattr(swap, "_force_to_disk", lambda path: (original(path), server.listen()))
    try:
        assert manage.main(["apply-migrations"]) == 1
        said = "".join(capsys.readouterr())
        assert f"Something is running on port {swap.SITE_PORT}" in said
        assert len(backup.list_backups()) == (0 if when == "at the start" else 1)
    finally:
        server.close()
    assert real.read_bytes() == before and folder(real) == [real.name]


def test_the_sites_port_is_the_one_it_uses():
    from app import serve

    result = subprocess.run([sys.executable, "-c", "from app import swap; print(swap.SITE_PORT)"],
                            cwd=BACKEND_DIR, capture_output=True, text=True, check=True)
    assert int(result.stdout) == serve._parse_args([]).port == 8000


def test_a_held_lock_stops_it(real, capsys):
    before = real.read_bytes()
    with db_lock.hold(real):
        assert manage.main(["apply-migrations", "--yes"]) == 1
    assert "already running" in capsys.readouterr().err
    assert real.read_bytes() == before and backup.list_backups() == []


def test_changing_without_the_lock_is_refused(real):
    before = real.read_bytes()
    with pytest.raises(RuntimeError, match="needs site_stopped"):
        swap.change(real, lambda copy: None)
    with db_lock.hold(real), db_lock.hold(real):  # held twice: something else here is using it
        with pytest.raises(RuntimeError, match="needs site_stopped"):
            swap.change(real, lambda copy: None)
    assert real.read_bytes() == before


# -----------------------------------------
# Tidying up
# -----------------------------------------

def test_tidying_up_only_ever_deletes_its_own_copies(real, tmp_path):
    here = real.parent
    ours = [".security_hub.db.changing-0123abcd" + ending for ending in ("", "-journal", "-wal", "-shm")]
    others = [
        "security_hub.db-journal", "security_hub.db-wal", "security_hub.before-auth.db", "security_hub.db.changing-0123abcd",
        "security-hub-manual-20261230-062041.db", "security-hub-pre-upgrade-20261230-062106.db",
        ".security_hub.db.changing-0123abc", ".security_hub.db.changing-0123abcde", ".security_hub.db.changing-0123ABCD",
        ".security_hub.db.changing-0123abcd.db", ".security_hub.db.changing-0123abcd-other", ".security_hubxdb.changing-0123abcd",
        ".other.db.changing-0123abcd", "x.security_hub.db.changing-0123abcd", ".security_hub.db.changing-0123abcd\n", "data.key",
    ]
    for name in ours + others:
        (here / name).write_bytes(b"x")
    inside = here / "backups"
    inside.mkdir()
    (inside / ours[0]).write_bytes(b"x")  # the right name in another folder
    (here / ".security_hub.db.changing-aaaaaaaa").symlink_to(real)
    (here / ".security_hub.db.changing-dddddddd").symlink_to(here / "security-hub-manual-20261230-062041.db")
    (here / ".security_hub.db.changing-bbbbbbbb").mkdir()
    (here / ".security_hub.db.changing-cccccccc").hardlink_to(real)
    before, database_file = set(folder(real)), real.read_bytes()

    assert sorted(path.name for path in swap.remove_leftovers(real)) == sorted(ours)
    assert before - set(folder(real)) == set(ours)
    assert (inside / ours[0]).exists() and real.read_bytes() == database_file


def test_names_it_makes_are_names_it_tidies(real):
    path = swap._new_copy_path(real)
    path.write_bytes(b"x")
    assert swap.remove_leftovers(real) == [path]
    assert swap._new_copy_path(real) != path


def test_a_stopped_runs_leftovers_are_named(real):
    left = real.with_name(".security_hub.db.changing-0123abcd")
    left.write_bytes(b"half")
    code, said = apply()
    assert code == 0 and f"Removed an unfinished copy from a run that was stopped: {left.name}" in said


# -----------------------------------------
# What a crash left beside the old file
# -----------------------------------------

CRASH = """
import os, signal, sqlite3, sys
c = sqlite3.connect(sys.argv[1], isolation_level=None)
c.execute("PRAGMA journal_mode = " + sys.argv[2]); c.execute("PRAGMA cache_size = 1"); c.execute("PRAGMA wal_autocheckpoint = 0")
if sys.argv[2] == "WAL":
    c.execute("UPDATE users SET name = 'Sam'"); c.execute("INSERT INTO workspaces (id, created_at) VALUES (2, '2026-12-01')")
else:
    c.execute("BEGIN"); c.execute("UPDATE users SET name = 'Half'")
    c.execute("CREATE TABLE filler (x)"); c.executemany("INSERT INTO filler VALUES (?)", [("y" * 3000,)] * 500)
os.kill(os.getpid(), signal.SIGKILL)
"""


@pytest.mark.parametrize("mode", ["DELETE", "WAL"])
def test_unfinished_work_never_ends_up_in_the_new_file(real, mode):
    subprocess.run([sys.executable, "-c", CRASH, str(real), mode], timeout=60)
    beside = real.with_name(real.name + ("-journal" if mode == "DELETE" else "-wal"))
    assert beside.stat().st_size > 0  # the crash left something

    code, said = apply()
    assert code == 0, said
    assert_new(real)  # "Half" was never finished, so it's gone
    with sqlite3.connect(real) as connection:
        # What was finished, but only in the -wal file, is kept.
        assert connection.execute("SELECT COUNT(*) FROM workspaces").fetchone()[0] == (2 if mode == "WAL" else 1)
    connection.close()
    assert not beside.exists() or beside.stat().st_size == 0


def test_old_values_are_not_left_in_the_new_file(real):
    secret = b"a-value-that-was-deleted-long-ago"
    with sqlite3.connect(real) as connection:
        connection.execute("PRAGMA secure_delete = OFF")
        connection.execute("CREATE TABLE old (value TEXT)")
        connection.executemany("INSERT INTO old VALUES (?)", [(secret.decode(),)] * 1000)
        connection.commit()
        connection.execute("DROP TABLE old")
    connection.close()
    assert secret in real.read_bytes()  # SQLite leaves it there
    assert apply()[0] == 0
    assert secret not in real.read_bytes()
    assert_new(real)


# -----------------------------------------
# The way back
# -----------------------------------------

def test_no_limit_removes_the_way_back(real, monkeypatch):
    monkeypatch.setenv("BACKUP_KEEP", "1")
    names = lambda: [info.name for info in backup.list_backups()]  # noqa: E731

    def make(kind, stamp):
        path = backup.backup_dir() / f"security-hub-{kind}-{stamp}.db"
        path.write_bytes(real.read_bytes())
        return path.name

    old = make("manual", "20260101-000000")
    newest_before = make("manual", "20260102-000000")
    upgrade = make("pre-upgrade", "20260103-000000")
    for number in range(30):
        make("manual", f"20260201-0000{number:02}")
        make("auto", f"20260202-0000{number:02}")
    assert backup.way_back() == {upgrade, newest_before}
    for kind in ("manual", "auto", "pre-upgrade"):
        backup.prune(kind)
    left = names()
    assert upgrade in left and newest_before in left and old not in left
    assert len([name for name in left if "-manual-" in name]) == backup.KEEP["manual"] + 1  # the limit still works
    assert len([name for name in left if "-auto-" in name]) == 1

    assert apply()[0] == 0  # a real upgrade now: its own backup, and the newest before it, take over
    made = backup.latest("pre-upgrade").name
    assert backup.way_back() == {made, left[0]}
    for number in range(30):
        make("manual", f"20990201-0000{number:02}")
        make("auto", f"20990202-0000{number:02}")
    for kind in ("manual", "auto"):
        backup.prune(kind)
    assert {made, left[0]} <= set(names())


def test_no_other_test_can_be_given_the_port_used_here():
    """Servers in tests ask for port 0, "any free one". Ours was picked that way too, so now and then it was theirs."""
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        assert swap.SITE_PORT < 32768 <= other.getsockname()[1]
