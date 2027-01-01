"""Changing the data key, going on without a lost one, and finding it again (app/key_change.py)."""

import os
import select as wait_for
import socket
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select, text, update

from app import backup, data_key, db_lock, key_change, key_commands, models, sealing, two_step
from tests.databases import sqlite_only
from tests.test_devices import REPORT
from tests.test_sealing import HIDDEN, READ, add_everything, everything_stored, key, off, on  # noqa: F401

pytestmark = pytest.mark.skipif(os.name != "posix", reason="These need a Mac or Linux terminal and file permissions")


@pytest.fixture(autouse=True)
def own_place(monkeypatch):
    for name in (data_key.KEY_VARIABLE, data_key.OLD_KEYS_VARIABLE, data_key.ALLOW_TEST_KEYS, "SECURITY_HUB_HOSTED"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(data_key, "_skip_in_time_machine", lambda path: None)
    monkeypatch.setattr(key_commands, "_clipboard_supported", lambda: False)


@pytest.fixture
def full(on):
    """Encryption on, and one of every encrypted value."""
    items = add_everything(on)
    return on, items


def versions(db) -> set[int]:
    found = set()
    for table, column, part in key_change._places():
        for value in db.connection().execute(select(column).where(column.is_not(None))).scalars():
            found.add(key_change.version_of(value if part is None else value.get(part)))
    return found


def assert_all_readable(db, items) -> None:
    db.expire_all()
    for table, (field, value) in READ.items():
        assert getattr(items[table], field) == value


def rows(db) -> dict[int, tuple[bool, bool]]:
    """version -> (retired, lost)"""
    db.rollback()
    return {row.version: (row.retired_at is not None, row.lost_at is not None) for row in sealing.listed(db)}


def lose(made) -> None:
    data_key.key_path().rename(data_key.key_path().with_name("somewhere-else"))
    sealing.forget_keys()


# -----------------------------------------
# Changing the key
# -----------------------------------------

def test_changing_the_key_moves_every_value_and_keeps_the_old_key(full, key):  # noqa: F811
    db, items = full
    engine = db.get_bind()
    db.rollback()
    new = data_key.make_waiting(key_change.next_version(engine))
    assert new.version == 2

    key_change.start_using(engine, new)
    sealing.forget_keys()
    assert_all_readable(db, items)  # before anything has moved
    assert versions(db) == {1}
    db.rollback()

    result = key_change.finish(engine)
    data_key.put_in_use(new)
    assert (result.changed, result.needs_lost_key, result.damaged) == (5, 0, [])
    assert versions(db) == {2}
    assert rows(db) == {1: (True, False), 2: (False, False)}
    assert not any(secret in everything_stored(db) for secret in HIDDEN)

    sealing.forget_keys()
    assert_all_readable(db, items)
    assert data_key.load() == new
    assert key in data_key.available()[0]  # older backups still need it
    assert data_key.waiting() is None


def test_the_new_key_alone_is_enough_afterwards(full, key, tmp_path):  # noqa: F811
    db, items = full
    db.rollback()
    new = data_key.make_waiting(2)
    key_change.start_using(db.get_bind(), new)
    key_change.finish(db.get_bind())
    data_key.put_in_use(new)
    for path in data_key._older_paths():
        path.unlink()
    sealing.forget_keys()
    assert_all_readable(db, items)


def test_stopping_halfway_leaves_everything_readable_and_carries_on(full, monkeypatch):
    db, items = full
    engine = db.get_bind()
    for number in range(5):
        db.add(models.DomainScan(domain_id=items["domain_scans"].domain_id, kind="basic", results=[{"detail": f"extra {number}"}]))
    db.commit()
    new = data_key.make_waiting(2)
    key_change.start_using(engine, new)
    monkeypatch.setattr(key_change, "BATCH", 2)

    real, calls = sealing.seal, []

    def stop_after_four(*arguments):
        calls.append(1)
        if len(calls) > 4:
            raise KeyboardInterrupt
        return real(*arguments)

    monkeypatch.setattr(sealing, "seal", stop_after_four)
    with pytest.raises(KeyboardInterrupt):
        key_change.finish(engine)
    monkeypatch.setattr(sealing, "seal", real)

    assert versions(db) == {1, 2}
    assert_all_readable(db, items)
    assert sealing.why_not_ready(db) is None  # the site can start
    assert any("isn't finished" in note for note in sealing.start_notes(db))
    db.rollback()

    result = key_change.finish(engine)
    assert result.already and result.changed and result.already + result.changed == 10
    assert versions(db) == {2} and rows(db)[1] == (True, False)
    assert_all_readable(db, items)
    assert sealing.start_notes(db) == []


def test_an_old_key_that_goes_missing_halfway_isnt_retired(full, key, monkeypatch, capsys):  # noqa: F811
    """Retired would mean "nothing needs it any more", and its values would never be looked at again."""
    db, items = full
    engine = db.get_bind()
    monkeypatch.setattr(key_commands, "engine", engine)
    monkeypatch.setattr(key_commands, "_log", lambda *_: pytest.fail("not finished"))
    db.rollback()
    new = data_key.make_waiting(2)
    key_change.start_using(engine, new)
    lose(key)

    assert key_commands._finish_change(new) == 1
    assert key.fingerprint in capsys.readouterr().err
    assert versions(db) == {1} and rows(db)[1] == (False, False)

    data_key.keep(key)  # what `key found` does
    result = key_change.finish(engine)
    assert result.changed == 5 and rows(db)[1] == (True, False)
    assert_all_readable(db, items)


def test_the_commands_also_refuse_a_site_started_from_older_code(monkeypatch, tmp_path):
    """One from before the lock file existed: only the second check sees it."""
    def in_use(_path):
        raise db_lock.DatabaseInUse("open elsewhere")

    monkeypatch.setattr(backup, "supported", lambda: True)
    monkeypatch.setattr(backup, "database_path", lambda: tmp_path / "hub.db")
    monkeypatch.setattr(db_lock, "refuse_if_open_elsewhere", in_use)
    with pytest.raises(db_lock.DatabaseInUse), key_commands._site_stopped():
        pytest.fail("went ahead")


def test_a_damaged_value_is_left_as_it_is_and_reported(full):
    db, items = full
    engine, number = db.get_bind(), items["domain_scans"].id
    with engine.begin() as connection:
        connection.execute(update(models.DomainScan.__table__).values(results="shd1.1.AAAA"))
    db.rollback()
    key_change.start_using(engine, data_key.make_waiting(2))
    result = key_change.finish(engine)
    assert result.changed == 4 and len(result.damaged) == 1
    assert f"domain_scans.results, record {number}" in result.damaged[0]
    assert db.connection().execute(select(models.DomainScan.__table__.c.results)).scalar() == "shd1.1.AAAA"


def test_a_plain_value_slipped_in_isnt_encrypted_as_if_it_were_real(full):
    """Otherwise changing the key would turn a planted two-step secret into a valid one."""
    db, _items = full
    with db.get_bind().begin() as connection:
        connection.execute(text("UPDATE users SET two_step_secret = 'PLANTED'"))
    db.rollback()
    key_change.start_using(db.get_bind(), data_key.make_waiting(2))
    result = key_change.finish(db.get_bind())
    assert result.changed == 4 and "isn't encrypted" in result.damaged[0]
    assert "PLANTED" not in str(result)


def test_a_new_key_needs_a_higher_version(full):
    db, _items = full
    db.rollback()
    for change in (key_change.start_using, key_change.go_on_without):
        with pytest.raises(data_key.DataKeyError, match="higher version"):
            change(db.get_bind(), data_key.new_key("mac", 1))
    assert rows(db) == {1: (False, False)}


def test_someone_saving_while_the_key_changes(full, key):  # noqa: F811
    """A value being saved with the old key at that moment must be moved too, not left behind."""
    db, items = full
    engine = db.get_bind()
    new = data_key.make_waiting(2)
    sealing.forget_keys()

    db.add(models.DomainScan(domain_id=items["domain_scans"].domain_id, kind="basic", results=[{"detail": "just now"}]))
    db.flush()  # encrypted with the old key, but not finished
    errors = []

    def change():
        try:
            key_change.start_using(engine, new)
            key_change.finish(engine)
        except Exception as error:
            errors.append(error)

    changing = threading.Thread(target=change)
    changing.start()
    time.sleep(0.5)
    assert changing.is_alive()  # waiting for it
    db.commit()
    changing.join(30)
    assert not changing.is_alive() and errors == []
    assert versions(db) == {2} and rows(db)[1] == (True, False)


# -----------------------------------------
# The key files
# -----------------------------------------

def test_replacing_the_key_file_never_loses_a_key(key):  # noqa: F811
    path = data_key.key_path()
    data_key.remember_checked(key)
    new = data_key.make_waiting(2)
    assert not data_key.was_checked(new)
    data_key.remember_checked(new)
    assert data_key.was_checked(key) and data_key.was_checked(new)  # the one in use still counts

    data_key.put_in_use(new)
    assert data_key.load() == new and data_key.was_checked(new)
    kept = path.with_name(f"{path.name}.{key.fingerprint}")
    assert data_key._read(kept) == key
    assert all(item.stat().st_mode & 0o077 == 0 for item in (path, kept))
    data_key.put_in_use(new)  # again: nothing to do
    assert data_key.load() == new

    path.write_text("SHKEY-half a key")
    other = data_key.new_key("mac", 3)
    data_key.put_in_use(other)
    assert data_key.load() == other
    assert [item.read_text() for item in path.parent.glob("*.unreadable-*")] == ["SHKEY-half a key"]


@pytest.mark.parametrize("stop_at", ["replace", "unlink"])
def test_stopping_while_replacing_the_file_never_loses_a_key(key, monkeypatch, stop_at):  # noqa: F811
    new = data_key.make_waiting(2)

    def stop(*_arguments, **_options):
        raise KeyboardInterrupt

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(data_key.os, "replace", stop) if stop_at == "replace" else patch.setattr(Path, "unlink", stop)
        with pytest.raises(KeyboardInterrupt):
            data_key.put_in_use(new)
    assert {key, new} <= set(data_key.available()[0])
    data_key.put_in_use(new)
    assert data_key.load() == new and data_key.waiting() is None
    assert set(data_key.available()[0]) == {key, new}


def test_two_computers_first_keys_can_both_be_here(full, key):  # noqa: F811
    """Both are version 1. The database says which one its values need."""
    db, items = full
    other = data_key.new_key("mac")
    data_key.key_path().write_text(other.text())
    data_key.keep(key)
    sealing.forget_keys()
    assert sealing.why_not_ready(db) is None
    assert_all_readable(db, items)


def test_a_shared_server_reads_older_keys_from_its_settings(monkeypatch):
    old, new = data_key.new_key("hosted"), data_key.new_key("hosted", 2)
    monkeypatch.setenv("SECURITY_HUB_HOSTED", "1")
    monkeypatch.setenv(data_key.KEY_VARIABLE, new.text())
    monkeypatch.setenv(data_key.OLD_KEYS_VARIABLE, f" {old.text()}\n{data_key.new_key('mac').text()} ")
    keys, problems = data_key.available()
    assert keys == [new, old]
    assert len(problems) == 1 and data_key.OLD_KEYS_VARIABLE in problems[0] and "SHKEY" not in problems[0]


def test_changing_a_shared_servers_key(full, key, monkeypatch, capsys):  # noqa: F811
    db, items = full
    engine = db.get_bind()
    db.rollback()
    for name, value in (("engine", engine), ("_back_up", lambda: None), ("_log", lambda *_: None), ("_site_stopped", key_commands.nullcontext)):
        monkeypatch.setattr(key_commands, name, value)
    monkeypatch.setenv(data_key.KEY_VARIABLE, key.text())
    sealing.forget_keys()
    assert key_commands.rotate() == 1  # says what to set first
    assert data_key.OLD_KEYS_VARIABLE in capsys.readouterr().out
    assert versions(db) == {1}
    db.rollback()

    new = data_key.new_key("mac", 2)
    monkeypatch.setenv(data_key.KEY_VARIABLE, new.text())
    assert key_commands.rotate() == 1  # the old one isn't set
    assert versions(db) == {1}
    db.rollback()

    monkeypatch.setenv(data_key.OLD_KEYS_VARIABLE, key.text())
    assert key_commands.rotate() == 0
    assert versions(db) == {2}
    assert_all_readable(db, items)
    shown = "".join(capsys.readouterr())
    assert "SHKEY" not in shown


# -----------------------------------------
# A lost key
# -----------------------------------------

def test_everything_encrypted_has_a_name_for_a_person():
    """A table without one stopped "key lost" with an error, just when someone needs it."""
    assert set(key_change.NAMES) == {table.name for table, _, _ in key_change._places()}


def test_the_lost_key_command_names_a_saved_bad_day(full, key, monkeypatch, capsys):  # noqa: F811
    db, items = full
    db.add(models.BadDay(user_id=items["users"].id, answers={"happened": ["SECRET-HAPPENED"]}))
    db.commit()
    before = everything_stored(db)
    monkeypatch.setattr(key_commands, "engine", db.get_bind())
    monkeypatch.setattr(key_commands, "_site_stopped", key_commands.nullcontext)
    monkeypatch.setattr(key_commands, "_other_version", lambda: None)
    monkeypatch.setattr("builtins.input", lambda question: "no")
    db.rollback()
    lose(key)

    assert key_commands.lost() == 1
    said = capsys.readouterr().out
    assert "1 saved “I think I got hacked” list\n" in said and "1 two-step sign-in\n" in said
    assert "Nothing was changed." in said and "SECRET" not in said
    assert everything_stored(db) == before


def test_going_on_without_a_lost_key_deletes_nothing_and_finding_it_brings_all_back(full, key):  # noqa: F811
    db, items = full
    engine = db.get_bind()
    user = items["users"]
    user.two_step_enabled_at = models.utc_now()
    recovery = two_step.new_recovery_codes(db, user)[0]
    db.commit()
    before = everything_stored(db).replace("\n", " ")
    lose(key)
    assert "key lost" in sealing.why_not_ready(db)
    db.rollback()

    new = data_key.make_waiting(2)
    data_key.put_in_use(new)
    key_change.go_on_without(engine, new)
    sealing.forget_keys()
    assert sealing.why_not_ready(db) is None
    assert rows(db) == {1: (False, True), 2: (False, False)}
    # Every old value is still there, exactly as it was.
    after = everything_stored(db)
    assert all(part in after for part in before.split() if "shd1." in part)

    db.expire_all()
    assert two_step.enabled(user)  # never just off
    assert "recovery code" in two_step.wrong_code(user)
    assert two_step.check_code(db, user, recovery) == "recovery"
    assert any(key.fingerprint in note and "key found" in note for note in sealing.start_notes(db))

    # New values work, next to the ones that can't be read.
    scan = models.DomainScan(domain_id=items["domain_scans"].domain_id, kind="basic", results=[{"detail": "new"}])
    db.add(scan)
    db.commit()
    db.expire_all()
    assert scan.results == [{"detail": "new"}]
    with pytest.raises(sealing.Unreadable):
        _ = items["domain_scans"].results
    db.rollback()

    # Changing the key meanwhile leaves them alone too.
    key_change.start_using(engine, data_key.make_waiting(3))
    result = key_change.finish(engine)
    assert (result.changed, result.needs_lost_key) == (1, 5)
    assert rows(db)[1] == (False, True)

    data_key.keep(key)
    result = key_change.bring_back(engine)
    assert result.changed == 5 and result.needs_lost_key == 0
    assert versions(db) == {3}
    assert rows(db) == {1: (True, False), 2: (True, False), 3: (False, False)}
    sealing.forget_keys()
    assert_all_readable(db, items)


# -----------------------------------------
# The whole recovery, rehearsed on a throwaway copy
# -----------------------------------------

BACKEND = Path(__file__).parents[1]
PASSWORD = "a long and unusual passphrase"
RUN = """
import sys
from app import data_key, key_commands, manage, swap, switch_on
data_key._skip_in_time_machine = lambda path: None
key_commands._clipboard_supported = lambda: False  # never the real clipboard
swap.SITE_PORT = 1  # not the real site's
switch_on.on_battery = lambda: False
sys.exit(manage.main(sys.argv[1:]))
"""


class Copy:
    """A real, separate copy of the app: its own database, key and port, used only through commands and the web."""

    def __init__(self, folder: Path):
        self.folder, self.key, self.site = folder, folder / "keys" / "data.key", None
        (folder / "web").mkdir()
        (folder / "web" / "index.html").write_text("<p>hello</p>")
        self.env = {name: value for name, value in os.environ.items() if not name.startswith("SECURITY_HUB")} | {
            "DATABASE_URL": f"sqlite:///{folder / 'hub.db'}", "BACKUP_DIR": str(folder / "backups"),
            data_key.FILE_VARIABLE: str(self.key), "FRONTEND_DIST": str(folder / "web"), "PASSWORD_BREACH_CHECK": "off",
        }
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            self.port = free.getsockname()[1]
        self.web = httpx.Client(base_url=f"http://127.0.0.1:{self.port}/api", headers={"X-Requested-With": "SecurityHub"}, timeout=20)

    def start(self):
        self.site = subprocess.Popen(
            [sys.executable, "-m", "app.serve", "--port", str(self.port), "--no-browser", "--no-auto-backup"],
            cwd=BACKEND, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        for _ in range(400):
            if self.site.poll() is not None:
                break
            try:
                self.web.get("/health")
                return self
            except httpx.TransportError:
                time.sleep(0.05)
        raise AssertionError(self.stop())

    def stop(self) -> str:
        if self.site is None:
            return ""
        self.site.terminate()
        shown = self.site.communicate(timeout=30)[0]
        self.site = None
        return shown

    def refuses_to_start(self) -> str:
        done = subprocess.run(
            [sys.executable, "-m", "app.serve", "--port", str(self.port), "--no-browser", "--no-auto-backup"],
            cwd=BACKEND, env=self.env, capture_output=True, text=True, timeout=60)
        assert done.returncode == 1, done.stdout
        return done.stderr

    def run(self, *command: str, answer: str | None = None, prompt: str = "") -> tuple[int, str]:
        """A manage command in a real terminal. `answer` is typed when `prompt` shows."""
        import pty

        process, terminal = pty.fork()
        if process == 0:
            os.chdir(BACKEND)
            os.execve(sys.executable, [sys.executable, "-c", RUN, *command], self.env)
        shown, ends = "", time.monotonic() + 60
        while time.monotonic() < ends:
            if not wait_for.select([terminal], [], [], 0.2)[0]:
                if answer is not None and prompt in shown:
                    os.write(terminal, f"{answer}\n".encode())
                    answer = None
                continue
            try:
                piece = os.read(terminal, 4096)
            except OSError:
                break
            if not piece:
                break
            shown += piece.decode()
        os.close(terminal)
        code = os.waitstatus_to_exitcode(os.waitpid(process, 0)[1])
        assert answer is None, shown
        assert "SHKEY-" not in shown, "a key was shown"
        return code, shown

    def sql(self, statement: str, *values) -> list:
        connection = sqlite3.connect(self.folder / "hub.db")
        try:
            with connection:
                return connection.execute(statement, values).fetchall()
        finally:
            connection.close()

    def post(self, path: str, body: dict | None = None, **options) -> httpx.Response:
        return self.web.post(path, json=body or {}, **options)

    def sign_in(self) -> dict:
        self.web.cookies.clear()
        return self.post("/auth/login", {"email": "olive@example.com", "password": PASSWORD}).json()


@pytest.fixture
def copy(tmp_path):
    made = Copy(tmp_path)
    yield made
    made.stop()
    made.web.close()


def set_up(copy: Copy) -> dict:
    """An encrypted copy with an account, two-step sign-in, a paired computer and a phone check."""
    copy.start()
    first = data_key.parse(copy.key.read_text())
    assert copy.sql("SELECT version, fingerprint FROM encryption_keys") == [(1, first.fingerprint)]  # from the start
    assert copy.post("/auth/setup", {"name": "Olive", "email": "olive@example.com", "password": PASSWORD}).status_code == 201
    code = copy.post("/devices/pairing-codes").json()["code"]
    token = copy.post("/devices/pair", {"code": code, "report": REPORT}).json()["token"]
    phone = copy.post("/mobile-devices", {"name": "Phone", "kind": "iphone"}).json()["id"]
    checks = copy.web.get("/mobile-devices/checks").json()["iphone"]
    assert copy.post(f"/mobile-devices/{phone}/checks", {"answers": {check["id"]: "done" for check in checks}}).status_code == 201
    secret = copy.post("/auth/two-step/start", {"password": PASSWORD}).json()["key"].replace(" ", "")
    answer = copy.post("/auth/two-step/enable", {"code": two_step.code_at(secret, two_step.current_step())})
    assert answer.status_code == 200, answer.text
    assert copy.sql("SELECT substr(two_step_secret, 1, 7) FROM users") == [("shd1.1.",)]
    return {"key": first, "token": token, "secret": secret, "recovery": answer.json()["codes"]}


@sqlite_only
def test_the_recovery_rehearsal(copy):
    made = set_up(copy)
    copy.stop()

    # The key goes missing: the site won't start, and says what to do.
    copy.key.rename(copy.folder / "found-later")
    said = copy.refuses_to_start()
    assert made["key"].fingerprint in said and "key found" in said and "key lost" in said

    # Anything but LOST changes nothing.
    before = copy.sql("SELECT * FROM users") + copy.sql("SELECT * FROM encryption_keys")
    code, said = copy.run("key", "lost", answer="yes", prompt="Type LOST")
    assert code == 1 and "Nothing was changed" in said
    assert copy.sql("SELECT * FROM users") + copy.sql("SELECT * FROM encryption_keys") == before and not copy.key.exists()

    code, said = copy.run("key", "lost", answer="LOST", prompt="Type LOST")
    assert code == 0, said
    assert "1 two-step sign-in" in said and "1 computer report" in said and "1 phone check\r\n" in said
    assert "Backup saved first" in said and "SAVE IT NOW" in said

    # It starts. An app code can't be checked, and it says so; a recovery code works.
    copy.start()
    assert copy.sign_in() == {"two_step_required": True}
    answer = copy.post("/auth/login/two-step", {"code": two_step.code_at(made["secret"], two_step.current_step())})
    assert answer.status_code == 400 and "recovery code" in answer.json()["detail"]
    assert copy.post("/auth/login/two-step", {"code": made["recovery"][0]}).status_code == 200
    device = copy.web.get("/devices").json()[0]
    assert device["latest_report"]["unreadable"] is True

    # The computer's checker carries on without being paired again.
    sent = copy.post("/devices/reports", REPORT, headers={"Authorization": f"Bearer {made['token']}"})
    assert sent.status_code == 201
    device = copy.web.get("/devices").json()[0]
    assert device["latest_report"]["unreadable"] is False and device["latest_report"]["checks"]

    # The old key can't be put back under a running site.
    code, said = copy.run("key", "found")
    assert code == 1 and "already running" in said

    # Without recovery codes, the command line helps.
    copy.stop()
    code, said = copy.run("disable-two-step", "olive@example.com")
    assert code == 0
    copy.start()
    assert copy.sign_in()["email"] == "olive@example.com"
    copy.stop()

    # The old key turns up: its values can be read again, and are moved to the new key.
    other = data_key.new_key("mac").text()
    code, said = copy.run("key", "found", answer=other, prompt="Paste")
    assert code == 1 and "doesn't use it" in said and "Still lost" in said
    code, said = copy.run("key", "found", answer=made["key"].text(), prompt="Paste")
    assert code == 0 and "can be read again" in said, said
    assert copy.sql("SELECT count(*) FROM device_reports WHERE checks LIKE '\"shd1.2.%'") == [(2,)]
    copy.start()
    copy.sign_in()
    assert copy.web.get("/mobile-devices").json()[0]["latest_check"]["unreadable"] is False
    assert "WARNING" not in copy.stop()


@sqlite_only
def test_the_key_put_back_is_all_a_stopped_site_needs(copy):
    made = set_up(copy)
    copy.stop()
    copy.key.unlink()
    code, said = copy.run("key", "found", answer=made["key"].text(), prompt="Paste")
    assert code == 0 and "Put back the data key" in said, said
    assert data_key.parse(copy.key.read_text()) == made["key"] and copy.key.stat().st_mode & 0o077 == 0
    copy.start()
    assert copy.sign_in() == {"two_step_required": True}
    assert copy.post("/auth/login/two-step", {"code": two_step.code_at(made["secret"], two_step.current_step() + 1)}).status_code == 200


@sqlite_only
def test_changing_the_key_with_the_commands_and_restoring_backups_around_it(copy):
    made = set_up(copy)
    code, said = copy.run("backup")
    old_backup = next((copy.folder / "backups").glob("*manual*"))

    # Making the new key changes nothing, even with the site running.
    code, said = copy.run("key", "rotate")
    assert code == 0 and "nothing has been changed" in said
    assert copy.sql("SELECT version FROM encryption_keys") == [(1,)]
    waiting = copy.key.with_name("data.key.new")
    new = data_key.parse(waiting.read_text())
    assert new.version == 2

    # Not used until its saved copy has been checked, nor while the site runs.
    code, said = copy.run("key", "rotate")
    assert code == 1 and "Save it before it's used" in said
    code, said = copy.run("key", "check", "--new", answer=made["key"].text(), prompt="Paste")
    assert code == 1 and "different key" in said
    code, said = copy.run("key", "check", "--new", answer=new.text(), prompt="Paste")
    assert code == 0 and "saved copy is right" in said
    code, said = copy.run("key", "rotate")
    assert code == 1 and "already running" in said
    assert copy.sql("SELECT version FROM encryption_keys") == [(1,)]

    copy.stop()
    code, said = copy.run("key", "rotate")
    assert code == 0 and "Encrypted again with the key in use: 4" in said, said
    assert data_key.parse(copy.key.read_text()) == new and not waiting.exists()
    assert copy.sql("SELECT substr(two_step_secret, 1, 7) FROM users") == [("shd1.2.",)]
    said = copy.start().stop()
    assert "BACK UP" not in said and "NOTE" not in said

    # A backup from before the change still works, because the old key was kept...
    code, said = copy.run("restore", str(old_backup), "--yes")
    assert code == 0, said
    copy.start()
    assert copy.sign_in() == {"two_step_required": True}
    assert copy.post("/auth/login/two-step", {"code": made["recovery"][1]}).status_code == 200
    assert "older data key" in copy.stop()
    # ...and its data can be moved to the new one, without making a third.
    code, said = copy.run("key", "rotate")
    assert code == 0 and new.fingerprint in said, said
    assert copy.sql("SELECT version FROM encryption_keys ORDER BY 1") == [(1,), (2,)]

    # Without the old key, that backup is refused and nothing changes.
    kept = copy.key.with_name(f"data.key.{made['key'].fingerprint}")
    kept.unlink()
    before = copy.sql("SELECT * FROM users")
    code, said = copy.run("restore", str(old_backup), "--yes")
    assert code == 1 and made["key"].fingerprint in said and "Nothing was changed" in said
    assert copy.sql("SELECT * FROM users") == before

    # Putting the saved copy back is enough.
    code, said = copy.run("key", "found", answer=made["key"].text(), prompt="Paste")
    assert code == 0 and "Saved the data key" in said, said
    code, said = copy.run("restore", str(old_backup), "--yes")
    assert code == 0, said


def downgrade(copy: Copy) -> None:
    """As the code from before encryption left it."""
    from app import backup, switch_on

    patch = pytest.MonkeyPatch()
    patch.setenv(data_key.FILE_VARIABLE, str(copy.key))
    backup.downgrade_file(copy.folder / "hub.db", switch_on.BEFORE)
    patch.undo()


@sqlite_only
def test_a_backup_from_before_encryption_is_encrypted_as_its_restored(copy):
    made = set_up(copy)
    copy.stop()
    downgrade(copy)
    assert copy.sql("SELECT two_step_secret FROM users") == [(made["secret"],)]
    copy.run("backup")
    plain = next((copy.folder / "backups").glob("*manual*"))

    # On the database it came from, this would be what switches encryption on, so the key must be saved first.
    before = (copy.folder / "hub.db").read_bytes()
    code, said = copy.run("restore", str(plain), "--yes")
    assert code == 1 and "hasn't been checked" in said and "Nothing was changed" in said, said
    assert (copy.folder / "hub.db").read_bytes() == before
    assert copy.run("key", "check", answer=made["key"].text(), prompt="Paste")[0] == 0

    code, said = copy.run("restore", str(plain), "--yes")
    assert code == 0, said
    assert "Your restored data will be encrypted. The backup file itself won't be." in said
    assert copy.sql("SELECT substr(two_step_secret, 1, 7) FROM users") == [("shd1.1.",)]
    assert made["secret"].encode() not in (copy.folder / "hub.db").read_bytes()
    assert made["secret"].encode() in plain.read_bytes()
    copy.start()
    assert copy.sign_in() == {"two_step_required": True}
    assert copy.post("/auth/login/two-step", {"code": made["recovery"][0]}).status_code == 200
    assert copy.web.get("/devices").json()[0]["latest_report"]["checks"]
    listed = copy.web.get("/backups").json()
    assert listed["encryption_fingerprint"] == made["key"].fingerprint
    assert {item["kind"]: item["before_encryption"] for item in listed["backups"]} == {"manual": True, "pre-restore": True}


@sqlite_only
def test_the_key_can_be_put_back_or_replaced_before_encryption(copy):
    """While the update that encrypts is waiting. The database is never touched."""
    first = set_up(copy)["key"]
    copy.stop()
    downgrade(copy)
    before = (copy.folder / "hub.db").read_bytes()

    code, said = copy.run("key", "rotate")
    assert code == 1 and "apply-migrations" in said
    code, said = copy.run("key", "lost")
    assert code == 1 and "The data key is here" in said and "Nothing was changed" in said

    copy.key.unlink()
    code, said = copy.run("key", "found", answer=first.text(), prompt="Paste")
    assert code == 0 and f"Put back the data key with fingerprint {first.fingerprint}" in said and "apply-migrations" in said
    assert data_key.parse(copy.key.read_text()) == first and copy.key.stat().st_mode & 0o077 == 0
    assert copy.key.with_name("data.key.checked").exists()  # pasting it back showed that the saved copy is right

    # A different one never replaces it.
    other = data_key.new_key("mac")
    code, said = copy.run("key", "found", answer=other.text(), prompt="Paste")
    assert code == 0 and "next to the one in use" in said
    assert data_key.parse(copy.key.read_text()) == first

    copy.key.unlink()
    code, said = copy.run("key", "lost")
    assert code == 0 and "Made a new data key" in said and "key check" in said
    assert data_key.parse(copy.key.read_text()) not in (first, other)
    assert (copy.folder / "hub.db").read_bytes() == before


@sqlite_only
@pytest.mark.parametrize("command", ["lost", "found"])
def test_an_encrypted_database_from_newer_code_is_left_alone(copy, command):
    first = set_up(copy)["key"]
    copy.stop()
    copy.sql("UPDATE alembic_version SET version_num = 'ffffffffffff'")
    copy.key.unlink()
    before = (copy.folder / "hub.db").read_bytes()
    if command == "lost":
        code, said = copy.run("key", "lost")
        assert code == 1 and "newer version of Security Hub" in said
        assert not copy.key.exists()
    else:
        code, said = copy.run("key", "found", answer=first.text(), prompt="Paste")
        assert code == 0 and "Put back" in said and "newer version of Security Hub" in said
        assert data_key.parse(copy.key.read_text()) == first
    assert (copy.folder / "hub.db").read_bytes() == before
