"""The key that will encrypt sensitive data (step 7; see sealing.py). Nothing is encrypted with it yet.

At home it's a file that only this account can read, outside the project, so it
doesn't travel with the database, the backups or the repository:

    Mac      ~/Library/Application Support/Security Hub/data.key
    Windows  %LOCALAPPDATA%\\Security Hub\\data.key
    Linux    ~/.local/share/security-hub/data.key

The first start makes it. On a shared server (SECURITY_HUB_HOSTED) it must come
from the environment, in SECURITY_HUB_DATA_KEY, and is never made automatically.
For a throwaway copy, set SECURITY_HUB_DATA_KEY_FILE to a file of its own.

When the key has been changed, older ones stay next to it, each in a file named
after its fingerprint (data.key.<fingerprint>): backups made before the change
still need them. A new key waits in data.key.new until its saved copy has been
checked. On a shared server, older keys go in SECURITY_HUB_OLD_DATA_KEYS.

The key itself must never be printed, logged, put in an error message or sent
in a response. Only its fingerprint may be shown: it identifies the key, and
the key can't be worked out from it.

A key is written like this, and the checksum catches a bad copy:

    SHKEY-<label>-<version>-<52 letters and digits>-<checksum>
"""

import base64
import binascii
import hashlib
import hmac
import json
import os
import re
import secrets
import stat
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path


KEY_BYTES = 32
KEY_VARIABLE = "SECURITY_HUB_DATA_KEY"
OLD_KEYS_VARIABLE = "SECURITY_HUB_OLD_DATA_KEYS"
FILE_VARIABLE = "SECURITY_HUB_DATA_KEY_FILE"
ALLOW_TEST_KEYS = "SECURITY_HUB_ALLOW_TEST_KEYS"

LABELS = ("mac", "windows", "linux", "hosted", "test")
_FINGERPRINT = r"[0-9A-F]{4}(?:-[0-9A-F]{4}){3}"
_KEY_TEXT = re.compile(rf"SHKEY-({'|'.join(LABELS)})-([1-9][0-9]{{0,5}})-([A-Z2-7]{{52}})-([0-9A-F]{{8}})")

COPY_COMMAND = "python -m app.manage key copy"
CHECK_COMMAND = "python -m app.manage key check"
CHANGE_COMMAND = "python -m app.manage key rotate"
FOUND_COMMAND = "python -m app.manage key found"
LOST_COMMAND = "python -m app.manage key lost"
# Said wherever a fingerprint is shown to someone handling their key.
NOT_THE_KEY = "This is not your key. It's safe to share."


def hosted() -> bool:
    from . import tenancy  # not at the top: tenancy needs the models, which need this file

    return tenancy.hosted()


class DataKeyError(RuntimeError):
    """A problem with the key, in words safe to show: never any part of the key."""


class DataKeyMissing(DataKeyError):
    pass


@dataclass(frozen=True)
class DataKey:
    label: str
    version: int
    material: bytes = field(repr=False)  # never in a log or a traceback

    @property
    def fingerprint(self) -> str:
        """Such as 7F3A-91C2-04DE-B815. Safe to show and store."""
        mac = hmac.new(self.material, b"security-hub data key fingerprint 1", hashlib.sha256)
        digits = mac.hexdigest()[:16].upper()
        return "-".join(digits[start:start + 4] for start in range(0, 16, 4))

    def text(self) -> str:
        """The key itself, as it's saved. Only for the key file and the clipboard."""
        body = f"SHKEY-{self.label}-{self.version}-{base64.b32encode(self.material).decode().rstrip('=')}"
        return f"{body}-{_checksum(body)}"


def _checksum(body: str) -> str:
    return hashlib.sha256(body.encode()).hexdigest()[:8].upper()


def new_key(label: str, version: int = 1) -> DataKey:
    return DataKey(label, version, secrets.token_bytes(KEY_BYTES))


def parse(text: str) -> DataKey:
    """Read a key as text() writes it. Spaces and line breaks around it are ignored."""
    match = _KEY_TEXT.fullmatch(text.strip())
    if match is None:
        raise DataKeyError("That isn't a complete Security Hub data key. It starts with SHKEY- and is one long line.")
    label, version, material, checksum = match.groups()
    if not hmac.compare_digest(_checksum(match[0].rpartition("-")[0]), checksum):
        raise DataKeyError("That key has a mistake in it: a character is wrong or missing.")
    try:
        key = DataKey(label, int(version), base64.b32decode(material + "===="))
    except binascii.Error:
        raise DataKeyError("That key has a mistake in it: a character is wrong or missing.") from None
    if label == "test" and os.getenv(ALLOW_TEST_KEYS) != "1":
        raise DataKeyError("That key was made for tests, and can't be used with real data.")
    return key


# -----------------------------------------
# Where it lives
# -----------------------------------------

def _home_label() -> str:
    return {"darwin": "mac", "win32": "windows"}.get(sys.platform, "linux")


def key_path() -> Path:
    if chosen := os.getenv(FILE_VARIABLE, "").strip():
        return Path(chosen).expanduser().absolute()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Security Hub" / "data.key"
    if sys.platform == "win32":
        base = os.getenv("LOCALAPPDATA")
        return (Path(base) if base else Path.home() / "AppData" / "Local") / "Security Hub" / "data.key"
    base = os.getenv("XDG_DATA_HOME")
    return (Path(base) if base else Path.home() / ".local" / "share") / "security-hub" / "data.key"


def from_environment() -> bool:
    return bool(os.getenv(KEY_VARIABLE, "").strip())


def _from_variable(name: str, text: str) -> DataKey:
    try:
        key = parse(text)
    except DataKeyError as error:
        raise DataKeyError(f"{name} can't be used. {error}") from None
    if hosted() and key.label not in ("hosted", "test"):
        raise DataKeyError(f"{name} holds a key made for a computer at home. A shared server needs its own.")
    return key


def load() -> DataKey:
    """The key this copy uses. DataKeyMissing if there isn't one."""
    if from_environment():
        return _from_variable(KEY_VARIABLE, os.environ[KEY_VARIABLE])
    if hosted():
        raise DataKeyMissing(f"A shared server needs its data key in {KEY_VARIABLE}. It isn't set.")

    return _read(key_path())


def _read(path: Path) -> DataKey:
    try:
        saved = path.read_bytes()
    except FileNotFoundError:
        raise DataKeyMissing(f"There's no data key at {path}.") from None
    except OSError as error:
        raise DataKeyError(f"The data key at {path} can't be read: {error.strerror}.") from None
    try:
        return parse(saved.decode("ascii", errors="replace"))
    except DataKeyError as error:
        raise DataKeyError(f"The data key at {path} can't be used. {error}") from None


def create() -> DataKey:
    """Make this computer's key. Never replaces a file that's already there."""
    key = new_key(_home_label())
    try:
        _save(key, key_path())
    except FileExistsError:
        return load()  # another start made it a moment ago
    return key


def _save(key: DataKey, path: Path) -> None:
    """Write a key to a new, private file. FileExistsError if there's one already."""
    created = False
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        created = True
        with os.fdopen(descriptor, "w", encoding="ascii") as file:
            file.write(key.text() + "\n")
            file.flush()
            os.fsync(file.fileno())
    except FileExistsError:
        raise
    except OSError as error:
        if created:
            path.unlink(missing_ok=True)  # never leave half a key behind
        raise DataKeyError(f"A data key couldn't be saved at {path}: {error.strerror}.") from None
    _skip_in_time_machine(path)


def _skip_in_time_machine(path: Path) -> None:
    """A Time Machine disk would otherwise hold the key next to the database."""
    if sys.platform != "darwin":
        return
    try:
        subprocess.run(["/usr/bin/tmutil", "addexclusion", str(path)], capture_output=True, timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        pass  # the key still works


def make_private(path: Path) -> bool:
    """Let only this account read a file. True if others could until now."""
    if os.name != "posix":
        return False
    try:
        mode = stat.S_IMODE(path.stat().st_mode)
        if not mode & 0o077:
            return False
        os.chmod(path, mode & 0o700)
    except OSError:
        return False
    return True


# -----------------------------------------
# More than one key (after changing it)
# -----------------------------------------

def waiting_path() -> Path:
    """Where a new key waits until its saved copy has been checked."""
    return key_path().with_name(key_path().name + ".new")


def _older_paths() -> list[Path]:
    path = key_path()
    name = re.compile(re.escape(path.name) + rf"\.{_FINGERPRINT}")
    try:
        return sorted(item for item in path.parent.iterdir() if name.fullmatch(item.name))
    except OSError:
        return []


def available() -> tuple[list[DataKey], list[str]]:
    """Every key here, the one in use first, and what's wrong with any that can't be read."""
    keys, problems = [], []

    def add(read, *arguments) -> None:
        try:
            key = read(*arguments)
        except DataKeyMissing as error:
            if read is load:
                problems.append(str(error))
        except DataKeyError as error:
            problems.append(str(error))
        else:
            if key not in keys:
                keys.append(key)

    add(load)
    for text in re.split(r"[\s,]+", os.getenv(OLD_KEYS_VARIABLE, "").strip()):
        if text:
            add(_from_variable, OLD_KEYS_VARIABLE, text)
    if not from_environment() and not hosted():
        for path in (waiting_path(), *_older_paths()):
            add(_read, path)
    return keys, problems


def waiting() -> DataKey | None:
    """The new key, while a change of key isn't finished."""
    try:
        return _read(waiting_path())
    except DataKeyMissing:
        return None


def make_waiting(version: int) -> DataKey:
    key = new_key(_home_label(), version)
    _save(key, waiting_path())
    return key


def keep(key: DataKey) -> Path:
    """Keep a key next to the one in use, under its fingerprint. Fine if it's there already."""
    path = key_path().with_name(f"{key_path().name}.{key.fingerprint}")
    try:
        _save(key, path)
    except FileExistsError:
        if _read(path) != key:
            raise DataKeyError(f"{path} holds something else. Nothing was replaced.") from None
    return path


def put_in_use(key: DataKey) -> None:
    """Make this the key in data.key. Whatever was there is kept first.

    Each step is one move or one new file, so stopping anywhere leaves every
    key in some file, and running it again finishes the job.
    """
    path = key_path()
    checked = was_checked(key)
    try:
        now = load()
    except DataKeyMissing:
        now = None
    except DataKeyError:
        # Not a key we can read. Keep it anyway: it may hold most of one.
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        os.replace(path, path.with_name(f"{path.name}.unreadable-{stamp}"))
        now = None

    if now is None:
        _save(key, path)
    elif now != key:
        keep(now)
        beside = path.with_name(path.name + ".moving")
        beside.unlink(missing_ok=True)  # left by a stop just here; its key is still in its own file
        _save(key, beside)
        os.replace(beside, path)
        _skip_in_time_machine(path)
    if waiting() == key:
        waiting_path().unlink()
    if checked:
        remember_checked(key)


# -----------------------------------------
# Is there a saved copy?
# -----------------------------------------

def _record_path(name: str = "") -> Path:
    path = key_path()
    return path.with_name(path.name + name + ".checked")


def remember_checked(key: DataKey) -> None:
    """Note that someone's saved copy of this key was checked. Holds only the fingerprint."""
    # A new key gets a record of its own, so the key still in use keeps counting as checked.
    is_waiting = waiting() == key
    record = {"fingerprint": key.fingerprint, "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    path = _record_path(".new" if is_waiting else "")
    try:
        path.write_text(json.dumps(record) + "\n", encoding="utf-8")
    except OSError as error:
        raise DataKeyError(f"Your copy is right, but that couldn't be noted at {path}: {error.strerror}.") from None
    make_private(path)
    if not is_waiting:
        _record_path(".new").unlink(missing_ok=True)


def was_checked(key: DataKey) -> bool:
    for name in ("", ".new"):
        try:
            record = json.loads(_record_path(name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(record, dict) and record.get("fingerprint") == key.fingerprint:
            return True
    return False


def works(key: DataKey) -> bool:
    """Encrypt and decrypt a made-up value, to prove the encryption package works here."""
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    nonce, sample, place = secrets.token_bytes(12), secrets.token_bytes(32), b"key check"
    try:
        return AESGCM(key.material).decrypt(nonce, AESGCM(key.material).encrypt(nonce, sample, place), place) == sample
    except InvalidTag:
        return False


# -----------------------------------------
# When the site starts
# -----------------------------------------

def prepare(encrypted: bool = False) -> list[str]:
    """Make the key if there isn't one. Returns notes for the start-up messages.

    Never stops the site. If encryption is on, sealing.why_not_ready() has
    already made sure that the right key is here, so none is ever made then.
    """
    notes = []
    fine = "" if encrypted else " Nothing is encrypted yet, so the site still works."
    try:
        try:
            key = load()
        except DataKeyMissing as missing:
            if hosted():
                return [f"NOTE: {missing}{fine}"]
            if encrypted or _record_path().exists():
                # There was a key here, and someone saved a copy. Don't quietly start another.
                return [
                    f"WARNING: {missing} There was one before. Put your saved copy back in that file.{fine}",
                ]
            key = create()
            notes.append(f"Made a data key for this computer: {key_path()}")
        if not from_environment():
            if make_private(key_path()):
                notes.append("The data key could be read by other accounts on this computer. Now only yours can.")
            if not was_checked(key):
                notes.append("BACK UP YOUR DATA KEY. Without it, encrypted data can't be read again.")
                notes.append(f"In another terminal, from backend/ with its venv active: {COPY_COMMAND}")
    except DataKeyError as error:
        notes.append(f"WARNING: {error}{fine}")
    return notes
