"""How well the listed online accounts are protected, 0-100. A tenth of it counts in the security score.

Each account can earn:

    Two-step sign-in   3   app, key or passkey: all. Text message, or on without
                           knowing which kind: 60%. A code by email: half. Off: none.
    Recovery details   1   a recovery email or phone that works
    Recovery codes     1   saved somewhere safe. Only asked once two-step is on

"I don't know yet" is left out altogether, so not having checked costs nothing.
Very important accounts weigh 3 times as much as less important ones, and the
others twice as much.

There's no number until two-step sign-in is answered for three accounts: one
well-protected account says nothing about the rest.

The answers are encrypted and may differ per person, so only this one number
leaves here: everyone in the workspace sees the points, as with the network.
"""

from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models, sealing

NEEDED = 3
TWO_STEP_POINTS = 3
TWO_STEP = {"app": 1.0, "key": 1.0, "text": 0.6, "on": 0.6, "email": 0.5, "no": 0.0}
WEIGHT = {"high": 3, "normal": 2, "low": 1}


def work_out(accounts: Iterable[dict]) -> int | None:
    """The score for these accounts' details, or None while too little is known."""
    earned = possible = answered = 0
    for account in accounts:
        weight = WEIGHT[account["importance"]]
        two_step = account["two_step"]
        answers = [(1, account["recovery"])]
        if two_step in TWO_STEP:
            answered += 1
            earned += weight * TWO_STEP_POINTS * TWO_STEP[two_step]
            possible += weight * TWO_STEP_POINTS
            if two_step != "no":
                answers.append((1, account["codes_saved"]))
        for points, answer in answers:
            if answer != "unknown":
                earned += weight * points * (answer == "yes")
                possible += weight * points
    return round(100 * earned / possible) if answered >= NEEDED else None


def read(db: Session) -> dict[int, dict]:
    """Each account's details, by its number. One that can't be read is left out."""
    found = {}
    for account in db.scalars(select(models.OnlineAccount)):
        try:
            found[account.id] = account.details
        except sealing.Unreadable as error:
            sealing.log_unreadable(error)
    return found


def latest(db: Session) -> int | None:
    """This workspace's score as things are now."""
    return work_out(read(db).values())
