"""Switching encryption on, and undoing it: the migration, and the checks around it (app/switch_on.py)."""

import json
import logging
import os
import signal
import sqlite3
import stat
import subprocess
import sys

import pytest
from alembic import command
from sqlalchemy import create_engine, insert, inspect, select, text
from sqlalchemy.orm import Session

from app import backup, data_key, database, db_lock, manage, migration_tools, models, reminders, sealing, swap, switch_on, tenancy
from app import web  # noqa: F401  (imported before any test swaps the database it would keep)
from tests import databases
from tests.conftest import BACKEND_DIR, alembic_config
from tests.databases import answer, sqlite_only
from tests.test_sealing import CHECKS, HIDDEN, READ, SECRET, add_plain, key, use  # noqa: F401
from tests.test_swap import ANSWER

BEFORE, REVISION = switch_on.BEFORE, switch_on.REVISION
T = models.Base.metadata.tables


def migrate(engine, revision, down=False):
    with engine.begin() as connection:
        config = alembic_config()
        config.attributes["connection"] = connection
        (command.downgrade if down else command.upgrade)(config, revision)


def contents(engine) -> dict:
    with engine.connect() as connection:
        there = set(inspect(connection).get_table_names())  # not the ones that later migrations add
        return {name: [tuple(map(str, row)) for row in connection.execute(text(f'SELECT * FROM "{name}" ORDER BY id'))]
                for name in T if name in there}


def all_text(engine) -> str:
    return str(contents(engine))


# -----------------------------------------
# The migration (SQLite and PostgreSQL)
# -----------------------------------------

@pytest.fixture
def plain(key):  # noqa: F811
    """A database from just before, with one of every value."""
    engine = databases.blank_database()
    migrate(engine, BEFORE)
    add_plain(engine)
    yield engine
    engine.dispose()


def test_it_encrypts_every_value_and_nothing_else_and_can_be_undone(plain, key, caplog):  # noqa: F811
    before = contents(plain)
    assert all(hidden in str(before) for hidden in HIDDEN)
    with caplog.at_level(logging.DEBUG):
        migrate(plain, REVISION)
    after = contents(plain)
    assert not [hidden for hidden in HIDDEN if hidden in str(after)]
    untouched = set(before) - set(READ) - {"encryption_keys"}
    assert {name: after[name] for name in untouched} == {name: before[name] for name in untouched}

    with plain.connect() as connection:
        named = connection.execute(select(T["encryption_keys"])).one()
        assert (named.version, named.label, named.fingerprint) == (key.version, key.label, key.fingerprint)
        entry = connection.execute(select(T["audit_events"]).where(T["audit_events"].c.action == "admin.encryption_on")).one()
    assert entry.summary == (
        f"Switched on encryption with data key {key.fingerprint}: 5 values (1 two-step sign-in, 1 computer report, "
        "1 phone check, 1 domain check result, 1 phone check in the audit log)")
    assert entry.changes is None and entry.workspace_id == 1
    for shown in (caplog.text, str(after)):
        assert key.text() not in shown and key.text().split("-")[3] not in shown

    migrate(plain, "head")
    with Session(plain) as db:  # and the app reads them
        tenancy.use_workspace(db, 1)
        for model, (field, value) in zip(
            (models.User, models.DeviceReport, models.MobileCheck, models.DomainScan), READ.values()
        ):
            assert getattr(db.scalar(select(model)), field) == value
        assert db.get(models.AuditEvent, 1).changes == READ["audit_events"][1]

    migrate(plain, BEFORE, down=True)
    undone = contents(plain)
    added = undone["audit_events"][1:]
    undone["audit_events"] = undone["audit_events"][:1]
    assert undone == before
    assert ["admin.encryption_on" in added[0], "admin.encryption_off" in added[1], len(added)] == [True, True, 2]


def test_each_workspace_gets_its_own_counts(plain):
    with plain.begin() as connection:
        connection.execute(insert(T["workspaces"]).values(id=2, created_at=models.utc_now()))
        connection.execute(insert(T["workspaces"]).values(id=3, created_at=models.utc_now()))
        for number in (8, 9):
            connection.execute(text(
                "INSERT INTO users (id, workspace_id, email, name, password_hash, role, is_active, must_change_password, "
                "created_at, two_step_secret) VALUES (:id, 2, :email, 'N', 'x', 'member', true, false, '2026-12-01', :secret)"),
                dict(id=number, email=f"{number}@example.com", secret=SECRET))
    migrate(plain, REVISION)
    with plain.connect() as connection:
        found = dict(connection.execute(
            select(T["audit_events"].c.workspace_id, T["audit_events"].c.summary)
            .where(T["audit_events"].c.action == "admin.encryption_on")).all())
    assert found.keys() == {1, 2, 3}
    assert found[2].endswith(": 2 values (2 two-step sign-ins)") and found[3].endswith(": 0 values")


@pytest.mark.parametrize("problem, says", [
    ("no key", "no data key"), ("a key is named already", "already names a data key"),
    ("a value looks encrypted", "already looks encrypted"), ("it reads back differently", "didn't read back the same"),
])
def test_anything_unexpected_stops_it_and_changes_nothing(plain, key, monkeypatch, problem, says):  # noqa: F811
    if problem == "no key":
        data_key.key_path().unlink()
    elif problem == "a key is named already":
        use(plain, key)
    elif problem == "a value looks encrypted":
        with plain.begin() as connection:
            connection.execute(T["users"].update().values(two_step_secret="shd1.1.AAAA"))
    else:  # the last kind of value, after the others were changed
        real = sealing.unseal
        monkeypatch.setattr(sealing, "unseal", lambda stored, keys, table, *rest: (
            "something else" if table == "audit_events" else real(stored, keys, table, *rest)))
    before = contents(plain)
    with pytest.raises(RuntimeError, match=says) as error:
        migrate(plain, REVISION)
    assert contents(plain) == before
    assert not [hidden for hidden in HIDDEN if hidden in str(error.value)]


@pytest.mark.parametrize("problem", ["the key is gone", "damaged", "not encrypted"])
def test_undoing_refuses_if_anything_cant_be_read(plain, monkeypatch, tmp_path, problem):
    migrate(plain, REVISION)
    if problem == "the key is gone":
        monkeypatch.setenv(data_key.FILE_VARIABLE, str(tmp_path / "none"))
    else:
        with plain.begin() as connection:
            connection.execute(T["domain_scans"].update().values(
                results="shd1.1.AAAA" if problem == "damaged" else [{"detail": "planted"}]))
    before = contents(plain)
    with pytest.raises(Exception, match="needs version 1|the key is wrong|isn't encrypted, and should be"):
        migrate(plain, "-1", down=True)
    assert contents(plain) == before


def test_dismissed_reminders_stay_dismissed_and_dont_name_the_checks(plain, key):  # noqa: F811
    """Their stored names held a hash of which checks failed, which could be guessed."""
    import hashlib

    which = hashlib.sha256(b"firewall").hexdigest()[:16]
    other = f"device:1:failing:{'0' * 16}"  # from a report that's gone
    names = [f"device:1:failing:{which}", other, "task:4:due:2026-12-30"]
    with plain.begin() as connection:
        connection.execute(T["reminder_states"].insert(), [
            dict(workspace_id=1, user_id=1, key=name, dismissed=True) for name in names])
    migrate(plain, "head")

    def stored():
        with plain.connect() as connection:
            return connection.execute(select(T["reminder_states"].c.key).order_by(T["reminder_states"].c.id)).scalars().all()

    assert which not in str(stored()) and stored()[2] == names[2] and stored()[1] != other
    with Session(plain) as db:
        tenancy.use_workspace(db, 1)
        user = db.scalar(select(models.User))
        [item] = reminders._failing_devices(db, user)
        assert item["key"] == stored()[0]  # so it's still hidden
        assert which not in item["key"]
        assert not [found for found in reminders.visible(db, user, models.utc_now().date())[0] if found["kind"] == "device_failing"]

    # Another key gives another name.
    assert sealing.hide_reminder(data_key.new_key("mac"), names[0]) != sealing.hide_reminder(key, names[0])

    migrate(plain, BEFORE, down=True)
    assert [stored()[0], stored()[2]] == [names[0], names[2]]


def test_a_new_database_is_encrypted_from_the_start(key):  # noqa: F811
    engine = databases.blank_database()
    migrate(engine, "head")
    with Session(engine) as db:
        assert sealing.in_use(db).fingerprint == key.fingerprint and sealing.why_not_ready(db) is None
        assert db.connection().execute(text("SELECT COUNT(*) FROM audit_events")).scalar() == 0
    engine.dispose()


# -----------------------------------------
# apply-migrations (SQLite from here on)
# -----------------------------------------

def reminder(path, name="device:1:failing:" + "ab12" * 4):
    with sqlite3.connect(path) as connection:
        connection.execute(
            "INSERT INTO reminder_states (workspace_id, user_id, key, dismissed, updated_at) VALUES (1, 1, ?, 1, '2026-12-01')"
            if "updated_at" in [row[1] for row in connection.execute("PRAGMA table_info(reminder_states)")]
            else "INSERT INTO reminder_states (workspace_id, user_id, key, dismissed) VALUES (1, 1, ?, 1)", (name,))
    connection.close()


@pytest.fixture
def real(tmp_path, monkeypatch, key):  # noqa: F811
    """A database at home from just before, with its key's saved copy checked."""
    path = tmp_path / "data" / "security_hub.db"
    path.parent.mkdir()
    engine = create_engine(f"sqlite:///{path}")
    monkeypatch.setattr(database, "DEFAULT_DATABASE_URL", f"sqlite:///{path}")
    monkeypatch.setattr(backup, "engine", engine)
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "backups"))
    monkeypatch.setattr("builtins.input", answer)
    backup.upgrade_file(tmp_path / "copy", BEFORE)
    os.replace(tmp_path / "copy", path)
    add_plain(engine)
    reminder(path)
    engine.dispose()
    data_key.remember_checked(key)
    yield path
    engine.dispose()


def beside(path) -> bytes:
    """Every byte in the database's folder."""
    return b"\0".join(item.read_bytes() for item in sorted(path.parent.iterdir()))


def apply(ask=answer):
    said = []
    return migration_tools.apply_migrations(ask=ask, say=said.append), "\n".join(said)


@sqlite_only
def test_applying_it(real, key, caplog):  # noqa: F811
    before = switch_on.read(real, encrypted=False)
    assert all(hidden.encode() in beside(real) for hidden in HIDDEN)
    with caplog.at_level(logging.DEBUG):
        code, said = apply()
    assert code == 0, said
    assert "Checked before it was swapped in: 5 values encrypted, 5 read back, 0 found in plain text." in said
    assert "  1 two-step sign-in\n" in said and f"Encryption is on. Key fingerprint: {key.fingerprint}." in said
    assert "encryption_keys          0 -> 1   changed" in said and "audit_events             1 -> 2   changed" in said

    # Nothing in the file, or in anything beside it. A backup from before still has them.
    assert not [hidden for hidden in HIDDEN if hidden.encode() in beside(real)]
    assert ("ab12" * 4).encode() not in beside(real)
    saved = backup.latest("pre-upgrade")
    assert all(hidden.encode() in saved.path.read_bytes() for hidden in HIDDEN)
    assert backup.before_encryption(saved.path) and not backup.before_encryption(real)
    # A backup from now on doesn't.
    made = backup.create_backup("manual").path.read_bytes()
    assert not [hidden for hidden in HIDDEN if hidden.encode() in made]

    assert switch_on.read(real, encrypted=True).values == before.values
    assert stat.S_IMODE(real.stat().st_mode) == 0o600 and real.stat().st_uid == os.getuid()
    for shown in (said, caplog.text, beside(real).decode(errors="replace"), made.decode(errors="replace")):
        assert key.text().split("-")[3] not in shown
        assert not [hidden for hidden in HIDDEN if hidden in shown]
    assert apply()[0] == 0  # nothing more to do


@sqlite_only
@pytest.mark.parametrize("problem, says", [
    ("missing", "key found"), ("damaged", "can't be used"), ("unchecked", "hasn't been checked"),
    ("another was checked", "hasn't been checked"), ("--yes", "can't be run with --yes"),
    ("doesn't work", "Encryption doesn't work"), ("battery", "running on its battery"),
])
def test_what_it_needs_first(real, key, monkeypatch, capsys, problem, says):  # noqa: F811
    """All of it before even the backup is made."""
    path = data_key.key_path()
    if problem == "missing":
        path.unlink()
    elif problem == "damaged":
        path.write_text(key.text()[:-1] + "x")
    elif problem == "unchecked":
        data_key._record_path().unlink()
    elif problem == "another was checked":
        path.write_text(data_key.new_key("mac").text())
    elif problem == "doesn't work":
        monkeypatch.setattr(data_key, "works", lambda key: False)
    elif problem == "battery":
        monkeypatch.setattr(switch_on, "on_battery", lambda: True)
        monkeypatch.setattr("builtins.input", lambda question: "y" if "Go on anyway?" in question else pytest.fail(question))
    before = real.read_bytes()
    assert manage.main(["apply-migrations", *(["--yes"] if problem == "--yes" else [])]) == 1
    said = capsys.readouterr().out
    assert says in said and "Nothing was changed" in said and key.text().split("-")[3] not in said
    assert real.read_bytes() == before and backup.list_backups() == []


@sqlite_only
def test_on_battery_yes_goes_on(real, monkeypatch):
    monkeypatch.setattr(switch_on, "on_battery", lambda: True)
    asked = []

    def ask(question):
        asked.append(question)
        return "yes" if "Go on anyway?" in question else answer(question)

    assert apply(ask)[0] == 0 and len(asked) == 2


@pytest.mark.parametrize("shown, expected", [
    ("Now drawing from 'Battery Power'\n -InternalBattery-0 80%; discharging", True),
    ("Now drawing from 'AC Power'\n -InternalBattery-0 80%; charging", False), (None, False),
])
def test_reading_the_battery(monkeypatch, shown, expected):
    from importlib.util import find_spec, module_from_spec

    def run(*_args, **_options):
        if shown is None:
            raise OSError
        return subprocess.CompletedProcess([], 0, shown)

    monkeypatch.setattr(sys, "platform", "darwin")
    # The real function, not conftest's. In a copy of the module: loading the module itself again would
    # give it a new NotProven, which the tests that run after this one wouldn't recognise.
    spec = find_spec("app.switch_on")
    fresh = module_from_spec(spec)
    spec.loader.exec_module(fresh)
    monkeypatch.setattr(fresh.subprocess, "run", run)
    assert fresh.on_battery() is expected


@sqlite_only
@pytest.mark.parametrize("typed", ["", "yes", "0000", "whole"])
def test_the_last_4_characters_must_be_right(real, key, typed):  # noqa: F811
    before = real.read_bytes()
    if typed == key.fingerprint[-4:]:
        typed = "1111"  # the key is random, so once in 65,536 times "0000" is the right answer
    code, said = apply(lambda _question: key.fingerprint if typed == "whole" else typed)
    assert code == 1 and "doesn't match" in said and "Nothing was changed" in said
    assert key.fingerprint[-4:] not in said  # it doesn't give the answer away
    assert real.read_bytes() == before
    assert apply(lambda _question: f" {key.fingerprint[-4:].lower()} ")[0] == 0


# -----------------------------------------
# What's checked before the swap
# -----------------------------------------

def spoil(monkeypatch, sql):
    """Change the copy right after it was encrypted."""
    original = backup.upgrade_file

    def work(copy, revision="head"):
        original(copy, revision)
        if revision == REVISION:
            with sqlite3.connect(copy) as connection:
                connection.executescript(sql)
            connection.close()

    monkeypatch.setattr(backup, "upgrade_file", work)


@sqlite_only
@pytest.mark.parametrize("sql, says", [
    ("UPDATE device_reports SET checks = '[]'", "device_reports.checks, record 1 is not encrypted"),
    (f"UPDATE users SET two_step_secret = '{SECRET}'", "users.two_step_secret, record 1 is not encrypted"),
    ("UPDATE users SET two_step_secret = NULL", "1 values didn't read back the same"),
    ("UPDATE mobile_checks SET answers = (SELECT checks FROM device_reports)", "mobile_checks.answers, record 1"),
    ("UPDATE users SET name = 'Changed'", "something else changed in users"),
    ("DELETE FROM domains", "something else changed in domains"),
    ("UPDATE audit_events SET summary = 'x' WHERE id = 1", "something else changed in audit_events"),
    ("DELETE FROM audit_events WHERE id > 1", "one new entry"),
    ("INSERT INTO audit_events (occurred_at, action, summary) VALUES ('2026-12-30', 'x', 'x')", "one new entry"),
    ("UPDATE reminder_states SET key = 'device:1:failing:0123456789abcdef'", "something else changed in reminder_states"),
    ("CREATE TABLE extra (id INTEGER)", "the tables aren't the same"),
    (f"CREATE INDEX leak ON workspaces (id || '{SECRET}')", "can still be read in the file"),
])
def test_a_copy_that_isnt_right_is_never_swapped_in(real, monkeypatch, sql, says):
    before = real.read_bytes()
    spoil(monkeypatch, sql)
    code, said = apply()
    assert code == 1 and says in said and "Your database wasn't changed" in said, said
    assert not [hidden for hidden in HIDDEN if hidden in said]
    assert real.read_bytes() == before
    assert sorted(item.name for item in real.parent.iterdir()) == [real.name, real.name + ".lock"]


@sqlite_only
def test_values_left_in_unused_space_are_found(real, monkeypatch):
    """What the rebuild is for. Without it, the search must notice."""
    leave_in_unused_space(real)
    before = real.read_bytes()
    with monkeypatch.context() as patch:
        patch.setattr(swap, "_rebuild", lambda copy: None)
        code, said = apply()
    assert code == 1 and "can still be read in the file" in said and real.read_bytes() == before
    assert apply()[0] == 0
    assert SECRET.encode() not in beside(real)


@sqlite_only
def test_the_search_must_work_before_its_trusted(real, monkeypatch):
    before = real.read_bytes()
    monkeypatch.setattr(switch_on, "search", lambda samples, data: set())
    code, said = apply()
    assert code == 1 and "can't be trusted: it missed 6 values" in said and real.read_bytes() == before


@sqlite_only
@pytest.mark.parametrize("ending", ["", "-wal", "-journal", "-shm"])
def test_the_search_looks_in_every_file(tmp_path, ending):
    path = tmp_path / "a.db"
    path.write_bytes(b"x" * 5000)
    path.with_name(path.name + ending).write_bytes(b"y" * 5000 + SECRET.encode() + b"z" * 10)
    found = switch_on.Contents({("users", "two_step_secret", 1): json.dumps(SECRET), ("a", "b", 2): '"not there at all"'})
    samples = switch_on._samples(found)
    assert switch_on.search(samples, switch_on._file_bytes(path)) == {("users", "two_step_secret", 1)}


def test_the_search_finds_any_part_of_a_long_value():
    value = json.dumps(CHECKS * 40)
    samples = {"it": switch_on._samples(switch_on.Contents({("device_reports", "checks", 1): value}))[("device_reports", "checks", 1)]}
    raw = value.encode()
    for start in range(0, len(raw) - 60, 97):
        assert switch_on.search(samples, b"\0" * 7 + raw[start:start + 60] + b"\0")
    assert not switch_on.search(samples, b"nothing of it here" * 100)


STOPPED = """
import os, signal, sys
from app import migration_tools, sealing, swap
swap.SITE_PORT = int(sys.argv[1])
original, done = sealing.seal, []
def seal(*args):
    if len(done) == 3:
        os.kill(os.getpid(), signal.SIGKILL)
    done.append(1)
    return original(*args)
sealing.seal = seal
migration_tools.apply_migrations(ask=answer)
"""


@sqlite_only
def test_killed_halfway_through_encrypting(real):
    before = real.read_bytes()
    killed = subprocess.run(
        [sys.executable, "-c", ANSWER + STOPPED, str(swap.SITE_PORT)], cwd=BACKEND_DIR, capture_output=True, text=True, timeout=60,
        env={**os.environ, "DATABASE_URL": f"sqlite:///{real}"})
    assert killed.returncode == -signal.SIGKILL, killed.stdout + killed.stderr
    assert real.read_bytes() == before
    code, said = apply()
    assert code == 0 and "Removed an unfinished copy" in said
    assert not [hidden for hidden in HIDDEN if hidden.encode() in beside(real)]


@sqlite_only
def test_a_failure_never_shows_a_value(real, monkeypatch):
    """A database error would normally list what it was saving."""
    with sqlite3.connect(real) as connection:
        connection.execute("CREATE TRIGGER no BEFORE UPDATE ON users BEGIN SELECT RAISE(ABORT, 'not allowed'); END")
    connection.close()
    code, said = apply()
    assert code == 1 and "not allowed" in said
    assert "shd1." not in said and SECRET not in said


@sqlite_only
def test_trying_it_on_a_copy_first(real, monkeypatch, capsys):
    """As if it were still the newest."""
    step = migration_tools._step
    monkeypatch.setattr(backup, "head_revision", lambda: REVISION)
    monkeypatch.setattr(migration_tools, "_step", lambda url, place, direction, to: step(
        url, place, direction, REVISION if to == "head" else to))
    before = real.read_bytes()
    assert manage.main(["test-migration"]) == 0
    said = capsys.readouterr().out
    assert "PASS" in said and "The audit log keeps" in said
    assert real.read_bytes() == before


# -----------------------------------------
# Undoing it
# -----------------------------------------

def undo(typed="UNDO"):
    said = []
    return switch_on.undo(lambda question: typed, said.append), "\n".join(said)


@sqlite_only
def test_undoing_it(real):
    before = switch_on.read(real, encrypted=False)
    assert apply()[0] == 0
    # The two to protect, given earlier times: names only count seconds, and this test is quick.
    made = backup.latest("pre-upgrade").path
    upgrade, newest_before = made.with_name("security-hub-pre-upgrade-20260102-000000.db"), made.with_name("security-hub-manual-20260101-000000.db")
    newest_before.write_bytes(made.read_bytes())
    made.rename(upgrade)
    way_back = backup.way_back()
    assert way_back == {upgrade.name, newest_before.name}
    with sqlite3.connect(real) as connection:  # something saved since is kept
        connection.execute("UPDATE users SET name = 'Since then'")
    connection.close()

    code, said = undo()
    assert code == 0 and "5 values are stored readable again" in said and f"git switch --detach {switch_on.CODE_BEFORE}" in said
    assert backup.read_revision(real) == BEFORE and stat.S_IMODE(real.stat().st_mode) == 0o600
    after = switch_on.read(real, encrypted=False)
    assert after.values == before.values
    assert after.rest["users"][0]["name"] == "Since then"
    actions = [row["action"] for row in after.rest["audit_events"]]
    assert actions == [sealing.AUDIT_ACTION, "admin.encryption_on", "admin.encryption_off"]
    assert {name for name in after.rest if after.rest[name] != before.rest[name]} == {"users", "audit_events", "reminder_states"}
    # Its own backup doesn't take over from the one made before encryption.
    assert backup.way_back() == way_back and backup.latest().kind == "pre-restore"

    assert apply()[0] == 0  # and it can be switched on again
    assert not [hidden for hidden in HIDDEN if hidden.encode() in beside(real)]


@sqlite_only
@pytest.mark.parametrize("problem, says", [
    ("no", "Nothing was changed"), ("the key is gone", "put it back first"), ("a damaged value", "nothing was changed"),
    ("a readable value", "is not encrypted"), ("a failed step", "Your database wasn't changed"),
])
def test_undoing_changes_nothing_if(real, monkeypatch, problem, says):
    assert apply()[0] == 0
    if problem == "the key is gone":
        data_key.key_path().unlink()
    elif problem in ("a damaged value", "a readable value"):
        with sqlite3.connect(real) as connection:
            connection.execute("UPDATE domain_scans SET results = ?", ('"shd1.1.AAAA"' if "damaged" in problem else "[]",))
        connection.close()
    elif problem == "a failed step":
        monkeypatch.setattr(swap, "_put_in_place", lambda copy, real: (_ for _ in ()).throw(OSError("no")))
    before, saved = real.read_bytes(), len(backup.list_backups())
    code, said = undo("no" if problem == "no" else "UNDO")
    assert code == 1 and says in said, said
    assert real.read_bytes() == before
    assert len(backup.list_backups()) == saved + (problem == "a failed step")


@sqlite_only
@pytest.mark.parametrize("when, sql, says", [
    (BEFORE, "UPDATE users SET two_step_secret = 'OTHER'", "didn't read back the same"),
    (REVISION, "UPDATE users SET name = 'Changed'", "added after encryption changed something else"),
    (REVISION, "DELETE FROM mobile_devices", "added after encryption changed something else"),
])
def test_undoing_checks_its_copy(real, monkeypatch, when, sql, says):
    """After each of its two steps."""
    assert apply()[0] == 0
    before = real.read_bytes()
    original = backup.downgrade_file

    def spoiled(copy, revision):
        original(copy, revision)
        if revision == when:
            with sqlite3.connect(copy) as connection:
                connection.execute(sql)
            connection.close()

    monkeypatch.setattr(backup, "downgrade_file", spoiled)
    code, said = undo()
    assert code == 1 and says in said and real.read_bytes() == before


def test_what_came_after_encryption_is_all_listed(key):  # noqa: F811
    """undo-encryption takes away what later migrations added, and checks the rest. A new one must be added to its lists."""
    engine = databases.blank_database()

    def structure():
        with engine.connect() as connection:
            look = inspect(connection)
            return {name: {column["name"] for column in look.get_columns(name)} for name in look.get_table_names()}

    migrate(engine, REVISION)
    then = structure()
    migrate(engine, "head")
    now = structure()
    assert now.keys() - then.keys() == switch_on.TABLES_SINCE and not then.keys() - now.keys()
    assert {name: now[name] - then[name] for name in then if now[name] != then[name]} == switch_on.COLUMNS_SINCE
    assert all(then[name] <= now[name] for name in then)
    engine.dispose()


@sqlite_only
def test_undoing_takes_away_confirmed_addresses_and_codes_and_says_so(real):
    assert apply()[0] == 0
    with sqlite3.connect(real) as connection:
        connection.execute("UPDATE users SET email_confirmed_at = '2026-12-31', email_confirmed_locally = 1")
        connection.execute("INSERT INTO email_codes (purpose, user_id, created_at, expires_at, tries_left) "
                           "VALUES ('confirm', 1, '2026-12-31', '2026-12-31', 5)")
    connection.close()
    code, said = undo()
    assert code == 0 and "people would confirm again" in said and backup.read_revision(real) == BEFORE


@sqlite_only
def test_undoing_takes_away_the_country_and_says_so(real):
    assert apply()[0] == 0
    with sqlite3.connect(real) as connection:
        connection.execute("DELETE FROM workspace_settings")
        connection.execute("INSERT INTO workspace_settings (workspace_id, profile, country, count_pages, updated_at) "
                           "SELECT id, 'personal', 'CA', 1, '2027-01-02' FROM workspaces")
    connection.close()
    code, said = undo()
    assert code == 0 and "doesn't know your country" in said, said
    with sqlite3.connect(real) as connection:
        assert "country" not in {row[1] for row in connection.execute("PRAGMA table_info(workspace_settings)")}
    connection.close()


@sqlite_only
def test_undoing_takes_away_the_network_page_and_says_so(real, key):  # noqa: F811
    """What it found is encrypted too, so those values must go without counting as lost ones."""
    assert apply()[0] == 0
    code, said = undo("no")
    assert code == 1 and "Network page" not in said and "This stores 5 values" in said
    with sqlite3.connect(real) as connection:
        for table, place, value in (
            ("network_people", "name", "Kids"), ("network_devices", "seen", {"names": ["Kitchen TV"]}),
            ("network_door_checks", "results", {"open": [23]}),
        ):
            sealed = json.dumps(sealing.seal(value, key, table, place, 1))
            if table == "network_people":
                connection.execute("INSERT INTO network_people (id, name, workspace_id) VALUES (1, ?, 1)", (sealed,))
            elif table == "network_door_checks":
                connection.execute(
                    "INSERT INTO network_door_checks (id, device_id, asked_at, state, results, workspace_id) "
                    "VALUES (1, 1, '2026-12-31', 'done', ?, 1)", (sealed,))
            else:
                connection.execute(
                    "INSERT INTO network_devices (id, seen, is_router, starting, first_seen_at, last_seen_at, workspace_id) "
                    "VALUES (1, ?, 0, 0, '2026-12-31', '2026-12-31', 1)", (sealed,))
    connection.close()
    assert len(switch_on.read(real, encrypted=True).values) == 8
    code, said = undo()
    assert code == 0, said
    assert "The devices it found and your answers there are lost" in said
    assert "This stores 5 values" in said and "5 values are stored readable again" in said
    assert backup.read_revision(real) == BEFORE and b"Kitchen TV" not in real.read_bytes()


@sqlite_only
def test_undoing_works_from_the_encryption_version_itself(real):
    """Someone who updated the code, and not yet the database."""
    assert apply()[0] == 0
    copy = real.with_name("copy.db")
    copy.write_bytes(real.read_bytes())
    backup.downgrade_file(copy, REVISION)  # it refuses the real one
    copy.replace(real)
    code, said = undo()
    assert code == 0 and "confirm again" not in said and backup.read_revision(real) == BEFORE


@sqlite_only
def test_undoing_needs_the_site_stopped_and_this_version(real, capsys):
    assert manage.main(["undo-encryption"]) == 1  # not switched on yet
    assert "apply-migrations" in capsys.readouterr().err
    code, said = undo()
    assert code == 1 and "only undoes a database at version" in said and "Nothing was changed" in said
    assert apply()[0] == 0
    before = real.read_bytes()
    with db_lock.hold(real):
        assert manage.main(["undo-encryption"]) == 1
    assert "already running" in capsys.readouterr().err and real.read_bytes() == before


# -----------------------------------------
# Restoring
# -----------------------------------------

def leave_in_unused_space(path):
    """The secret, where a table was dropped: no query finds it, but it's in the file."""
    with sqlite3.connect(path) as connection:
        connection.execute("PRAGMA secure_delete = OFF")
        connection.execute("CREATE TABLE gone (value TEXT)")
        # Enough pages that later migrations' new tables can't reuse them all: some
        # SQLite builds (Ubuntu's) wipe a page as it's reused, and nothing would be left to find.
        connection.executemany("INSERT INTO gone VALUES (?)", [(SECRET,)] * 50_000)
        connection.commit()
        connection.execute("DROP TABLE gone")
    connection.close()


@pytest.fixture
def restoring(real, monkeypatch):
    """Encryption on, and a backup from before it."""
    old = backup.create_backup("manual").path
    assert apply()[0] == 0
    monkeypatch.setattr(backup, "SessionLocal", lambda: Session(backup.engine))
    return real, old


@sqlite_only
def test_an_older_backup_is_encrypted_as_its_restored(restoring):
    real, old = restoring
    leave_in_unused_space(old)
    file = old.read_bytes()
    backup.restore_backup(old)
    assert backup.names_a_key(real) and len(switch_on.read(real, encrypted=True).values) == 5
    assert not [hidden for hidden in HIDDEN if hidden.encode() in beside(real)]
    assert old.read_bytes() == file and all(hidden.encode() in file for hidden in HIDDEN)
    assert not [item for item in backup.backup_dir().iterdir() if item.name.startswith(".")]


@sqlite_only
@pytest.mark.parametrize("problem, says", [
    ("the key is gone", "Put your saved copy back"), ("not rebuilt", "can still be read"), ("spoiled", "something else changed in users"),
])
def test_an_older_backup_that_cant_be_encrypted_is_refused(restoring, monkeypatch, problem, says):
    real, old = restoring
    if problem == "the key is gone":
        data_key.key_path().unlink()
    elif problem == "not rebuilt":
        leave_in_unused_space(old)
        monkeypatch.setattr(swap, "_rebuild", lambda copy: None)
    else:
        spoil(monkeypatch, "UPDATE users SET name = 'x'")
    before, saved = real.read_bytes(), len(backup.list_backups())
    with pytest.raises(backup.BackupError, match=says):
        backup.restore_backup(old)
    assert real.read_bytes() == before and len(backup.list_backups()) == saved


@sqlite_only
def test_a_backup_that_should_be_encrypted_and_names_no_key_is_refused(restoring, tmp_path):
    real, _ = restoring
    odd = backup.create_backup("manual").path
    with sqlite3.connect(odd) as connection:
        connection.execute("DELETE FROM encryption_keys")
    connection.close()
    before = real.read_bytes()
    with pytest.raises(backup.BackupError, match="doesn't say with which key"):
        backup.restore_backup(odd)
    assert real.read_bytes() == before


@sqlite_only
def test_the_list_says_which_backups_are_from_before(restoring, capsys):
    backup.create_backup("manual")
    assert manage.main(["list-backups"]) == 0
    lines = [line for line in capsys.readouterr().out.splitlines() if "security-hub-" in line]
    assert ["made before encryption" in line for line in lines] == [False, True, True]


# -----------------------------------------
# Starting
# -----------------------------------------

@sqlite_only
def test_the_first_start_makes_the_key_then_the_database(tmp_path, monkeypatch):
    monkeypatch.delenv(data_key.KEY_VARIABLE, raising=False)
    monkeypatch.setenv(data_key.FILE_VARIABLE, str(tmp_path / "keys" / "data.key"))
    monkeypatch.setattr(data_key, "_skip_in_time_machine", lambda path: None)
    engine = create_engine(f"sqlite:///{tmp_path / 'new.db'}")
    monkeypatch.setattr(backup, "engine", engine)
    notes = " ".join(backup.prepare_database())
    made = data_key.load()
    assert "Made a data key" in notes and "BACK UP YOUR DATA KEY" in notes and made.text() not in notes
    with Session(engine) as db:
        assert sealing.in_use(db).fingerprint == made.fingerprint
    engine.dispose()


@sqlite_only
def test_a_new_database_doesnt_quietly_replace_a_saved_key(tmp_path, monkeypatch):
    monkeypatch.delenv(data_key.KEY_VARIABLE, raising=False)
    monkeypatch.setenv(data_key.FILE_VARIABLE, str(tmp_path / "data.key"))
    data_key.remember_checked(data_key.new_key("mac"))
    engine = create_engine(f"sqlite:///{tmp_path / 'new.db'}")
    monkeypatch.setattr(backup, "engine", engine)
    with pytest.raises(backup.BackupError, match="key found"):
        backup.prepare_database()
    assert not data_key.key_path().exists() and not (tmp_path / "new.db").exists()


@sqlite_only
def test_a_shared_server_needs_its_key_before_its_database(tmp_path, monkeypatch):
    monkeypatch.delenv(data_key.KEY_VARIABLE, raising=False)
    monkeypatch.setenv("SECURITY_HUB_HOSTED", "1")
    engine = create_engine(f"sqlite:///{tmp_path / 'new.db'}")
    monkeypatch.setattr(backup, "engine", engine)
    with pytest.raises(backup.BackupError, match=data_key.KEY_VARIABLE) as refused:
        backup.prepare_database()
    assert "key found" not in str(refused.value)  # that's for a key in a file
    assert not (tmp_path / "new.db").exists()


@pytest.mark.parametrize("problem", ["no key is named", "the key is gone"])
def test_the_developer_start_refuses_too(monkeypatch, tmp_path, problem, key):  # noqa: F811
    """The normal start is in test_sealing.py."""
    from fastapi.testclient import TestClient

    from app.main import app

    engine = databases.blank_database()
    migrate(engine, "head")
    monkeypatch.setattr(backup, "engine", engine)
    with TestClient(app):
        pass
    if problem == "no key is named":
        with engine.begin() as connection:
            connection.execute(T["encryption_keys"].delete())
    else:
        data_key.key_path().unlink()
    with pytest.raises(backup.BackupError, match="should be encrypted|no data key"):
        with TestClient(app):
            pytest.fail("the API started")
    engine.dispose()
