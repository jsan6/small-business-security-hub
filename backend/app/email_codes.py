"""Codes sent by email: 8 digits that work once, for 15 minutes, with 5 tries.

Used to confirm that an address is yours, or a new one before it replaces it
(email_address_api.py), to reset a forgotten password (password_reset_api.py),
and before another address of yours is watched for data breaches (breach_watch.py).

The code itself is never stored, logged or shown by the site. The database holds
an HMAC of it, made with the data key. There are only 100 million codes, so a
plain hash could be undone by trying them all; without the key, this one can't.
What the code is for goes into it too: the purpose, account, row, address, and
whether emails were really being sent. So a hash copied to another row, a code
for an address that has changed since, or one that was only caught on this
computer, doesn't fit.

The code is made in the background, right before it's sent (outbox.py).
"""

import hashlib
import hmac
import json
import logging
import re
import secrets
from datetime import datetime, timedelta, timezone
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from . import data_key, email_sender, models, outbox
from .security import LoginLimiter, plain_email
from .tenancy import unscoped

logger = logging.getLogger("security_hub.email")

DIGITS = 8
LIFETIME = timedelta(minutes=15)
TRIES = 5

CONFIRM = "confirm"
RESET = "reset"
CHANGE = "change"
WATCH = "watch"

# Emails with a code, for one account: 4 an hour and 8 a day.
hourly_limiter = LoginLimiter(window_seconds=60 * 60, max_per_email=4, max_per_client=10)
daily_limiter = LoginLimiter(window_seconds=24 * 60 * 60, max_per_email=8, max_per_client=100)

NOT_8_DIGITS = "The code is 8 digits."
RAN_OUT = "That code has run out. Ask for a new one."
NO_TRIES_LEFT = "Too many wrong codes. Ask for a new one."

# Rows whose email couldn't be sent, so the page can say so. Only for people who are signed in.
_not_sent: set[int] = set()


# -----------------------------------------
# Is the address confirmed?
# -----------------------------------------

def confirmed(user: models.User) -> bool:
    """A code that was caught on this computer, instead of sent, stops counting once email is set up."""
    if user.email_confirmed_at is None:
        return False
    return not user.email_confirmed_locally or email_sender.catching()


def proven(user: models.User) -> bool:
    """Confirmed with an email that really went there. For anything that leaves this computer, or that others rely on."""
    return user.email_proven


CONFIRM_FIRST = "Confirm your email address first, on the Account page."
CANT_CONFIRM = "This needs a confirmed email address, and this Security Hub can't send email yet. Whoever runs it can set that up."


def why_not_proven(user: models.User) -> str | None:
    """What to say to someone whose address isn't proven. None: it is."""
    if proven(user):
        return None
    return CONFIRM_FIRST if email_sender.delivery() == "sent" and plain_email(user.email) else CANT_CONFIRM


# -----------------------------------------
# The code
# -----------------------------------------

def keyed(name: str, value: list) -> str:
    key = hmac.digest(data_key.load().material, f"security-hub {name} 1".encode(), "sha256")
    return hmac.new(key, json.dumps(value).encode(), hashlib.sha256).hexdigest()


def _hash(row: models.EmailCode, address: str, code: str) -> str:
    return keyed("emailed code", [row.purpose, row.user_id, row.id, address, email_sender.catching(), code])


def new_code() -> str:
    return f"{secrets.randbelow(10 ** DIGITS):0{DIGITS}}"


def reference(row: models.EmailCode) -> str:
    """Such as K7. On the page and in the email, to tell a new email from an older one. Not a secret."""
    number = int(hashlib.sha256(f"email reference {row.id}".encode()).hexdigest()[:8], 16)
    letters = "ABCDEFGHJKLMNPRTUVWXYZ"  # none that look like a digit
    return f"{letters[number % len(letters)]}{2 + number // len(letters) % 8}"


def tidy(typed: str) -> str | None:
    """The 8 digits, without spaces or dashes. None if that isn't what was typed."""
    digits = re.sub(r"[\s-]", "", typed)
    return digits if re.fullmatch(rf"[0-9]{{{DIGITS}}}", digits) else None


def _now() -> datetime:
    return models.utc_now()


def _usable():
    return (models.EmailCode.used_at.is_(None), models.EmailCode.expires_at > _now())


# -----------------------------------------
# Asking for one
# -----------------------------------------

def retry_after(user: models.User, client: str) -> int:
    """Seconds until this account can be sent another; 0 for now."""
    key = f"user:{user.id}"
    return max(hourly_limiter.retry_after(key, client), daily_limiter.retry_after(key, client))


def count(user: models.User, client: str) -> None:
    for limiter in (hourly_limiter, daily_limiter):
        limiter.record_failure(f"user:{user.id}", client)


def start(db: Session, user: models.User, purpose: str, new_address: str | None = None) -> models.EmailCode:
    """A new row, and any earlier one for the same thing stops working. Commit, then call send()."""
    now = _now()
    stop(db, user, purpose)
    row = models.EmailCode(purpose=purpose, user_id=user.id, new_address=new_address, created_at=now,
                           expires_at=now + LIFETIME, tries_left=TRIES)
    db.add(row)
    db.flush()
    return row


def stop(db: Session, user: models.User, purpose: str) -> None:
    """Codes for this no longer work. The caller commits."""
    # Not deleted yet: SQLite would give the new row the same number, and emails on their way go by number.
    db.execute(update(models.EmailCode).where(
        models.EmailCode.user_id == user.id, models.EmailCode.purpose == purpose, models.EmailCode.used_at.is_(None),
    ).values(used_at=_now()).execution_options(synchronize_session=False))


def start_confirming(db: Session, user: models.User, client: str) -> int | None:
    """For a new account, before it's saved: a row to send() afterwards, or None if emails can't be sent."""
    if email_sender.mode() == "off" or retry_after(user, client):
        return None
    count(user, client)
    return start(db, user, CONFIRM).id


def send(number: int | None) -> None:
    """Make the code and send it, in the background."""
    _not_sent.discard(number)
    if number is not None and not outbox.outbox.put(lambda: _make(number), outbox.CODE, lambda _why: _not_sent.add(number)):
        _not_sent.add(number)


def _make(number: int) -> EmailMessage | None:
    from .database import SessionLocal  # when it runs, not when this is loaded: tests swap it

    with SessionLocal() as db, unscoped(db):
        row = db.scalar(select(models.EmailCode).where(models.EmailCode.id == number, *_usable()))
        user = db.get(models.User, row.user_id) if row is not None and row.user_id is not None else None
        if user is None or not user.is_active:
            return None
        to = row.new_address if row.purpose in (CHANGE, WATCH) else user.email
        if row.purpose == CHANGE and db.scalar(select(models.User.id).where(models.User.email == to)) is not None:
            # Only whoever reads that mailbox is told. The page says the same as always.
            return _message(to, "This email address already has a Security Hub account", _TAKEN_TEXT)
        code = new_code()
        text = {CHANGE: _change_text, WATCH: _watch_text}.get(row.purpose, _confirm_text)(row, code)
        message = _message(to, "Confirm your email for Security Hub", text)
        row.code_hash = _hash(row, to, code)
        db.commit()
    return message


def _message(to: str, subject: str, text: str) -> EmailMessage:
    """Plain text, with no links, pictures or names."""
    sender = email_sender.settings().sender
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = sender or Address("Security Hub", "security-hub", "localhost")
    message["Date"] = format_datetime(datetime.now(timezone.utc))
    message["Message-ID"] = make_msgid(domain=sender.domain if sender else "localhost")
    email_sender.address_to(message, to)
    message.set_content(text)
    return message


def _code_lines(row: models.EmailCode, code: str, where: str = "") -> str:
    return (f"Your code is: {code}\n\n"
            f"Request {reference(row)}, made at {row.created_at:%H:%M} UTC. It works for 15 minutes from when you asked{where}.\n")


DONT_SHARE = ("Don't share this code. Nobody from Security Hub will ask you for it, "
              "and we will never ask for your password.\n")


def _confirm_text(row: models.EmailCode, code: str) -> str:
    return (f"{_code_lines(row, code)}\n"
            "Type it on the Account page in Security Hub, to confirm that this address is yours.\n\n"
            "Didn't ask for this? Ignore this email. Someone may have typed your address by mistake.\n\n"
            f"{DONT_SHARE}")


def _change_text(row: models.EmailCode, code: str) -> str:
    return (f"{_code_lines(row, code)}\n"
            "Someone wants to use this address for their Security Hub account. If that's you, type the code on the "
            "Account page.\n\n"
            "Didn't ask for this? Ignore this email, and nothing will change.\n\n"
            f"{DONT_SHARE}")


def _watch_text(row: models.EmailCode, code: str) -> str:
    return (f"{_code_lines(row, code)}\n"
            "Someone wants Security Hub to tell them when this address appears in a data breach. If that's you, type the code "
            "on the Online accounts page.\n\n"
            "Didn't ask for this? Ignore this email, and nothing will happen.\n\n"
            f"{DONT_SHARE}")


_TAKEN_TEXT = ("Someone asked to use this address for another Security Hub account. It already has an account of its own, "
               "so it can't be used for a second one. Nothing has changed.\n\n"
               "If that was you, choose another address. If it wasn't, there's nothing to do.\n")


def forget(db: Session, user_id: int, everything: bool = False) -> None:
    """The password or address changed, so codes for changing them stop working. The caller commits.

    everything: also one for confirming the address, because that's the old one now."""
    db.execute(delete(models.EmailCode).where(
        models.EmailCode.user_id == user_id, everything or models.EmailCode.purpose != CONFIRM,
    ).execution_options(synchronize_session=False))


def tell_password_changed(user: models.User) -> None:
    """After it was saved. Only to a confirmed address: another could be a stranger's."""
    if not confirmed(user) or not plain_email(user.email):
        return
    to, when = user.email, _now()
    outbox.outbox.put(lambda: _message(to, "Your Security Hub password was changed", (
        f"The password for your Security Hub account was changed on {when.day} {when:%B %Y} at {when:%H:%M} UTC.\n\n"
        "If that was you, there's nothing to do.\n\n"
        "If it wasn't: open Security Hub the way you always do, choose \"Forgot your password?\" and set a new one. "
        "Change the password of your email account too, because someone else may be reading it. "
        "Then tell whoever runs your Security Hub.\n")))


def tell_signed_out_others(user: models.User) -> None:
    """After it was done. Needs no password, so the person should hear about it."""
    if not confirmed(user) or not plain_email(user.email):
        return
    to, when = user.email, _now()
    outbox.outbox.put(lambda: _message(to, "Your Security Hub account was signed out on other devices", (
        f"Someone who is signed in to your Security Hub account signed out every other device on {when.day} "
        f"{when:%B %Y} at {when:%H:%M} UTC.\n\n"
        "If that was you, there's nothing to do.\n\n"
        "If it wasn't: open Security Hub the way you always do, sign in, and change your password. "
        "That signs out every other device too.\n\n"
        "We will never ask for your password.\n")))


def tell_address_changed(old: str) -> None:
    """After it was saved, to the address that was replaced, confirmed or not: it's the only one that
    can warn the person if this wasn't them. It says nothing about the account or the new address."""
    if not plain_email(old):
        return
    when = _now()
    outbox.outbox.put(lambda: _message(old, "Your Security Hub email address was changed", (
        f"Your Security Hub account now uses a different email address. This was changed on {when.day} {when:%B %Y} "
        f"at {when:%H:%M} UTC. This address no longer works for signing in.\n\n"
        "If that was you, there's nothing to do.\n\n"
        "If it wasn't, contact your workspace's owner or whoever runs your Security Hub right away. "
        "They can put your address back.\n\n"
        "We will never ask for your password.\n")))


# -----------------------------------------
# Typing it in
# -----------------------------------------

class Wrong(Exception):
    """The code can't be accepted. The message is for the person."""


def waiting(db: Session, user: models.User, purpose: str) -> models.EmailCode | None:
    """The code this person can still type in."""
    return db.scalar(
        select(models.EmailCode)
        .where(models.EmailCode.user_id == user.id, models.EmailCode.purpose == purpose, *_usable())
        .order_by(models.EmailCode.id.desc()).limit(1)
    )


def was_not_sent(row: models.EmailCode) -> bool:
    return row.id in _not_sent


def spend(db: Session, row: models.EmailCode | None, address: str, typed: str,
          keep: timedelta | None = None, hint: str = "") -> None:
    """Use up the code, or raise Wrong. The caller commits what the code was for.

    keep: how long its row is needed afterwards. hint: added when the code is wrong.

    A try is taken before the code is looked at, in one statement, so sending
    many guesses at the same moment gives nobody more than 5.
    """
    code = tidy(typed)
    if code is None:
        raise Wrong(NOT_8_DIGITS)  # a slip, not a guess
    if row is None:
        raise Wrong(RAN_OUT)

    this = models.EmailCode.id == row.id
    taken = db.execute(
        update(models.EmailCode).where(this, models.EmailCode.tries_left > 0, *_usable())
        .values(tries_left=models.EmailCode.tries_left - 1).execution_options(synchronize_session=False)
    ).rowcount
    db.commit()  # the try counts, whatever happens next
    current = db.scalar(select(models.EmailCode).where(this).execution_options(populate_existing=True))
    if current is None:
        raise Wrong(RAN_OUT)
    if not taken:
        raise Wrong(NO_TRIES_LEFT if current.tries_left <= 0 else RAN_OUT)

    expected = _hash(current, address, code)  # even if there's nothing to compare it with, to take as long
    if not hmac.compare_digest(current.code_hash or "", expected):
        left = current.tries_left
        raise Wrong(f"That code isn't right. {left} {'try' if left == 1 else 'tries'} left.{hint}" if left else NO_TRIES_LEFT)

    used = db.execute(
        update(models.EmailCode).where(this, *_usable())
        .values(used_at=_now(), expires_at=current.expires_at if keep is None else _now() + keep)
        .execution_options(synchronize_session=False)
    ).rowcount
    if used != 1:  # the same code, a moment earlier
        db.rollback()
        raise Wrong(RAN_OUT)


# -----------------------------------------
# Tidying up
# -----------------------------------------

def clean_up() -> int:
    """Delete the rows that have run out. Runs hourly."""
    from .database import SessionLocal

    with SessionLocal() as db:
        old = list(db.scalars(select(models.EmailCode.id).where(models.EmailCode.expires_at <= _now())))
        db.execute(delete(models.EmailCode).where(models.EmailCode.id.in_(old)))
        db.commit()
    _not_sent.difference_update(old)
    return len(old)


def reset() -> None:
    """For tests."""
    _not_sent.clear()
    hourly_limiter.reset()
    daily_limiter.reset()
