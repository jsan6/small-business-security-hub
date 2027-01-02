"""Switching encryption on, proving it worked, and undoing it. For SQLite.

The migration e8a4c2d97f16 does the encrypting. This is what surrounds it, in
`manage apply-migrations`, in restoring a backup from before encryption, and in
`manage undo-encryption`. All of it works on a copy (swap.py), so when any
check here fails, the copy is thrown away and the real database is as it was.

The byte search looks for pieces of the values in the finished file itself. To
show that it would find them, it must first find them in the unencrypted copy.
"""

import json
import sqlite3
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from alembic.script import ScriptDirectory

from . import backup, data_key, key_change, sealing, swap

BEFORE = "d6b0f3a8c251"
REVISION = "e8a4c2d97f16"
UNDO_COMMAND = "python -m app.manage undo-encryption"

# The code just before this migration, for going back to after an undo.
CODE_BEFORE = "254ec08"

# What the migrations after it have added: whole tables, and columns of older ones.
# Undoing encryption takes these away first, and checks that nothing else went with them.
TABLES_SINCE = {"email_codes", "bad_days", "online_accounts", "breach_watches", "helper_links", "guide_progress", "calendar_items", "device_apps", "leavings", "certificate_watches", "page_counts"}
COLUMNS_SINCE = {"users": {"email_confirmed_at", "email_confirmed_locally"}, "score_snapshots": {"network_points", "accounts_points"},
                 "workspace_settings": {"country", "count_pages"}}

NETWORK_TABLES = {"network_devices", "network_door_checks", "network_homes", "network_macs", "network_people", "network_scans", "network_scores"}
TABLES_SINCE |= NETWORK_TABLES | {"server_door_checks"}


class NotProven(RuntimeError):
    """A check failed, so the copy mustn't be used. Says where, never what."""


# -----------------------------------------
# Is it part of this upgrade?
# -----------------------------------------

def is_ahead_of(revision: str | None) -> bool:
    """Whether upgrading an existing database from this version switches encryption on."""
    if revision is None:
        return False
    script = ScriptDirectory.from_config(backup._alembic_config())
    return REVISION in {step.revision for step in script.iterate_revisions(backup.head_revision(), revision)}


def is_encrypted_version(revision: str | None) -> bool:
    """Whether this is the version that switches encryption on, or one that this code knows after it."""
    return revision in backup.known_revisions() and not is_ahead_of(revision)


# -----------------------------------------
# Reading a whole database, with the values opened
# -----------------------------------------

@dataclass
class Contents:
    # (table, place, record) -> the value as JSON text, so 1 and true don't count as the same
    values: dict[tuple[str, str, int], str] = field(default_factory=dict)
    # table -> its rows, with those values left out
    rest: dict[str, list[dict]] = field(default_factory=dict)


def read(path: Path, encrypted: bool) -> Contents:
    """Everything in the database. Raises if a value isn't stored the way `encrypted` says."""
    found = Contents()
    connection = sqlite3.connect(backup._sqlite_uri(path, "ro"), uri=True)
    connection.row_factory = sqlite3.Row
    try:
        keys = {}
        if encrypted:
            here = {(key.version, key.fingerprint): key for key in data_key.available()[0]}
            for row in connection.execute("SELECT version, fingerprint FROM encryption_keys"):
                if key := here.get(tuple(row)):
                    keys[row["version"]] = key

        state = "is not" if encrypted else "is already"

        def opened(stored, table: str, place: str, record: int) -> str:
            if sealing.is_sealed(stored) != encrypted:
                raise NotProven(f"{table}.{place}, record {record} {state} encrypted")
            return json.dumps(sealing.unseal(stored, keys, table, place, record) if encrypted else stored)

        for table in sorted(backup._tables(connection)):
            if table.startswith("sqlite_") or table in ("alembic_version", "encryption_keys"):
                continue
            rows = found.rest[table] = []
            for item in connection.execute(f'SELECT * FROM "{table}"'):
                row = dict(item)
                for column in sealing.SEALED_COLUMNS.get(table, ()):
                    stored = row.pop(column, None)
                    if stored is not None and table != "users":
                        stored = json.loads(stored)
                    if stored is not None:
                        found.values[(table, column, row["id"])] = opened(stored, table, column, row["id"])
                if table == "audit_events" and row["action"] == sealing.AUDIT_ACTION and row["changes"]:
                    changes = json.loads(row["changes"])
                    if isinstance(changes, dict) and changes.get(sealing.AUDIT_FIELD) is not None:
                        place = f"changes.{sealing.AUDIT_FIELD}"
                        found.values[(table, place, row["id"])] = opened(
                            changes.pop(sealing.AUDIT_FIELD), table, place, row["id"])
                    row["changes"] = json.dumps(changes)
                rows.append(row)
    finally:
        connection.close()
    return found


def compare(old: Contents, new: Contents, action: str, same_reminder) -> None:
    """Every value the same, and nothing else different except one new audit entry in each workspace."""
    if old.values != new.values:
        different = [place for place in old.values.keys() | new.values.keys()
                     if old.values.get(place) != new.values.get(place)]
        table, place, record = min(different)
        raise NotProven(f"{len(different)} values didn't read back the same, starting with {table}.{place}, record {record}")
    if old.rest.keys() != new.rest.keys():
        raise NotProven("the tables aren't the same")
    for table, before in old.rest.items():
        after = new.rest[table]
        if table == "audit_events":
            known = {row["id"] for row in before}
            added = [row for row in after if row["id"] not in known]
            after = [row for row in after if row["id"] in known]
            expected = Counter((row["id"], action) for row in old.rest["workspaces"])
            if Counter((row["workspace_id"], row["action"]) for row in added) != expected:
                raise NotProven("the audit log doesn't have exactly the one new entry it should")
        if table == "reminder_states" and len(before) == len(after):
            after = [
                {**new_row, "key": old_row["key"]} if same_reminder(old_row["key"], new_row["key"]) else new_row
                for old_row, new_row in zip(before, after)
            ]
        if before != after:
            raise NotProven(f"something else changed in {table}")


def without_later_additions(contents: Contents) -> Contents:
    """The same contents, as they'd be if the migrations after encryption hadn't run."""
    rest = {}
    for table, rows in contents.rest.items():
        if table not in TABLES_SINCE:
            added = COLUMNS_SINCE.get(table, set())
            rest[table] = [{name: value for name, value in row.items() if name not in added} for row in rows]
    values = {place: value for place, value in contents.values.items() if place[0] not in TABLES_SINCE}
    return Contents(values, rest)


# -----------------------------------------
# The byte search
# -----------------------------------------

PIECE = 24     # bytes
SHORTEST = 12  # anything shorter can turn up by chance


def _file_bytes(path: Path) -> bytes:
    """The database file, and anything SQLite keeps beside it."""
    beside = [path, *(path.with_name(path.name + ending) for ending in ("-wal", "-journal", "-shm"))]
    return b"\0".join(item.read_bytes() for item in beside if item.exists())


def _samples(contents: Contents) -> dict[tuple, set[bytes]]:
    """Pieces of every value, as its bytes would be in the file. Leaves out what's also stored readable elsewhere."""
    texts = {}
    for place, value in contents.values.items():
        texts[place] = json.loads(value) if place[0] == "users" else value
    for row in contents.rest.get("reminder_states", ()):
        if sealing._NAMES_CHECKS.fullmatch(row["key"]):
            texts[("reminder_states", "key", row["id"])] = row["key"].split(":", 2)[2]
    readable = "\0".join(
        str(value) for table, rows in contents.rest.items() if table != "reminder_states"
        for row in rows for value in row.values()
    ).encode()

    samples = {}
    for place, text in texts.items():
        raw = text.encode()
        pieces = {raw} if len(raw) <= PIECE else {
            raw[start:start + PIECE] for start in (*range(0, len(raw) - PIECE, PIECE), len(raw) - PIECE)}
        samples[place] = {piece for piece in pieces if len(piece) >= SHORTEST and piece not in readable}
    return {place: pieces for place, pieces in samples.items() if pieces}


def search(samples: dict[tuple, set[bytes]], data: bytes) -> set[tuple]:
    """The values with any piece in these bytes. One pass, however many pieces there are."""
    whole = {piece for pieces in samples.values() for piece in pieces if len(piece) == PIECE}
    found = {piece for pieces in samples.values() for piece in pieces if len(piece) < PIECE and piece in data}
    if whole:
        found |= {piece for start in range(len(data) - PIECE + 1) if (piece := data[start:start + PIECE]) in whole}
    return {place for place, pieces in samples.items() if pieces & found}


# -----------------------------------------
# An upgrade, checked
# -----------------------------------------

class Upgrade:
    """Bring a copy up to date. If that switches encryption on, prove that it worked.

    Call work(copy), then rebuild the file, then check(copy), as swap.change does.
    """

    def __init__(self) -> None:
        self.old: Contents | None = None  # stays None if encryption was on already
        self.samples: dict[tuple, set[bytes]] = {}

    def work(self, copy: Path) -> None:
        if is_ahead_of(backup.read_revision(copy)):
            backup.upgrade_file(copy, BEFORE)
            self.old = read(copy, encrypted=False)
            self.samples = _samples(self.old)
            if missed := self.samples.keys() - search(self.samples, _file_bytes(copy)):
                raise NotProven(f"the search for readable text can't be trusted: it missed {len(missed)} values that are there")
            backup.upgrade_file(copy, REVISION)
            key = data_key.load()
            compare(self.old, read(copy, encrypted=True), "admin.encryption_on",
                    lambda old, new: new == sealing.hide_reminder(key, old))
        backup.upgrade_file(copy)

    def check(self, copy: Path) -> None:
        if (ended := backup.read_revision(copy)) != (head := backup.head_revision()):
            raise NotProven(f"it ended at version {ended}, not {head}")
        if not backup.names_a_key(copy):
            raise NotProven("it should be encrypted, and doesn't say with which key")
        if self.old is None:
            return
        if read(copy, encrypted=True).values != self.old.values:
            raise NotProven("the values didn't read back the same")
        if found := self.still_readable(copy):
            raise NotProven(f"{found} values can still be read in the file")

    def still_readable(self, path: Path) -> int:
        return len(search(self.samples, _file_bytes(path)))

    def counts(self) -> list[str]:
        """Such as "1 two-step sign-in", for each kind there is."""
        numbers = Counter(table for table, _, _ in self.old.values)
        return key_change.describe({table: numbers[table] for table in key_change.NAMES if table in numbers})


# -----------------------------------------
# What must be true first
# -----------------------------------------

def on_battery() -> bool:
    """Mac only. Elsewhere, or if it can't tell, False."""
    if sys.platform != "darwin":
        return False
    try:
        found = subprocess.run(["/usr/bin/pmset", "-g", "batt"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return False
    return "Battery Power" in found.stdout


def key_problem() -> str | None:
    """Why this copy's key can't be relied on yet, or None."""
    try:
        key = data_key.load()
    except data_key.DataKeyMissing as error:
        return (f"{error} This update encrypts your data with it. Put your saved copy back: {data_key.FOUND_COMMAND}\n"
                f"If you never saved one, make a new one: {data_key.LOST_COMMAND}")
    except data_key.DataKeyError as error:
        return f"{error} This update encrypts your data with it. Put your saved copy back: {data_key.FOUND_COMMAND}"
    if not data_key.works(key):
        return "Encryption doesn't work on this computer, so nothing can be encrypted."
    if not data_key.from_environment() and not data_key.was_checked(key):
        return (f"This update encrypts your data, and your saved copy of the key hasn't been checked. "
                f"Without that key, your data couldn't be read again.\n"
                f"1. Save the key: {data_key.COPY_COMMAND}\n2. Check your copy: {data_key.CHECK_COMMAND}")
    return None


def ready(ask, say) -> bool:
    """The checks before the backup is made. Says what's wrong and returns False if one fails."""
    if ask is None:
        say("This update encrypts your data, so it asks you to confirm your key. It can't be run with --yes.")
        return False
    if problem := key_problem():
        say(problem)
        return False
    if on_battery():
        say("This Mac is running on its battery. If it runs out halfway, your data is safe, but you'd start again.")
        if ask("Plug it in if you can. Go on anyway? (yes/no) ").strip().lower() != "yes":
            return False
    return True


def confirmed(ask, say) -> bool:
    """The person shows they have the key's fingerprint, from their saved copy's check."""
    say(f"This update encrypts your sensitive data. To see your key's fingerprint, run in another window: {data_key.CHECK_COMMAND}")
    typed = ask("Type the last 4 characters of your key's fingerprint: ").strip().upper()
    if typed != data_key.load().fingerprint[-4:]:
        say("That doesn't match this computer's key.")
        return False
    return True


# -----------------------------------------
# Undoing it
# -----------------------------------------

def swap_in_undone(real: Path, old: Contents, **options) -> None:
    """old: what `real` holds now, read before."""
    keys = data_key.available()[0]
    old = without_later_additions(old)

    def work(copy: Path) -> None:
        backup.downgrade_file(copy, REVISION)
        if read(copy, encrypted=True) != old:
            raise NotProven("taking away what was added after encryption changed something else")
        backup.downgrade_file(copy, BEFORE)

    def check(copy: Path) -> None:
        if (ended := backup.read_revision(copy)) != BEFORE or backup.names_a_key(copy):
            raise NotProven(f"it ended at version {ended}")
        compare(old, read(copy, encrypted=False), "admin.encryption_off",
                lambda before, after: any(before == sealing.hide_reminder(key, after) for key in keys))

    swap.change(real, work, check, **options)


def undo(ask=input, say=print) -> int:
    """Decrypt everything, on a copy that's then swapped in. For going back to the code before encryption."""
    real = backup.database_path()
    with swap.site_stopped(real):
        swap.remove_leftovers(real)
        swap._settle(real)
        if not is_encrypted_version(revision := backup.existing_revision(real)):
            say(f"This only undoes a database at version {REVISION} or later, and yours is at {revision}. Nothing was changed.")
            return 1
        try:
            old = read(real, encrypted=True)
        except (NotProven, sealing.Unreadable) as error:
            say(f"Not everything can be read, so nothing was changed. {error}.")
            say(f"If a key is missing, put it back first: {data_key.FOUND_COMMAND}")
            return 1

        old.values = without_later_additions(old).values
        if any(old.rest.get(table) for table in NETWORK_TABLES):
            say("The older code has no Network page. The devices it found and your answers there are lost. You could scan again later.")
        if old.rest.get("server_door_checks"):
            say("The older code can't check which doors are open on a server. Those results are lost.")
        say(f"This stores {len(old.values):,} values readable again, for going back to the code from before encryption.")
        if old.rest.get("helper_links"):
            say("The older code has no family helpers. Nobody can look at another home's score any more.")
        if old.rest.get("device_apps"):
            say("The older code doesn't look at app versions. They're lost here, and come back with a computer's next report after an update.")
        if old.rest.get("page_counts") or any(row.get("country") for row in old.rest.get("workspace_settings", ())):
            say("The older code doesn't know your country, or how often pages are opened. Both are lost.")
        if old.rest.get("certificate_watches"):
            say("The older code can't watch certificates. Which ones to watch is lost.")
        if old.rest.get("leavings"):
            say("The older code has no leaving checklists. They're lost.")
        if old.rest.get("calendar_items"):
            say("The older code has no security calendar. Its dates are lost.")
        if old.rest.get("guide_progress"):
            say("The older code has no Guides page. Which steps people did there is lost.")
        if old.rest.get("breach_watches"):
            say("The older code has no breach alerts. The addresses people watched are lost; nothing is sent out for them any more.")
        if old.rest.get("online_accounts"):
            say("The older code has no Accounts page. The list of accounts there is lost. The accounts themselves aren't touched.")
        if TABLES_SINCE & old.rest.keys():
            say("Newer versions also remember who has confirmed their email address. That's lost: people would confirm again. "
                "So is anyone's saved progress in \"I think I got hacked\".")
        say("Nothing else you've added since is lost. Security Hub won't start again until you've switched to that code.")
        if ask("Type UNDO to go on: ").strip() != "UNDO":
            say("Nothing was changed.")
            return 1
        # Not "pre-upgrade": that would take over from the backup made before encryption (backup.way_back).
        say(f"Backup saved first: {backup.create_backup('pre-restore').path}")
        try:
            swap_in_undone(real, old)
        except BaseException as error:  # Ctrl+C too
            if backup.read_revision(real) != BEFORE:
                say(f"It failed: {error or 'stopped'}")
                say("Your database wasn't changed: the work was done on a copy, and that copy was thrown away.")
                return 1
            say(f"Encryption was undone, but then this went wrong: {error or 'stopped'}.")
        finally:
            backup.engine.dispose()
    say(f"Done. {len(old.values):,} values are stored readable again.")
    say("Next, before you start Security Hub, switch to the code from before encryption, from the project folder:")
    say(f"  git switch --detach {CODE_BEFORE}")
    say("Then build its web interface and start it: see \"Going back to before encryption\" in docs/GUIDE.md.")
    return 0
