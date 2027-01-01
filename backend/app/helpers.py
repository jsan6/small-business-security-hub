"""Family helper: someone you trust can see your score and to-dos. They can't change anything.

Both sides have a say. An owner makes a one-time code (their password again) and
gives it to the person, best by phone. That person, signed in to their own
Security Hub account in another home, types it. Only when the owner then says
"yes, that's them" can they see anything. Either side can end it at any time,
and it stops at once: the row is deleted.

  GET    /helpers                 who helps this home (owners)
  POST   /helpers                 {password, code?}: make a code. It's shown once
  POST   /helpers/{id}/confirm    "yes, that's them"
  DELETE /helpers/{id}            end it, or take a code back
  GET    /helping                 whom you help
  POST   /helping                 {code}: offer to help
  GET    /helping/{id}            what you may see. Every look is in that home's audit log
  DELETE /helping/{id}            stop helping

What a helper sees is exactly what look() returns, and nothing else: the score
and its parts, and the title, due date and priority of each open to-do. Never
"I think I got hacked", online accounts, devices, people, settings, sign-ins,
descriptions or whose task it is.

A request belongs to one workspace (tenancy.py). Looking at another home uses a
session of its own, tied to that home, only after the link was checked.

Only for homes, and only on a shared server (SECURITY_HUB_HOSTED=1): in a copy of your
own, everyone you add already sees the score and to-dos.
"""

import hashlib
import secrets
from contextlib import contextmanager
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from . import email_codes, models, score
from .audit import Audit
from .auth import current_user, get_audit
from .database import get_db
from .deletion import PasswordAgain, _confirm_password
from .devices import CODE_ALPHABET, normalize_code
from .security import LoginLimiter
from .tenancy import hosted, unscoped, use_workspace

CODE_LENGTH = 12
CODE_LIFETIME = timedelta(days=2)
MOST = 5  # helpers and open codes for a home
MOST_HELPED = 20  # homes for one helper
TASKS_SHOWN = 50

code_limiter = LoginLimiter(max_per_email=10, max_per_client=20)
router = APIRouter(tags=["family helper"])


class HelperCode(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(max_length=40)


def _hash(code: str) -> str:
    return hashlib.sha256(f"helper:{normalize_code(code)}".encode()).hexdigest()


def _owner(user: models.User = Depends(current_user)) -> models.User:
    if user.role != "owner":
        raise HTTPException(403, "Only an owner can choose who helps.")
    return user


def available(db: Session) -> bool:
    return hosted() and score.current_profile(db) == "personal"


# -----------------------------------------
# The home that gets help
# -----------------------------------------

def _state(link: models.HelperLink) -> str:
    return "active" if link.confirmed_at else "waiting" if link.helper_user_id else "invited"


def _forget_old_codes(db: Session) -> None:
    for link in db.scalars(select(models.HelperLink).where(
        models.HelperLink.helper_user_id.is_(None), models.HelperLink.code_expires_at <= models.utc_now(),
    )):
        db.delete(link)
    db.flush()


def _people(db: Session, numbers) -> dict[int, models.User]:
    """Helpers are in another workspace, so these few are looked up across all."""
    with unscoped(db):
        return {user.id: user for user in db.scalars(select(models.User).where(models.User.id.in_(list(numbers))))}


def _link(db: Session, link_id: int) -> models.HelperLink:
    link = db.scalar(select(models.HelperLink).where(models.HelperLink.id == link_id))
    if link is None:
        raise HTTPException(404, "That's not on the list any more.")
    return link


def waiting(db: Session) -> list[tuple[models.HelperLink, str]]:
    """For the owners' bell: who typed a code and isn't confirmed yet."""
    links = list(db.scalars(select(models.HelperLink).where(
        models.HelperLink.helper_user_id.is_not(None), models.HelperLink.confirmed_at.is_(None)).order_by(models.HelperLink.id)))
    people = _people(db, [link.helper_user_id for link in links]) if links else {}
    return [(link, people[link.helper_user_id].name) for link in links if link.helper_user_id in people]


@router.get("/helpers")
def read_helpers(db: Session = Depends(get_db), user: models.User = Depends(_owner)):
    _forget_old_codes(db)
    db.commit()
    links = list(db.scalars(select(models.HelperLink).order_by(models.HelperLink.id)))
    people = _people(db, [link.helper_user_id for link in links if link.helper_user_id])
    return {
        "available": available(db),
        "most": MOST,
        "helpers": [{
            "id": link.id, "state": _state(link),
            "name": people[link.helper_user_id].name if link.helper_user_id in people else None,
            "email": people[link.helper_user_id].email if link.helper_user_id in people else None,
            "code_expires_at": link.code_expires_at if link.helper_user_id is None else None,
            "confirmed_at": link.confirmed_at, "looked_at": link.looked_at,
        } for link in links],
    }


@router.post("/helpers", status_code=201)
def invite_helper(
    payload: PasswordAgain, request: Request, db: Session = Depends(get_db),
    user: models.User = Depends(_owner), audit: Audit = Depends(get_audit),
):
    if not available(db):
        raise HTTPException(409, "Helpers are for homes on a shared Security Hub.")
    _confirm_password(db, user, payload.password, payload.code, request)
    _forget_old_codes(db)
    if (db.scalar(select(func.count()).select_from(models.HelperLink)) or 0) >= MOST:
        raise HTTPException(409, f"You can have {MOST} helpers and open codes. End one first.")
    raw = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
    link = models.HelperLink(code_hash=_hash(raw), code_expires_at=models.utc_now() + CODE_LIFETIME)
    db.add(link)
    db.flush()
    audit.log("user.helper_code", "Made a code for someone to see the score and to-dos", entity_type="helper", entity_id=link.id)
    db.commit()
    return {"id": link.id, "code": "-".join(raw[i:i + 4] for i in range(0, CODE_LENGTH, 4)), "code_expires_at": link.code_expires_at}


@router.post("/helpers/{link_id}/confirm", status_code=204)
def confirm_helper(link_id: int, db: Session = Depends(get_db), user: models.User = Depends(_owner), audit: Audit = Depends(get_audit)):
    link = _link(db, link_id)
    if link.helper_user_id is None:
        raise HTTPException(409, "Nobody has used this code yet.")
    if not available(db):
        raise HTTPException(409, "Helpers are for homes on a shared Security Hub.")
    if link.confirmed_at is None:
        link.confirmed_at = models.utc_now()
        person = _people(db, [link.helper_user_id])[link.helper_user_id]
        audit.log("user.helper_confirmed", f"Let {person.email} see the score and to-dos", entity_type="helper", entity_id=link.id)
        db.commit()
    return Response(status_code=204)


@router.delete("/helpers/{link_id}", status_code=204)
def end_helper(link_id: int, db: Session = Depends(get_db), user: models.User = Depends(_owner), audit: Audit = Depends(get_audit)):
    link = _link(db, link_id)
    person = _people(db, [link.helper_user_id]).get(link.helper_user_id) if link.helper_user_id else None
    said = f"{person.email} can't see the score and to-dos any more" if person else "Took back a helper code"
    audit.log("user.helper_ended", said, entity_type="helper", entity_id=link.id)
    db.delete(link)
    db.commit()
    return Response(status_code=204)


# -----------------------------------------
# The helper
# -----------------------------------------

@contextmanager
def _their_home(db: Session, workspace_id: int):
    """A session of its own, tied to the home that's helped. This request's session stays in the helper's own."""
    with Session(bind=db.get_bind(), autoflush=False) as theirs:
        use_workspace(theirs, workspace_id)
        yield theirs


def _say_there(theirs: Session, helper: models.User, action: str, summary: str, link_id: int) -> None:
    # Without the helper's IP address and browser: those aren't the home's business.
    event = Audit(theirs, None, None, None).log(action, summary, entity_type="helper", entity_id=link_id, actor_email=helper.email)
    event.actor_user_id = helper.id


def _mine(db: Session, user: models.User, link_id: int) -> models.HelperLink:
    with unscoped(db):
        link = db.scalar(select(models.HelperLink).where(
            models.HelperLink.id == link_id, models.HelperLink.helper_user_id == user.id))
    if link is None:  # also someone else's, or one that was ended
        raise HTTPException(404, "You don't help there any more.")
    return link


def _called(theirs: Session) -> str:
    settings = theirs.scalar(select(models.WorkspaceSettings))
    if settings and settings.name:
        return settings.name
    first = theirs.scalar(select(models.User).where(models.User.role == "owner").order_by(models.User.id).limit(1))
    return first.name if first else "A home"


@router.get("/helping")
def whom_i_help(db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    with unscoped(db):
        links = [(link.id, link.workspace_id, link.confirmed_at) for link in db.scalars(
            select(models.HelperLink).where(models.HelperLink.helper_user_id == user.id).order_by(models.HelperLink.id))]
    homes = []
    for link_id, workspace_id, confirmed_at in links:
        name = None
        if confirmed_at:  # not before the yes, in case the code was typed by the wrong person
            with _their_home(db, workspace_id) as theirs:
                name = _called(theirs)
        homes.append({"id": link_id, "state": "active" if confirmed_at else "waiting", "name": name})
    return {"available": hosted(), "homes": homes}


@router.post("/helping", status_code=201)
def offer_help(payload: HelperCode, request: Request, db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    if problem := email_codes.why_not_proven(user):
        # The home decides by this address whether it's really the person they asked.
        raise HTTPException(409, problem)
    client = request.client.host if request.client else "unknown"
    if wait := code_limiter.retry_after(f"user:{user.id}", client):
        raise HTTPException(429, "Too many tries. Try again later.", headers={"Retry-After": str(wait)})

    def refuse():
        code_limiter.record_failure(f"user:{user.id}", client)
        # One message for every reason, so it doesn't say which codes exist.
        return HTTPException(400, "That code doesn't work. Codes work once, for 2 days. Ask for a new one.")

    with unscoped(db):
        link = db.scalar(select(models.HelperLink).where(models.HelperLink.code_hash == _hash(payload.code)))
        helping = db.scalar(select(func.count()).select_from(models.HelperLink).where(models.HelperLink.helper_user_id == user.id)) or 0
        again = link is not None and db.scalar(select(models.HelperLink.id).where(
            models.HelperLink.helper_user_id == user.id, models.HelperLink.workspace_id == link.workspace_id)) is not None
        found = (link.id, link.workspace_id, link.code_expires_at) if link else None
    if not hosted() or found is None or found[2] <= models.utc_now():
        raise refuse()
    link_id, workspace_id, _expires = found
    if workspace_id == user.workspace_id:
        raise HTTPException(409, "This is a code from your own home. The person who helps types it in their own account.")
    if again or helping >= MOST_HELPED:
        raise HTTPException(409, "You already help there." if again else f"You can help {MOST_HELPED} homes.")
    with _their_home(db, workspace_id) as theirs:
        # In one statement, so two people with the same code can't both get in.
        claimed = theirs.execute(
            update(models.HelperLink)
            .where(models.HelperLink.id == link_id, models.HelperLink.helper_user_id.is_(None))
            .values(helper_user_id=user.id, code_hash=None).execution_options(synchronize_session=False)
        ).rowcount
        if claimed != 1:
            raise refuse()
        _say_there(theirs, user, "user.helper_offered", f"{user.email} used a helper code, and waits for a yes", link_id)
        theirs.commit()
    return {"id": link_id, "state": "waiting", "name": None}


def look(theirs: Session) -> dict:
    """Everything a helper may see of a home. Add to this with care: see the docstring above."""
    current = score.compute(theirs)
    parts = [] if current is None else [
        {"part": part, "points": getattr(current, f"{part}_points"), "most": getattr(current, f"{part}_max")}
        for part in ("controls", "devices", "network", "accounts", "risks", "actions") if getattr(current, f"{part}_points") is not None
    ]
    todo = models.RemediationAction
    tasks = theirs.scalars(select(todo).where(todo.status != "done").order_by(todo.due_date.is_(None), todo.due_date, todo.id))
    titles = [{"title": task.title, "due_date": task.due_date, "priority": task.priority} for task in tasks]
    return {"name": _called(theirs), "score": current.score if current else None, "parts": parts,
            "tasks": titles[:TASKS_SHOWN], "more_tasks": max(0, len(titles) - TASKS_SHOWN)}


@router.get("/helping/{link_id}")
def look_at_home(link_id: int, db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    link = _mine(db, user, link_id)
    if link.confirmed_at is None:
        raise HTTPException(403, "They haven't said yes yet.")
    with _their_home(db, link.workspace_id) as theirs:
        if not available(theirs):
            raise HTTPException(403, "This isn't a home any more, so there's nothing to see.")
        # Said before anything is shown: no look without a line in their log.
        _say_there(theirs, user, "user.helper_looked", f"{user.email} looked at the score and to-dos", link_id)
        theirs.execute(update(models.HelperLink).where(models.HelperLink.id == link_id)
                       .values(looked_at=models.utc_now()).execution_options(synchronize_session=False))
        theirs.commit()
        return look(theirs)


@router.delete("/helping/{link_id}", status_code=204)
def stop_helping(link_id: int, db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    link = _mine(db, user, link_id)
    with _their_home(db, link.workspace_id) as theirs:
        _say_there(theirs, user, "user.helper_ended", f"{user.email} stopped helping", link_id)
        theirs.delete(theirs.scalar(select(models.HelperLink).where(models.HelperLink.id == link_id)))
        theirs.commit()
    return Response(status_code=204)
