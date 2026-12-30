"""Testing and applying migrations safely: `manage test-migration` and `manage apply-migrations`.

test-migration only ever reads the real database. It works on a temporary
copy, and every Alembic step is given that copy's address in code: nothing
comes from an environment variable or falls back to a default.

apply-migrations is the one way to upgrade an existing real database by hand
(alembic/env.py refuses a bare `alembic upgrade`). It needs the site stopped,
makes a verified backup, and upgrades a copy that then replaces the database
in one step (swap.py), so stopping anywhere can't leave it half done.

SQLite only. A hosted PostgreSQL database is upgraded with the steps in
docs/deploy.md: a snapshot from the provider, and a rehearsal on a copy of it.
"""

import os
import re
import sqlite3
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import make_url

from . import backup, data_key, migration_guard, postgresql, swap, switch_on

MISSING = "(none)"


def _database() -> Path:
    if not backup.supported():
        raise backup.BackupError(
            "This command only works with a SQLite database file. Nothing was changed. "
            f"For PostgreSQL: {postgresql.STEPS}."
        )
    path = backup.database_path()
    if not path.exists():
        raise backup.BackupError(f"There is no database at {path} yet. Starting Security Hub creates it.")
    return path


checksum = backup.checksum


# -----------------------------------------
# What a database looks like
# -----------------------------------------

@dataclass
class Picture:
    """A database's version, record counts, and structure as {item: definition}."""
    revision: str | None
    counts: dict[str, int]
    structure: dict[str, str]


def _plain(sql: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r'["`\[\]]', "", sql)).strip()


def picture(path: Path) -> Picture:
    uri = f"{path.resolve().as_uri()}?mode=ro"
    connection = sqlite3.connect(uri, uri=True)
    try:
        tables = sorted(name for name in backup._tables(connection)
                        if not name.startswith("sqlite_") and name != "alembic_version")
        counts = {name: connection.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0] for name in tables}
        structure: dict[str, str] = {}
        for table in tables:
            structure[f"table {table}"] = "present"
            for _, name, kind, not_null, default, key in connection.execute(f'PRAGMA table_info("{table}")'):
                structure[f"column {table}.{name}"] = " ".join(filter(None, [
                    kind, "NOT NULL" if not_null else "", f"DEFAULT {default}" if default is not None else "",
                    f"KEY {key}" if key else "",
                ]))
            for _, name, unique, origin, _ in connection.execute(f'PRAGMA index_list("{table}")').fetchall():
                if origin != "c":  # made by a UNIQUE or PRIMARY KEY constraint, so its name is automatic
                    columns = ", ".join(str(row[2]) for row in connection.execute(f'PRAGMA index_info("{name}")'))
                    structure[f"unique {table} ({columns})"] = "present"
        for kind, name, table, sql in connection.execute(
            "SELECT type, name, tbl_name, sql FROM sqlite_master WHERE type != 'table' AND sql IS NOT NULL"
        ):
            structure[f"{kind} {name} on {table}"] = _plain(sql)
        revision = backup._read_revision(connection)
    finally:
        connection.close()

    engine = create_engine(f"sqlite:///file:{path.resolve().as_posix()}?mode=ro&uri=true")
    try:
        inspector = inspect(engine)
        for table in tables:
            for item in inspector.get_foreign_keys(table):
                source = ", ".join(item["constrained_columns"])
                target = f"{item['referred_table']}({', '.join(item['referred_columns'])})"
                structure[f"foreign key {table} ({source}) to {target}"] = str(sorted(item["options"].items()))
            for item in inspector.get_check_constraints(table):
                structure[f"check on {table}: {_plain(item['sqltext'])}"] = "present"
    finally:
        engine.dispose()
    return Picture(revision, counts, structure)


def differences(expected: dict, found: dict) -> dict[str, tuple[str, str]]:
    return {
        item: (str(expected.get(item, MISSING)), str(found.get(item, MISSING)))
        for item in sorted(expected.keys() | found.keys())
        if expected.get(item) != found.get(item)
    }


def _lines(diff: dict[str, tuple[str, str]]) -> list[str]:
    return [f"{item}: expected {old}, found {new}" for item, (old, new) in diff.items()]


# -----------------------------------------
# test-migration
# -----------------------------------------

@dataclass
class Result:
    problems: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    checksum_before: str = ""
    checksum_after: str = ""

    @property
    def passed(self) -> bool:
        return not self.problems


def _step(url: str, real: Path, direction: str, revision: str) -> None:
    """Run one Alembic command on the database at `url`, after checking it isn't the real one."""
    engine = create_engine(url)
    try:
        with engine.begin() as connection:
            opened = migration_guard.open_file(connection)
            if not opened or os.path.samefile(opened, real):
                raise RuntimeError("test-migration was about to use the real database, so it stopped.")
            config = backup._alembic_config()
            config.attributes["connection"] = connection
            (command.upgrade if direction == "up" else command.downgrade)(config, revision)
    finally:
        engine.dispose()


def _newest_and_previous() -> tuple[str, str]:
    script = ScriptDirectory.from_config(backup._alembic_config())
    head = backup.head_revision()
    down = script.get_revision(head).down_revision
    if isinstance(down, tuple):
        raise backup.BackupError("The newest migration merges two others, which test-migration can't check.")
    return head, down or "base"


def _rehearse(real: Path, folder: Path, result: Result, say) -> None:
    head, previous = _newest_and_previous()

    copy = folder / "copy.db"
    backup._copy_database(real, copy)
    os.chmod(copy, 0o600)
    copy_url = make_url(f"sqlite:///{copy}").render_as_string(hide_password=False)

    # Empty databases built by the migrations alone: what each version should look like.
    expected, seeded = {}, {}
    for revision in (previous, head):
        reference = folder / f"reference-{revision}.db"
        if revision == "base":
            sqlite3.connect(reference).close()
        else:
            _step(f"sqlite:///{reference}", real, "up", revision)
        empty = picture(reference)
        expected[revision], seeded[revision] = empty.structure, empty.counts

    start = picture(copy)

    def run(direction: str, revision: str, label: str) -> Picture:
        _step(copy_url, real, direction, revision)
        after = picture(copy)
        say(f"  {label:<28} now at {after.revision or 'base'}, "
            f"{sum(after.counts.values())} records in {len(after.counts)} tables")
        return after

    say(f"  {'copy of the real database':<28} at {start.revision or 'base'}, "
        f"{sum(start.counts.values())} records in {len(start.counts)} tables")
    up = run("up", "head", "upgrade to the newest")

    for table in start.counts.keys() - up.counts.keys():
        result.notes.append(f"The upgrade removes the table {table} ({start.counts[table]} records).")
    for table in sorted(start.counts.keys() & up.counts.keys()):
        before, after = start.counts[table], up.counts[table]
        if after < before:
            result.problems.append(f"The upgrade lost records in {table}: {before} before, {after} after.")
        elif after > before:
            result.notes.append(f"The upgrade added records to {table}: {before} before, {after} after.")

    # Differences the real database already has are worth knowing, but no migration's fault.
    existing = differences(expected[head], up.structure)
    result.notes.extend(f"Already different in your database, not caused by this migration: {line}"
                        for line in _lines(existing))

    down = run("down", "-1", "downgrade one step")
    wrong = {item: pair for item, pair in differences(expected[previous], down.structure).items()
             if existing.get(item) != pair}
    result.problems.extend(f"The downgrade doesn't undo the upgrade. {line}" for line in _lines(wrong))
    for item in sorted(up.structure.keys() - down.structure.keys()):
        if item.startswith("column ") and item.removeprefix("column ").split(".")[0] in down.counts:
            result.notes.append(f"A real downgrade would delete what's stored in {item.removeprefix('column ')}.")

    only_newest_was_pending = start.revision == (None if previous == "base" else previous)
    baseline = start if only_newest_was_pending else up
    if baseline is up:  # the downgrade also takes back what the migration itself puts in an empty database
        own = {table: count - seeded[previous].get(table, 0) for table, count in seeded[head].items()}
        baseline = Picture(up.revision, {table: count - own.get(table, 0) for table, count in up.counts.items()}, up.structure)
    for table in sorted(baseline.counts.keys() & down.counts.keys()):
        if table == "audit_events" and baseline.counts[table] < down.counts[table]:
            # Entries are never taken back, including the ones a migration adds about itself.
            result.notes.append(f"The audit log keeps {down.counts[table] - baseline.counts[table]} new entries after a downgrade.")
        elif baseline.counts[table] != down.counts[table]:
            result.problems.append(
                f"The downgrade changed the records in {table}: {baseline.counts[table]} before, "
                f"{down.counts[table]} after."
            )

    again = run("up", "head", "upgrade again")
    result.problems.extend(f"Upgrading again gave a different structure. {line}"
                           for line in _lines(differences(up.structure, again.structure)))
    for table in sorted(up.counts.keys() & again.counts.keys()):
        if up.counts[table] == again.counts[table]:
            continue
        change = f"{table}: {up.counts[table]} records before, {again.counts[table]} after."
        if table == "audit_events" and up.counts[table] < again.counts[table]:
            continue  # as above
        if table in down.counts:
            result.problems.append(f"Going down and up again changed {change}")
        else:
            result.notes.append(f"The downgrade removes a whole table, so its records don't come back. {change}")


def test_migration(say=print) -> Result:
    """Up, down one, up again on a temporary copy. The real database is only read."""
    real = _database()
    backup.existing_revision(real)  # refuses one that can't be upgraded
    result = Result(checksum_before=checksum(real))
    say(f"Real database (only read): {real}")
    say(f"  checksum before: {result.checksum_before}")

    try:
        # Private to this account, and deleted even if a step fails or Ctrl+C is pressed.
        with tempfile.TemporaryDirectory(prefix="security-hub-migration-test-") as folder:
            _rehearse(real, Path(folder), result, say)
    except backup.BackupError:
        raise
    except Exception as error:
        result.problems.append(f"A step failed: {type(error).__name__}: {str(error).splitlines()[0] if str(error) else ''}")

    result.checksum_after = checksum(real)
    say(f"  checksum after:  {result.checksum_after}")
    if result.checksum_after != result.checksum_before:
        result.problems.append(
            "THE REAL DATABASE CHANGED during the test. If Security Hub was being used, that's probably why: "
            "stop it and run this again. If it wasn't, don't apply this migration."
        )

    for note in result.notes:
        say(f"Note: {note}")
    for problem in result.problems:
        say(f"Problem: {problem}")
    say("PASS: the migration goes up, down and up again cleanly." if result.passed
        else "FAIL: don't apply this migration.")
    return result


# -----------------------------------------
# apply-migrations
# -----------------------------------------

def apply_migrations(ask=input, say=print) -> int:
    """Back up the real database, then replace it with an upgraded copy. Pass ask=None to skip the question.

    An upgrade that switches encryption on asks more, and its question can't be skipped.
    """
    real = _database()
    with swap.site_stopped(real):
        for left in swap.remove_leftovers(real):
            say(f"Removed an unfinished copy from a run that was stopped: {left.name}")
        swap._settle(real)
        before_revision = backup.existing_revision(real)
        head = backup.head_revision()
        if before_revision == head:
            say(f"Nothing to apply: {real} is already at the newest version ({head}).")
            return 0

        encrypts = switch_on.is_ahead_of(before_revision)
        if encrypts and not switch_on.ready(ask, say):
            say("Nothing was changed.")
            return 1

        before = picture(real)
        saved = backup.create_backup("pre-upgrade")  # verified before it's kept
        if picture(saved.path) != before:
            raise backup.BackupError("The backup doesn't match the database, so nothing was upgraded.")

        say(f"Database: {real}")
        say(f"Backup:   {saved.path} (checked)")
        say(f"Version:  {before_revision or 'none'} -> {head}")
        if encrypts:
            agreed = switch_on.confirmed(ask, say)
        else:
            agreed = ask is None or ask("Apply to the real database? (yes/no) ").strip().lower() == "yes"
        if not agreed:
            say("Nothing was changed. The backup was kept.")
            return 1

        upgrade = switch_on.Upgrade()
        try:
            swap.change(real, upgrade.work, upgrade.check)
        except BaseException as error:  # Ctrl+C too: say where that leaves the database
            if backup.read_revision(real) == head:
                say(f"The database was upgraded, but then this went wrong: {error or 'stopped'}. The backup was kept.")
                return 1
            say(f"The upgrade failed: {error or 'stopped'}")
            say("Your database wasn't changed: the upgrade was made on a copy, and that copy was thrown away. The backup was kept.")
            return 1
        finally:
            backup.engine.dispose()  # it may still have the old file open

        if encrypts:
            values = len(upgrade.old.values)
            say(f"Checked before it was swapped in: {values:,} values encrypted, {values:,} read back, "
                f"{upgrade.still_readable(real)} found in plain text.")
            for count in upgrade.counts():
                say(f"  {count}")
            say(f"Encryption is on. Key fingerprint: {data_key.load().fingerprint}. {data_key.NOT_THE_KEY}")

        after = picture(real)
        say("Records (before -> after):")
        for table in sorted(before.counts.keys() | after.counts.keys()):
            old, new = before.counts.get(table, "-"), after.counts.get(table, "-")
            say(f"  {table:<24} {old} -> {new}{'' if old == new else '   changed'}")
        say(f"Done. Version before: {before_revision or 'none'}. Version now: {after.revision}.")
        return 0
