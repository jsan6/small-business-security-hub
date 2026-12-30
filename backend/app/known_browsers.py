"""Remembering which accounts have signed in on a browser.

It allows only one thing: a few more "Forgot your password?" emails for those
accounts (password_reset_api.py). A stranger can use up an account's usual
limit, and this keeps that from shutting out the person it belongs to. It
never signs anyone in, and no page shows it.

The cookie holds account numbers and a date, signed with a key made from the
data key. When the data key changes, older cookies stop counting until that
person signs in again.
"""

import hmac
import re
from datetime import timedelta

from fastapi import Request, Response

from . import data_key, email_codes, models
from .security import COOKIE_SECURE

COOKIE = "sh_known"
KEPT = timedelta(days=180)
MOST = 5  # accounts in one browser
_SHAPE = re.compile(r"([0-9]{1,18}(?:-[0-9]{1,18})*)\.([0-9]{1,12})\.([0-9a-f]{64})")


def _signature(accounts: str, until: str) -> str:
    return email_codes.keyed("known browser", [accounts, until])


def accounts(request: Request) -> list[int]:
    """Empty if the cookie isn't ours, is too old, or was made with another data key."""
    found = _SHAPE.fullmatch(request.cookies.get(COOKIE, ""))
    if found is None or int(found[2]) <= models.utc_now().timestamp():
        return []
    try:
        ours = hmac.compare_digest(_signature(found[1], found[2]), found[3])
    except data_key.DataKeyError:
        return []
    return [int(number) for number in found[1].split("-")] if ours else []


def remember(request: Request, response: Response, user: models.User) -> None:
    """After signing in."""
    numbers = "-".join(map(str, [user.id, *(number for number in accounts(request) if number != user.id)][:MOST]))
    until = str(int((models.utc_now() + KEPT).timestamp()))
    try:
        value = f"{numbers}.{until}.{_signature(numbers, until)}"
    except data_key.DataKeyError:
        return  # signing in works without it
    response.set_cookie(COOKIE, value, max_age=int(KEPT.total_seconds()), httponly=True, secure=COOKIE_SECURE,
                        samesite="lax", path="/")
