"""The rehearsal, rehearsed: it passes on good data, notices what's wrong, and leaves nothing behind (app/rehearsal.py)."""

import json
import os
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

from app import backup, data_key, db_lock, manage, migration_tools, models, rehearsal, sealing, security, swap, switch_on
from tests.conftest import BACKEND_DIR
from tests.databases import answer, sqlite_only
from tests.test_sealing import HIDDEN, SECRET, key  # noqa: F401
from tests.test_switch_on import real  # noqa: F401

pytestmark = [sqlite_only, pytest.mark.skipif(os.name != "posix", reason="Needs a Mac or Linux")]
PASSWORDS = []


@pytest.fixture
def mine(real, monkeypatch, tmp_path, key):  # noqa: F811
    """A database from before encryption, with two-step sign-in on. The site keeps running on it."""
    with sqlite3.connect(real) as connection:
        connection.execute("UPDATE users SET two_step_enabled_at = '2026-12-29 00:00:00', two_step_last_step = 99999999, password_hash = ?",
                           (security.hash_password("their own password"),))
        # What add_plain made, in the shape that the pages show.
        connection.execute("UPDATE domain_scans SET results = ?", (json.dumps([
            {"key": "spf", "title": "SPF", "severity": "high", "status": "fail", "detail": "SECRET-RESULT", "fix": "Add it"}]),))
    connection.close()
    folder = tmp_path / "temporary"
    folder.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(folder))
    # conftest's cheap hashing isn't in the temporary site's process, but it can still check these.
    PASSWORDS.clear()
    original = rehearsal._set_password
    monkeypatch.setattr(rehearsal, "_set_password", lambda database, person, password: (
        PASSWORDS.append(password), original(database, person, password)))
    return real


def rehearse():
    said = []
    code = rehearsal.rehearse(said.append)
    text = "\n".join(said)
    assert (code == 0) == (said[-1] == "PASS") and (code == 1) == said[-1].startswith("FAIL")
    for secret in (*HIDDEN, *PASSWORDS, "SHKEY-", "shd1."):
        assert secret not in text
    return code, text


def assert_nothing_left():
    assert list(Path(tempfile.gettempdir()).iterdir()) == []


def test_it_passes_and_leaves_nothing_behind(mine, key, monkeypatch, capfd):  # noqa: F811
    """While the update is waiting, and while the site runs (it holds the lock, and something is on its port)."""
    before, keys = mine.read_bytes(), sorted(item.name for item in data_key.key_path().parent.iterdir())
    ports = []
    original = rehearsal._start
    monkeypatch.setattr(rehearsal, "_start", lambda port, settings: ports.append(port) or original(port, settings))
    with socket.socket() as site, db_lock.hold(mine):
        site.bind(("127.0.0.1", 0))
        site.listen()
        monkeypatch.setattr(swap, "SITE_PORT", site.getsockname()[1])
        code, said = rehearse()
    assert code == 0, said
    assert "Encrypted 5 values of yours and 3 made-up ones" in said and "1 two-step sign-in" in said
    assert "exactly as in the original" in said and "A wrong code was refused" in said
    assert f"fingerprint: {key.fingerprint}" in said

    assert mine.read_bytes() == before and backup.read_revision(mine) == switch_on.BEFORE
    assert sorted(item.name for item in data_key.key_path().parent.iterdir()) == keys
    assert backup.list_backups() == []
    assert_nothing_left()
    assert len(set(ports)) == 1 and not rehearsal._answers(ports[0])
    assert len(PASSWORDS) == 1 and not rehearsal._password_works(mine, PASSWORDS[0])
    assert rehearsal._password_works(mine, "their own password")  # so that check does notice one
    shown = "".join(capfd.readouterr())
    assert not [secret for secret in (*HIDDEN, *PASSWORDS, key.text()) if secret in shown]


def test_the_command_works_before_the_update(mine, capsys):
    assert manage.main(["rehearse-encryption"]) == 0
    assert capsys.readouterr().out.rstrip().endswith("PASS")


def spoil_file(database, sql):
    with sqlite3.connect(database) as connection:
        connection.execute(sql)
    connection.close()


def test_a_real_database_that_changes_is_a_fail(mine, monkeypatch):
    monkeypatch.setattr(rehearsal, "_run", lambda *args: spoil_file(mine, "UPDATE users SET name = 'Changed'"))
    code, said = rehearse()
    assert code == 1 and "your real database changed meanwhile" in said


def test_a_password_in_the_real_database_is_a_fail(mine, monkeypatch):
    def leak(real_one, folder, password, port, say):
        spoil_file(mine, f"UPDATE users SET password_hash = '{security.hash_password(password)}'")

    monkeypatch.setattr(rehearsal, "_run", leak)
    assert "the temporary password got into your real database" in rehearse()[1]


def test_a_site_left_running_is_a_fail(mine, monkeypatch):
    with socket.socket() as left:
        left.bind(("127.0.0.1", 0))
        left.listen()
        monkeypatch.setattr(rehearsal, "_free_port", lambda: left.getsockname()[1])
        monkeypatch.setattr(rehearsal, "_run", lambda *args: None)
        assert "the temporary site is still running" in rehearse()[1]


def test_a_copy_left_behind_is_a_fail(mine, monkeypatch):
    monkeypatch.setattr(rehearsal, "_run", lambda *args: None)
    monkeypatch.setattr(rehearsal.shutil, "rmtree", lambda *args, **options: None)
    code, said = rehearse()
    assert code == 1 and "couldn't be deleted" in said


@pytest.mark.parametrize("error, says", [
    (KeyboardInterrupt(), "it was stopped"), (ValueError(SECRET), "something unexpected went wrong (ValueError)"),
    (switch_on.NotProven("a check failed"), "a check failed"),
])
def test_stopping_halfway_tidies_up_and_never_shows_a_value(mine, monkeypatch, error, says):
    def stop(database, person):
        raise error

    monkeypatch.setattr(rehearsal, "_add_made_up", stop)
    before = mine.read_bytes()
    code, said = rehearse()
    assert code == 1 and says in said and mine.read_bytes() == before
    assert_nothing_left()


# What goes wrong, where, and what it says. Each has to be noticed by the rehearsal itself.
@pytest.mark.parametrize("problem, says", [
    ("undo changes a record", "exactly what was there"),
    ("the site saves readable", "is not encrypted"),
    ("a file holds a value", "could be read in the copy's files"),
    ("two-step isn't asked for", "didn't ask for a two-step code"),
    ("starts without the key", "it should refuse to start"),
])
def test_it_notices(mine, monkeypatch, problem, says):
    if problem == "undo changes a record":
        original = switch_on.swap_in_undone
        monkeypatch.setattr(switch_on, "swap_in_undone", lambda database, old, **options: (
            original(database, old, **options), spoil_file(database, "UPDATE users SET name = 'Changed'")))
    elif problem == "two-step isn't asked for":
        original = rehearsal._set_password
        monkeypatch.setattr(rehearsal, "_set_password", lambda database, *rest: (
            original(database, *rest), spoil_file(database, "UPDATE users SET two_step_enabled_at = NULL")))
    elif problem == "starts without the key":
        original = rehearsal._start
        path = str(data_key.key_path())
        monkeypatch.setattr(rehearsal, "_start", lambda port, settings: original(
            port, settings | {data_key.FILE_VARIABLE: path}))
        monkeypatch.setattr(rehearsal, "SITE_STARTS_WITHIN", 6)
    else:
        original = rehearsal._look_around

        def and_then(browser, person, contents, catcher, say):
            original(browser, person, contents, catcher, say)
            folder = next(Path(tempfile.gettempdir()).iterdir())
            if problem == "a file holds a value":
                (folder / "backups" / "left.txt").write_text(f"it is {SECRET}")
            else:
                spoil_file(folder / "security_hub.db", "UPDATE mobile_checks SET answers = '{}' WHERE id = 1")

        monkeypatch.setattr(rehearsal, "_look_around", and_then)
    before = mine.read_bytes()
    code, said = rehearse()
    assert code == 1 and says in said, said
    assert mine.read_bytes() == before
    assert_nothing_left()


def test_the_temporary_site_is_private(mine, monkeypatch, tmp_path):
    """Only 127.0.0.1, only its own files, and no real mail server."""
    monkeypatch.setenv("SMTP_HOST", "mail.example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "their mail password")
    monkeypatch.setenv("SECURITY_HUB_HOSTED", "1")
    settings = rehearsal._settings(tmp_path, tmp_path / "a.db", 25)
    assert settings["SMTP_HOST"] == "127.0.0.1" and "SMTP_PASSWORD" not in settings and "SECURITY_HUB_HOSTED" not in settings
    assert settings["DATABASE_URL"] == f"sqlite:///{tmp_path / 'a.db'}" and settings["BACKUP_DIR"].startswith(str(tmp_path))
    assert settings["PASSWORD_BREACH_CHECK"] == "off" and settings[data_key.FILE_VARIABLE] == str(data_key.key_path())
    started = []
    monkeypatch.setattr(subprocess, "Popen", lambda arguments, **options: started.append((arguments, options)))
    rehearsal._start(1234, settings)
    [(arguments, options)] = started
    assert arguments[arguments.index("--host") + 1] == "127.0.0.1" and "--no-auto-backup" in arguments
    assert options["env"] is settings


def test_the_site_ends_with_the_program_that_started_it(tmp_path, key):  # noqa: F811
    """Killed, the rehearsal can't stop it. It notices by itself, and the next run removes the copy."""
    code = f"""
import os, signal, sys, time
from pathlib import Path
from app import rehearsal
port = rehearsal._free_port()
folder = Path({str(tmp_path)!r})
settings = rehearsal._settings(folder, folder / "new.db", 1)
start = rehearsal._start
def started(*given):
    site = start(*given)
    print(port, site.pid, flush=True)
    return site
rehearsal._start = started
with rehearsal._site(port, settings):
    os.kill(os.getpid(), signal.SIGKILL)
"""
    killed = subprocess.run([sys.executable, "-c", code], cwd=BACKEND_DIR, stdout=subprocess.PIPE, text=True, timeout=60)
    port, site = map(int, killed.stdout.split())
    try:
        ends = time.monotonic() + 20
        while rehearsal._answers(port) and time.monotonic() < ends:
            time.sleep(0.05)
        assert not rehearsal._answers(port)
    finally:
        if rehearsal._answers(port):  # it failed: don't leave the site running
            os.kill(site, signal.SIGKILL)


def test_leftovers_of_a_killed_rehearsal_are_removed_and_nothing_else(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    gone = subprocess.Popen([sys.executable, "-c", ""])
    gone.wait()
    ours = tmp_path / f"security-hub-rehearsal-{gone.pid}-abcd_123"
    others = [tmp_path / name for name in (
        f"security-hub-rehearsal-{os.getpid()}-abcdefgh", "security-hub-rehearsal-mine", f"x-security-hub-rehearsal-{gone.pid}-abcdefgh",
        f"security-hub-rehearsal-{gone.pid}-abcdefghi", "backups")]
    for folder in (ours, *others):
        folder.mkdir()
        (folder / "a.db").write_bytes(b"x")
    link = tmp_path / f"security-hub-rehearsal-{gone.pid}-linklink"
    link.symlink_to(tmp_path / "backups")
    assert rehearsal._remove_leftovers() == 1
    assert not ours.exists() and link.is_symlink() and all((folder / "a.db").exists() for folder in others)


@pytest.mark.parametrize("problem, says", [("no key", "key found"), ("unchecked", "hasn't been checked"), ("on already", "already")])
def test_when_theres_nothing_to_rehearse_yet(mine, monkeypatch, problem, says):
    if problem == "no key":
        data_key.key_path().unlink()
    elif problem == "unchecked":
        data_key._record_path().unlink()
    else:
        assert migration_tools.apply_migrations(ask=answer, say=lambda line: None) == 0
    monkeypatch.setattr(rehearsal, "_run", lambda *args: pytest.fail("it went on"))
    before, said = mine.read_bytes(), []
    assert rehearsal.rehearse(said.append) == 1
    assert says in "\n".join(said) and "PASS" not in said and mine.read_bytes() == before


def test_the_sites_own_database_never_counts_as_a_copy(mine):
    before = mine.read_bytes()
    with pytest.raises(RuntimeError, match="not a copy"):
        with swap.site_stopped(mine, private_copy=True):
            pytest.fail("it went on")
    with db_lock.hold(mine, share_in_process=False):
        with pytest.raises(RuntimeError, match="not a copy"):
            swap.change(mine, lambda copy: pytest.fail("it went on"), private_copy=True)
    assert mine.read_bytes() == before
