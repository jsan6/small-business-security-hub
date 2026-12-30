"""The real database can't be migrated by accident.

Here "the real database" is always a temporary file: `real` points the app's
default address at it. Nothing in these tests knows where the actual one is.
"""

import os
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.request
from contextlib import contextmanager

import pytest
from alembic.config import main as alembic_cli
from alembic.util import CommandError
from sqlalchemy import create_engine

from app import backup, database, db_lock, manage, migration_tools, switch_on
from app import web  # noqa: F401  (imported before any test swaps the database it would keep)
from tests.conftest import BACKEND_DIR
from tests.databases import answer, sqlite_only

pytestmark = sqlite_only

OLDER = switch_on.BEFORE  # so the update is the one that encrypts, and everything since
PREVIOUS = migration_tools._newest_and_previous()[1]  # one migration behind
INI = str(BACKEND_DIR / "alembic.ini")


def use_as_real(monkeypatch, path):
    engine = create_engine(f"sqlite:///{path}")
    monkeypatch.setattr(database, "DEFAULT_DATABASE_URL", f"sqlite:///{path}")
    monkeypatch.setattr(database, "engine", engine)  # what a bare alembic command uses
    monkeypatch.setattr(backup, "engine", engine)
    monkeypatch.setenv("BACKUP_DIR", str(path.parent / "backups"))
    return engine


def build(path, revision="head"):
    """A database at a version, with an account and a risk in it."""
    from alembic import command

    engine = create_engine(f"sqlite:///{path}")
    with engine.begin() as connection:
        config = backup._alembic_config()
        config.attributes["connection"] = connection
        command.upgrade(config, revision)
        connection.exec_driver_sql("INSERT INTO workspaces (id, created_at) VALUES (1, '2026-12-01 00:00:00')")
        connection.exec_driver_sql(
            "INSERT INTO users (id, workspace_id, email, name, password_hash, role, is_active, "
            "must_change_password, is_admin, created_at) "
            "VALUES (1, 1, 'sam@example.com', 'Sam', 'x', 'owner', 1, 0, 0, '2026-12-01 00:00:00')"
        )
    engine.dispose()


@pytest.fixture
def real(tmp_path, monkeypatch):
    path = tmp_path / "real.db"
    build(path)
    engine = use_as_real(monkeypatch, path)
    yield path
    engine.dispose()


@pytest.fixture
def older_real(tmp_path, monkeypatch):
    path = tmp_path / "real.db"
    build(path, OLDER)
    engine = use_as_real(monkeypatch, path)
    yield path
    engine.dispose()


@pytest.fixture
def add_migration(tmp_path, monkeypatch):
    """Put one more migration on top, in a temporary copy of the migrations folder."""
    head = backup.head_revision()
    folder = tmp_path / "alembic"
    shutil.copytree(BACKEND_DIR / "alembic", folder, ignore=shutil.ignore_patterns("__pycache__"))
    original = backup._alembic_config

    def config():
        made = original()
        made.set_main_option("script_location", str(folder))
        return made

    def add(upgrade, downgrade):
        (folder / "versions" / "extra.py").write_text(
            "from alembic import op\nimport sqlalchemy as sa\n"
            f"revision = 'extra'\ndown_revision = '{head}'\nbranch_labels = None\ndepends_on = None\n"
            f"def upgrade():\n    {upgrade}\ndef downgrade():\n    {downgrade}\n"
        )
        monkeypatch.setattr(backup, "_alembic_config", config)

    return add


ADD_COLUMN = "op.add_column('risks', sa.Column('extra', sa.Integer()))"
DROP_COLUMN = "op.drop_column('risks', 'extra')"


def revision(path):
    return backup.read_revision(path)


def set_revision(path, version):
    with sqlite3.connect(path) as connection:
        connection.execute("UPDATE alembic_version SET version_num = ?", (version,))
    connection.close()


def rehearse():
    said = []
    return migration_tools.test_migration(said.append), said


# -----------------------------------------
# test-migration
# -----------------------------------------

def test_a_good_migration_passes_and_the_real_file_never_changes(real, tmp_path, monkeypatch, capsys):
    folders = tmp_path / "temporary"
    folders.mkdir()
    monkeypatch.setattr(migration_tools.tempfile, "tempdir", str(folders))
    before = real.read_bytes()

    assert manage.main(["test-migration"]) == 0
    out = capsys.readouterr().out
    assert "PASS" in out and out.count(migration_tools.checksum(real)) == 2
    assert real.read_bytes() == before
    assert list(folders.iterdir()) == []  # the copy is gone


@pytest.mark.parametrize("already_applied", [False, True])
def test_a_downgrade_that_doesnt_undo_its_upgrade_fails(real, add_migration, already_applied):
    add_migration(ADD_COLUMN, "pass")
    if already_applied:  # then only the reference database shows what "before" looked like
        assert migration_tools.apply_migrations(ask=None) == 0
    before = migration_tools.checksum(real)
    result, said = rehearse()
    assert not result.passed and said[-1].startswith("FAIL")
    assert any("doesn't undo" in problem and "risks.extra" in problem for problem in result.problems)
    assert migration_tools.checksum(real) == before


def test_a_pending_good_migration_passes_and_says_what_a_downgrade_deletes(real, add_migration):
    add_migration(ADD_COLUMN, DROP_COLUMN)
    result, _ = rehearse()
    assert result.passed, result.problems
    assert "A real downgrade would delete what's stored in risks.extra." in result.notes
    assert revision(real) != "extra"


@pytest.mark.parametrize("upgrade, downgrade, expected", [
    ("op.execute('DELETE FROM users')", "pass", "upgrade lost records in users"),
    ("pass", "op.execute('DELETE FROM users')", "downgrade changed the records in users"),
    ("pass", "raise ValueError('no way back')", "no way back"),
])
def test_lost_records_and_errors_fail(real, add_migration, tmp_path, monkeypatch, upgrade, downgrade, expected):
    folders = tmp_path / "temporary"
    folders.mkdir()
    monkeypatch.setattr(migration_tools.tempfile, "tempdir", str(folders))
    add_migration(upgrade, downgrade)
    result, _ = rehearse()
    assert not result.passed
    assert any(expected in problem for problem in result.problems), result.problems
    assert list(folders.iterdir()) == []


@pytest.mark.parametrize("upgrade, downgrade, passes", [
    ("pass", "op.execute('DELETE FROM audit_events')", False),
    ("op.execute(\"INSERT INTO audit_events (occurred_at, action, summary) VALUES ('2026-12-30', 'x', 'x')\")", "pass", True),
])
def test_audit_entries_may_be_added_but_never_lost(real, add_migration, upgrade, downgrade, passes):
    with sqlite3.connect(real) as connection:
        connection.execute("INSERT INTO audit_events (occurred_at, action, summary) VALUES ('2026-12-01', 'x', 'x')")
    connection.close()
    add_migration(upgrade, downgrade)
    result, _ = rehearse()
    assert result.passed is passes, result.problems
    assert passes or any("downgrade changed the records in audit_events" in problem for problem in result.problems)


def test_differences_the_database_already_had_are_only_notes(real):
    with sqlite3.connect(real) as connection:
        connection.execute("CREATE INDEX leftover ON risks (title)")
    result, _ = rehearse()
    assert result.passed, result.problems
    assert any("Already different" in note and "leftover" in note for note in result.notes)


def test_a_changed_real_file_fails_loudly(real, monkeypatch):
    original = migration_tools._rehearse

    def someone_uses_the_site(*args):
        original(*args)
        with sqlite3.connect(real) as connection:
            connection.execute("UPDATE users SET name = 'Changed'")
        connection.close()

    monkeypatch.setattr(migration_tools, "_rehearse", someone_uses_the_site)
    result, _ = rehearse()
    assert not result.passed and any("REAL DATABASE CHANGED" in problem for problem in result.problems)


def test_a_step_refuses_to_run_on_the_real_file(real):
    before = real.read_bytes()
    with pytest.raises(RuntimeError, match="about to use the real database"):
        migration_tools._step(f"sqlite:///{real}", real, "down", "-1")
    assert real.read_bytes() == before


@pytest.mark.parametrize("command", ["test-migration", "apply-migrations"])
def test_other_databases_are_refused(monkeypatch, capsys, command):
    class Postgres:
        class dialect:
            name = "postgresql"

        class url:
            database = "security_hub"

    monkeypatch.setattr(backup, "engine", Postgres)
    assert manage.main([command]) == 1
    assert '"Upgrading the database" in docs/deploy.md' in capsys.readouterr().err


# -----------------------------------------
# apply-migrations
# -----------------------------------------

def test_apply_backs_up_asks_and_upgrades(older_real, monkeypatch, capsys):
    def type_it(question):
        assert [revision(info.path) for info in backup.list_backups()] == [OLDER]  # backed up before asking
        assert revision(older_real) == OLDER
        return answer(question)

    monkeypatch.setattr("builtins.input", type_it)
    assert manage.main(["apply-migrations"]) == 0
    out = capsys.readouterr().out
    assert revision(older_real) == backup.head_revision()
    assert backup.latest().name in out and "1 -> 1" in out
    assert f"Version before: {OLDER}. Version now: {backup.head_revision()}." in out

    assert manage.main(["apply-migrations"]) == 0
    assert "Nothing to apply" in capsys.readouterr().out
    assert len(backup.list_backups()) == 1


@pytest.mark.parametrize("typed", ["no", "", "y", "yes"])
def test_encrypting_needs_the_end_of_the_fingerprint(older_real, monkeypatch, typed):
    monkeypatch.setattr("builtins.input", lambda question: typed)
    before = older_real.read_bytes()
    assert manage.main(["apply-migrations"]) == 1
    assert older_real.read_bytes() == before


@pytest.mark.parametrize("typed", ["no", "", "y", "yes"])
def test_anything_but_yes_changes_nothing(real, add_migration, monkeypatch, typed):
    """Any other update."""
    add_migration(ADD_COLUMN, DROP_COLUMN)
    before, asked = real.read_bytes(), []
    monkeypatch.setattr("builtins.input", lambda question: asked.append(question) or typed)
    assert manage.main(["apply-migrations"]) == (0 if typed == "yes" else 1)
    assert asked == ["Apply to the real database? (yes/no) "]
    assert (real.read_bytes() == before) is (typed != "yes")
    assert (revision(real) == "extra") is (typed == "yes")


def damage(monkeypatch):
    original = backup._copy_database

    def copy(source, destination):
        original(source, destination)
        with open(destination, "r+b") as file:  # keep the header; spoil the pages
            file.seek(4096)
            file.write(b"\xff" * 8192)

    monkeypatch.setattr(backup, "_copy_database", copy)


def test_apply_stops_if_the_backup_is_bad(older_real, monkeypatch, capsys):
    monkeypatch.setattr("builtins.input", answer)
    damage(monkeypatch)
    before = older_real.read_bytes()
    assert manage.main(["apply-migrations"]) == 1
    assert "didn't pass its check" in capsys.readouterr().err
    assert older_real.read_bytes() == before
    assert backup.list_backups() == [] and list(backup.backup_dir().iterdir()) == []


def test_apply_stops_if_the_backup_differs(older_real, monkeypatch, capsys):
    monkeypatch.setattr("builtins.input", answer)
    original = backup._copy_database

    def incomplete(source, destination):
        original(source, destination)
        with sqlite3.connect(destination) as connection:
            connection.execute("DELETE FROM users")
        connection.close()

    monkeypatch.setattr(backup, "_copy_database", incomplete)
    assert manage.main(["apply-migrations"]) == 1
    assert "doesn't match" in capsys.readouterr().err
    assert revision(older_real) == OLDER


def test_a_failed_upgrade_changes_nothing_and_says_so(real, add_migration, capsys):
    add_migration("op.execute('DELETE FROM users'); raise ValueError('broken')", "pass")
    before = real.read_bytes()
    assert manage.main(["apply-migrations", "--yes"]) == 1
    out = capsys.readouterr().out
    assert "broken" in out and "Your database wasn't changed" in out
    assert real.read_bytes() == before
    assert backup.latest().kind == "pre-upgrade"  # still there


def test_apply_refuses_while_a_server_without_the_lock_has_the_database_open(older_real, capsys):
    """As a server started from older code would."""
    if not (shutil.which("lsof") or os.path.exists("/usr/sbin/lsof")):
        pytest.skip("needs lsof")
    other = subprocess.Popen(
        [sys.executable, "-c", "import sqlite3, sys, time\nc = sqlite3.connect(sys.argv[1])\n"
         "c.execute('SELECT COUNT(*) FROM users').fetchone()\nprint('open', flush=True)\ntime.sleep(60)", str(older_real)],
        stdout=subprocess.PIPE, text=True,
    )
    try:
        assert other.stdout.readline() == "open\n"
        assert manage.main(["apply-migrations", "--yes"]) == 1
        assert f"process {other.pid}" in capsys.readouterr().err
        assert revision(older_real) == OLDER
    finally:
        other.kill()
        other.wait()
        other.stdout.close()


# -----------------------------------------
# Bare alembic commands
# -----------------------------------------

@pytest.mark.parametrize("target", ["-1", "base"])
def test_a_bare_downgrade_of_the_real_database_is_refused(real, capsys, target):
    before = real.read_bytes()
    with pytest.raises(SystemExit):
        alembic_cli(["-c", INI, "downgrade", target])
    assert "i-have-a-backup=yes" in "".join(capsys.readouterr())
    assert real.read_bytes() == before


def test_a_bare_downgrade_works_when_asked_for_explicitly(real):
    alembic_cli(["-c", INI, "-x", "i-have-a-backup=yes", "downgrade", "-1"])
    assert revision(real) == PREVIOUS


@pytest.mark.parametrize("version", ["older", "current"])
def test_a_bare_upgrade_of_the_real_database_is_refused(tmp_path, monkeypatch, capsys, version):
    path = tmp_path / "real.db"
    build(path, OLDER if version == "older" else "head")
    engine = use_as_real(monkeypatch, path)
    before = path.read_bytes()
    for flag in ([], ["-x", "i-have-a-backup=yes"]):  # the downgrade flag doesn't open this door
        with pytest.raises(SystemExit):
            alembic_cli(["-c", INI, *flag, "upgrade", "head"])
        assert "python -m app.manage apply-migrations" in "".join(capsys.readouterr())
    assert path.read_bytes() == before
    engine.dispose()


def another_name(real, kind):
    """A different path to the same file."""
    folder = real.parent
    if kind == "symlink":
        (folder / "link.db").symlink_to(real)
        return folder / "link.db"
    if kind == "hard link":
        (folder / "hard.db").hardlink_to(real)
        return folder / "hard.db"
    if kind == "symlinked folder":
        (folder / "shortcut").symlink_to(folder, target_is_directory=True)
        return folder / "shortcut" / real.name
    if kind == "dot dot":
        (folder / "inner").mkdir()
        return f"{folder}/inner/../{real.name}"
    other_case = folder / real.name.upper()
    if not other_case.exists():
        pytest.skip("this disk treats REAL.DB and real.db as different files")
    return other_case


@pytest.mark.parametrize("odd_side", ["the file opened", "the default address"])
@pytest.mark.parametrize("kind", ["symlink", "hard link", "symlinked folder", "dot dot", "other case"])
def test_another_name_for_the_real_database_is_still_the_real_database(real, monkeypatch, kind, odd_side):
    """SQLite tidies some paths when it opens them, so the odd name is tried on both sides."""
    from alembic import command

    opened, default = another_name(real, kind), real
    if odd_side == "the default address":
        opened, default = default, opened
    monkeypatch.setattr(database, "DEFAULT_DATABASE_URL", f"sqlite:///{default}")

    before = real.read_bytes()
    engine = create_engine(f"sqlite:///{opened}")
    try:
        for change, target in ((command.downgrade, "-1"), (command.upgrade, "head")):
            config = backup._alembic_config()
            with engine.begin() as connection:
                config.attributes["connection"] = connection
                with pytest.raises(CommandError, match="Refused"):
                    change(config, target)
    finally:
        engine.dispose()
    assert real.read_bytes() == before


def test_a_brand_new_real_database_can_be_created(tmp_path, monkeypatch):
    path = tmp_path / "new.db"
    engine = use_as_real(monkeypatch, path)
    alembic_cli(["-c", INI, "upgrade", "head"])
    assert revision(path) == backup.head_revision()
    engine.dispose()


def test_the_test_suites_own_migrations_are_not_blocked():
    """conftest's way: alembic_config() on the suite's existing database."""
    from alembic import command

    from tests.conftest import alembic_config

    command.downgrade(alembic_config(), "-1")
    command.upgrade(alembic_config(), "head")


def test_alembic_on_a_database_url_is_not_blocked(tmp_path):
    """CI's way: a new process, with DATABASE_URL naming another file. New, then existing."""
    path = tmp_path / "ci.db"
    environment = {**os.environ, "DATABASE_URL": f"sqlite:///{path}"}
    for arguments in (["upgrade", "head"], ["downgrade", "-1"], ["upgrade", "head"]):
        subprocess.run([sys.executable, "-m", "alembic", *arguments],
                       cwd=BACKEND_DIR, env=environment, check=True, capture_output=True, timeout=120)
    assert revision(path) == backup.head_revision()


# -----------------------------------------
# The site's own start-up, and its lock
# -----------------------------------------

@pytest.fixture
def frontend(tmp_path, monkeypatch):
    folder = tmp_path / "dist"
    folder.mkdir()
    (folder / "index.html").write_text("<!doctype html><title>Security Hub</title>")
    monkeypatch.setenv("FRONTEND_DIST", str(folder))
    return folder


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def test_starting_the_site_never_upgrades_the_real_database(older_real, frontend, monkeypatch, capsys):
    """It refuses and says what to run. After that it starts, on the same data."""
    monkeypatch.setattr("builtins.input", answer)
    import uvicorn

    from app import serve

    started = []
    monkeypatch.setattr(uvicorn, "run", lambda *args, **kwargs: started.append(revision(older_real)))
    monkeypatch.setattr(database, "SessionLocal", database.sessionmaker(bind=backup.engine))
    start = ["--port", str(free_port()), "--no-browser", "--no-auto-backup"]
    before = older_real.read_bytes()

    assert serve.main(start) == 1
    said = capsys.readouterr().err
    assert "Can't start: The database needs an update first" in said
    assert "python -m app.manage apply-migrations" in said
    assert started == [] and older_real.read_bytes() == before
    assert backup.list_backups() == []  # nothing was about to change, so there's nothing to back up

    assert manage.main(["apply-migrations"]) == 0
    assert serve.main(start) == 0
    assert started == [backup.head_revision()]
    assert [info.kind for info in backup.list_backups()] == ["pre-upgrade"]


@contextmanager
def site(path, command="serve"):
    """A real, separate copy of the site on a temporary database."""
    port = free_port()
    arguments = (
        ["-m", "app.serve", "--port", str(port), "--no-browser", "--no-auto-backup"] if command == "serve"
        else ["-m", "uvicorn", "app.main:app", "--port", str(port)]
    )
    log = path.parent / f"site-{port}.log"
    with open(log, "w") as output:
        process = subprocess.Popen(
            [sys.executable, *arguments], cwd=BACKEND_DIR, stdout=output, stderr=subprocess.STDOUT,
            env={**os.environ, "DATABASE_URL": f"sqlite:///{path}"},
        )
    process.log = log
    process.health = f"http://127.0.0.1:{port}{'/api' if command == 'serve' else ''}/health"
    try:
        yield process
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=30)


def wait_until_up(process):
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        assert process.poll() is None, process.log.read_text()
        try:
            with urllib.request.urlopen(process.health, timeout=2) as response:
                assert response.status == 200
                return
        except OSError:
            time.sleep(0.1)
    pytest.fail(f"The site didn't start: {process.log.read_text()}")


def wait_until_refused(process):
    """Wait for it to give up, failing at once if it starts instead."""
    deadline = time.monotonic() + 60
    while process.poll() is None:
        assert time.monotonic() < deadline, "It neither started nor gave up"
        try:
            urllib.request.urlopen(process.health, timeout=2).close()
        except OSError:
            time.sleep(0.1)
        else:
            pytest.fail("It started, though the database was in use")
    assert process.returncode != 0
    return process.log.read_text()


@pytest.mark.parametrize("second", ["serve", "uvicorn"])
def test_two_copies_of_the_site_cant_share_a_database(real, frontend, second):
    with site(real) as first:
        wait_until_up(first)
        with site(real, second) as other:
            assert "already running" in wait_until_refused(other)
        assert first.poll() is None


@pytest.mark.parametrize("command", ["serve", "uvicorn"])
@pytest.mark.parametrize("version", ["older", "newer"])
def test_the_real_thing_doesnt_start_on_another_version(older_real, frontend, command, version):
    """Both ways of starting, as separate programs."""
    if version == "newer":
        set_revision(older_real, "ffffffffffff")
    before = older_real.read_bytes()
    with site(older_real, command) as starting:
        said = wait_until_refused(starting)
    assert ("apply-migrations" if version == "older" else "newer version of Security Hub") in said
    assert older_real.read_bytes() == before


def test_a_killed_site_never_stops_the_next_one(real, frontend):
    with site(real) as first:
        wait_until_up(first)
        with pytest.raises(db_lock.DatabaseInUse):
            with db_lock.hold(real):
                pass
        first.send_signal(signal.SIGKILL)
        assert first.wait(timeout=30) == -signal.SIGKILL
    assert db_lock.lock_file(real).exists()  # left behind, and harmless
    with site(real) as second:
        wait_until_up(second)


def test_apply_refuses_while_the_site_runs(real, frontend, capsys, monkeypatch):
    monkeypatch.setattr(db_lock, "refuse_if_open_elsewhere", lambda path: None)  # the lock alone must do it
    with site(real, "uvicorn") as running:
        wait_until_up(running)
        set_revision(real, OLDER)  # the site won't start on an older one, so make something to apply now
        assert manage.main(["apply-migrations", "--yes"]) == 1
        assert "already running" in capsys.readouterr().err
        assert revision(real) == OLDER


def test_the_site_cant_start_during_an_upgrade(older_real, frontend):
    with db_lock.hold(older_real, share_in_process=False):
        with site(older_real) as starting:
            assert "Can't start: Security Hub is already running" in wait_until_refused(starting)
    assert revision(older_real) == OLDER
