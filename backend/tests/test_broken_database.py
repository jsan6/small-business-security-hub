"""The day it goes wrong: the database file is damaged or gone, and there's a backup."""

import os
import sqlite3
import stat
import subprocess
import sys

import pytest

from app import backup, db_lock, manage
from tests.conftest import make_client, sign_in_owner
from tests.databases import sqlite_only
from tests.test_backup import backup_dir  # noqa: F401

pytestmark = sqlite_only


def garbage(path):
    path.write_bytes(b"\x07made up noise" * 9000)


def gone(path):
    for file in path.parent.glob(path.name + "*"):
        if not file.name.endswith(".lock"):
            file.unlink()


def leftovers(path):
    """What a site that was cut off leaves next to the file, from another time."""
    garbage(path)
    for extra in ("-journal", "-wal", "-shm"):
        path.with_name(path.name + extra).write_bytes(b"old" * 500)


WRECKS = [garbage, gone, leftovers]


@pytest.fixture
def saved():
    """An encrypted value, a backup that has it, and the site stopped. The database comes back for the next test."""
    with make_client() as client:
        sign_in_owner(client)
        made = client.post("/online-accounts", json={"kind": "email", "name": "Made-up mail"})
        assert made.status_code in (200, 201), made.text
    info = backup.create_backup("manual")
    yield info
    backup.engine.dispose()
    try:
        fine = backup.version_problem() is None
    except sqlite3.DatabaseError:
        fine = False
    if not fine:
        gone(backup.database_path())
        backup._copy_database(info.path, backup.database_path())
    with make_client() as client:
        sign_in_owner(client)
        client.delete(f"/online-accounts/{made.json()['id']}")


@pytest.mark.parametrize("wreck", WRECKS)
def test_the_command_puts_everything_back(saved, wreck, capsys):
    path = backup.database_path()
    backup.engine.dispose()
    wreck(path)
    assert manage.main(["restore", str(saved.path), "--yes"]) == 0
    said = capsys.readouterr().out
    with make_client() as again:
        sign_in_owner(again)
        assert "Made-up mail" in again.get("/online-accounts").text  # encrypted in the file, and readable
        assert again.get("/audit").json()["items"][1]["action"] == "backup.restore"
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    kept = list(saved.path.parent.glob("damaged-*.db"))
    if wreck is gone:
        assert kept == [] and "There was no database" in said
    else:
        assert len(kept) == 1 and kept[0].read_bytes().startswith(b"\x07made up noise") and str(kept[0]) in said
        assert os.name != "posix" or stat.S_IMODE(kept[0].stat().st_mode) == 0o600
    assert kept == [] or kept[0].name not in [info.name for info in backup.list_backups()]


@pytest.mark.parametrize("wreck", [garbage, gone])
def test_starting_says_what_to_do_and_changes_nothing(saved, wreck):
    path = backup.database_path()
    backup.engine.dispose()
    wreck(path)
    before = path.read_bytes() if path.exists() else None
    for asked in (backup.version_problem, backup.prepare_database):
        try:
            said = asked()
        except backup.BackupError as error:
            said = str(error)
        assert f'python -m app.manage restore "{saved.path}"' in said
    assert (path.read_bytes() if path.exists() else None) == before
    assert manage.main(["list-users"]) == 1


def test_a_first_start_still_works(saved, monkeypatch, tmp_path):
    """No data and no backups: nothing was lost."""
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "none yet"))
    backup.engine.dispose()
    gone(backup.database_path())
    assert "Created a new database" in backup.prepare_database()[0]
    backup.engine.dispose()
    gone(backup.database_path())


def test_a_damaged_file_isnt_replaced_under_a_running_site(saved):
    path = backup.database_path()
    backup.engine.dispose()
    garbage(path)
    before = path.read_bytes()
    with db_lock.hold(path), pytest.raises(backup.BackupError, match="Nothing was changed"):
        backup.restore_backup(saved.path)
    assert path.read_bytes() == before and not list(saved.path.parent.glob("damaged-*"))


def test_a_busy_database_isnt_called_damaged():
    busy = sqlite3.OperationalError("database is locked")
    busy.sqlite_errorcode = sqlite3.SQLITE_BUSY
    full = sqlite3.OperationalError("database or disk is full")
    full.sqlite_errorcode = sqlite3.SQLITE_FULL
    assert not backup.is_damage(busy) and not backup.is_damage(full) and not backup.is_damage(ValueError())


def test_a_bad_backup_leaves_a_broken_database_as_it_was(saved, tmp_path):
    path = backup.database_path()
    backup.engine.dispose()
    garbage(path)
    before, bad = path.read_bytes(), tmp_path / "bad.db"
    bad.write_bytes(b"holiday photos")
    assert manage.main(["restore", str(bad), "--yes"]) == 1
    assert path.read_bytes() == before


CUT_OFF = """
import os, sqlite3, sys
db = sqlite3.connect(sys.argv[1], isolation_level=None)
db.execute("PRAGMA cache_size = 2")  # so it writes to the file before it's done
db.execute("BEGIN IMMEDIATE")
db.execute("CREATE TABLE half (x)")
db.executemany("INSERT INTO half VALUES (?)", [(os.urandom(3000),)] * 400)
db.execute("UPDATE users SET name = 'Half saved'")
os._exit(9)
"""


def test_after_a_power_cut_in_the_middle_of_saving_it_starts_with_what_was_saved(saved):
    path = backup.database_path()
    backup.engine.dispose()
    size = path.stat().st_size
    assert subprocess.run([sys.executable, "-c", CUT_OFF, str(path)]).returncode == 9
    journal = path.with_name(path.name + "-journal")
    assert journal.stat().st_size > 0 and path.stat().st_size > size  # it really was halfway
    assert backup.version_problem() is None and backup.prepare_database() == []
    assert not journal.exists()
    with make_client() as client:
        sign_in_owner(client)
        assert "Made-up mail" in client.get("/online-accounts").text
        assert client.get("/auth/me").json()["name"] != "Half saved"


def test_a_backup_works_after_a_power_cut_too(saved):
    path = backup.database_path()
    backup.engine.dispose()
    assert subprocess.run([sys.executable, "-c", CUT_OFF, str(path)]).returncode == 9
    info = backup.create_backup("manual")
    with sqlite3.connect(info.path) as copy:
        assert copy.execute("SELECT count(*) FROM sqlite_master WHERE name = 'half'").fetchone()[0] == 0


@pytest.mark.skipif(os.name != "posix", reason="Windows has no such permissions")
def test_the_damaged_file_is_private_before_anything_is_in_it(saved, monkeypatch):
    path = backup.database_path()
    backup.engine.dispose()
    garbage(path)
    modes, copy = [], backup.shutil.copyfile

    def watched(source, target, **more):
        if os.path.basename(target).startswith("damaged-"):
            modes.append(stat.S_IMODE(os.stat(target).st_mode))
        return copy(source, target, **more)

    monkeypatch.setattr(backup.shutil, "copyfile", watched)
    assert manage.main(["restore", str(saved.path), "--yes"]) == 0
    assert modes == [0o600]
