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
"""

from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import models
from .auth import current_user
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
