"""Emails that were caught instead of sent (EMAIL_MODE=catch, the default at home).

Each one is a file in a private folder next to the data key, which only this
account can read. Nothing leaves the computer. `manage show-emails` shows them.

There's no web page for them on purpose: they can hold codes, and the site may
be open to everyone on the same network. Whoever can read these files can also
read the database and run `manage reset-password`, so they give away nothing new.

They're deleted after an hour: when the next one is caught, when they're shown,
and by the site's hourly job.
"""

import os
import re
import secrets
import time
from email import message_from_bytes, policy
from email.message import EmailMessage
from pathlib import Path

from . import data_key

FOLDER_VARIABLE = "EMAIL_CATCH_DIR"
KEPT_SECONDS = 60 * 60
MOST = 50  # so a loop somewhere can't fill the disk
_NAME = re.compile(r"\d{16}-[0-9a-f]{8}\.eml")


def folder() -> Path:
    if chosen := os.getenv(FOLDER_VARIABLE, "").strip():
        return Path(chosen).expanduser().absolute()
    return data_key.key_path().with_name("caught-emails")


def _ready() -> Path:
    path = folder()
    if not path.exists():
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        data_key._skip_in_time_machine(path)
    data_key.make_private(path)
    return path


def _files() -> list[Path]:
    """Only files that were made here, oldest first."""
    try:
        return sorted(path for path in folder().iterdir() if _NAME.fullmatch(path.name) and path.is_file())
    except FileNotFoundError:
        return []


def clean_up() -> int:
    """Delete the ones over an hour old, and the oldest if there are too many."""
    files = _files()
    limit = (time.time() - KEPT_SECONDS) * 1_000_000
    old = [path for number, path in enumerate(files) if int(path.name[:16]) < limit or number < len(files) - MOST]
    for path in old:
        path.unlink(missing_ok=True)
    return len(old)


def catch(message: EmailMessage) -> None:
    path = _ready() / f"{int(time.time() * 1_000_000):016d}-{secrets.token_hex(4)}.eml"
    half = path.with_suffix(".part")
    descriptor = os.open(half, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as file:
            file.write(message.as_bytes())
        half.rename(path)  # so nobody sees half of one
    finally:
        half.unlink(missing_ok=True)
    clean_up()


def caught() -> list[EmailMessage]:
    """The ones from the last hour, oldest first."""
    clean_up()
    found = []
    for path in _files():
        try:
            found.append(message_from_bytes(path.read_bytes(), policy=policy.default))
        except FileNotFoundError:
            continue  # deleted just now
    return found


def as_text(message: EmailMessage) -> str:
    body = message.get_body(("plain",))
    lines = [f"{name}: {message[name]}" for name in ("Date", "From", "To", "Subject")]
    text = "\n".join([*lines, "", body.get_content().rstrip() if body else "(no text)"])
    # Nothing in an email may move the cursor or change the terminal's settings.
    return "".join(ch for ch in text if ch == "\n" or ch.isprintable())
