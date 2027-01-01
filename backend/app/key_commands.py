"""python -m app.manage key copy | check | rotate | lost | found | for-server. The key is never shown, only its fingerprint.

Nothing typed or pasted shows while either command waits, and anything left
over is thrown away, so it can't land at the shell's prompt (and in its history).
"""

import getpass
import hmac
import select
import signal
import subprocess
import sys
import time
import warnings
from contextlib import contextmanager, nullcontext

from . import backup, data_key, db_lock, key_change, sealing
from .audit import cli_audit
from .database import SessionLocal, engine
from .data_key import NOT_THE_KEY, DataKeyError
from .tenancy import server_wide

CLEAR_AFTER_SECONDS = 60


# -----------------------------------------
# The clipboard (Mac only)
# -----------------------------------------

def _clipboard_supported() -> bool:
    return sys.platform == "darwin"


def _set_clipboard(text: str) -> None:
    try:
        subprocess.run(["/usr/bin/pbcopy"], input=text.encode(), check=True, timeout=10, capture_output=True)
    except (OSError, subprocess.SubprocessError):
        # "from None": the original error can hold what was being copied.
        raise DataKeyError("The clipboard couldn't be used.") from None


def _get_clipboard() -> str:
    try:
        found = subprocess.run(["/usr/bin/pbpaste"], check=True, timeout=10, capture_output=True)
    except (OSError, subprocess.SubprocessError):
        raise DataKeyError("The clipboard couldn't be read.") from None
    return found.stdout.decode(errors="replace")


def _clear_clipboard(key: data_key.DataKey) -> bool:
    """Empty the clipboard, unless something else has been copied since."""
    if not hmac.compare_digest(_get_clipboard().strip().encode(), key.text().encode()):
        return False
    _set_clipboard("")
    return True


@contextmanager
def _hidden_typing():
    """Don't show what's typed or pasted, and throw away what's left of it at the end."""
    try:
        import termios

        terminal = sys.stdin.fileno()
        before = termios.tcgetattr(terminal)
    except (ImportError, AttributeError, OSError, ValueError):  # Windows, or not a terminal
        yield
        return
    except termios.error:
        yield
        return
    hidden = termios.tcgetattr(terminal)
    hidden[3] &= ~(termios.ECHO | termios.ECHONL)
    termios.tcsetattr(terminal, termios.TCSAFLUSH, hidden)
    try:
        yield
    finally:
        termios.tcsetattr(terminal, termios.TCSAFLUSH, before)


def _wait(seconds: float) -> None:
    """Until Enter is pressed, or the time is up."""
    if sys.stdin is not None and sys.stdin.isatty():
        if select.select([sys.stdin], [], [], seconds)[0]:
            sys.stdin.readline()
    else:
        time.sleep(seconds)


def _stop(_signal, _frame):
    raise KeyboardInterrupt


def _chosen(new: bool) -> data_key.DataKey:
    """The key in use, or with --new the one that will replace it."""
    if not new:
        return data_key.load()
    key = data_key.waiting()
    if key is None:
        raise DataKeyError(f"There's no new key waiting. To make one: {data_key.CHANGE_COMMAND}")
    return key


def _lend_clipboard(key: data_key.DataKey, entry: str, note: str = "") -> bool:
    """Put the key on the clipboard until Enter is pressed. True if it was still there to clear."""
    # Closing the window must clear the clipboard too, like Ctrl+C.
    before = {number: signal.signal(number, _stop) for number in (signal.SIGHUP, signal.SIGTERM)}
    try:
        with _hidden_typing():
            try:
                _set_clipboard(key.text())
                print("Your data key is on the clipboard now. It isn't shown here. Don't copy anything from this window.")
                print()
                print("1. Go to your password manager.")
                print(f"2. Make {entry}")
                if note:
                    print(f"   {note}")
                print("3. Paste into its password box. It must start with SHKEY-")
                print("4. Save it.")
                print(f"5. Come back here and press Enter. The clipboard is cleared then, or after {CLEAR_AFTER_SECONDS} seconds.")
                print()
                print("Never paste the key into a chat, an email or a note.")
                print(f"Fingerprint: {key.fingerprint}  ({NOT_THE_KEY})", flush=True)
                _wait(CLEAR_AFTER_SECONDS)
            except KeyboardInterrupt:
                pass
            finally:
                cleared = _clear_clipboard(key)
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)
    return cleared


def _say_cleared(cleared: bool) -> None:
    print("Cleared the clipboard." if cleared else "The clipboard holds something else now, so it was left alone.")


def for_server(version: int = 1) -> int:
    """A new key for a shared server. Only your password manager gets it: nothing here is read, saved or changed."""
    if not _clipboard_supported():
        print("Run this on your Mac, not on the server. It hands you the key on the clipboard, so it's never shown.", file=sys.stderr)
        return 1
    if not sys.stdin.isatty():  # it's checked by pasting it back, which must not show
        print("Run this in a terminal window, where the key can be pasted without showing it.", file=sys.stderr)
        return 1
    key = data_key.new_key("hosted", version)
    unused = "Don't use this key: delete its entry in your password manager. Nothing else has it. Then run this again."
    try:
        _say_cleared(_lend_clipboard(
            key, f'a new entry called "Security Hub data key (server{f" {version}" if version > 1 else ""})".',
            "It's another key than your Mac's. Keep both entries.",
        ))
        print("Now copy the key back from your password manager, to check that it was saved whole.")
        with _hidden_typing():
            saved = data_key.parse(_ask())
        if not hmac.compare_digest(saved.text().encode(), key.text().encode()):
            raise DataKeyError(f"That's a different key: {saved.fingerprint}, not {key.fingerprint}.")
    except KeyboardInterrupt:
        print(f"\nStopped before it was checked. {unused}", file=sys.stderr)
        return 1
    except DataKeyError as error:
        print(f"{error} {unused}", file=sys.stderr)
        return 1
    if _clear_clipboard(key):
        print("Your saved copy is right. Cleared the key from the clipboard.")
    else:
        print("Your saved copy is right.")
    print(f"On the server, put it in the secret setting {data_key.KEY_VARIABLE}. This Mac hasn't kept it.")
    return 0


def copy(new: bool = False) -> int:
    check_command = data_key.CHECK_COMMAND + (" --new" if new else "")
    try:
        key = _chosen(new)
        if data_key.from_environment():
            print(f"This copy's key comes from {data_key.KEY_VARIABLE}. Save it from where you set that.", file=sys.stderr)
            return 1
        if not _clipboard_supported():
            print("Copying works on a Mac only. Open this file, and save its one line in your password manager:")
            print(f"  {data_key.waiting_path() if new else data_key.key_path()}")
            print(f"Then check your copy: {check_command}")
            return 0

        cleared = _lend_clipboard(
            key,
            f'{"a new" if new else "an"} entry called "Security Hub data key (Mac{f" {key.version}" if new else ""})".',
            "Keep the old entry too: backups you already have still need that key." if new else "",
        )
    except DataKeyError as error:
        print(error, file=sys.stderr)
        return 1

    _say_cleared(cleared)
    print(f"Next, copy the key back from your password manager and run: {check_command}")
    return 0


# -----------------------------------------
# Checking a saved copy
# -----------------------------------------

def _ask() -> str:
    """Paste without showing it. Refuses where it would show."""
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            return getpass.getpass("Paste your saved key and press Enter (nothing will show): ")
        except (getpass.GetPassWarning, EOFError):
            raise DataKeyError("Run this in a terminal window, where the key can be pasted without showing it.") from None


def refuse_typed_key(arguments: list[str]) -> bool:
    """True if someone put a key in the command itself. Says so without repeating it."""
    if not any("SHKEY-" in argument.upper() for argument in arguments):
        return False
    print("Don't put the key in the command: this window and your terminal's history now hold it.", file=sys.stderr)
    print("Nothing was done. Clear both, or treat that key as seen by others and ask how to replace it.", file=sys.stderr)
    print(f"To check a saved copy, run this on its own, then paste when it asks: {data_key.CHECK_COMMAND}", file=sys.stderr)
    return True


def check(new: bool = False) -> int:
    try:
        key = _chosen(new)
        with _hidden_typing():  # getpass hides the first line; this also hides and drops anything after it
            saved = data_key.parse(_ask())
        if not hmac.compare_digest(saved.text().encode(), key.text().encode()):
            print("That's a different key.", file=sys.stderr)
            print(f"  The one you pasted: {saved.fingerprint}", file=sys.stderr)
            print(f"  This site's key:    {key.fingerprint}", file=sys.stderr)
            print("Those are fingerprints, not keys. They're safe to share.", file=sys.stderr)
            return 1
        if not data_key.works(saved):
            raise DataKeyError("The key is right, but encryption doesn't work on this computer. Don't go further.")
        if not data_key.from_environment():
            data_key.remember_checked(key)
        print("Your saved copy is right, and it works.")
        print(f"  Fingerprint: {key.fingerprint}")
        print(f"  {NOT_THE_KEY}")
        if _clipboard_supported() and _clear_clipboard(key):
            print("Cleared the key from the clipboard.")
        if new:
            print(f"Now stop Security Hub (Ctrl+C in its window), and run: {data_key.CHANGE_COMMAND}")
    except KeyboardInterrupt:
        print("\nStopped. Nothing was checked.", file=sys.stderr)
        return 1
    except DataKeyError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


# -----------------------------------------
# Changing the key, losing it, and finding it
# -----------------------------------------

ON_SERVER = "On a shared server the keys come from its settings, not from a file."


@contextmanager
def _site_stopped():
    """SQLite: hold the database's lock, so the site can't run or start meanwhile."""
    if not backup.supported():
        yield
        return
    path = backup.database_path()
    with db_lock.hold(path, share_in_process=False):
        db_lock.refuse_if_open_elsewhere(path)
        yield


def _command(work) -> int:
    try:
        return work()
    except KeyboardInterrupt:
        print("\nStopped. Nothing is lost: run the same command again to carry on.", file=sys.stderr)
        return 1
    except (DataKeyError, backup.BackupError, db_lock.DatabaseInUse) as error:
        print(error, file=sys.stderr)
        return 1
    finally:
        sealing.forget_keys()


def _back_up() -> None:
    if backup.supported():
        print(f"Backup saved first: {backup.create_backup('manual').path}")
    else:
        print("This database is backed up by whoever runs its server. Make sure there's a recent backup.")


def _log(action: str, summary: str) -> None:
    with SessionLocal() as db, server_wide(db):
        cli_audit(db).log(f"admin.{action}", f"{summary} from the command line", entity_type="data_key")
        db.commit()


def _report(result: key_change.Moved) -> None:
    print(f"Encrypted again with the key in use: {result.changed:,}. Already done: {result.already:,}.")
    if result.needs_lost_key:
        print(f"Left as they are, because they need a lost key: {result.needs_lost_key:,}.")
    if result.damaged:
        print(f"WARNING: {len(result.damaged):,} couldn't be read, and were left as they are:")
        for where in result.damaged[:20]:
            print(f"  {where}")


def _state():
    """(the row of the key in use or None, whether an earlier change isn't finished)"""
    with engine.connect() as connection:
        return sealing.in_use(connection), len(key_change.open_rows(connection)) > 1


def _the_key(row) -> data_key.DataKey:
    for key in data_key.available()[0]:
        if (key.version, key.fingerprint) == (row.version, row.fingerprint):
            return key
    with SessionLocal() as db:
        raise DataKeyError(sealing.why_not_ready(db))


def _in_environment() -> bool:
    return data_key.from_environment() or data_key.hosted()


def _other_version() -> str | None:
    """What to do about a database this code doesn't match, or None if it does.

    With one that's encrypted, it raises: only code that matches may decide about its key.
    """
    problem = backup.version_problem()
    if problem and backup.site_names_a_key():
        raise backup.BackupError(problem)
    return problem


def rotate() -> int:
    return _command(_rotate)


def _rotate() -> int:
    row, unfinished = _state()
    if row is None:
        raise DataKeyError(sealing.NOT_ON)
    current = _the_key(row)
    if unfinished or (not _in_environment() and data_key.waiting() == current):
        print("Finishing the change of key that was started before.")
        with _site_stopped():
            return _finish_change(current)

    new = _new_key(row)
    if new is None:
        return 1 if _in_environment() else 0
    if not _in_environment() and not data_key.was_checked(new):
        _say_how_to_save()
        return 1
    with _site_stopped():
        _back_up()
        key_change.start_using(engine, new)
        return _finish_change(new)


def _new_key(row) -> data_key.DataKey | None:
    """The key to change to, if it's ready. Otherwise says what to do first."""
    if _in_environment():
        key = data_key.load()
        if key.version > row.version:
            return key
        print(ON_SERVER)
        print(f"1. Put the new key in {data_key.KEY_VARIABLE}. Its version must be higher than {row.version}.")
        print(f"2. Put the key you have now in {data_key.OLD_KEYS_VARIABLE}, so everything can still be read.")
        print(f"3. Restart Security Hub, and run this again: {data_key.CHANGE_COMMAND}")
        return None

    waiting = data_key.waiting()
    if waiting is not None and waiting.version <= row.version:
        data_key.keep(waiting)  # from before a restore, perhaps. Out of the way, but not gone.
        data_key.waiting_path().unlink()
        waiting = None
    if waiting is not None:
        return waiting
    try:
        here = data_key.load()  # newer than the database after restoring an older backup
    except DataKeyError:
        here = None
    if here is not None and here.version > row.version:
        return here
    data_key.make_waiting(key_change.next_version(engine))
    print("Made a new data key. It isn't used yet, and nothing has been changed.")
    _say_how_to_save()
    return None


def _say_how_to_save() -> None:
    print("Save it before it's used:")
    print(f"1. Run: {data_key.COPY_COMMAND} --new")
    print("2. Follow what it says, to put the key in your password manager. Keep your old entry too.")
    print(f"3. Run: {data_key.CHECK_COMMAND} --new")
    print("4. Stop Security Hub (Ctrl+C in its window).")
    print(f"5. Run this again: {data_key.CHANGE_COMMAND}")


def _finish_change(key: data_key.DataKey) -> int:
    result = key_change.finish(engine)
    if not _in_environment():
        data_key.put_in_use(key)
    _report(result)
    with engine.connect() as connection:
        missing = [row.fingerprint for row in key_change.open_rows(connection) if not key_change.is_here(row)]
    if missing:
        print(f"Not finished: some data still needs the key with fingerprint {', '.join(missing)}, and it isn't here.", file=sys.stderr)
        print(f"Put your saved copy back with {data_key.FOUND_COMMAND}, then run this again.", file=sys.stderr)
        return 1
    _log("key_changed", f"Changed the data key to the one with fingerprint {key.fingerprint}")
    print(f"Done. The key in use now has fingerprint {key.fingerprint}. {NOT_THE_KEY}")
    if _in_environment():
        print(f"Keep the old key in {data_key.OLD_KEYS_VARIABLE} for as long as you have backups from before today.")
    else:
        print("Keep the old key in your password manager too: backups from before today need it.")
    return 0


def lost() -> int:
    return _command(_lost)


def _lost() -> int:
    if problem := _other_version():
        return _lost_before_encryption(problem)
    row, _ = _state()
    if row is None:
        raise DataKeyError(sealing.NOT_ON)
    with _site_stopped():
        with engine.connect() as connection:
            missing = [item for item in key_change.open_rows(connection) if not key_change.is_here(item)]
        if not missing:
            print(f"The data key is here ({row.fingerprint}). Nothing was changed.")
            return 1

        if _in_environment():
            new = data_key.load()
            if new.version <= row.version:
                raise DataKeyError(
                    f"{ON_SERVER} Put a new key in {data_key.KEY_VARIABLE}, with a version higher than {row.version}, "
                    "then run this again. Nothing was changed."
                )

        needed = key_change.describe(key_change.count(engine, {item.version for item in missing}))
        print(f"The missing key has fingerprint {', '.join(item.fingerprint for item in missing)}.")
        print("LOOK FOR IT FIRST: your password manager, and any other computer that ran this copy.")
        print(f"If you find it, don't go on. Run this instead: {data_key.FOUND_COMMAND}")
        print()
        print("If you go on, Security Hub starts again with a new key. Nothing is deleted, but these can't be read:")
        for item in needed or ["nothing"]:
            print(f"  {item}")
        print("Two-step sign-in stays on. People sign in with a recovery code, then set it up again.")
        print("Computers and phones stay on your list. Their next check shows as usual.")
        print("If the key turns up later, everything can be read again.")
        print()
        if input("Type LOST to go on without the key: ").strip() != "LOST":
            print("Nothing was changed.")
            return 1

        _back_up()
        if not _in_environment():
            new = _replacement()
            data_key.put_in_use(new)
        key_change.go_on_without(engine, new)
        _log("key_lost", f"Went on without a lost data key ({', '.join(item.fingerprint for item in missing)})")
    print("Done. You can start Security Hub again.")
    if not _in_environment():
        print(f"There's a new data key ({new.fingerprint}). SAVE IT NOW: {data_key.COPY_COMMAND}")
    return 0


def _lost_before_encryption(problem: str) -> int:
    """Nothing here is encrypted yet, so a new key is all that's needed. Never touches the database."""
    try:
        key = data_key.load()
    except data_key.DataKeyMissing:
        if _in_environment():
            raise
        data_key.create()
        print("Nothing is encrypted yet, so nothing is lost. Made a new data key.")
        print(f"Save it: {data_key.COPY_COMMAND}")
        print(f"Then check your copy: {data_key.CHECK_COMMAND}")
        print(problem)
        return 0
    print(f"The data key is here ({key.fingerprint}), and nothing is encrypted yet. Nothing was changed.")
    return 1


def _replacement() -> data_key.DataKey:
    """The new key for after a loss: one that was made but never used, or a new one."""
    with engine.connect() as connection:
        newest = max(row.version for row in sealing.listed(connection))
    unused = [key for key in data_key.available()[0] if key.version > newest]
    if unused:
        return unused[0]
    if (waiting := data_key.waiting()) is not None:
        data_key.keep(waiting)
        data_key.waiting_path().unlink()
    return data_key.make_waiting(key_change.next_version(engine))


def found() -> int:
    return _command(_found)


def _found() -> int:
    if problem := backup.version_problem():
        # Only the key's file: the database isn't this code's to change, or even to read.
        if _in_environment():
            print(ON_SERVER)
        else:
            _put_back_file(_pasted())
        print(problem)
        return 0
    with engine.connect() as connection:
        rows = sealing.listed(connection)
    was_lost = [row for row in rows if row.lost_at is not None]
    with _site_stopped() if was_lost else nullcontext():
        if _in_environment():
            print(f"{ON_SERVER} This uses the ones in {data_key.KEY_VARIABLE} and {data_key.OLD_KEYS_VARIABLE}.")
        elif not any(key_change.is_here(row) for row in was_lost):
            _put_back(rows)
        sealing.forget_keys()

        back = [row for row in was_lost if key_change.is_here(row)]
        if not back:
            if was_lost:
                print(f"Still lost: {', '.join(row.fingerprint for row in was_lost)}.")
            return 1 if was_lost else 0
        _the_key(_state()[0])  # the one in use must be here too
        _back_up()
        _report(key_change.bring_back(engine))
        _log("key_found", f"Brought back a lost data key ({', '.join(row.fingerprint for row in back)})")
    print("Done. What needed that key can be read again. You can start Security Hub.")
    return 0


def _pasted() -> data_key.DataKey:
    with _hidden_typing():
        key = data_key.parse(_ask())
    if _clipboard_supported() and _clear_clipboard(key):
        print("Cleared the key from the clipboard.")
    return key


def _put_back_file(key: data_key.DataKey) -> None:
    """Without knowing which key the data needs: use this one if there's none, and never replace one that works."""
    try:
        here = data_key.load()
    except DataKeyError:
        here = None  # none, or a damaged file, which put_in_use keeps
    if here in (None, key):
        data_key.put_in_use(key)
        data_key.remember_checked(key)
        print(f"{'Put back the' if here is None else 'Already here: the'} data key with fingerprint {key.fingerprint}.")
    else:
        data_key.keep(key)
        print(f"Saved the data key with fingerprint {key.fingerprint} next to the one in use ({here.fingerprint}).")


def _put_back(rows: list) -> None:
    """Ask for a saved key and store it. Never replaces one that's here."""
    key = _pasted()
    current = _state()[0]
    if current is not None and (key.version, key.fingerprint) == (current.version, current.fingerprint):
        data_key.put_in_use(key)
        data_key.remember_checked(key)
        print(f"Put back the data key with fingerprint {key.fingerprint}. You can start Security Hub.")
    else:
        data_key.keep(key)
        print(f"Saved the data key with fingerprint {key.fingerprint} next to the one in use.")
        if (key.version, key.fingerprint) not in {(row.version, row.fingerprint) for row in rows}:
            print("Your data here doesn't use it, but a backup that does can now be restored.")
