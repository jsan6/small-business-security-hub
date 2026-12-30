"""python -m app.manage key copy | check. The key is never shown, only its fingerprint.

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
from contextlib import contextmanager

from . import data_key
from .data_key import NOT_THE_KEY, DataKeyError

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


def copy() -> int:
    try:
        key = data_key.load()
        if data_key.from_environment():
            print(f"This copy's key comes from {data_key.KEY_VARIABLE}. Save it from where you set that.", file=sys.stderr)
            return 1
        if not _clipboard_supported():
            print("Copying works on a Mac only. Open this file, and save its one line in your password manager:")
            print(f"  {data_key.key_path()}")
            print(f"Then check your copy: {data_key.CHECK_COMMAND}")
            return 0

        # Closing the window must clear the clipboard too, like Ctrl+C.
        before = {number: signal.signal(number, _stop) for number in (signal.SIGHUP, signal.SIGTERM)}
        try:
            with _hidden_typing():
                try:
                    _set_clipboard(key.text())
                    print("Your data key is on the clipboard now. It isn't shown here. Don't copy anything from this window.")
                    print()
                    print("1. Go to your password manager.")
                    print('2. Make an entry called "Security Hub data key (Mac)".')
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
    except DataKeyError as error:
        print(error, file=sys.stderr)
        return 1

    print("Cleared the clipboard." if cleared else "The clipboard holds something else now, so it was left alone.")
    print(f"Next, copy the key back from your password manager and run: {data_key.CHECK_COMMAND}")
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


def check() -> int:
    try:
        key = data_key.load()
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
    except KeyboardInterrupt:
        print("\nStopped. Nothing was checked.", file=sys.stderr)
        return 1
    except DataKeyError as error:
        print(error, file=sys.stderr)
        return 1
    return 0
