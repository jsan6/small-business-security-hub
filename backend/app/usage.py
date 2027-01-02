"""Usage counts, kept in Security Hub's own database (no outside trackers).

Each event is only what happened, in which workspace, and when: no person,
no device names, no text. The admin sees totals and weekly trends across all
workspaces (GET /admin/usage, in admin_api.py), never a workspace's events.

Most events are recorded by the server, in the same commit as the change
they count, so a request that fails counts nothing. The browser sends three
events the server can't see (POST /usage): the Getting started guide started
and finished (worked out from the checklist in the browser), and a phone
check opened. The guide events count once per workspace.

  Signed in   POST /usage

Apart from these, each workspace counts for itself how often its pages and a few
buttons are used (PageCount). Only its owners see that, never the admin. It has the
name, the week and a number: not who, and nothing anyone typed. Pages that are
private even from the owners ("I think I got hacked", the guides) are never counted:
in a home of two, "opened once" would say who. An owner can switch it off, which
deletes the counts.

  Signed in   POST /usage/pages
  Owner       GET /usage/pages; on and off is PATCH /workspace {"count_pages": false}
"""

from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import models, workspace
from .auth import current_user, require_owner
from .database import get_db
from .security import LoginLimiter, _utc
from .tenancy import unscoped

ClientEvent = Literal["guide_started", "guide_finished", "phone_check_started"]
CLIENT_EVENTS: tuple[str, ...] = ClientEvent.__args__
SERVER_EVENTS = (
    "asset_added",           # Asset Inventory
    "computer_paired",       # the Mac or Windows checker
    "phone_added",           # a phone or tablet
    "phone_check_finished",
    "task_done",             # a remediation task marked done
    "control_in_place",      # a checklist control moved to "in place"
)
EVENTS = CLIENT_EVENTS + SERVER_EVENTS
ONCE_PER_WORKSPACE = {"guide_started", "guide_finished"}

TREND_WEEKS = 8

# 60 events an hour per person from the browser, and 120 from one address.
usage_limiter = LoginLimiter(window_seconds=60 * 60, max_per_email=60, max_per_client=120)


def record(db: Session, event: str) -> None:
    """Note an event for the current workspace. The caller commits it with its own change."""
    if event not in EVENTS:
        raise ValueError(f"Unknown usage event {event!r}")
    if event in ONCE_PER_WORKSPACE and db.scalar(
        select(models.UsageEvent.id).where(models.UsageEvent.event == event).limit(1)
    ):
        return
    db.add(models.UsageEvent(event=event))


def summary(db: Session) -> dict:
    """Totals across every workspace, for the admin. Counts only."""
    now = models.utc_now()
    week_starts = [now - timedelta(weeks=TREND_WEEKS - n) for n in range(TREND_WEEKS)]
    with unscoped(db):
        totals = dict(db.execute(
            select(models.UsageEvent.event, func.count()).group_by(models.UsageEvent.event)
        ).all())
        workspaces = dict(db.execute(
            select(models.UsageEvent.event, func.count(func.distinct(models.UsageEvent.workspace_id)))
            .group_by(models.UsageEvent.event)
        ).all())
        recent = db.execute(
            select(models.UsageEvent.event, models.UsageEvent.created_at)
            .where(models.UsageEvent.created_at >= week_starts[0])
        ).all()

    events = []
    for event in EVENTS:
        times = [_utc(created_at) for name, created_at in recent if name == event]
        weekly = [
            sum(1 for t in times if start <= t < start + timedelta(weeks=1))
            for start in week_starts
        ]
        events.append({
            "event": event,
            "total": totals.get(event, 0),
            "workspaces": workspaces.get(event, 0),
            "last_7_days": sum(1 for t in times if t >= now - timedelta(days=7)),
            "last_30_days": sum(1 for t in times if t >= now - timedelta(days=30)),
            "weekly": weekly,
        })
    return {"week_starts": week_starts, "events": events}


# -----------------------------------------
# What the browser sends
# -----------------------------------------

class UsageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event: ClientEvent


router = APIRouter(prefix="/usage", tags=["usage"])


def _client_id(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.post("", status_code=204)
def record_from_browser(
    payload: UsageCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    key, client = f"user:{user.id}", _client_id(request)
    wait = usage_limiter.retry_after(key, client)
    if wait:
        raise HTTPException(429, "Too many requests. Try again later.", headers={"Retry-After": str(wait)})
    usage_limiter.record_failure(key, client)  # counts every request
    record(db, payload.event)
    db.commit()
    return Response(status_code=204)


# -----------------------------------------
# How often pages are used, for the workspace's own owners
# -----------------------------------------

# The same list is in frontend/src/utils/pageCounts.ts; a test compares them.
PageUse = Literal[
    "overview", "network", "things", "accounts", "devices", "domains", "checklist", "risks", "todo",
    "reports", "audit_log", "account",
    "button:add", "button:print_report", "button:month_in_review", "button:help", "button:tell_us",
]
PAGE_USES: tuple[str, ...] = PageUse.__args__
KEEP_WEEKS = 13

# Plenty for a person clicking around, and an end to a page that's stuck in a loop.
page_limiter = LoginLimiter(window_seconds=60 * 60, max_per_email=600, max_per_client=3000)


class PageUsed(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: PageUse


class PageTimes(BaseModel):
    name: str
    this_week: int
    last_4_weeks: int


class PageTimesRead(BaseModel):
    counting: bool
    pages: list[PageTimes]


def _monday() -> date:
    today = models.utc_now().date()
    return today - timedelta(days=today.weekday())


def count_page(db: Session, name: str) -> None:
    """One more. Two at the same moment both count: the database adds, not we."""
    week = _monday()
    one_more = update(models.PageCount).where(models.PageCount.week == week, models.PageCount.name == name).values(
        times=models.PageCount.times + 1).execution_options(synchronize_session=False)
    if db.execute(one_more).rowcount:
        return
    try:
        with db.begin_nested():
            db.add(models.PageCount(week=week, name=name, times=1))
    except IntegrityError:  # someone else was first, just now
        db.execute(one_more)
    db.execute(delete(models.PageCount).where(models.PageCount.week < week - timedelta(weeks=KEEP_WEEKS)))


@router.post("/pages", status_code=204)
def page_used(
    payload: PageUsed,
    request: Request,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    key, client = f"user:{user.id}", _client_id(request)
    wait = page_limiter.retry_after(key, client)
    if wait:
        raise HTTPException(429, "Too many requests. Try again later.", headers={"Retry-After": str(wait)})
    page_limiter.record_failure(key, client)  # counts every request
    if workspace.current(db).count_pages is not False:
        count_page(db, payload.name)
        db.commit()
    return Response(status_code=204)


@router.get("/pages", response_model=PageTimesRead, dependencies=[Depends(require_owner)])
def page_times(db: Session = Depends(get_db)):
    week = _monday()
    rows = db.execute(select(models.PageCount.name, models.PageCount.week, models.PageCount.times).where(
        models.PageCount.week > week - timedelta(weeks=4))).all()
    pages = [PageTimes(name=name, this_week=sum(times for one, at, times in rows if one == name and at == week),
                       last_4_weeks=sum(times for one, _, times in rows if one == name)) for name in PAGE_USES]
    return PageTimesRead(counting=workspace.current(db).count_pages is not False,
                         pages=sorted((page for page in pages if page.last_4_weeks), key=lambda page: -page.last_4_weeks))
