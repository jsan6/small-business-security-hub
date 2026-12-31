"""How old something is, decided in one place so every page agrees.

Times are stored in UTC, and a person's "today" is a date in their own time
zone. Comparing the two directly is a day out every evening in the Americas,
so ages are worked out from the time that has really passed, in whole days.

Due dates are different: they're calendar dates the person picked, and are
compared with the person's own date.
"""

from datetime import date, datetime, timedelta, timezone

from . import tenancy


def days_old(moment: datetime, now: datetime | None = None) -> int:
    """Whole days since `moment`. A time without a zone is UTC, as SQLite returns it."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return ((now or datetime.now(timezone.utc)) - moment).days


def older_than(moment: datetime, days: int, now: datetime | None = None) -> bool:
    """More than `days` whole days old: on day 90 something isn't over 90 days old yet."""
    return days_old(moment, now) > days


def shared_today(now: datetime | None = None) -> date:
    """Today, for something a whole workspace shares and no one person asked for, such as its score.

    At home that's this computer's own date. A shared server doesn't know where a
    workspace is, so it waits until a day has begun everywhere on Earth (UTC-12).
    A task due today is then never overdue early, only up to a day late.
    """
    now = now or datetime.now(timezone.utc)
    return now.astimezone(timezone(timedelta(hours=-12))).date() if tenancy.hosted() else now.astimezone().date()
