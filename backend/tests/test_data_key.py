"""The data key: made once, kept private, never shown, and checked against a saved copy."""

import logging
import os
import re
import stat
import subprocess
import sys
import traceback

import pytest

from app import data_key, key_commands, manage, serve

PRIVATE = pytest.mark.skipif(os.name != "posix", reason="File permissions work differently on Windows")


@pytest.fixture(autouse=True)
def own_place(tmp_path, monkeypatch):
    """Every test starts with no key, in its own folder, and never touches the real clipboard."""
    monkeypatch.setenv(data_key.FILE_VARIABLE, str(tmp_path / "keys" / "data.key"))
    for name in (data_key.KEY_VARIABLE, data_key.ALLOW_TEST_KEYS, "SECURITY_HUB_HOSTED"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(data_key, "_skip_in_time_machine", lambda path: None)
    monkeypatch.setattr(key_commands, "_clipboard_supported", lambda: False)


@pytest.fixture
def clipboard(monkeypatch):
    held = {"text": "", "history": []}

    def put(text):
        held["text"] = text
        held["history"].append(text)

    monkeypatch.setattr(key_commands, "_clipboard_supported", lambda: True)
    monkeypatch.setattr(key_commands, "_set_clipboard", put)
    monkeypatch.setattr(key_commands, "_get_clipboard", lambda: held["text"])
    monkeypatch.setattr(key_commands, "_wait", lambda seconds: None)
    return held


def paste(monkeypatch, text):
    monkeypatch.setattr(key_commands, "_ask", lambda: text)


def assert_no_key(shown: str, key: data_key.DataKey):
    text = key.text()
    material = text.split("-")[3]
    assert text not in shown
    # Not a part of it either, nor the raw bytes in the usual spellings.
    assert not any(material[start:start + 8] in shown for start in range(len(material) - 7))
    assert key.material.hex() not in shown.lower() and repr(key.material) not in shown


# -----------------------------------------
# Making and reading it
# -----------------------------------------

def test_a_key_reads_back_exactly():
    key = data_key.new_key("mac", 3)
    assert data_key.parse(f"  {key.text()}\n") == key
    assert len(key.material) == 32
    assert re.fullmatch(r"([0-9A-F]{4}-){3}[0-9A-F]{4}", key.fingerprint)


def test_every_key_is_different():
    keys = [data_key.new_key("mac") for _ in range(50)]
    assert len({key.material for key in keys}) == len({key.fingerprint for key in keys}) == 50


def test_every_single_wrong_character_is_noticed():
    text = data_key.new_key("mac").text()
    for position, character in enumerate(text):
        wrong = text[:position] + ("B" if character != "B" else "C") + text[position + 1:]
        with pytest.raises(data_key.DataKeyError):
            data_key.parse(wrong)
        with pytest.raises(data_key.DataKeyError):
            data_key.parse(text[:position] + text[position + 1:])


@pytest.mark.parametrize("text", ["", "hello", "SHKEY-", "SHKEY-mac-1-ÉÉ-00000000", "A" * 5000])
def test_other_text_isnt_a_key(text):
    with pytest.raises(data_key.DataKeyError, match="isn't a complete"):
        data_key.parse(text)


@PRIVATE
def test_the_file_and_its_folder_are_private_from_the_start():
    before = os.umask(0)  # the most open setting a computer can have
    try:
        data_key.create()
    finally:
        os.umask(before)
    assert stat.S_IMODE(data_key.key_path().stat().st_mode) == 0o600
    assert stat.S_IMODE(data_key.key_path().parent.stat().st_mode) == 0o700


def test_a_key_thats_there_is_never_replaced():
    key = data_key.create()
    assert data_key.create() == key == data_key.load()


def test_a_key_that_couldnt_be_written_leaves_nothing_behind(monkeypatch):
    def full(descriptor):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "fsync", full)
    with pytest.raises(data_key.DataKeyError, match="No space left"):
        data_key.create()
    assert not data_key.key_path().exists()


def test_a_broken_file_is_refused_and_kept():
    data_key.create()
    data_key.key_path().write_text("SHKEY-mac-1-oops")
    assert any("can't be used" in note for note in data_key.prepare())
    assert data_key.key_path().read_text() == "SHKEY-mac-1-oops"


@pytest.mark.skipif(sys.platform != "darwin", reason="Mac only")
def test_time_machine_skips_it(monkeypatch):
    monkeypatch.undo()
    # undo() also restored the run's own key file, so this never reaches the real one.
    assert "security-hub-test-key-" in str(data_key.key_path())
    data_key.key_path().unlink(missing_ok=True)
    data_key.create()
    found = subprocess.run(["/usr/bin/xattr", str(data_key.key_path())], capture_output=True, text=True)
    assert "com_apple_backup_excludeItem" in found.stdout
    data_key.key_path().unlink()


def test_the_usual_place_is_outside_the_project(monkeypatch):
    monkeypatch.delenv(data_key.FILE_VARIABLE)
    from app.database import BACKEND_DIR

    assert BACKEND_DIR.parent not in data_key.key_path().parents


# -----------------------------------------
# Separate keys
# -----------------------------------------

def test_a_test_key_is_refused_unless_tests_allow_it(monkeypatch):
    text = data_key.new_key("test").text()
    with pytest.raises(data_key.DataKeyError, match="made for tests"):
        data_key.parse(text)
    monkeypatch.setenv(data_key.ALLOW_TEST_KEYS, "1")
    assert data_key.parse(text).label == "test"


def test_a_shared_server_only_takes_its_own_key_from_the_environment(monkeypatch):
    data_key.create()  # a file is never used there
    monkeypatch.setenv("SECURITY_HUB_HOSTED", "1")
    with pytest.raises(data_key.DataKeyMissing):
        data_key.load()

    home = data_key.new_key("mac")
    monkeypatch.setenv(data_key.KEY_VARIABLE, home.text())
    with pytest.raises(data_key.DataKeyError, match="at home") as refused:
        data_key.load()
    assert_no_key(str(refused.value), home)

    own = data_key.new_key("hosted")
    monkeypatch.setenv(data_key.KEY_VARIABLE, own.text())
    assert data_key.load() == own


def test_a_shared_server_never_makes_one(monkeypatch):
    monkeypatch.setenv("SECURITY_HUB_HOSTED", "1")
    assert "It isn't set" in " ".join(data_key.prepare())
    assert not data_key.key_path().exists()


# -----------------------------------------
# When the site starts
# -----------------------------------------

def test_the_first_start_makes_it_and_asks_for_a_backup_until_checked(monkeypatch):
    first = " ".join(data_key.prepare())
    key = data_key.load()
    assert "Made a data key" in first and "BACK UP YOUR DATA KEY" in first
    assert "Made a data key" not in (second := " ".join(data_key.prepare()))
    assert "BACK UP YOUR DATA KEY" in second
    assert_no_key(first + second, key)

    paste(monkeypatch, key.text())
    assert manage.main(["key", "check"]) == 0
    assert data_key.prepare() == []


def test_a_lost_file_isnt_quietly_replaced(monkeypatch):
    key = data_key.create()
    data_key.remember_checked(key)
    data_key.key_path().unlink()
    assert "Put your saved copy back" in " ".join(data_key.prepare())
    assert not data_key.key_path().exists()

    data_key.key_path().write_text(key.text())  # putting it back is all it takes
    data_key.prepare()
    assert data_key.prepare() == []


@PRIVATE
def test_a_key_others_could_read_is_made_private():
    data_key.create()
    os.chmod(data_key.key_path(), 0o644)
    assert "Now only yours can" in " ".join(data_key.prepare())
    assert stat.S_IMODE(data_key.key_path().stat().st_mode) == 0o600


def test_a_new_site_doesnt_start_if_no_key_can_be_saved(tmp_path, monkeypatch):
    """A new database is encrypted from the start, so there's none without a key."""
    from sqlalchemy import create_engine

    from app import backup

    (tmp_path / "in the way").write_text("a file, not a folder")
    monkeypatch.setenv(data_key.FILE_VARIABLE, str(tmp_path / "in the way" / "data.key"))
    monkeypatch.setattr(backup, "engine", create_engine(f"sqlite:///{tmp_path / 'new' / 'site.db'}"))
    with pytest.raises(backup.BackupError, match="Nothing was created"):
        backup.prepare_database()
    assert not (tmp_path / "new").exists()


@PRIVATE
def test_starting_the_site_makes_the_key_and_the_database_private(tmp_path, monkeypatch, capsys):
    """The real start-up, on a throwaway database that other accounts could read."""
    import socket

    import uvicorn
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app import backup, database

    path = tmp_path / "site.db"
    engine = create_engine(f"sqlite:///{path}")
    monkeypatch.setattr(backup, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=engine))
    monkeypatch.setenv("FRONTEND_DIST", str(tmp_path))
    (tmp_path / "index.html").write_text("<title>Security Hub</title>")
    started = []
    monkeypatch.setattr(uvicorn, "run", lambda *args, **kwargs: started.append(True))
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = str(probe.getsockname()[1])
    arguments = ["--port", port, "--no-browser", "--no-auto-backup"]

    assert serve.main(arguments) == 0
    os.chmod(path, 0o644)
    assert serve.main(arguments) == 0
    engine.dispose()

    assert started == [True, True]
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    shown = capsys.readouterr()
    assert "The database could be read by other accounts" in shown.out
    assert "BACK UP YOUR DATA KEY" in shown.out
    assert_no_key(shown.out + shown.err, data_key.load())


# -----------------------------------------
# key copy
# -----------------------------------------

def test_copy_puts_it_on_the_clipboard_then_clears_it(clipboard, capsys):
    key = data_key.create()
    assert manage.main(["key", "copy"]) == 0
    assert clipboard["history"] == [key.text(), ""]
    shown = capsys.readouterr()
    assert f"{key.fingerprint}  (This is not your key. It's safe to share.)" in shown.out
    assert_no_key(shown.out + shown.err, key)


def test_copy_clears_it_after_ctrl_c_or_a_closed_window(clipboard, monkeypatch):
    import signal

    data_key.create()
    if os.name == "posix":
        monkeypatch.setattr(key_commands, "_wait", lambda seconds: os.kill(os.getpid(), signal.SIGHUP))
    else:
        def stopped(seconds):
            raise KeyboardInterrupt
        monkeypatch.setattr(key_commands, "_wait", stopped)
    manage.main(["key", "copy"])
    assert clipboard["text"] == ""


IN_A_TERMINAL = """
import select, sys
from app import key_commands, manage
key_commands._clipboard_supported = lambda: True
key_commands._set_clipboard = key_commands._get_clipboard = lambda *text: ""
code = manage.main(["key", sys.argv[1]])
# Anything still waiting would be typed at the shell's prompt next, and kept in its history.
print("LEFT OVER" if select.select([sys.stdin], [], [], 0.3)[0] else "NOTHING LEFT")
sys.exit(code)
"""


def in_a_terminal(command: str, pasted: str) -> str:
    """Run a key command in a real terminal, paste into it as it waits, and return everything shown."""
    import pty
    import select
    import time

    process, terminal = pty.fork()
    if process == 0:
        os.execv(sys.executable, [sys.executable, "-c", IN_A_TERMINAL, command])
    shown, waiting, ends = b"", "Fingerprint" if command == "copy" else "Paste your saved key", time.monotonic() + 60
    sent = False
    while time.monotonic() < ends:
        if select.select([terminal], [], [], 0.5)[0]:
            try:
                piece = os.read(terminal, 4096)
            except OSError:  # Linux says so when the other end closes
                break
            if not piece:
                break
            shown += piece
        elif not sent and waiting.encode() in shown:
            os.write(terminal, pasted.encode())
            sent = True
    os.close(terminal)
    os.waitpid(process, 0)
    assert sent, shown.decode()
    return shown.decode()


@PRIVATE
@pytest.mark.parametrize("command", ["copy", "check"])
def test_a_key_pasted_in_the_terminal_never_shows_or_reaches_the_shell(command):
    """An easy mistake: pasting into the terminal while `key copy` was waiting."""
    key = data_key.create()
    shown = in_a_terminal(command, f"{key.text()}\n{key.text()}\n{key.text()}")
    assert_no_key(shown, key)
    assert "NOTHING LEFT" in shown


@PRIVATE
def test_typing_shows_again_afterwards():
    import pty
    import termios

    controller, terminal = pty.openpty()
    try:
        before = termios.tcgetattr(terminal)
        with open(terminal, closefd=False) as fake, pytest.MonkeyPatch.context() as patch:
            patch.setattr(sys, "stdin", fake)
            with pytest.raises(KeyboardInterrupt), key_commands._hidden_typing():
                assert not termios.tcgetattr(terminal)[3] & termios.ECHO
                raise KeyboardInterrupt
        assert termios.tcgetattr(terminal)[3] == before[3]
    finally:
        os.close(controller)
        os.close(terminal)


@pytest.mark.parametrize("words", [["key", "check"], ["key"], ["list-users"], []])
def test_a_key_typed_into_the_command_isnt_repeated(words, capsys):
    key = data_key.create()
    assert manage.main([*words, key.text()]) == 2
    shown = capsys.readouterr()
    assert "history" in shown.err
    assert_no_key(shown.out + shown.err, key)


def test_copy_leaves_something_copied_since(clipboard, monkeypatch, capsys):
    data_key.create()
    monkeypatch.setattr(key_commands, "_wait", lambda seconds: clipboard.update(text="a shopping list"))
    assert manage.main(["key", "copy"]) == 0
    assert clipboard["text"] == "a shopping list"
    assert "left alone" in capsys.readouterr().out


def test_copy_without_a_clipboard_says_where_the_file_is(capsys):
    key = data_key.create()
    assert manage.main(["key", "copy"]) == 0
    shown = capsys.readouterr().out
    assert str(data_key.key_path()) in shown
    assert_no_key(shown, key)


@pytest.mark.parametrize("command", ["copy", "check"])
def test_with_no_key_the_commands_say_so(command, capsys):
    assert manage.main(["key", command]) == 1
    assert "no data key" in capsys.readouterr().err
    assert not data_key.key_path().exists()


# -----------------------------------------
# key check
# -----------------------------------------

def test_check_accepts_the_right_copy_and_clears_the_clipboard(clipboard, monkeypatch, capsys):
    key = data_key.create()
    clipboard["text"] = key.text()  # just copied from the password manager
    paste(monkeypatch, f" {key.text()} ")
    assert manage.main(["key", "check"]) == 0
    assert clipboard["text"] == ""
    assert data_key.was_checked(key)
    shown = capsys.readouterr()
    assert key.fingerprint in shown.out and "This is not your key. It's safe to share." in shown.out
    assert_no_key(shown.out + shown.err, key)
    assert_no_key(data_key._record_path().read_text(), key)


def test_check_refuses_another_key_and_a_bad_copy(monkeypatch, capsys):
    key, other = data_key.create(), data_key.new_key("mac")
    for wrong in (other.text(), key.text()[:-1], key.text()[:20], ""):
        paste(monkeypatch, wrong)
        assert manage.main(["key", "check"]) == 1
    assert not data_key.was_checked(key)
    shown = capsys.readouterr()
    assert key.fingerprint in shown.err and other.fingerprint in shown.err
    assert "Those are fingerprints, not keys" in shown.err
    assert_no_key(shown.out + shown.err, key)
    assert_no_key(shown.out + shown.err, other)


def test_a_check_of_an_older_key_doesnt_count_for_a_new_one():
    data_key.remember_checked(data_key.create())
    assert not data_key.was_checked(data_key.new_key("mac"))


def test_check_wont_ask_where_the_key_would_show():
    """With no terminal, getpass would show what's pasted. Run for real, in a process with none."""
    key = data_key.create()
    found = subprocess.run(
        [sys.executable, "-m", "app.manage", "key", "check"], input=key.text() + "\n",
        capture_output=True, text=True, start_new_session=True, timeout=60,
    )
    assert found.returncode == 1
    assert "terminal window" in found.stderr
    assert_no_key(found.stdout + found.stderr, key)
    assert not data_key.was_checked(key)


def test_encryption_works_here():
    assert data_key.works(data_key.new_key("mac"))


# -----------------------------------------
# Never shown
# -----------------------------------------

def test_the_key_isnt_in_its_own_description_or_an_error(caplog):
    key = data_key.new_key("mac")
    logging.getLogger("test").warning("Using %s, %r", key, key)
    try:
        raise data_key.DataKeyError(f"Problem with {key!r}")
    except data_key.DataKeyError:
        shown = traceback.format_exc()
    assert_no_key(caplog.text + shown, key)


def test_a_failing_clipboard_doesnt_show_the_key(monkeypatch):
    key = data_key.new_key("mac")

    def fail(*args, **kwargs):
        raise subprocess.CalledProcessError(1, "pbcopy", output=kwargs.get("input"))

    monkeypatch.setattr(subprocess, "run", fail)
    with pytest.raises(data_key.DataKeyError) as error:
        key_commands._set_clipboard(key.text())
    assert_no_key("".join(traceback.format_exception(error.value)), key)


def test_a_backup_holds_nothing_of_the_key(tmp_path, monkeypatch):
    from app import backup
    from tests import databases

    if databases.ON_POSTGRESQL:
        pytest.skip("The app's own backups are for SQLite")
    key = data_key.create()
    data_key.remember_checked(key)
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "backups"))
    saved = backup.create_backup("manual").path.read_bytes()
    assert key.material not in saved and key.text().encode() not in saved


# -----------------------------------------
# key for-server
# -----------------------------------------

@pytest.fixture
def terminal(monkeypatch):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)


def given(clipboard) -> data_key.DataKey:
    """The key that was put on the clipboard."""
    return data_key.parse(clipboard["history"][0])


def test_a_servers_key_goes_to_the_password_manager_and_nowhere_else(clipboard, terminal, monkeypatch, tmp_path, capsys):
    mine = data_key.create()
    before = {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()}
    monkeypatch.setattr(key_commands, "_ask", lambda: clipboard["history"][0])
    monkeypatch.setattr(key_commands, "SessionLocal", lambda: pytest.fail("it used the database"))
    monkeypatch.setattr(key_commands, "engine", None)
    assert manage.main(["key", "for-server"]) == 0

    key = given(clipboard)
    assert (key.label, key.version) == ("hosted", 1) and key != mine
    assert clipboard["text"] == ""
    shown = capsys.readouterr()
    assert key.fingerprint in shown.out and "SECURITY_HUB_DATA_KEY" in shown.out
    assert_no_key(shown.out + shown.err, key)
    # Nothing was saved here, and this computer's own key is as it was.
    assert {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()} == before
    assert data_key.load() == mine

    # A shared server takes it, and refuses this computer's.
    monkeypatch.setenv("SECURITY_HUB_HOSTED", "1")
    monkeypatch.setenv(data_key.KEY_VARIABLE, key.text())
    assert data_key.load() == key
    monkeypatch.setenv(data_key.KEY_VARIABLE, mine.text())
    with pytest.raises(data_key.DataKeyError):
        data_key.load()


def test_a_servers_key_is_a_new_one_every_time(clipboard, terminal, monkeypatch):
    monkeypatch.setattr(key_commands, "_ask", lambda: clipboard["history"][-2])
    for version in ("1", "2"):
        assert manage.main(["key", "for-server", "--version", version]) == 0
    first, second = (data_key.parse(text) for text in clipboard["history"] if text)
    assert first.material != second.material and (first.version, second.version) == (1, 2)


@pytest.mark.parametrize("pasted", ["another", "part", "nothing", "stopped"])
def test_a_servers_key_that_wasnt_saved_whole_mustnt_be_used(pasted, clipboard, terminal, monkeypatch, capsys):
    def ask():
        if pasted == "stopped":
            raise KeyboardInterrupt
        return {"another": data_key.new_key("hosted").text(), "part": clipboard["history"][0][:30], "nothing": ""}[pasted]

    monkeypatch.setattr(key_commands, "_ask", ask)
    assert manage.main(["key", "for-server"]) == 1
    shown = capsys.readouterr()
    assert "Don't use this key" in shown.err and "is right" not in shown.out
    assert_no_key(shown.out + shown.err, given(clipboard))


def test_a_servers_key_isnt_made_where_it_could_show(clipboard, monkeypatch, capsys):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False, raising=False)
    assert manage.main(["key", "for-server"]) == 1  # no terminal to paste into
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
    monkeypatch.setattr(key_commands, "_clipboard_supported", lambda: False)
    assert manage.main(["key", "for-server"]) == 1  # not a Mac
    assert clipboard["history"] == []


@pytest.mark.parametrize("version", ["0", "-1", "1000000", "two", "²"])
def test_a_servers_key_needs_a_real_version(version, clipboard, terminal):
    with pytest.raises(SystemExit):
        manage.main(["key", "for-server", f"--version={version}"])
    assert clipboard["history"] == []
