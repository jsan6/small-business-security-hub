"""The security score: a rough 0-100 guide to how well the basics are covered.

It is meant to show direction (is this getting better?), not to certify
anything. Three parts, each easy to explain:

    Controls      up to 60  Each control on the workspace's checklist
                            (business or personal), plus any custom control
                            that has been assessed: in place = full credit,
                            needs improvement = half, not in place or not
                            assessed = none. Not applicable controls don't count.
    Open risks    up to 25  Each open or in-progress risk costs points by
                            level: critical or high 10, medium 5, low 2
                            (never below 0).
    Follow-through up to 15 Each overdue remediation action costs 5.

Once a paired device has reported a pass or fail, or a phone or tablet has
been self-checked, devices become a fourth part and the others make room for
it (Controls 45, Devices 20, Open risks 20, Follow-through 15):

    Devices       up to 20  The share of checks that pass in each device's
                            latest report. "Couldn't check" counts neither way.
                            Self-checked phones and tablets (mobile_checks.py)
                            count too, each answer at half the weight of a
                            checked one, and only while their latest check is
                            under 180 days old.

Once the Network page has a score of its own (network_score.py), it becomes a
part too. Controls makes room for it (35 with devices, 50 without) and nothing
else moves:

    Network       up to 10  A tenth of the network score.

The online accounts do the same once three of them say whether two-step
sign-in is on (account_score.py). Controls makes room for these as well, so
with everything it's up to 25:

    Accounts      up to 10  A tenth of the accounts' score.

There's no score until at least one control has been assessed, so an empty
workspace doesn't look partly secure.

Each workspace has its own score and history (see tenancy.py).

Whenever assessments, risks or remediation actions change, the score is
recomputed in the same transaction and a snapshot is saved if it changed.
Overdue actions also change with the calendar, so the score is checked again
whenever the Overview loads and hourly while app.serve runs.
"""

from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import event, func, select
from sqlalchemy.orm import Session

from . import account_score, ages, mobile_checks, models, network_score, tenancy
from .database import SessionLocal

# Keep in step with frontend/src/data/controls.ts (tests/test_score.py checks).
BUSINESS_CONTROL_KEYS = (
    "AC-01", "AC-02", "AC-03", "AC-04",
    "DV-01", "DV-02", "DV-03", "DV-04",
    "DP-01", "DP-02", "DP-03",
    "EM-01", "EM-02", "EM-03",
    "NW-01", "NW-02", "NW-03",
    "IR-01", "IR-02",
    "VC-01", "VC-02",
)

PERSONAL_CONTROL_KEYS = (
    "PA-01", "PA-02", "PA-03", "PA-04",
    "PD-01", "PD-02", "PD-03", "PD-04",
    "PB-01", "PB-02", "PB-03",
    "PS-01", "PS-02", "PS-03",
    "PH-01", "PH-02", "PH-03",
    "PR-01", "PR-02",
)

# The checklist for each workspace profile (see workspace.py).
# Answers that go out of date by themselves, so the check-up asks about them again.
# Repeated in frontend/src/data/controls.ts; tests/test_score.py checks they match.
CHECK_UP_DAYS = 90
CHECK_UP_KEYS = (
    "AC-03", "AC-04", "DV-01", "DV-02", "DV-03", "DP-01", "DP-02", "DP-03", "NW-01", "IR-01", "VC-01", "VC-02",
    "PA-04", "PD-01", "PD-02", "PD-04", "PB-01", "PB-02", "PB-03", "PS-02", "PH-03", "PR-02",
)

BASELINES = {"business": BUSINESS_CONTROL_KEYS, "personal": PERSONAL_CONTROL_KEYS}

CONTROLS_MAX = 60
RISKS_MAX = 25
ACTIONS_MAX = 15

# The parts' maximums once device checks count (see the docstring).
WITH_DEVICES_MAX = {"controls": 45, "devices": 20, "risks": 20, "actions": 15}

# What the network score and the accounts' score are worth here. Controls gives it up.
NETWORK_MAX = 10
ACCOUNTS_MAX = 10


def maxes(devices: bool, network: bool, accounts: bool) -> dict[str, int]:
    """What each part can be worth, by which of the three extra parts count."""
    base = WITH_DEVICES_MAX if devices else {
        "controls": CONTROLS_MAX, "devices": 0, "risks": RISKS_MAX, "actions": ACTIONS_MAX,
    }
    extra = {"network": NETWORK_MAX if network else 0, "accounts": ACCOUNTS_MAX if accounts else 0}
    return {**base, **extra, "controls": base["controls"] - sum(extra.values())}

CONTROL_CREDIT = {"in_place": 1.0, "needs_improvement": 0.5}
RISK_COST = {"critical": 10, "high": 10, "medium": 5, "low": 2}
OVERDUE_COST = 5

# A self-reported answer counts half as much as a check the device checker verified.
SELF_CHECK_WEIGHT = 0.5

_LEVEL_VALUE = {"low": 1, "medium": 2, "high": 3}

# Changes to these can move the score.
_SCORED_MODELS = (
    models.ControlAssessment,
    models.Risk,
    models.RemediationAction,
    models.WorkspaceSettings,  # switching checklists changes the score
    models.Device,  # removing a device takes its checks out of the score
    models.DeviceReport,
    models.MobileDevice,
    models.MobileCheck,
    models.NetworkScore,
    models.OnlineAccount,
)


def risk_level(likelihood: str, impact: str) -> str:
    """Same thresholds as the frontend (utils/risks.ts): 9 critical, 6+ high, 3+ medium."""
    value = _LEVEL_VALUE.get(likelihood, 1) * _LEVEL_VALUE.get(impact, 1)
    if value >= 9:
        return "critical"
    if value >= 6:
        return "high"
    if value >= 3:
        return "medium"
    return "low"


@dataclass
class Score:
    score: int
    controls_points: int
    risks_points: int
    actions_points: int
    controls_counted: int
    controls_in_place: int
    controls_needs_improvement: int
    controls_not_in_place: int
    controls_not_assessed: int
    controls_not_applicable: int
    open_risks: dict[str, int] = field(default_factory=dict)
    overdue_actions: int = 0
    controls_max: int = CONTROLS_MAX
    risks_max: int = RISKS_MAX
    actions_max: int = ACTIONS_MAX
    # None until a device has reported a pass or fail.
    devices_points: int | None = None
    devices_max: int = 0
    devices_reporting: int = 0
    device_checks_passed: int = 0
    device_checks_failed: int = 0
    # Self-checked phones and tablets (counted at SELF_CHECK_WEIGHT).
    self_checked_devices: int = 0
    self_checks_done: int = 0
    self_checks_not_done: int = 0
    # Phones and tablets whose latest check is too old to count.
    self_checks_stale: int = 0
    # None while the Network page has no score.
    network_points: int | None = None
    network_max: int = 0
    network_score: int | None = None
    # None until enough accounts are listed with an answer. No counts: a member sees only their own accounts.
    accounts_points: int | None = None
    accounts_max: int = 0

    def as_dict(self) -> dict:
        return asdict(self)


def _latest_status_by_key(db: Session) -> dict[str, str]:
    """The newest assessment's status for each control key (as the frontend picks it)."""
    rows = db.execute(
        select(
            models.ControlAssessment.control_key,
            models.ControlAssessment.status,
            models.ControlAssessment.assessed_at,
            models.ControlAssessment.id,
        )
    ).all()

    latest: dict[str, tuple] = {}
    for key, status, assessed_at, row_id in rows:
        key = key.upper()
        current = latest.get(key)
        if current is None or (assessed_at, row_id) > (current[1], current[2]):
            latest[key] = (status, assessed_at, row_id)

    return {key: value[0] for key, value in latest.items()}


def _device_checks(db: Session) -> dict[int, tuple[int, int]]:
    """Each device's (checks passed, checks failed) from its latest report."""
    latest: dict[int, tuple] = {}
    for device_id, received_at, row_id, passed, failed in db.execute(
        select(
            models.DeviceReport.device_id,
            models.DeviceReport.received_at,
            models.DeviceReport.id,
            models.DeviceReport.passed,
            models.DeviceReport.failed,
        )
    ):
        current = latest.get(device_id)
        if current is None or (received_at, row_id) > current[:2]:
            latest[device_id] = (received_at, row_id, passed, failed)
    return {device_id: row[2:] for device_id, row in latest.items()}


def _self_checks(db: Session, now: datetime | None) -> tuple[dict[int, tuple[int, int]], int]:
    """Each phone's (answers done, answers not done) from its latest self-check, and how many are too old to count."""
    latest: dict[int, tuple] = {}
    for device_id, checked_at, row_id, done, not_done in db.execute(
        select(
            models.MobileCheck.mobile_device_id,
            models.MobileCheck.checked_at,
            models.MobileCheck.id,
            models.MobileCheck.done,
            models.MobileCheck.not_done,
        )
    ):
        current = latest.get(device_id)
        if current is None or (checked_at, row_id) > current[:2]:
            latest[device_id] = (checked_at, row_id, done, not_done)
    fresh = {
        device_id: row[2:] for device_id, row in latest.items() if not ages.older_than(row[0], mobile_checks.STALE_AFTER_DAYS, now)
    }
    return fresh, len(latest) - len(fresh)


def _network(db: Session) -> int | None:
    """The network score as last worked out, or None while there's too little for one."""
    latest = network_score.latest(db)
    return latest.score if latest else None


def current_profile(db: Session) -> str:
    settings = db.scalar(select(models.WorkspaceSettings))
    return settings.profile if settings else "business"


@dataclass(frozen=True)
class Facts:
    """Everything the score is worked out from, so that it can also be worked out as if something were different (score_up.py)."""
    # Each control that counts on this checklist, and custom ones with an answer.
    controls: dict[str, str]
    # By device: (passed, failed), and for phones and tablets (done, not done).
    computers: dict[int, tuple[int, int]]
    phones: dict[int, tuple[int, int]]
    phones_stale: int
    network: int | None
    accounts: dict[int, dict]
    # By number: the level of each open risk.
    risks: dict[int, str]
    overdue: frozenset[int]


def facts(db: Session, today: date | None = None, profile: str | None = None, now: datetime | None = None) -> Facts:
    today = today or ages.shared_today(now)
    profile = profile or current_profile(db)
    # Assessments of the other profile's checklist are kept, but don't count:
    # they come back if the workspace is switched back.
    other_checklists = {
        key for name, keys in BASELINES.items() if name != profile for key in keys
    }
    statuses = {
        key: status for key, status in _latest_status_by_key(db).items()
        if key not in other_checklists
    }
    baseline = BASELINES[profile]
    extra = sorted(key for key, status in statuses.items() if status != "not_assessed" and key not in baseline)
    phones, stale = _self_checks(db, now)
    return Facts(
        controls={key: statuses.get(key, "not_assessed") for key in (*baseline, *extra)},
        computers=_device_checks(db),
        phones=phones,
        phones_stale=stale,
        network=_network(db),
        accounts=account_score.read(db),
        risks={
            number: risk_level(likelihood, impact) for number, likelihood, impact in db.execute(
                select(models.Risk.id, models.Risk.likelihood, models.Risk.impact).where(models.Risk.status.in_(["open", "in_progress"])))
        },
        overdue=frozenset(db.scalars(
            select(models.RemediationAction.id)
            .where(models.RemediationAction.status != "done")
            .where(models.RemediationAction.due_date < today)
        )),
    )


def compute(
    db: Session, today: date | None = None, profile: str | None = None, now: datetime | None = None,
) -> Score | None:
    """The score. `today` (the person's date) decides what's overdue; `now` decides how old checks are."""
    return work_out(facts(db, today, profile, now))


def work_out(known: Facts) -> Score | None:
    if all(status == "not_assessed" for status in known.controls.values()):
        return None

    checks_passed = sum(passed for passed, _ in known.computers.values())
    checks_failed = sum(failed for _, failed in known.computers.values())
    self_done = sum(done for done, _ in known.phones.values())
    self_not_done = sum(not_done for _, not_done in known.phones.values())
    counted_weight = checks_passed + checks_failed + SELF_CHECK_WEIGHT * (self_done + self_not_done)
    network = known.network
    accounts = account_score.work_out(known.accounts.values())
    most = maxes(devices=bool(counted_weight), network=network is not None, accounts=accounts is not None)
    accounts_points = None if accounts is None else round(most["accounts"] * accounts / 100)
    network_points = None if network is None else round(most["network"] * network / 100)
    if counted_weight:
        passed_weight = checks_passed + SELF_CHECK_WEIGHT * self_done
        devices_points = round(most["devices"] * passed_weight / counted_weight)
    else:
        devices_points = None

    counted = [status for status in known.controls.values() if status != "not_applicable"]
    credit = sum(CONTROL_CREDIT.get(status, 0.0) for status in counted)
    controls_points = round(most["controls"] * credit / len(counted)) if counted else most["controls"]

    open_risks = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    for level in known.risks.values():
        open_risks[level] += 1
    risk_cost = sum(RISK_COST[level] * count for level, count in open_risks.items())
    risks_points = max(0, most["risks"] - risk_cost)

    overdue = len(known.overdue)
    actions_points = max(0, most["actions"] - OVERDUE_COST * overdue)

    return Score(
        score=controls_points + (devices_points or 0) + (network_points or 0) + (accounts_points or 0) + risks_points + actions_points,
        controls_points=controls_points,
        risks_points=risks_points,
        actions_points=actions_points,
        controls_counted=len(counted),
        controls_in_place=sum(1 for s in counted if s == "in_place"),
        controls_needs_improvement=sum(1 for s in counted if s == "needs_improvement"),
        controls_not_in_place=sum(1 for s in counted if s == "not_in_place"),
        controls_not_assessed=sum(1 for s in counted if s == "not_assessed"),
        controls_not_applicable=len(known.controls) - len(counted),
        open_risks=open_risks,
        overdue_actions=overdue,
        controls_max=most["controls"],
        risks_max=most["risks"],
        actions_max=most["actions"],
        devices_points=devices_points,
        devices_max=most["devices"],
        devices_reporting=len(known.computers),
        device_checks_passed=checks_passed,
        device_checks_failed=checks_failed,
        self_checked_devices=len(known.phones),
        self_checks_done=self_done,
        self_checks_not_done=self_not_done,
        self_checks_stale=known.phones_stale,
        network_points=network_points,
        network_max=most["network"],
        network_score=network,
        accounts_points=accounts_points,
        accounts_max=most["accounts"],
    )


def record(db: Session, today: date | None = None) -> Score | None:
    """Save a snapshot if the score changed since the last one. Doesn't commit."""
    current = compute(db, today)
    if current is None:
        return None

    last = db.scalars(
        select(models.ScoreSnapshot)
        .order_by(models.ScoreSnapshot.recorded_at.desc(), models.ScoreSnapshot.id.desc())
        .limit(1)
    ).first()
    parts = (
        current.score, current.controls_points, current.risks_points,
        current.actions_points, current.devices_points, current.network_points, current.accounts_points,
    )
    if last and (
        last.score, last.controls_points, last.risks_points,
        last.actions_points, last.devices_points, last.network_points, last.accounts_points,
    ) == parts:
        return current

    db.add(models.ScoreSnapshot(
        score=current.score,
        controls_points=current.controls_points,
        risks_points=current.risks_points,
        actions_points=current.actions_points,
        devices_points=current.devices_points,
        network_points=current.network_points,
        accounts_points=current.accounts_points,
    ))
    return current


def history(db: Session, days: int) -> list[models.ScoreSnapshot]:
    """Snapshots from the last `days` days, plus the one in force when the window began."""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    in_window = db.scalars(
        select(models.ScoreSnapshot)
        .where(models.ScoreSnapshot.recorded_at >= since)
        .order_by(models.ScoreSnapshot.recorded_at, models.ScoreSnapshot.id)
    ).all()
    before = db.scalars(
        select(models.ScoreSnapshot)
        .where(models.ScoreSnapshot.recorded_at < since)
        .order_by(models.ScoreSnapshot.recorded_at.desc(), models.ScoreSnapshot.id.desc())
        .limit(1)
    ).all()
    return [*before, *in_window]


def record_now() -> None:
    """For the app server's hourly check (overdue actions change with the date)."""
    with SessionLocal() as db:
        workspace_ids = db.scalars(select(models.Workspace.id)).all()
    for workspace_id in workspace_ids:
        with SessionLocal() as db:
            tenancy.use_workspace(db, workspace_id)
            record(db)
            db.commit()


# -----------------------------------------
# Record automatically when scored data changes
# -----------------------------------------

_FLAG = "security_score_changed"


def changed(session: Session) -> None:
    """For a delete that goes straight to the database, which the check below can't see."""
    session.info[_FLAG] = True


@event.listens_for(SessionLocal, "after_flush")
def _note_scored_changes(session: Session, _flush_context) -> None:
    if any(
        isinstance(item, _SCORED_MODELS)
        for item in (*session.new, *session.dirty, *session.deleted)
    ):
        session.info[_FLAG] = True


@event.listens_for(SessionLocal, "before_commit")
def _record_on_commit(session: Session) -> None:
    # Flush first so this commit's own changes are counted.
    session.flush()
    # A session with no workspace (command line, restores) has no score to update.
    if session.info.pop(_FLAG, False) and tenancy.workspace_id(session) is not None:
        record(session)
