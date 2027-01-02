"""One next step for the Overview: the single most useful thing this person can do now.

  GET /next-step   that step, and up to five more that come after it

The order, and why it's that one, is in docs/next-step-order.md. In short: first
what may be going wrong right now, then what stands wide open, then a first
device, then the accounts that open all the others, then the router, and only
then plans, smaller repairs and questions.

Most steps are reminders (reminders.py), so the bell and the Overview never
disagree, and one that was put away in the bell stays away here. The rest is
what nobody is reminded of: gaps on the checklist, accounts without two-step
sign-in, and the router. "Not now" on those is kept like a snoozed reminder.

Only what this person may see: a member never gets a step about somebody else's
account, about the network, or about a computer only owners manage. It changes
nothing and sends nothing.
"""

from datetime import date, datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models, network, network_steps, online_accounts, reminders, score
from .auth import current_user
from .database import get_db

MORE_SHOWN = 5

# The levels, from first to last. Keep in step with docs/next-step-order.md
# (tests/test_next_step.py checks) and frontend/src/data/nextStep.ts.
LEVELS = ("now", "open", "first", "accounts", "router", "late", "repair", "gaps", "questions", "soon", "network", "small")
Level = Literal["now", "open", "first", "accounts", "router", "late", "repair", "gaps", "questions", "soon", "network", "small"]

# Where each kind of reminder belongs. An urgent one of a kind with two places takes the first.
OF_KIND: dict[str, tuple[Level, Level]] = {
    "new_sign_in": ("now", "now"), "two_step_alert": ("now", "now"), "breach": ("now", "now"),
    "helper_waiting": ("now", "now"), "bad_day": ("now", "small"),
    "device_failing": ("open", "repair"), "phone_to_fix": ("open", "repair"), "domain_certificate": ("open", "soon"),
    "two_step_off": ("accounts", "accounts"),
    "task_overdue": ("late", "late"),
    "network_weakness": ("repair", "repair"), "network_door": ("repair", "repair"), "app_weakness": ("repair", "repair"),
    "network_new": ("repair", "repair"),
    "risk_stale": ("soon", "soon"), "task_due_soon": ("soon", "soon"), "device_quiet": ("soon", "soon"),
    "backup": ("soon", "soon"), "phone_recheck": ("soon", "soon"),
    "checklist_review": ("small", "small"), "backup_copy": ("small", "small"), "device_outdated": ("small", "small"),
    "email_unconfirmed": ("small", "small"), "guide": ("small", "small"), "calendar": ("small", "small"),
}
NOT_A_STEP = {"wrapped"}  # nice to look at, but nothing to do

ROUTER = {
    "admin_password": ("Change your router’s admin password", "Whoever knows it can change everything on your network."),
    "updates": ("Update your router, and turn on automatic updates", "Your router faces the internet all day."),
    "wifi_security": ("Set your Wi-Fi’s security to WPA2 or WPA3", "Someone nearby can get past the older kinds."),
}


class Step(BaseModel):
    key: str
    kind: str
    level: Level
    title: str
    detail: str
    page: str
    # A gap on the checklist: the page has its title.
    control: str | None = None


class NextStep(BaseModel):
    step: Step | None
    more: list[Step]
    # How many more there are after those.
    left: int


def _step(
    level: Level, key: str, kind: str, title: str, detail: str, page: str, control: str | None = None, first: bool = False,
) -> dict:
    return {"level": level, "key": key, "kind": kind, "title": title, "detail": detail, "page": page, "control": control, "first": first}


ABOUT_THEMSELVES = {"two_step_off", "two_step_alert", "new_sign_in", "email_unconfirmed", "bad_day", "breach", "guide"}


def _reminded(items: list[dict]) -> list[dict]:
    found = []
    for item in items:
        if item["kind"] in NOT_A_STEP:
            continue
        urgent, other = OF_KIND[item["kind"]]
        level = urgent if item["severity"] == "urgent" else other
        found.append(_step(level, item["key"], item["kind"], item["title"], item["detail"], item["page"]))
    return found


def _first_device(db: Session, user: models.User) -> list[dict]:
    """Nothing has been checked yet: one device says more than any question."""
    checked = db.scalar(select(models.Device.id).limit(1)) or db.scalar(select(models.MobileDevice.id).limit(1))
    if checked:
        return []
    detail = (
        "Your computer with one command, or your phone by answering a few questions. About 5 minutes."
        if user.role == "owner" else "Your phone, by answering a few questions with it in your hand. About 5 minutes."
    )
    return [_step("first", "step:first-device", "first_device", "Check your first device", detail, "Devices")]


def _accounts(db: Session, user: models.User) -> list[dict]:
    """Their own, and for an owner also those that are nobody's. Never another person's."""
    mine = models.OnlineAccount.user_id == user.id
    if user.role == "owner":
        mine = mine | models.OnlineAccount.user_id.is_(None)
    found = []
    for account in db.scalars(select(models.OnlineAccount).where(mine).order_by(models.OnlineAccount.id)):
        details = online_accounts.read(account)
        if not details or details["two_step"] != "no":
            continue
        # Whoever reads your email can reset the passwords of the rest.
        email = details["kind"] == "email"
        matters = email or details["importance"] == "high"
        step = _step(
            "accounts" if matters else "small", f"step:account:{account.id}", "account_two_step",
            f"Turn on two-step sign-in for {details['name']}",
            "Your email can reset the passwords of your other accounts, so it comes first." if email
            else "Then someone who learns the password still can’t get in.",
            "Online accounts", first=email,
        )
        found.append((not email, details["importance"] != "high", account.id, step))
    return [step for *_, step in sorted(found, key=lambda entry: entry[:3])]


def _network(db: Session, user: models.User) -> list[dict]:
    if user.role != "owner":
        return []
    place = network.agreed(db)
    if place is None:
        # Only a Mac can look around, so without one there's nothing to offer.
        mac = db.scalar(select(models.Device.id).where(models.Device.platform == "macos").limit(1))
        return [_step(
            "network", "step:network", "network_start", "See what’s on your Wi-Fi",
            "Your Mac can look which devices are on your network, so you can spot one that isn’t yours.", "Network",
        )] if mac else []
    found = []
    for row in db.scalars(select(models.NetworkDevice).where(models.NetworkDevice.answer == "not_mine").order_by(models.NetworkDevice.id)):
        device = network.describe(row)
        if set(network_steps.NOT_MINE) - set(row.steps or ()):
            found.append(_step(
                "open", f"step:not-mine:{row.id}", "network_not_mine", f"Get {device['called']} off your network",
                "You said it isn’t yours. Until the steps are done, it can still be on your network.", "Network",
            ))
    answers = place.answers or {}
    return found + [
        _step("router", f"step:router:{key}", "router", title, why, "Network")
        for key, (title, why) in ROUTER.items() if answers.get(key) == "no"
    ]


def _checklist(db: Session) -> list[dict]:
    """Gaps nobody has planned yet, in the checklist's own order; then what has no answer."""
    baseline = score.BASELINES[score.current_profile(db)]
    others = {key for keys in score.BASELINES.values() for key in keys} - set(baseline)
    newest: dict[str, models.ControlAssessment] = {}
    for item in db.scalars(select(models.ControlAssessment).order_by(models.ControlAssessment.assessed_at, models.ControlAssessment.id)):
        newest[item.control_key.upper()] = item
    planned = {
        (key or "").upper() for key in db.scalars(
            select(models.RemediationAction.control_key).where(models.RemediationAction.status != "done"))
    }
    order = [*baseline, *sorted(newest.keys() - set(baseline) - others)]
    missing = [key for key in order if key in newest and newest[key].status == "not_in_place" and key not in planned]
    partly = [key for key in order if key in newest and newest[key].status == "needs_improvement" and key not in planned]
    found = [
        _step("gaps", f"step:control:{key}", "gap", newest[key].title, "You answered that this isn’t done yet." if key in missing
              else "You answered that this is only partly done.", "Security Assessments", control=key)
        # The control's own key may hold anything that was typed; one that can't be put away isn't offered.
        for key in [*missing, *partly] if all(c.isascii() and (c.isalnum() or c in "_:.-") for c in key) and len(key) <= 60
    ]
    open_questions = sum(key not in newest or newest[key].status == "not_assessed" for key in baseline)
    if open_questions:
        begun = open_questions < len(baseline)
        found.append(_step(
            "questions", "step:questions", "questions", "Go on with the checklist" if begun else "Start the checklist",
            f"{open_questions} {'question has' if open_questions == 1 else 'questions have'} no answer yet, so we can’t tell what needs doing. "
            "You can stop at any time.", "Security Assessments",
        ))
    return found


def steps(
    db: Session, user: models.User, today: date, now: datetime | None = None, offset: timedelta = timedelta(),
) -> list[dict]:
    """Everything worth doing for this person, most useful first."""
    now = now or datetime.now(timezone.utc)
    shown, _ = reminders.visible(db, user, today, now, offset)
    away = {
        state.key for state in db.scalars(
            select(models.ReminderState).where(models.ReminderState.user_id == user.id, models.ReminderState.key.startswith("step:")))
        if state.dismissed or (state.snoozed_until and state.snoozed_until > today)
    }
    if user.role == "viewer":  # only what's about themselves: they can't do the rest
        return sorted((step for step in _reminded(shown) if step["kind"] in ABOUT_THEMSELVES), key=lambda step: LEVELS.index(step["level"]))
    own = [*_first_device(db, user), *_accounts(db, user), *_network(db, user), *_checklist(db)]
    found = [*_reminded(shown), *(step for step in own if step["key"] not in away)]
    # Keeps the order within a level, except that your email account comes before everything it can reset.
    return sorted(found, key=lambda step: (LEVELS.index(step["level"]), step["level"] == "accounts" and not step["first"]))


router = APIRouter(prefix="/next-step", tags=["next step"])


@router.get("", response_model=NextStep)
def read_next_step(
    today: date | None = Query(default=None, description="The person's own date, YYYY-MM-DD"),
    utc_offset_minutes: int = Query(default=0, ge=-14 * 60, le=14 * 60, description="How far ahead of UTC the person's clock is"),
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    found = steps(db, user, reminders._today(today), offset=timedelta(minutes=utc_offset_minutes))
    return {"step": found[0] if found else None, "more": found[1:1 + MORE_SHOWN], "left": max(0, len(found) - 1 - MORE_SHOWN)}
