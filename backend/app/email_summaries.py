"""The weekly email summary: what goes in it, what it looks like, and when it's sent.

Who:   only people who turned it on for themselves (models.EmailPreference),
       only to their own account address, and only while their account is active.
When:  Monday after 8:00 in their own time zone. If the server was off then, the
       next run that week catches up. Each ISO week is dealt with once
       (last_week), so a restart never sends twice. A failed send is retried
       at the next hourly run.
What:  their reminders, worked out exactly as the bell does (reminders.visible,
       so dismissed and snoozed ones are left out), as counts by kind with
       generic wording. Never titles, names, domains or check results: email
       passes through other people's servers, so the details stay in the app.
       Plus the security score and its change over the last week.
Quiet: a week with nothing to say sends nothing, except a short "all clear" in
       the first week of each month, so people know it's still working.
"""

import hashlib
import html
import logging
import secrets
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import email_codes, email_sender, models, network_score, reminders, score, tenancy
from .audit import Audit
from .database import SessionLocal

logger = logging.getLogger("security_hub.email")

SEND_HOUR = 8
UNSUBSCRIBE_LINKS_KEPT = 8  # links in the last 8 emails keep working

# Generic wording for each kind of reminder: (one, several). No names, ever.
KIND_LABELS: dict[str, tuple[str, str]] = {
    "task_overdue": ("overdue task", "overdue tasks"),
    "task_due_soon": ("task due in the next 7 days", "tasks due in the next 7 days"),
    "risk_stale": ("risk to review", "risks to review"),
    "checklist_review": ("checklist area to review", "checklist areas to review"),
    "backup": ("backup to make", "backups to make"),
    "backup_copy": ("question about where your backups are kept", "questions about where your backups are kept"),
    "device_quiet": ("computer that hasn't reported in", "computers that haven't reported in"),
    "device_failing": ("computer with settings to fix", "computers with settings to fix"),
    "device_outdated": ("device checker to update", "device checkers to update"),
    "wrapped": ("monthly recap ready to view", "monthly recaps ready to view"),
    "domain_certificate": ("website certificate expiring soon", "website certificates expiring soon"),
    "phone_to_fix": ("phone or tablet with settings to fix", "phones or tablets with settings to fix"),
    "phone_recheck": ("phone or tablet to check", "phones or tablets to check"),
    "bad_day": ("person who may need your help", "people who may need your help"),
    "helper_waiting": ("helper waiting for your yes", "helpers waiting for your yes"),
    "app_weakness": ("computer with an app to update", "computers with apps to update"),
    "calendar": ("thing on your security calendar", "things on your security calendar"),
    "guide": ("reminder you asked for", "reminders you asked for"),
    "breach": ("email address in a new data breach", "email addresses in new data breaches"),
    "new_sign_in": ("new sign-in to check", "new sign-ins to check"),
    "network_new": ("new device on your network", "new devices on your network"),
    "network_weakness": ("device on your network to update", "devices on your network to update"),
    "network_door": ("open door to look at", "open doors to look at"),
    "email_unconfirmed": ("email address to confirm", "email addresses to confirm"),
}
OTHER_LABEL = ("other reminder", "other reminders")

SEVERITY_SECTIONS = (
    ("urgent", "Needs attention now", "#b91c1c"),
    ("warning", "Coming up", "#b45309"),
    ("info", "When you have a moment", "#475569"),
)

BANDS = ((90, "Strong"), (75, "Good"), (50, "Fair"), (0, "Needs work"))  # as utils/score.ts


def band(value: int) -> str:
    return next(label for floor, label in BANDS if value >= floor)


def valid_time_zone(name: str) -> bool:
    return name in available_timezones()


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def week_of(local: datetime) -> str:
    year, week, _ = local.isocalendar()
    return f"{year}-W{week:02d}"


def is_due(pref: models.EmailPreference, now: datetime) -> bool:
    """On or after Monday 8:00 in their time zone, in a week not yet dealt with."""
    local = now.astimezone(_zone(pref.time_zone))
    monday_8 = (local - timedelta(days=local.weekday())).replace(hour=SEND_HOUR, minute=0, second=0, microsecond=0)
    return local >= monday_8 and pref.last_week != week_of(local)


# -----------------------------------------
# What's in it
# -----------------------------------------

@dataclass
class Line:
    count: int
    label: str


@dataclass
class Summary:
    week_starting: date
    workspace_name: str
    sections: list[tuple[str, str, str, list[Line]]] = field(default_factory=list)  # (severity, heading, colour, lines)
    total: int = 0
    score: int | None = None
    change: int | None = None  # since a week ago; None if there's no score a week back
    # The network score and its change, for owners: only they see the Network page.
    network: int | None = None
    network_change: int | None = None
    moved: list[str] = field(default_factory=list)  # "checklist up 4": parts only, never what in it
    unanswered: int = 0  # checklist items with no answer yet: then nothing may say "all clear"
    all_clear: bool = False  # nothing to say, and it's the first week of the month

    @property
    def worth_sending(self) -> bool:
        return self.total > 0 or self.all_clear


def build(db: Session, user: models.User, pref: models.EmailPreference, now: datetime) -> Summary:
    local = now.astimezone(_zone(pref.time_zone))
    today = local.date()
    monday = today - timedelta(days=today.weekday())
    settings = db.scalar(select(models.WorkspaceSettings))
    summary = Summary(monday, (settings.name if settings and settings.name else "") or "Your workspace")

    shown, _hidden = reminders.visible(db, user, today, now, local.utcoffset())
    counts: dict[tuple[str, str], int] = {}
    for item in shown:
        counts[(item["severity"], item["kind"])] = counts.get((item["severity"], item["kind"]), 0) + 1
    for severity, heading, colour in SEVERITY_SECTIONS:
        lines = []
        for (sev, kind), count in sorted(counts.items(), key=lambda pair: -pair[1]):
            if sev == severity:
                one, many = KIND_LABELS.get(kind, OTHER_LABEL)
                lines.append(Line(count, one if count == 1 else many))
        if lines:
            summary.sections.append((severity, heading, colour, lines))
    summary.total = sum(counts.values())
    summary.all_clear = summary.total == 0 and monday.day <= 7

    current = score.compute(db, today, now=now)
    # There's no score until something is answered, so then it's the whole checklist.
    summary.unanswered = (
        len(score.BASELINES[score.current_profile(db)]) if current is None else current.controls_not_assessed
    )
    if current is not None:
        summary.score = current.score
        week_ago = db.scalar(
            select(models.ScoreSnapshot)
            .where(models.ScoreSnapshot.recorded_at <= now - timedelta(days=7))
            .order_by(models.ScoreSnapshot.recorded_at.desc(), models.ScoreSnapshot.id.desc())
            .limit(1)
        )
        if week_ago is not None:
            summary.change = current.score - week_ago.score
            summary.moved = _moved(week_ago, current)
    if user.role == "owner":
        latest = network_score.latest(db)
        if latest is not None and latest.score is not None:
            summary.network = latest.score
            trend = network_score.trend(db, latest.score, latest.checked, now)
            summary.network_change = trend["change"] if trend else None
    return summary


PARTS = (
    ("controls_points", "checklist"), ("devices_points", "device checks"), ("network_points", "network"),
    ("accounts_points", "online accounts"), ("risks_points", "risks"), ("actions_points", "tasks"),
)


def _moved(before: models.ScoreSnapshot, now: score.Score) -> list[str]:
    """Which parts of the score went up or down, biggest first."""
    points = [(getattr(before, column), getattr(now, column), name) for column, name in PARTS]
    if any((old is None) != (new is None) for old, new, _ in points):
        return []  # a part came or went, so every part is worth something else now
    moved = [((new or 0) - (old or 0), name) for old, new, name in points]
    return [f"{name} {'up' if by > 0 else 'down'} {abs(by)}" for by, name in sorted(moved, key=lambda one: -abs(one[0])) if by]


def subject_for(summary: Summary) -> str:
    if summary.total == 0 and summary.unanswered:
        return "No reminders, but your checklist isn't finished"
    if summary.total == 0:
        return "All clear: nothing needs your attention"
    if summary.total == 1:
        return "1 thing needs your attention this week"
    return f"{summary.total} things need your attention this week"


def _change_text(change: int | None) -> str:
    if change is None:
        return ""
    if change > 0:
        return f"Up {change} since last week"
    if change < 0:
        return f"Down {-change} since last week"
    return "No change since last week"


def _week_text(monday: date) -> str:
    return f"Week of {monday.day} {monday:%B %Y}"


# -----------------------------------------
# What it looks like
# -----------------------------------------

FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"
INK = "#0f172a"
MUTED = "#475569"
FAINT = "#566479"  # 5.5:1 on the page background
# Band chip (text, background), each at least 6:1.
BAND_CHIPS = {
    "Strong": ("#166534", "#dcfce7"),
    "Good": ("#115e59", "#ccfbf1"),
    "Fair": ("#92400e", "#fef3c7"),
    "Needs work": ("#991b1b", "#fee2e2"),
}
LINE = "#e2e8f0"
ACCENT = "#0e7490"


def _text(summary: Summary, *, base_url: str, unsubscribe_url: str, to: str, title: str, intro: str) -> str:
    out = [title, f"{summary.workspace_name} · {_week_text(summary.week_starting)}", ""]
    if summary.score is not None:
        change = _change_text(summary.change)
        out += [f"Security score: {summary.score} / 100 ({band(summary.score)})" + (f". {change}." if change else "")]
        out += [f"What moved: {', '.join(summary.moved)}."] if summary.moved else []
        out.append("")
    if summary.network is not None:
        change = _change_text(summary.network_change)
        out += [f"Network score: {summary.network} / 100" + (f". {change}." if change else ""), ""]
    if intro:
        out += [intro, ""]
    for _severity, heading, _colour, lines in summary.sections:
        out.append(heading.upper())
        out += [f"  {line.count}  {line.label}" for line in lines]
        out.append("")
    out += [
        f"Open Security Hub: {base_url}/",
        "",
        "For your privacy, this email only says what kind of thing needs attention. The details are in Security Hub.",
        "",
        f"You're getting this because you turned on the weekly summary for {to}.",
        f"Unsubscribe: {unsubscribe_url}",
    ]
    return "\n".join(out)


def _html(summary: Summary, *, base_url: str, unsubscribe_url: str, to: str, title: str, intro: str, preheader: str) -> str:
    e = html.escape
    rows = []

    if summary.score is not None:
        change = _change_text(summary.change)
        colour = "#047857" if (summary.change or 0) > 0 else "#b91c1c" if (summary.change or 0) < 0 else FAINT
        rows.append(f'''
          <tr><td style="padding:0 40px 8px 40px;">
            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f8fafc;border:1px solid {LINE};border-radius:10px;">
              <tr><td style="padding:18px 20px;">
                <div style="font-size:12px;letter-spacing:.06em;text-transform:uppercase;color:{FAINT};font-weight:600;">Security score</div>
                <div style="margin-top:6px;">
                  <span style="font-size:30px;line-height:36px;font-weight:700;color:{INK};">{summary.score}</span>
                  <span style="font-size:15px;color:{FAINT};">&nbsp;/ 100</span>
                  <span style="display:inline-block;margin-left:10px;padding:3px 10px;border-radius:999px;background:{BAND_CHIPS[band(summary.score)][1]};color:{BAND_CHIPS[band(summary.score)][0]};font-size:12px;font-weight:600;vertical-align:5px;">{e(band(summary.score))}</span>
                </div>
                {f'<div style="margin-top:4px;font-size:13px;color:{colour};">{e(change)}</div>' if change else ''}
                {f'<div style="margin-top:4px;font-size:13px;color:{MUTED};">What moved: {e(", ".join(summary.moved))}</div>' if summary.moved else ''}
              </td></tr>
            </table>
          </td></tr>''')

    if summary.network is not None:
        change = _change_text(summary.network_change)
        rows.append(f'''
          <tr><td style="padding:4px 40px 8px 40px;font-size:15px;line-height:24px;color:{INK};">
            Network score: <strong>{summary.network}</strong> / 100{f'<span style="color:{MUTED};">. {e(change)}.</span>' if change else ''}
          </td></tr>''')

    if intro:
        rows.append(f'''
          <tr><td style="padding:16px 40px 0 40px;font-size:15px;line-height:24px;color:{MUTED};">{e(intro)}</td></tr>''')

    for _severity, heading, colour, lines in summary.sections:
        items = "".join(f'''
                <tr>
                  <td width="44" style="padding:10px 0;border-top:1px solid {LINE};font-size:17px;font-weight:700;color:{INK};vertical-align:top;">{line.count}</td>
                  <td style="padding:10px 0;border-top:1px solid {LINE};font-size:15px;line-height:22px;color:{INK};">{e(line.label[:1].upper() + line.label[1:])}</td>
                </tr>''' for line in lines)
        rows.append(f'''
          <tr><td style="padding:24px 40px 0 40px;">
            <div style="font-size:12px;letter-spacing:.06em;text-transform:uppercase;font-weight:700;color:{colour};padding-bottom:6px;">
              <span style="display:inline-block;width:8px;height:8px;border-radius:4px;background:{colour};margin-right:8px;vertical-align:1px;"></span>{e(heading)}
            </div>
            <table role="presentation" width="100%" cellpadding="0" cellspacing="0">{items}
            </table>
          </td></tr>''')

    return f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light">
<meta name="supported-color-schemes" content="light">
<title>{e(title)}</title>
</head>
<body style="margin:0;padding:0;background:#f1f5f9;">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;color:transparent;">{e(preheader)}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f1f5f9;">
  <tr><td align="center" style="padding:32px 12px;">
    <table role="article" aria-roledescription="email" aria-label="{e(title)}" width="600" cellpadding="0" cellspacing="0" style="width:100%;max-width:600px;background:#ffffff;border:1px solid {LINE};border-radius:14px;font-family:{FONT};">
      <tr><td style="height:4px;background:{ACCENT};border-radius:14px 14px 0 0;font-size:0;line-height:0;">&nbsp;</td></tr>
      <tr><td style="padding:28px 40px 0 40px;">
        <div style="font-size:13px;font-weight:700;letter-spacing:.12em;text-transform:uppercase;color:{ACCENT};">Security Hub</div>
      </td></tr>
      <tr><td style="padding:14px 40px 0 40px;">
        <h1 style="margin:0;font-size:24px;line-height:32px;font-weight:700;color:{INK};">{e(title)}</h1>
        <div style="margin-top:6px;font-size:14px;color:{FAINT};">{e(summary.workspace_name)} &middot; {e(_week_text(summary.week_starting))}</div>
      </td></tr>
      <tr><td style="height:20px;font-size:0;line-height:0;">&nbsp;</td></tr>
      {"".join(rows)}
      <tr><td style="padding:32px 40px 0 40px;">
        <table role="presentation" cellpadding="0" cellspacing="0"><tr>
          <td style="border-radius:8px;background:{ACCENT};">
            <a href="{e(base_url)}/" style="display:inline-block;padding:13px 24px;font-size:15px;font-weight:600;color:#ffffff;text-decoration:none;border-radius:8px;">Open Security Hub</a>
          </td>
        </tr></table>
      </td></tr>
      <tr><td style="padding:28px 40px 32px 40px;">
        <div style="border-top:1px solid {LINE};padding-top:18px;font-size:13px;line-height:20px;color:{FAINT};">
          For your privacy, this email only says what kind of thing needs attention. The details are in Security Hub.
        </div>
      </td></tr>
    </table>
    <table role="presentation" width="600" cellpadding="0" cellspacing="0" style="width:100%;max-width:600px;font-family:{FONT};">
      <tr><td style="padding:18px 40px;font-size:12px;line-height:18px;color:{FAINT};text-align:center;">
        You're getting this because you turned on the weekly summary for {e(to)}.<br>
        <a href="{e(unsubscribe_url)}" style="color:{FAINT};text-decoration:underline;">Unsubscribe</a>
        &nbsp;&middot;&nbsp;
        <a href="{e(base_url)}/" style="color:{FAINT};text-decoration:underline;">Email settings are on the Account page</a>
      </td></tr>
    </table>
  </td></tr>
</table>
</body>
</html>
'''


def _words(summary: Summary) -> tuple[str, str, str]:
    """(title, intro, preheader)."""
    if summary.total == 0 and summary.unanswered:
        items = "1 checklist item has" if summary.unanswered == 1 else f"{summary.unanswered} checklist items have"
        return (
            "Your checklist isn't finished",
            f"There are no reminders right now, but {items} no answer yet, so this isn't an all-clear. "
            "This note comes once a month when there are no reminders, so you know the summary is still on.",
            f"There are no reminders, but {items} no answer yet.",
        )
    if summary.total == 0:
        return (
            "All clear",
            "Nothing needs your attention right now. This note comes once a month when things are quiet, "
            "so you know the summary is still on.",
            "Nothing needs your attention right now.",
        )
    title = subject_for(summary)
    first = summary.sections[0][3][0]
    return title, "", f"{first.count} {first.label}" + (" and more." if summary.total > first.count else ".")


def compose(
    settings: email_sender.Settings, user: models.User, summary: Summary, unsubscribe_token: str, *, test: bool = False,
) -> EmailMessage:
    title, intro, preheader = _words(summary)
    if test and summary.total == 0:
        intro = preheader + " This is a test: your weekly summary arrives on Mondays when something needs your attention."
    unsubscribe_url = f"{settings.base_url}/#unsubscribe={unsubscribe_token}"
    message = EmailMessage()
    message["Subject"] = ("Test: " if test else "") + subject_for(summary)
    message["From"] = settings.sender or Address("Security Hub", "security-hub", "localhost")
    message["Date"] = format_datetime(datetime.now(timezone.utc))
    message["Message-ID"] = make_msgid(domain=(settings.sender.domain if settings.sender else "localhost"))
    message["List-Unsubscribe"] = f"<{unsubscribe_url}>"
    kwargs = {"base_url": settings.base_url, "unsubscribe_url": unsubscribe_url, "to": user.email, "title": title, "intro": intro}
    message.set_content(_text(summary, **kwargs))
    message.add_alternative(_html(summary, **kwargs, preheader=preheader), subtype="html")
    return message


# -----------------------------------------
# Unsubscribe links
# -----------------------------------------

def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def new_unsubscribe_token(pref: models.EmailPreference) -> str:
    """A fresh link secret for one email. Only its hash is kept, with the last few."""
    secret = secrets.token_urlsafe(24)
    pref.unsubscribe_hashes = [_hash(secret), *(pref.unsubscribe_hashes or [])][:UNSUBSCRIBE_LINKS_KEPT]
    return f"{pref.id}.{secret}"


def find_by_token(db: Session, token: str) -> models.EmailPreference | None:
    """The preference an unsubscribe link belongs to (any workspace), or None."""
    pref_id, _, secret = (token or "").partition(".")
    if not pref_id.isdigit() or not secret or len(token) > 100:
        return None
    with tenancy.unscoped(db):
        pref = db.get(models.EmailPreference, int(pref_id))
    if pref is None:
        return None
    wanted = _hash(secret)
    return pref if any(secrets.compare_digest(wanted, kept) for kept in pref.unsubscribe_hashes or []) else None


# -----------------------------------------
# Sending
# -----------------------------------------

def preference(db: Session, user: models.User) -> models.EmailPreference:
    """This person's setting, created (off) if they don't have one yet. Doesn't commit."""
    pref = db.scalar(select(models.EmailPreference).where(models.EmailPreference.user_id == user.id))
    if pref is None:
        pref = models.EmailPreference(user_id=user.id, weekly_summary=False, time_zone="UTC", unsubscribe_hashes=[])
        db.add(pref)
        db.flush()
    return pref


def _plural(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


def send_one(db: Session, user: models.User, pref: models.EmailPreference, now: datetime, audit: Audit, *, force: bool = False) -> str:
    """Deal with this week for one person: "sent", "quiet", "failed" or "not_due". Commits."""
    local = now.astimezone(_zone(pref.time_zone))
    if not force and not is_due(pref, now):
        return "not_due"
    summary = build(db, user, pref, now)
    if not summary.worth_sending and not force:
        pref.last_week = week_of(local)
        db.commit()
        return "quiet"

    settings, sender = email_sender.current_sender()
    message = compose(settings, user, summary, new_unsubscribe_token(pref), test=force)
    try:
        email_sender.address_to(message, user.email)
        sender.send(message)
    except email_sender.SendFailed as error:
        # A test's error is shown to the person straight away, so only the weekly send keeps it.
        first_this_week = force or not (pref.last_error_at and week_of(_utc(pref.last_error_at).astimezone(local.tzinfo)) == week_of(local))
        if not force:
            pref.last_error, pref.last_error_at = str(error)[:200], now
        if first_this_week:
            audit.log(
                "email.summary_failed", f"Couldn't send {'a test' if force else 'the weekly'} summary to {user.email}: {error}",
                entity_type="user", entity_id=user.id,
            )
        db.commit()
        return "failed"

    if not force:
        pref.last_week = week_of(local)
    pref.last_sent_at, pref.last_error, pref.last_error_at = now, None, None
    audit.log(
        "email.summary_sent",
        f"Sent {'a test' if force else 'the weekly'} summary to {user.email} ({_plural(summary.total, 'item')})",
        entity_type="user", entity_id=user.id,
    )
    db.commit()
    return "sent"


def _subscribers(db: Session) -> list[tuple[models.EmailPreference, models.User]]:
    """This workspace's active people who have the summary turned on."""
    return [tuple(row) for row in db.execute(
        select(models.EmailPreference, models.User)
        .join(models.User, models.User.id == models.EmailPreference.user_id)
        .where(models.EmailPreference.weekly_summary.is_(True))
        .where(models.User.is_active.is_(True))
        .order_by(models.User.id)
    ).all()]


def plan(now: datetime | None = None) -> list[tuple[str, str]]:
    """For send-summaries --dry-run: (email, what would happen now) per subscriber. Sends and saves nothing."""
    now = now or datetime.now(timezone.utc)
    rows = []
    with SessionLocal() as db:
        workspace_ids = db.scalars(select(models.Workspace.id).order_by(models.Workspace.id)).all()
    for workspace_id in workspace_ids:
        with SessionLocal() as db:
            tenancy.use_workspace(db, workspace_id)
            for pref, user in _subscribers(db):
                if not email_codes.proven(user):
                    rows.append((user.email, "nothing, until they confirm this address"))
                    continue
                if not is_due(pref, now):
                    rows.append((user.email, "not due (already handled this week, or before Monday 08:00 their time)"))
                    continue
                summary = build(db, user, pref, now)
                rows.append((user.email, f"would send: {subject_for(summary)}" if summary.worth_sending else "quiet week, nothing to send"))
    return rows


def send_due(now: datetime | None = None) -> dict[str, int]:
    """For the app server's hourly job: every summary that's due, in every workspace."""
    now = now or datetime.now(timezone.utc)
    totals = {"sent": 0, "quiet": 0, "failed": 0, "not_due": 0}
    if not email_sender.status()["available"]:
        return totals  # nothing is marked as done, so summaries go out once email is set up

    with SessionLocal() as db:
        workspace_ids = db.scalars(select(models.Workspace.id).order_by(models.Workspace.id)).all()
    for workspace_id in workspace_ids:
        with SessionLocal() as db:
            tenancy.use_workspace(db, workspace_id)
            audit = Audit(db, None, None, "weekly email summary")
            for pref, user in _subscribers(db):
                if not email_codes.proven(user):  # it could be a stranger's. Not marked as done, so it goes out once it's confirmed
                    if pref.last_error != email_codes.CONFIRM_FIRST:
                        pref.last_error, pref.last_error_at = email_codes.CONFIRM_FIRST, now
                        db.commit()
                    continue
                try:
                    totals[send_one(db, user, pref, now, audit)] += 1
                except Exception:  # one person's problem never stops the others
                    db.rollback()
                    logger.exception("Weekly summary for user %s failed", user.id)
                    totals["failed"] += 1
    return totals


def preview(db: Session, user: models.User, now: datetime | None = None) -> dict:
    """What this person's summary would say right now (sends nothing, changes nothing)."""
    now = now or datetime.now(timezone.utc)
    pref = db.scalar(select(models.EmailPreference).where(models.EmailPreference.user_id == user.id))
    pref = pref or models.EmailPreference(user_id=user.id, time_zone="UTC", unsubscribe_hashes=[])
    summary = build(db, user, pref, now)
    try:
        settings = email_sender.settings()
    except email_sender.EmailNotConfigured:
        settings = email_sender.Settings("off", "http://localhost:8000")
    message = compose(settings, user, summary, "preview")
    return {
        "subject": message["Subject"],
        "text": message.get_body(("plain",)).get_content(),
        "html": message.get_body(("html",)).get_content(),
        "would_send": summary.worth_sending,
    }
