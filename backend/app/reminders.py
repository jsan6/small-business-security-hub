"""Reminders for the header bell, worked out from current data for each person.

Nothing is sent anywhere: reminders only show inside the app. Each one has a
key that names what it's about and when (for example "task:12:overdue:2026-12-10"),
so dismissing or snoozing it is remembered per person (models.ReminderState),
and a new situation (a changed due date, a fresh update) brings it back.

    Task overdue      an open action you own, or nobody owns, past its due date
    Task due soon     the same, due within the next 7 days
    Stale risk        an open risk not updated in over 90 days
    Checklist review  answers on your checklist more than a year old (one reminder).
                      Before that, a check-up: answers that go out of date by
                      themselves (score.CHECK_UP_KEYS), after 90 days
    Backup            owners only: no backup in the last 2 days, or none yet
    Copied elsewhere  owners only, once a month from the 8th: is a copy of the
                      backups somewhere other than this computer? "Yes" is the
                      same as dismissing it. Not in the first week of backups
    Quiet device      owners only: a paired device hasn't reported in 3 days
    Device to fix     owners only: a device's latest report has failing checks
                      (urgent when a core protection is off)
    Wrapped           days 1-7 of a month: last month's look back is ready
                      (only if the workspace had a score or activity by then)
    Phone to fix      a self-checked phone or tablet has items not done (urgent
                      when its screen lock or updates aren't); for its owner
                      and workspace owners
    Re-check a phone  never checked, or last checked over 90 days ago; same people
    Certificate       owners only: a checked domain's HTTPS certificate expires
                      within 21 days (urgent within 7), from its latest check
    New on the Wi-Fi  owners only: a device found after the first day that nobody
                      has answered for yet, one reminder each, ever. Not for one
                      behind an extender without a name: only its address is
                      known, and that moves from device to device
    Known weakness    owners only: a device of yours is a model on the public list
                      of weaknesses attackers have used (weaknesses.py), until
                      they say they updated it. One per device and weakness
    Two-step off      anyone who hasn't turned on two-step sign-in
    Two-step alert    urgent: someone entered this person's password correctly
                      but not their two-step code, in the last 7 days. Keyed
                      by the hour of the latest attempt, so it shows at most
                      once an hour
    Someone hacked    owners only: someone started "I think I got hacked", or
                      finished it. At home, only if they chose to say so
                      (bad_day.py). Never what they answered
    New sign-in       urgent: a sign-in from a browser, system or country this
                      account hadn't used before, in the last 7 days. "Was this
                      you?" Whoever just signed in there can't see it or answer
                      it: it's for the person's other devices

"today" comes from the browser so due dates follow the person's own calendar.
"""

import hashlib
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import (
    ages,
    app_watch,
    backup,
    bad_day,
    breach_watch,
    calendar_api,
    checker_download,
    email_codes,
    email_sender,
    guides,
    helpers,
    login_events,
    mobile_checks,
    models,
    network,
    network_doors,
    newest,
    schemas,
    score,
    sealing,
    server_doors,
    tenancy,
    weaknesses,
)
from .audit import Audit
from .auth import current_user, get_audit
from .database import get_db
from .domain_checks import CERTIFICATE_URGENT_DAYS, CERTIFICATE_WARNING_DAYS
from .security import plain_email

DUE_SOON_DAYS = 7
STALE_RISK_DAYS = 90
REVIEW_AFTER_DAYS = 365
BACKUP_STALE_DAYS = 2
BACKUP_COPY_FROM_DAY = 8  # a yes on the 31st isn't followed by the same question the next day
DEVICE_QUIET_DAYS = 3  # a daily schedule, with room for a long weekend
MAX_SNOOZE_DAYS = 90
REVIEW_TITLES_SHOWN = 3
WRAPPED_DAYS = 7  # how long into a month the look back at the last one is offered

# Check ids whose failure leaves a device badly exposed: from the Mac checker
# (agent/checker/macos.py) and the Windows one (agent/windows/checks.ps1).
CORE_DEVICE_CHECKS = {
    "disk_encryption", "os_supported",                 # both
    "system_integrity_protection", "gatekeeper",       # Mac
    "antivirus", "uac",                                # Windows
}

Severity = Literal["urgent", "warning", "info"]
SEVERITY_ORDER = {"urgent": 0, "warning": 1, "info": 2}


def backup_api_allowed(db: Session) -> bool:
    """In-app backups only for a copy that holds one workspace and isn't a shared service."""
    return not tenancy.hosted() and tenancy.workspace_count(db) <= 1


def _plural(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


def _format(day: date) -> str:
    return f"{day:%b} {day.day}, {day.year}"


def _normalise(value: str | None) -> str:
    return (value or "").strip().lower()


def _is_for(action: models.RemediationAction, user: models.User) -> bool:
    """Same rule as My tasks on the Overview: yours by name or email, or nobody's."""
    owner = _normalise(action.owner)
    return owner in ("", _normalise(user.name), _normalise(user.email))


def _reminder(key, kind, severity: Severity, title, detail, page, when: date | None = None) -> dict:
    return {
        "key": key,
        "kind": kind,
        "severity": severity,
        "title": title,
        "detail": detail,
        "page": page,
        "on": when,
    }


def _tasks(db: Session, user: models.User, today: date) -> list[dict]:
    found = []
    actions = db.scalars(
        select(models.RemediationAction)
        .where(models.RemediationAction.status != "done")
        .where(models.RemediationAction.due_date.is_not(None))
        .order_by(models.RemediationAction.id)
    )
    for action in actions:
        if not _is_for(action, user):
            continue
        due = action.due_date
        days = (due - today).days
        mine = "" if _normalise(action.owner) else " · No owner yet"
        if days < 0:
            found.append(_reminder(
                f"task:{action.id}:overdue:{due.isoformat()}", "task_overdue", "urgent",
                f"Overdue: {action.title}",
                f"Was due {_format(due)}, {_plural(-days, 'day')} ago{mine}",
                "Remediation", due,
            ))
        elif days <= DUE_SOON_DAYS:
            when = "today" if days == 0 else "tomorrow" if days == 1 else f"in {days} days"
            found.append(_reminder(
                f"task:{action.id}:due:{due.isoformat()}", "task_due_soon", "warning",
                f"Due {when}: {action.title}",
                f"Due {_format(due)}{mine}",
                "Remediation", due,
            ))
    return found


def _stale_risks(db: Session, now: datetime) -> list[dict]:
    found = []
    risks = db.scalars(select(models.Risk).where(models.Risk.status.in_(["open", "in_progress"])).order_by(models.Risk.id))
    for risk in risks:
        updated = risk.updated_at.date()
        if not ages.older_than(risk.updated_at, STALE_RISK_DAYS, now):
            continue
        days = ages.days_old(risk.updated_at, now)
        level = score.risk_level(risk.likelihood, risk.impact)
        found.append(_reminder(
            f"risk:{risk.id}:stale:{updated.isoformat()}", "risk_stale",
            "urgent" if level in ("critical", "high") else "warning",
            f"Review risk: {risk.title}",
            f"{level.capitalize()} risk, not updated in {_plural(days, 'day')}. "
            "Check it's still accurate, or update its status.",
            "Risk Register", updated,
        ))
    return found


def _checklist_review(db: Session, now: datetime) -> list[dict]:
    profile = score.current_profile(db)
    other = {key for name, keys in score.BASELINES.items() if name != profile for key in keys}

    latest: dict[str, models.ControlAssessment] = {}
    for item in db.scalars(select(models.ControlAssessment).order_by(models.ControlAssessment.id)):
        key = item.control_key.upper()
        if key in other:
            continue
        current = latest.get(key)
        if current is None or (item.assessed_at, item.id) > (current.assessed_at, current.id):
            latest[key] = item

    old = sorted(
        (item for item in latest.values()
         if item.status != "not_assessed" and ages.older_than(item.assessed_at, REVIEW_AFTER_DAYS, now)),
        key=lambda item: (item.assessed_at, item.id),
    )
    if not old:
        due = [item.assessed_at for key, item in latest.items() if key in score.CHECK_UP_KEYS
               and item.status not in ("not_assessed", "not_applicable") and ages.older_than(item.assessed_at, score.CHECK_UP_DAYS, now)]
        if not due:
            return []
        # Named after the oldest answer: dismissing it lasts until that one is looked at again.
        return [_reminder(
            f"checklist:checkup:{min(due).date().isoformat()}", "checklist_review", "info",
            "Time for a 10-minute check-up",
            f"{_plural(len(due), 'answer')} from over 3 months ago that may have changed. One question at a time.",
            "Security Assessments", min(due).date(),
        )]

    oldest = old[0].assessed_at.date()
    names = ", ".join(item.title for item in old[:REVIEW_TITLES_SHOWN])
    more = f" and {len(old) - REVIEW_TITLES_SHOWN} more" if len(old) > REVIEW_TITLES_SHOWN else ""
    return [_reminder(
        # Count in the key: another answer going stale brings it back.
        f"checklist:review:{oldest.isoformat()}:{len(old)}", "checklist_review", "info",
        f"{_plural(len(old), 'checklist answer')} over a year old",
        f"Things change: check these are still right. {names}{more}.",
        "Security Assessments", oldest,
    )]


def _backup(db: Session, user: models.User, now: datetime) -> list[dict]:
    # Backups cover the whole server, so customers of a shared one don't manage them.
    if user.role != "owner" or not backup.supported() or not backup_api_allowed(db):
        return []
    last = backup.latest()
    if last is None:
        return [_reminder(
            "backup:never", "backup", "warning",
            "Make your first backup",
            "Back up now and download a copy to keep somewhere other than this computer.",
            "Account",
        )]
    created = last.created_at if last.created_at.tzinfo else last.created_at.replace(tzinfo=timezone.utc)
    age = now - created
    if age <= timedelta(days=BACKUP_STALE_DAYS):
        return []
    return [_reminder(
        f"backup:{created.date().isoformat()}", "backup", "warning",
        "Time for a backup",
        f"Your last backup was {_plural(age.days, 'day')} ago.",
        "Account", created.date(),
    )]


def _backup_copied(db: Session, user: models.User, today: date, now: datetime) -> list[dict]:
    """Security Hub can't see where a copy went, so it asks."""
    if user.role != "owner" or today.day < BACKUP_COPY_FROM_DAY or not backup.supported() or not backup_api_allowed(db):
        return []
    made = [info.created_at for info in backup.list_backups()]
    if not made:
        return []
    first = made[-1] if made[-1].tzinfo else made[-1].replace(tzinfo=timezone.utc)
    if now - first < timedelta(days=7):
        return []
    return [_reminder(
        f"backup-copy:{today:%Y-%m}", "backup_copy", "info",
        "Is there a copy of your backups somewhere else?",
        "If this computer breaks or is stolen, the backups on it go too. "
        "Download the newest one and copy it to a USB drive or cloud storage.",
        "Account",
    )]


def _quiet_devices(db: Session, user: models.User, now: datetime) -> list[dict]:
    if user.role != "owner":
        return []
    found = []
    for device in db.scalars(select(models.Device).order_by(models.Device.id)):
        last = device.last_report_at or device.paired_at
        last = last if last.tzinfo else last.replace(tzinfo=timezone.utc)
        days = (now - last).days
        if days < DEVICE_QUIET_DAYS:
            continue
        found.append(_reminder(
            f"device:{device.id}:quiet:{last.date().isoformat()}", "device_quiet", "warning",
            f"{device.name} hasn't reported in {_plural(days, 'day')}",
            "It may be switched off, or not scheduled. Run its checker with --schedule (-Schedule on Windows).",
            "Devices", last.date(),
        ))
    return found


def _last_reports(db: Session) -> dict[int, models.DeviceReport]:
    return newest.of_each(db, models.DeviceReport.device_id, models.DeviceReport.received_at)


def _failing_devices(db: Session, user: models.User, reports: dict | None = None) -> list[dict]:
    if user.role != "owner":
        return []
    found, hidden = [], sealing.reminder_names(db)
    reports = _last_reports(db) if reports is None else reports
    for device in db.scalars(select(models.Device).order_by(models.Device.id)):
        report = reports.get(device.id)
        try:
            checks = report.checks if report else []
        except sealing.Unreadable as error:
            sealing.log_unreadable(error)  # the Devices page says so; the next report replaces it
            continue
        failing = [check for check in checks if check.get("status") == "fail"]
        if not failing:
            continue
        ids = sorted(check["id"] for check in failing)
        core = any(check_id in CORE_DEVICE_CHECKS for check_id in ids)
        names = ", ".join(check["title"] for check in failing[:REVIEW_TITLES_SHOWN])
        if len(failing) > REVIEW_TITLES_SHOWN:
            names += f" and {len(failing) - REVIEW_TITLES_SHOWN} more"
        collected = report.collected_at
        # The key names the set of failing checks (hashed, with the data key mixed in),
        # so a different set brings the reminder back after a dismiss. So does
        # changing the data key, once.
        which = hashlib.sha256(",".join(ids).encode()).hexdigest()[:16]
        found.append(_reminder(
            hidden(f"device:{device.id}:failing:{which}"), "device_failing",
            "urgent" if core else "warning",
            f"{device.name}: {_plural(len(failing), 'thing')} to fix ({names})",
            "Open Device checks to see how to fix each one.",
            "Devices", collected.date() if collected else None,
        ))
    return found


def _apps(db: Session, user: models.User, today: date) -> list[dict]:
    if user.role != "owner":
        return []
    found, hidden = [], sealing.reminder_names(db)
    known = app_watch.of_all(db)
    for device in db.scalars(select(models.Device).order_by(models.Device.name, models.Device.id)):
        apps = app_watch.to_remind(known.get(device.id), today)
        if not apps:
            continue
        which = hashlib.sha256(",".join(sorted(f"{app['key']} {app['may']['id']}" for app in apps)).encode()).hexdigest()[:16]
        names = ", ".join(app["name"] for app in apps[:3]) + (f" and {len(apps) - 3} more" if len(apps) > 3 else "")
        found.append(_reminder(
            hidden(f"apps:{device.id}:may:{which}"), "app_weakness", "warning", f"{device.name}: update {names}",
            "Attackers have used a weakness in an older version. Yours may be affected.", "Devices", max(app["may"]["added"] for app in apps),
        ))
    return found


def _outdated_checkers(db: Session, user: models.User, reports: dict) -> list[dict]:
    if user.role != "owner":
        return []
    found = []
    for device in db.scalars(select(models.Device).order_by(models.Device.id)):
        report = reports.get(device.id)
        if report is None:
            continue
        newer = checker_download.available_update(device.platform, report.checker_version)
        if newer is None:
            continue
        # One per version offered, so the next release brings it back after a dismiss.
        found.append(_reminder(
            f"device:{device.id}:checker:{newer}", "device_outdated", "info",
            f"{device.name}: a newer checker is available ({report.checker_version} to {newer})",
            "Open Device checks and click Update the checker on it. It keeps the device's pairing.",
            "Devices",
        ))
    return found


def _new_on_the_network(db: Session, user: models.User, offset: timedelta) -> list[dict]:
    if user.role != "owner" or network.agreed(db) is None:
        return []
    where = "your Wi-Fi" if score.current_profile(db) == "personal" else "the office network"
    found = []
    new = select(models.NetworkDevice).where(
        models.NetworkDevice.answer.is_(None), models.NetworkDevice.starting.is_(False),
        models.NetworkDevice.is_router.is_(False), models.NetworkDevice.computer_id.is_(None),
    )
    for row in db.scalars(new.order_by(models.NetworkDevice.id)):
        device = network.describe(row)
        if device["through"] and not device["name"]:
            continue
        first_seen = (row.first_seen_at + offset).date()
        found.append(_reminder(
            f"network:device:{row.id}:new", "network_new", "warning",
            f"New device on {where}: do you recognize it?",
            f"{device['called']}, first seen {_format(first_seen)}. Open Network to say whether it's yours.",
            "Network", first_seen,
        ))
    return found


def _weaknesses(db: Session, user: models.User) -> list[dict]:
    if user.role != "owner" or network.agreed(db) is None or weaknesses.list_date() is None:
        return []
    found = []
    mine = select(models.NetworkDevice).where(models.NetworkDevice.answer == "mine")
    for row in db.scalars(mine.order_by(models.NetworkDevice.id)):
        device = network.describe(row)
        known = device["weaknesses"]
        if not known or not known["found"] or known["settled"]:
            continue
        newest = known["found"][0]
        found.append(_reminder(
            # A newer one brings it back once; the others don't.
            f"network:device:{row.id}:weakness:{newest['id']}", "network_weakness", "warning",
            f"Update {device['called']}: its model may have a known weakness",
            "Open Network to see what the public list says. An update may have fixed yours already.",
            "Network", newest["added"],
        ))
    return found


# What each kind of open door is called here; the page explains them (frontend/src/data/networkDoors.ts).
_DOORS = {
    "ftp": "file transfer without encryption (FTP)", "telnet": "remote sign-in without encryption (Telnet)",
    "files": "file sharing", "video": "a video stream", "database": "a database", "screen": "remote control of its screen",
}


def _open_doors(db: Session, user: models.User) -> list[dict]:
    """Risky doors a check found: once for each kind of door on each device."""
    if user.role != "owner" or network.agreed(db) is None:
        return []
    D, C = models.NetworkDevice, models.NetworkDoorCheck
    found = []
    checked = select(D, C).join(C, C.device_id == D.id).where(D.answer == "mine", C.results_at.is_not(None))
    for row, check in db.execute(checked.order_by(D.id)):
        device = network.describe(row)
        results = network_doors.found(check, device["kind"])
        for door in results["to_close"] if results else ():
            found.append(_reminder(
                f"network:device:{row.id}:door:{door}", "network_door", "warning",
                f"{device['called']} has a door open: {_DOORS[door]}",
                "Open Network to see what it is and how to close it, or to say it's open on purpose.",
                "Network", check.results_at.date(),
            ))
    return found


def _server_doors(db: Session, user: models.User) -> list[dict]:
    """Open on a server of yours, and you didn't say it should be: once for each door."""
    if user.role != "owner":
        return []
    D, C = models.Domain, models.ServerDoorCheck
    names = {**_DOORS, "ssh": "remote sign-in (SSH)", "settings": "a second website or a settings page", "website": "a website"}
    found = []
    for domain, check in db.execute(select(D, C).join(C, C.domain_id == D.id).where(D.verified_at.is_not(None)).order_by(D.id)):
        for door in server_doors.unexpected(check):
            found.append(_reminder(
                f"domain:{domain.id}:door:{door}", "network_door", "warning",
                f"{domain.name} has a door open: {names[server_doors.DOORS[door]]}",
                "Open Domain check to see how to close it, or to say it should be open.",
                "Domain check", check.results_at.date(),
            ))
    return found


def _wrapped(db: Session, today: date, offset: timedelta = timedelta()) -> list[dict]:
    if today.day > WRAPPED_DAYS:
        return []
    last_month = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
    # Only once there's something to look back on: a score or activity before this month.
    began = datetime.combine(today.replace(day=1), datetime.min.time(), tzinfo=timezone.utc) - offset
    has_history = db.scalar(
        select(models.ScoreSnapshot.id).where(models.ScoreSnapshot.recorded_at < began).limit(1)
    ) or db.scalar(
        select(models.AuditEvent.id).where(models.AuditEvent.occurred_at < began).limit(1)
    )
    if not has_history:
        return []
    return [_reminder(
        f"wrapped:{last_month:%Y-%m}", "wrapped", "info",
        f"Your {last_month:%B} in security is ready",
        "A look back at what you fixed, your score and your fortress.",
        "Wrapped", last_month,
    )]


def _phones(db: Session, user: models.User, now: datetime) -> list[dict]:
    """Self-checked phones and tablets: for whoever the device belongs to, and owners."""
    found, hidden = [], sealing.reminder_names(db)
    devices = select(models.MobileDevice).order_by(models.MobileDevice.id)
    if user.role != "owner":
        devices = devices.where(models.MobileDevice.owner_user_id == user.id)
    devices = db.scalars(devices).all()
    checks = newest.of_each(
        db, models.MobileCheck.mobile_device_id, models.MobileCheck.checked_at, only=[device.id for device in devices])
    for device in devices:
        check = checks.get(device.id)
        if check is None:
            found.append(_reminder(
                f"phone:{device.id}:unchecked", "phone_recheck", "info",
                f"Check {device.name}",
                "Go through its self-check on the Device checks page: about 5 minutes, with the device in hand.",
                "Devices", None,
            ))
            continue

        checked = check.checked_at if check.checked_at.tzinfo else check.checked_at.replace(tzinfo=timezone.utc)
        if ages.older_than(checked, mobile_checks.RECHECK_AFTER_DAYS, now):
            found.append(_reminder(
                f"phone:{device.id}:recheck:{checked.date().isoformat()}", "phone_recheck", "warning",
                f"Time to check {device.name} again",
                f"It was last checked {_plural(ages.days_old(checked, now), 'day')} ago. Settings change with updates and "
                "new apps; after 180 days its check stops counting towards the score.",
                "Devices", checked.date() + timedelta(days=mobile_checks.RECHECK_AFTER_DAYS),
            ))

        try:
            answers = check.answers
        except sealing.Unreadable as error:
            sealing.log_unreadable(error)  # the Devices page says so; checking again replaces it
            continue
        missing = mobile_checks.not_done(device.kind, answers)
        if not missing:
            continue
        ids = sorted(item.id for item in missing)
        names = ", ".join(item.title for item in missing[:REVIEW_TITLES_SHOWN])
        if len(missing) > REVIEW_TITLES_SHOWN:
            names += f" and {len(missing) - REVIEW_TITLES_SHOWN} more"
        which = hashlib.sha256(",".join(ids).encode()).hexdigest()[:16]
        found.append(_reminder(
            hidden(f"phone:{device.id}:fix:{which}"), "phone_to_fix",
            "urgent" if any(item.core for item in missing) else "warning",
            f"{device.name}: {_plural(len(missing), 'thing')} to fix ({names})",
            "Open Device checks to see how to fix each one, then check it again.",
            "Devices", checked.date(),
        ))
    return found


def _domain_certificates(db: Session, user: models.User, now: datetime) -> list[dict]:
    if user.role != "owner":
        return []
    found = []
    scans = newest.of_each(db, models.DomainScan.domain_id, models.DomainScan.run_at)
    watches = {watch.domain_id: watch for watch in db.scalars(select(models.CertificateWatch))}
    for domain in db.scalars(select(models.Domain).order_by(models.Domain.id)):
        latest = scans.get(domain.id)
        expires = latest.certificate_expires_at if latest else None
        watch = watches.get(domain.id)
        if watch and watch.checked_at and (latest is None or watch.checked_at >= latest.run_at):
            if watch.problem == "not_valid":
                found.append(_reminder(
                    f"domain:{domain.id}:cert:not_valid", "domain_certificate", "urgent", f"{domain.name}'s certificate isn't valid",
                    "Visitors see a warning. It may have expired, or be made for another name. Run the domain check to see more.",
                    "Domain check", watch.checked_at.date(),
                ))
                continue
            expires = watch.expires_at or expires
        if expires is None:
            continue
        expires = expires if expires.tzinfo else expires.replace(tzinfo=timezone.utc)
        days = (expires - now).days
        if days >= CERTIFICATE_WARNING_DAYS:
            continue
        title = (
            f"{domain.name}'s certificate has expired" if expires <= now
            else f"{domain.name}'s certificate expires in {_plural(max(days, 0), 'day')}"
        )
        found.append(_reminder(
            f"domain:{domain.id}:cert:{expires.date().isoformat()}", "domain_certificate",
            "urgent" if days < CERTIFICATE_URGENT_DAYS else "warning",
            title,
            "Renew it, or check that automatic renewal is working, then run the domain check again.",
            "Domain check", expires.date(),
        ))
    return found


def _bad_days(db: Session, user: models.User) -> list[dict]:
    found = []
    for row, name in bad_day.told_to(db, user):
        done = row.finished_at is not None
        when = row.finished_at or row.started_at
        found.append(_reminder(
            # With the time: SQLite can give a new row a deleted one's number.
            f"bad_day:{row.id}:{int(row.started_at.timestamp())}:{'finished' if done else 'started'}", "bad_day",
            "info" if done else "urgent",
            f"{name} finished “I think I got hacked”" if done else f"{name} started “I think I got hacked”",
            f"{when:%b} {when.day} at {when:%H:%M} UTC. Ask how you can help. Their answers are private.",
            "Overview", when.date(),
        ))
    return found


def _helpers(db: Session, user: models.User) -> list[dict]:
    if user.role != "owner":
        return []
    return [_reminder(
        f"helper:{link.id}:{int(link.created_at.timestamp())}", "helper_waiting", "urgent", f"{name} used your helper code. Is it them?",
        "They see nothing until you say yes. Not someone you know? Say no.", "Family helper",
    ) for link, name in helpers.waiting(db)]


def _guides(db: Session, user: models.User, today: date) -> list[dict]:
    """Only the ones they asked for."""
    return [_reminder(
        f"guide:{row.guide}:{row.remind_on}", "guide", "info", *guides.REMINDERS[row.guide], "Guides", row.remind_on,
    ) for row in guides.due(db, user, today)]


def _calendar(db: Session, user: models.User, today: date) -> list[dict]:
    return [_reminder(
        f"calendar:{row.key}:{row.next_on}", "calendar", "info", item["title"], item["detail"], "Guides", row.next_on,
    ) for row, item in calendar_api.due(db, user, today)]


def _breaches(db: Session, user: models.User) -> list[dict]:
    """One for each address with breaches found since it's being watched, until the person has looked."""
    found, hidden = [], sealing.reminder_names(db)
    for watch in breach_watch.mine(db, user):
        details = breach_watch.read(watch)
        new = [breach for breach in (details or {}).get("breaches", []) if breach["new"]]
        if new:
            names = ", ".join(breach["title"] for breach in new[:3]) + (f" and {len(new) - 3} more" if len(new) > 3 else "")
            which = hashlib.sha256(",".join(sorted(breach["name"] for breach in new)).encode()).hexdigest()[:16]
            found.append(_reminder(
                # Which breaches is private, so the key that's kept for "dismissed" doesn't say it.
                hidden(f"breach:{watch.id}:new:{which}"), "breach", "urgent",
                "Your email appeared in a new data breach", f"{names}. See what leaked and what to do.", "Online accounts",
            ))
    return found


TWO_STEP_ALERT_DAYS = 7


def _two_step(db: Session, user: models.User, now: datetime) -> list[dict]:
    found = []
    if user.two_step_enabled_at is None:
        found.append(_reminder(
            "two_step:off", "two_step_off", "warning",
            "Turn on two-step sign-in",
            "Then someone who learns your password still can't sign in as you. "
            "It takes about 2 minutes, with an authenticator app on your phone.",
            "Two-step sign-in",
        ))
    latest = db.scalar(
        select(models.LoginEvent)
        .where(
            models.LoginEvent.user_id == user.id,
            models.LoginEvent.outcome.in_(["wrong_code", "code_locked"]),
            models.LoginEvent.occurred_at >= now - timedelta(days=TWO_STEP_ALERT_DAYS),
        )
        .order_by(models.LoginEvent.occurred_at.desc(), models.LoginEvent.id.desc())
        .limit(1)
    )
    if latest is not None:
        when = latest.occurred_at if latest.occurred_at.tzinfo else latest.occurred_at.replace(tzinfo=timezone.utc)
        where = ", ".join(part for part in (latest.city, latest.country) if part)
        found.append(_reminder(
            f"two_step:alert:{when:%Y-%m-%dT%H}", "two_step_alert", "urgent",
            "Someone entered your password correctly but not your two-step code",
            "If this wasn't you, change your password now. "
            f"Last try: {when:%b} {when.day} at {when:%H:%M} UTC"
            + (f", from {latest.browser}" if latest.browser else "")
            + (f" near {where}" if where else "") + ".",
            "Change password", when.date(),
        ))
    return found


NEW_SIGN_IN_DAYS = 7
NEW_SIGN_INS_SHOWN = 3
_NEW_SIGN_IN = "sign_in:"


def _new_sign_ins(db: Session, user: models.User, now: datetime) -> list[models.LoginEvent]:
    """Sign-ins from somewhere new that this browser may ask about, latest first.

    Someone who got in with a stolen password mustn't be able to answer "yes,
    that was me", so a browser never sees a sign-in that looks like its own:
    the same kind of browser and system, from the same country. The weekly
    email has no browser, so it counts them all.
    """
    found = db.scalars(
        select(models.LoginEvent)
        .where(
            models.LoginEvent.user_id == user.id,
            models.LoginEvent.outcome == "success",
            models.LoginEvent.new_device.is_(True),
            models.LoginEvent.occurred_at >= now - timedelta(days=NEW_SIGN_IN_DAYS),
        )
        .order_by(models.LoginEvent.occurred_at.desc(), models.LoginEvent.id.desc())
    ).all()
    signed_in_at = db.info.get("signed_in_at")
    if not found or signed_in_at is None:
        return list(found)
    here = db.scalar(
        select(models.LoginEvent)
        .where(
            models.LoginEvent.user_id == user.id,
            models.LoginEvent.outcome == "success",
            models.LoginEvent.occurred_at <= signed_in_at,
        )
        .order_by(models.LoginEvent.occurred_at.desc(), models.LoginEvent.id.desc())
        .limit(1)
    )
    if here is None:  # signed in over 90 days ago, so before any of these
        return list(found)
    return [event for event in found
            if (event.browser, event.os, event.country) != (here.browser, here.os, here.country)]


def _sign_in_reminders(db: Session, user: models.User, now: datetime) -> list[dict]:
    found = []
    for event in _new_sign_ins(db, user, now)[:NEW_SIGN_INS_SHOWN]:
        when = event.occurred_at if event.occurred_at.tzinfo else event.occurred_at.replace(tzinfo=timezone.utc)
        where = ", ".join(part for part in (event.city, event.country) if part)
        found.append(_reminder(
            f"{_NEW_SIGN_IN}{event.id}", "new_sign_in", "urgent",
            f"New sign-in: {login_events.device_label(event.browser, event.os)}",
            f"Was this you? {when:%b} {when.day} at {when:%H:%M} UTC" + (f", near {where}" if where else "")
            + ". If it wasn't, change your password now. That also signs out every other device.",
            "Change password", when.date(),
        ))
    return found


def _check_may_answer(db: Session, user: models.User, key: str) -> models.LoginEvent | None:
    """The sign-in this reminder is about, if it's about one. 403 if it isn't this browser's to answer."""
    if not key.startswith(_NEW_SIGN_IN):
        return None
    for event in _new_sign_ins(db, user, datetime.now(timezone.utc)):
        if key == f"{_NEW_SIGN_IN}{event.id}":
            return event
    raise HTTPException(403, "Answer this on another device you were already signed in on.")


def _email_address(user: models.User) -> list[dict]:
    """Only where a code can really be sent."""
    if email_codes.confirmed(user) or not plain_email(user.email) or not email_sender.status()["available"]:
        return []
    return [_reminder(
        "email:unconfirmed", "email_unconfirmed", "info", "Confirm your email address",
        "Then you can get back in with an emailed code if you forget your password. It takes about a minute.", "Your email address",
    )]


def current(
    db: Session, user: models.User, today: date, now: datetime | None = None, offset: timedelta = timedelta(),
) -> list[dict]:
    """Every reminder that applies to this person today, most urgent first.

    `offset` is how far the person's clock is ahead of UTC. Ties keep the order below, and each part reads its rows in id order, so the
    list is the same every time.
    """
    now = now or datetime.now(timezone.utc)
    # Each computer's last report: two parts need it, and only owners see those.
    reports = _last_reports(db) if user.role == "owner" else {}
    items = (
        _tasks(db, user, today)
        + _stale_risks(db, now)
        + _checklist_review(db, now)
        + _backup(db, user, now)
        + _backup_copied(db, user, today, now)
        + _quiet_devices(db, user, now)
        + _failing_devices(db, user, reports)
        + _outdated_checkers(db, user, reports)
        + _new_on_the_network(db, user, offset)
        + _weaknesses(db, user)
        + _open_doors(db, user)
        + _server_doors(db, user)
        + _wrapped(db, today, offset)
        + _phones(db, user, now)
        + _domain_certificates(db, user, now)
        + _two_step(db, user, now)
        + _sign_in_reminders(db, user, now)
        + _bad_days(db, user)
        + _breaches(db, user)
        + _guides(db, user, today)
        + _calendar(db, user, today)
        + _apps(db, user, today)
        + _helpers(db, user)
        + _email_address(user)
    )
    return sorted(items, key=lambda item: (SEVERITY_ORDER[item["severity"]], item["on"] or date.max))


# -----------------------------------------
# Routes
# -----------------------------------------

router = APIRouter(prefix="/reminders", tags=["reminders"])


def _today(value: date | None) -> date:
    server_today = date.today()
    if value is None:
        return server_today
    # Time zones differ by at most a day or so; anything further is a mistake.
    if abs((value - server_today).days) > 2:
        raise HTTPException(422, "today must be the current date")
    return value


def _states(db: Session, user: models.User) -> dict[str, models.ReminderState]:
    rows = db.scalars(select(models.ReminderState).where(models.ReminderState.user_id == user.id))
    return {row.key: row for row in rows}


def visible(
    db: Session, user: models.User, today: date, now: datetime | None = None, offset: timedelta = timedelta(),
) -> tuple[list[dict], int]:
    """(reminders this person sees today, how many they've dismissed or snoozed).

    The bell and the weekly email (email_summaries.py) both use this, so they always agree.
    """
    states = _states(db, user)
    shown, hidden = [], 0
    for item in current(db, user, today, now, offset):
        state = states.get(item["key"])
        if state and (state.dismissed or (state.snoozed_until and state.snoozed_until > today)):
            hidden += 1
        else:
            shown.append(item)
    return shown, hidden


@router.get("", response_model=schemas.RemindersRead)
def list_reminders(
    today: date | None = Query(default=None, description="The person's own date, YYYY-MM-DD"),
    utc_offset_minutes: int = Query(default=0, ge=-14 * 60, le=14 * 60,
                                    description="How far ahead of UTC the person's clock is"),
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    shown, hidden = visible(db, user, _today(today), offset=timedelta(minutes=utc_offset_minutes))
    return {"items": shown, "hidden": hidden}


def _state_for(db: Session, user: models.User, key: str) -> models.ReminderState:
    state = db.scalar(
        select(models.ReminderState)
        .where(models.ReminderState.user_id == user.id)
        .where(models.ReminderState.key == key)
    )
    if state is None:
        state = models.ReminderState(user_id=user.id, key=key)
        db.add(state)
    return state


@router.post("/dismiss", status_code=204)
def dismiss(
    payload: schemas.ReminderKey,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
    audit: Audit = Depends(get_audit),
):
    if event := _check_may_answer(db, user, payload.key):
        audit.log(
            "auth.new_device_confirmed",
            f"Said the sign-in from {login_events.device_label(event.browser, event.os)} was them",
            entity_type="user", entity_id=user.id,
        )
    state = _state_for(db, user, payload.key)
    state.dismissed = True
    state.snoozed_until = None
    db.commit()
    return Response(status_code=204)


@router.post("/snooze", status_code=204)
def snooze(
    payload: schemas.ReminderSnooze,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    if not 0 < (payload.until - _today(payload.today)).days <= MAX_SNOOZE_DAYS + 1:
        raise HTTPException(422, f"Snooze for between 1 and {MAX_SNOOZE_DAYS} days")
    _check_may_answer(db, user, payload.key)
    state = _state_for(db, user, payload.key)
    state.dismissed = False
    state.snoozed_until = payload.until
    db.commit()
    return Response(status_code=204)


@router.post("/restore", status_code=204)
def restore(
    payload: schemas.ReminderKey,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    """Undo a dismiss or snooze."""
    db.execute(
        delete(models.ReminderState)
        .where(models.ReminderState.user_id == user.id)
        .where(models.ReminderState.key == payload.key)
    )
    db.commit()
    return Response(status_code=204)


@router.post("/restore-all", status_code=204)
def restore_all(db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    """Show every dismissed and snoozed reminder again."""
    db.execute(delete(models.ReminderState).where(models.ReminderState.user_id == user.id))
    db.commit()
    return Response(status_code=204)
