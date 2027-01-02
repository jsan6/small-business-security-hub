"""What would raise the security score: up to three things, and the score they'd really bring.

Nothing here adds points up by itself. Each thing changes the facts the score is
worked out from (score.Facts), and the score is worked out again from those, by the
same code. So the number a person reads is the one they get when they do all of it
and nothing else changes. tests/test_score_up.py does them through the API and compares.

The thing that adds most comes first. When two add the same, the order is that of
docs/next-step-order.md: accounts, then devices, what's late, risks and the checklist.
Only what this person can do something about: never somebody else's account or phone.

It's a guide to what this score counts, not to everything that matters. The network
has its own list, on its own page.
"""

from collections.abc import Callable
from dataclasses import dataclass, replace

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models, score
from .score import Facts

SHOWN = 3


@dataclass(frozen=True)
class Thing:
    kind: str
    page: str
    # What the page needs for its words: a name, how many, or a control's key (its title is in the frontend).
    name: str | None
    count: int | None
    control: str | None
    done: Callable[[Facts], Facts]


def _accounts(db: Session, user: models.User, known: Facts) -> list[Thing]:
    """Their own, and for an owner also those that are nobody's."""
    found = []
    for account in db.scalars(select(models.OnlineAccount).order_by(models.OnlineAccount.id)):
        details = known.accounts.get(account.id)
        if details is None or details["two_step"] != "no":
            continue
        if account.user_id != user.id and not (account.user_id is None and user.role == "owner"):
            continue

        def done(facts: Facts, number=account.id) -> Facts:
            return replace(facts, accounts={**facts.accounts, number: {**facts.accounts[number], "two_step": "app"}})

        # Your email first: it can reset the passwords of the others.
        found.append((details["kind"] != "email", account.id, Thing("account", "Online accounts", details["name"], None, None, done)))
    return [thing for *_, thing in sorted(found, key=lambda entry: entry[:2])]


def _devices(db: Session, user: models.User, known: Facts) -> list[Thing]:
    found = []
    if user.role == "owner":
        for number, name in db.execute(select(models.Device.id, models.Device.name).order_by(models.Device.id)):
            passed, failed = known.computers.get(number, (0, 0))
            if failed:
                found.append(Thing("computer", "Devices", name, failed, None, lambda facts, number=number, all_of=passed + failed: replace(
                    facts, computers={**facts.computers, number: (all_of, 0)})))
    phones = select(models.MobileDevice).order_by(models.MobileDevice.id)
    for phone in db.scalars(phones):
        if user.role != "owner" and phone.owner_user_id != user.id:
            continue
        yes, no = known.phones.get(phone.id, (0, 0))
        if no:
            found.append(Thing("phone", "Devices", phone.name, no, None, lambda facts, number=phone.id, all_of=yes + no: replace(
                facts, phones={**facts.phones, number: (all_of, 0)})))
    return found


def _late(db: Session, known: Facts) -> list[Thing]:
    tasks = db.execute(select(models.RemediationAction.id, models.RemediationAction.title)
                       .where(models.RemediationAction.id.in_(known.overdue)).order_by(models.RemediationAction.due_date, models.RemediationAction.id))
    return [
        Thing("late", "Remediation", title, None, None, lambda facts, number=number: replace(facts, overdue=facts.overdue - {number}))
        for number, title in tasks
    ]


def _risks(db: Session, known: Facts) -> list[Thing]:
    risks = db.execute(select(models.Risk.id, models.Risk.title).where(models.Risk.id.in_(list(known.risks))).order_by(models.Risk.id))
    return [
        Thing("risk", "Risk Register", title, None, None, lambda facts, number=number: replace(
            facts, risks={key: level for key, level in facts.risks.items() if key != number}))
        for number, title in risks
    ]


def _controls(db: Session, known: Facts) -> list[Thing]:
    """What isn't done comes before what's done partly, and that before what has no answer."""
    # The checklist's own titles are in the frontend. One that somebody added has its title here.
    ours = {key for keys in score.BASELINES.values() for key in keys}
    titles = dict(db.execute(select(models.ControlAssessment.control_key, models.ControlAssessment.title)
                             .order_by(models.ControlAssessment.assessed_at, models.ControlAssessment.id)).all()) if known.controls.keys() - ours else {}
    titles = {key.upper(): title for key, title in titles.items() if key.upper() not in ours}
    return [
        Thing("question" if status == "not_assessed" else "control", "Security Assessments", titles.get(key), None, key,
              lambda facts, key=key: replace(facts, controls={**facts.controls, key: "in_place"}))
        for status in ("not_in_place", "needs_improvement", "not_assessed")
        for key, now in known.controls.items() if now == status
    ]


def best(db: Session, user: models.User, known: Facts) -> dict | None:
    """Up to three things, each on top of the ones before it, and the score after all of them. None: there's no score yet,
    or they can only look."""
    if user.role == "viewer":
        return None
    now = score.work_out(known)
    if now is None:
        return None
    left = [*_accounts(db, user, known), *_devices(db, user, known), *_late(db, known), *_risks(db, known), *_controls(db, known)]
    things, at, points = [], known, now.score
    while left and len(things) < SHOWN:
        after = [score.work_out(thing.done(at)).score for thing in left]
        most = max(range(len(left)), key=lambda one: (after[one], -one))
        if after[most] <= points:
            break  # nothing adds a whole point by itself
        thing = left.pop(most)
        things.append({
            "kind": thing.kind, "page": thing.page, "name": thing.name, "count": thing.count, "control": thing.control,
            "gain": after[most] - points,
        })
        at, points = thing.done(at), after[most]
    return {"score": points, "things": things}
