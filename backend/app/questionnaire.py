"""Ready answers for a client's security questions, from what Security Hub knows.

  GET /questionnaire   the questions many clients ask, each with an honest answer

For owners of a business. Nothing is saved, and nothing is sent: an owner copies, downloads
or prints the answers.

An answer never says more than what it stands on:
- "checked": the newest report of each computer, or the newest domain check. It gives the count
  ("4 of 5"), and says which computers it leaves out because they've been quiet or couldn't be checked.
- "told": someone's own answer here, with its date. The sentence says it's our own assessment.
- "unknown": nothing here answers it, so the sentence says that and not "no" or "yes".
It names no person, device or domain.
"""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import ages, mobile_checks, models, score, sealing
from .auth import require_owner
from .database import get_db

# A computer that hasn't reported for this long isn't counted.
REPORT_DAYS = 30
DOMAIN_DAYS = 90
TOLD_DAYS = 365

router = APIRouter(tags=["client questionnaire"])

# key, question, the checker's checks that answer it, what passing means, and the checklist's control if there are no reports
COMPUTERS = (
    ("encryption", "Are your computers’ disks encrypted?", ("disk_encryption",), "disk encryption on", "DV-02"),
    ("firewall", "Do your computers have a firewall turned on?", ("firewall",), "the system’s firewall on", None),
    ("supported", "Do your computers still get security updates from the maker?", ("os_supported",), "a system version that still gets security updates", "DV-04"),
    ("updates", "Are updates installed automatically?", ("automatic_updates",), "automatic updates on", "DV-01"),
    ("malware", "Are your computers protected against malware?", ("antivirus", "xprotect"), "working malware protection", "DV-03"),
    ("lock", "Do your computers lock by themselves?", ("screen_lock",), "a screen lock that asks for a password", None),
)
# key, question, control, and the claim in words that fit after "Yes:", "Partly:" and "Not yet:"
TOLD = (
    ("mfa_admin", "Do administrator accounts use two-step sign-in?", "AC-01", "administrator accounts use two-step sign-in"),
    ("mfa_staff", "Do all staff accounts use two-step sign-in?", "AC-02", "all staff accounts use two-step sign-in"),
    ("mfa_remote", "Does remote access need two-step sign-in?", "NW-03", "remote access needs two-step sign-in"),
    ("leavers", "Is access removed when someone leaves?", "AC-03", "access is removed when someone leaves"),
    ("admin_rights", "Are administrator rights limited?", "AC-04", "only people who need administrator rights have them"),
    ("backups", "Is important data backed up automatically?", "DP-01", "important data is backed up automatically"),
    ("backup_copy", "Is a backup copy kept offline, or where it can’t be changed?", "DP-02", "a backup copy is kept offline, or where it can’t be changed"),
    ("backup_tested", "Do you test restoring a backup?", "DP-03", "restoring from a backup is tested"),
    ("training", "Do staff learn to recognize phishing?", "EM-03", "staff are trained to recognize phishing"),
    ("guest_wifi", "Is guest Wi-Fi separate from business systems?", "NW-02", "guest Wi-Fi is separate from business systems"),
    ("incident_plan", "Do you have a plan for a security incident?", "IR-02", "there is a basic plan for a security incident"),
    ("vendors", "Do you keep a list of critical suppliers and cloud services?", "VC-01", "critical suppliers and cloud services are listed"),
)
ORDER = ("mfa_admin", "mfa_staff", "mfa_remote", "leavers", "admin_rights", "encryption", "firewall", "supported", "updates", "malware", "lock",
         "phones", "backups", "backup_copy", "backup_tested", "email", "website", "training", "guest_wifi", "incident_plan", "vendors")


def _count(number: int, one: str, several: str) -> str:
    return f"{number} {one if number == 1 else several}"


def _newest(db: Session, model, device_column, when):
    """Each device's latest row."""
    newest = {}
    for row in db.scalars(select(model).order_by(when, model.id)):
        newest[getattr(row, device_column)] = row
    return list(newest.values())


def _reports(db: Session, now: datetime) -> tuple[list[dict[str, str]], int, int]:
    """([{check: status}] for each computer that counts, how many were quiet, how many couldn't be read)"""
    fresh, quiet, unreadable = [], 0, 0
    for report in _newest(db, models.DeviceReport, "device_id", models.DeviceReport.received_at):
        if ages.older_than(report.received_at, REPORT_DAYS, now):
            quiet += 1
            continue
        try:
            fresh.append({check["id"]: check["status"] for check in report.checks})
        except sealing.Unreadable as error:
            sealing.log_unreadable(error)
            unreadable += 1
    return fresh, quiet, unreadable


def _computers(checks: tuple[str, ...], good: str, reports) -> tuple[str, bool] | None:
    """(the sentence, whether something is missing), or None without one clear result."""
    fresh, quiet, unreadable = reports
    passed = failed = unsure = 0
    for report in fresh:
        found = [report[check] for check in checks if check in report]
        if "pass" in found:
            passed += 1
        elif "fail" in found:
            failed += 1
        else:
            unsure += 1
    if not passed and not failed:
        return None
    unsure += unreadable
    total = passed + failed + unsure
    said = [f"{passed} of {_count(total, 'computer', 'computers')} checked {'has' if passed == 1 else 'have'} {good}."]
    if unsure:
        said.append(f"{_count(unsure, 'computer', 'computers')} couldn’t be checked for this.")
    if quiet:
        said.append(f"{_count(quiet, 'more computer hasn’t', 'more computers haven’t')} reported in the last {REPORT_DAYS} days, so {'it isn’t' if quiet == 1 else 'they aren’t'} counted.")
    said.append("Checked by software on each computer. Computers without it aren’t counted.")
    return " ".join(said), bool(failed or unsure or quiet)


def _assessments(db: Session) -> dict[str, models.ControlAssessment]:
    found = {}
    for row in db.scalars(select(models.ControlAssessment).order_by(models.ControlAssessment.assessed_at, models.ControlAssessment.id)):
        found[row.control_key.upper()] = row
    return found


def _told(row: models.ControlAssessment | None, claim: str, now: datetime) -> dict:
    if row is None or row.status == "not_assessed":
        return {"basis": "unknown", "gap": True, "answer": "We haven’t assessed this yet."}
    if row.status == "not_applicable":
        return {"basis": "told", "gap": False, "answer": f"Doesn’t apply to us, by our own assessment of {row.assessed_at:%B} {row.assessed_at.day}, {row.assessed_at.year}."}
    start = {"in_place": "Yes", "needs_improvement": "Partly", "not_in_place": "Not yet"}[row.status]
    middle = {"in_place": claim, "needs_improvement": f"“{claim}” is true in part, and needs work", "not_in_place": f"we can’t say that {claim}"}[row.status]
    old = ages.older_than(row.assessed_at, TOLD_DAYS, now)
    day = f"{row.assessed_at:%B} {row.assessed_at.day}, {row.assessed_at.year}"
    return {
        "basis": "told", "gap": row.status != "in_place" or old,
        "answer": f"{start}: {middle}. This is our own assessment of {day}, not an outside audit." + (" It’s more than a year old." if old else ""),
    }


def _phones(db: Session, now: datetime) -> dict:
    fresh, old, locked, unsure = 0, 0, 0, 0
    for row in _newest(db, models.MobileCheck, "mobile_device_id", models.MobileCheck.checked_at):
        if ages.older_than(row.checked_at, mobile_checks.STALE_AFTER_DAYS, now):
            old += 1
            continue
        try:
            answer = row.answers.get("passcode") or row.answers.get("screen_lock")
        except sealing.Unreadable as error:
            sealing.log_unreadable(error)
            answer = None
        fresh += 1
        locked += answer == "done"
        unsure += answer not in ("done", "not_yet")
    if not fresh or unsure == fresh:
        return {"basis": "unknown", "gap": True, "answer": "We haven’t checked our phones and tablets for this yet."}
    said = [f"{locked} of {_count(fresh, 'phone or tablet', 'phones and tablets')} {'has' if locked == 1 else 'have'} a passcode or screen lock."]
    if unsure:
        said.append(f"We aren’t sure about {unsure}.")
    if old:
        said.append(f"{_count(old, 'more was', 'more were')} last checked over {mobile_checks.STALE_AFTER_DAYS} days ago, so {'it isn’t' if old == 1 else 'they aren’t'} counted.")
    said.append("Checked by hand by our own people. Phones that aren’t on our list aren’t counted.")
    return {"basis": "told", "gap": bool(locked < fresh or old), "answer": " ".join(said)}


def _domains(db: Session, now: datetime) -> dict[str, dict]:
    """About email and the website: the newest check of each domain."""
    found: dict[str, list[dict[str, str]]] = {"email": [], "website": []}
    for scan in _newest(db, models.DomainScan, "domain_id", models.DomainScan.run_at):
        if ages.older_than(scan.run_at, DOMAIN_DAYS, now):
            continue
        try:
            results = {result["key"]: result["status"] for result in scan.results}
        except sealing.Unreadable as error:
            sealing.log_unreadable(error)
            continue
        for about, keys in (("email", ("spf", "dkim", "dmarc")), ("website", ("https", "certificate"))):
            statuses = {key: results[key] for key in keys if results.get(key) in ("pass", "fail")}
            if statuses:
                found[about].append({**statuses, "": "pass" if len(statuses) == len(keys) else "unknown"})
    answers = {}
    for about, good, in (("email", "SPF, DKIM and DMARC set up against fake emails in our name"), ("website", "a secure website (HTTPS) with a valid certificate")):
        domains = found[about]
        if not domains:
            continue
        passed = sum(set(one.values()) == {"pass"} for one in domains)
        unsure = sum("fail" not in one.values() and "unknown" in one.values() for one in domains)
        said = [f"{passed} of {_count(len(domains), 'domain', 'domains')} checked {'has' if passed == 1 else 'have'} {good}."]
        if unsure:
            said.append(f"{_count(unsure, 'domain', 'domains')} couldn’t be checked completely.")
        said.append(f"From the latest check of each, in the last {DOMAIN_DAYS} days.")
        answers[about] = {"basis": "checked", "gap": passed < len(domains), "answer": " ".join(said)}
    return answers


def answers(db: Session) -> list[dict]:
    now = models.utc_now()
    reports, told, domains = _reports(db, now), _assessments(db), _domains(db, now)
    made = {}
    for key, question, control, claim in TOLD:
        made[key] = {"question": question, **_told(told.get(control), claim, now)}
    for key, question, checks, good, control in COMPUTERS:
        counted = _computers(checks, good, reports)
        if counted:
            made[key] = {"question": question, "basis": "checked", "gap": counted[1], "answer": counted[0]}
        elif control:
            made[key] = {"question": question, **_told(told.get(control), CLAIMS[control], now)}
        else:
            made[key] = {"question": question, "basis": "unknown", "gap": True, "answer": "We haven’t checked this yet."}
    made["phones"] = {"question": "Do phones and tablets lock with a passcode?", **_phones(db, now)}
    made["email"] = {"question": "Is your email protected against someone faking your address?",
                     **(domains.get("email") or _told(told.get("EM-02"), CLAIMS["EM-02"], now))}
    made["website"] = {"question": "Does your website use HTTPS?",
                       **(domains.get("website") or {"basis": "unknown", "gap": True, "answer": "We haven’t checked this yet."})}
    return [{"key": key, **made[key]} for key in ORDER]


# For questions that are better answered by a check, when there isn't one.
CLAIMS = {
    "DV-01": "systems update automatically",
    "DV-02": "devices have disk encryption on",
    "DV-03": "devices run malware protection",
    "DV-04": "devices that no longer get updates are replaced",
    "EM-02": "SPF, DKIM and DMARC are set up",
}


@router.get("/questionnaire")
def read_questionnaire(db: Session = Depends(get_db), _owner: models.User = Depends(require_owner)):
    if score.current_profile(db) != "business":
        raise HTTPException(404, "This is for businesses.")
    return {"made_on": ages.shared_today(), "answers": answers(db)}
