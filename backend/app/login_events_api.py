"""Sign-in history routes.

  GET /auth/sign-ins   Anyone signed in: their own recent sign-ins.
  GET /sign-ins        Owners: everyone's in their workspace, and accounts
                       with repeated failed attempts.

Both are scoped by tenancy.py like everything else; the first also filters to
the signed-in person, so members never see each other's.
"""

from datetime import timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from . import models, schemas
from .auth import current_user, require_owner
from .database import get_db
from .login_events import FAILED_OUTCOMES
from .security import login_limiter

RECENT_LIMIT = 20

# Several failures on one account in a day are worth an owner's look.
REPEATED_FAILURES = 3
REPEATED_WINDOW = timedelta(hours=24)

router = APIRouter(tags=["sign-ins"])


@router.get("/auth/sign-ins", response_model=list[schemas.LoginEventRead])
def my_sign_ins(db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    return db.scalars(
        select(models.LoginEvent)
        .where(models.LoginEvent.user_id == user.id)
        .order_by(models.LoginEvent.occurred_at.desc(), models.LoginEvent.id.desc())
        .limit(RECENT_LIMIT)
    ).all()


def _repeated_failures(db: Session) -> list[dict]:
    since = models.utc_now() - REPEATED_WINDOW
    rows = db.execute(
        select(
            models.LoginEvent.user_id,
            func.count(),
            func.count(distinct(models.LoginEvent.ip_address)),
        )
        .where(
            models.LoginEvent.user_id.is_not(None),
            models.LoginEvent.outcome.in_(FAILED_OUTCOMES),
            models.LoginEvent.occurred_at >= since,
        )
        .group_by(models.LoginEvent.user_id)
        .having(func.count() >= REPEATED_FAILURES)
        .order_by(func.count().desc(), models.LoginEvent.user_id)
    ).all()

    found = []
    for user_id, failures, addresses in rows:
        user = db.get(models.User, user_id)
        if user is None:
            continue
        found.append({
            "user_id": user.id,
            "name": user.name,
            "email": user.email,
            "failures": failures,
            "addresses": addresses,
            "locked_for_seconds": login_limiter.email_retry_after(user.email),
        })
    return found


@router.get("/sign-ins", response_model=schemas.WorkspaceLoginEvents)
def workspace_sign_ins(
    user_id: int | None = None,
    outcome: schemas.LoginOutcome | None = None,
    failed_only: bool = False,
    limit: int = Query(default=100, ge=1, le=200),
    before_id: int | None = None,
    db: Session = Depends(get_db),
    _owner: models.User = Depends(require_owner),
):
    statement = select(models.LoginEvent)
    if user_id is not None:
        statement = statement.where(models.LoginEvent.user_id == user_id)
    if outcome is not None:
        statement = statement.where(models.LoginEvent.outcome == outcome)
    if failed_only:
        statement = statement.where(models.LoginEvent.outcome.in_(FAILED_OUTCOMES))
    if before_id is not None:
        statement = statement.where(models.LoginEvent.id < before_id)

    events = db.scalars(statement.order_by(models.LoginEvent.id.desc()).limit(limit + 1)).all()
    more = len(events) > limit
    events = events[:limit]

    people = {u.id: u for u in db.scalars(select(models.User))}
    items = []
    for event in events:
        person = people.get(event.user_id)
        items.append({
            **schemas.LoginEventRead.model_validate(event).model_dump(),
            "user_id": event.user_id,
            "user_name": person.name if person else None,
            "user_email": person.email if person else None,
        })

    return {
        "items": items,
        "next_before_id": events[-1].id if more else None,
        "repeated_failures": _repeated_failures(db),
    }
