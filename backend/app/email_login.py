"""The email login at home: a private file next to the data key, with the same protections.

It's made by `manage set-email-login`, which asks for the password without
showing it. Only this account can read the file. It's outside the project, so
it can't be committed, it isn't in Security Hub's backups (they hold only the
database), and Time Machine leaves it out. Nothing here ever shows the password.

A shared server doesn't use this file: its settings are environment variables
(email_sender.py). If EMAIL_MODE is set, the environment is used and this file
isn't, so the two are never mixed.
"""

import json
import os
import secrets
from pathlib import Path

from . import data_key

FIELDS = ("SMTP_HOST", "SMTP_PORT", "SMTP_SECURITY", "SMTP_USERNAME", "SMTP_PASSWORD", "SMTP_FROM", "SECURITY_HUB_URL")


class EmailLoginError(RuntimeError):
    """Safe to show: never any part of the file."""


def path() -> Path:
    return data_key.key_path().with_name("email.login")


def exists() -> bool:
    return path().exists()


def load() -> dict[str, str]:
    file = path()
    data_key.make_private(file)  # in case something opened it up
    try:
        found = json.loads(file.read_text(encoding="utf-8"))
    except OSError as error:
        raise EmailLoginError(f"The email login at {file} can't be read: {error.strerror}.") from None
    except ValueError:
        found = None
    if not isinstance(found, dict) or not all(isinstance(found.get(name, ""), str) for name in FIELDS):
        raise EmailLoginError(f"The email login at {file} is damaged. Set it again: python -m app.manage set-email-login")
    return {name: found.get(name, "") for name in FIELDS}


def save(values: dict[str, str]) -> None:
    """Replace the file in one step, so it's never half written or readable by others."""
    file = path()
    half = file.with_name(f"{file.name}.{secrets.token_hex(4)}.part")
    try:
        file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            with os.fdopen(os.open(half, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as out:
                json.dump({name: values.get(name, "") for name in FIELDS}, out)
                out.flush()
                os.fsync(out.fileno())
            os.replace(half, file)
        finally:
            half.unlink(missing_ok=True)
    except OSError as error:
        raise EmailLoginError(f"The email login couldn't be saved at {file}: {error.strerror}.") from None
    data_key._skip_in_time_machine(file)


def forget() -> bool:
    try:
        path().unlink()
    except FileNotFoundError:
        return False
    return True
