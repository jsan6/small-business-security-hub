"""The weekly email summary: timing, what it says (and never says), who gets it,
unsubscribe links and the mail settings. A fake sender stands in for the mail
server, so no real email is ever sent."""

import re
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app import email_api, email_sender, email_summaries, models, reminders, score
from app.security import login_limiter
from tests.conftest import TEST_OWNER, make_client, owner_db, sign_in_owner, wipe_database

MEMBER = {"name": "Sam Member", "email": "sam@example.com", "temporary_password": "temporary pass 123"}
MEMBER_PASSWORD = "sam's own long passphrase"
MARKER = "Zebra-Quartz-Title"  # appears in a task title; must never reach an email

TODAY = date.today()
MONDAY = TODAY - timedelta(days=TODAY.weekday())
WEEK = f"{MONDAY.isocalendar()[0]}-W{MONDAY.isocalendar()[1]:02d}"


def at(day: date, hour: int, minute: int = 0, zone: str = "UTC") -> datetime:
    """A moment, as UTC, given as a local time somewhere."""
    return datetime.combine(day, time(hour, minute), tzinfo=ZoneInfo(zone)).astimezone(timezone.utc)


SMTP = {
    "EMAIL_MODE": "smtp", "SECURITY_HUB_URL": "https://hub.example.com", "SMTP_HOST": "smtp.example.com",
    "SMTP_FROM": "Security Hub <hub@example.com>", "SMTP_USERNAME": "hub", "SMTP_PASSWORD": "s3cret-pass",
}


class FakeSender:
    def __init__(self):
        self.sent = []
        self.fail = False

    def send(self, message):
        if self.fail:
            raise email_sender.SendFailed("The mail server refused the user name or password.")
        self.sent.append(message)


def flat(text: str) -> str:
    """Words only: HTML tags and runs of spaces collapsed."""
    return " ".join(re.sub(r"<[^>]+>", " ", text).split())


def body(message, kind="plain"):
    return message.get_body((kind,)).get_content()


def token_of(message):
    return message["List-Unsubscribe"].split("#unsubscribe=")[1].rstrip(">")


@pytest.fixture
def mail(monkeypatch):
    """Email set up, with sending replaced by a fake."""
    for name, value in SMTP.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("SECURITY_HUB_URL", "http://hub.test")
    fake = FakeSender()
    monkeypatch.setattr(email_sender, "current_sender", lambda: (email_sender.settings(), fake))
    return fake


@pytest.fixture
def no_mail(monkeypatch):
    for name in ("EMAIL_MODE", "SECURITY_HUB_URL", "SMTP_HOST", "SMTP_FROM"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def owner(migrated_database):
    wipe_database()
    for limiter in (login_limiter, email_api.test_limiter, email_api.unsubscribe_limiter):
        limiter.reset()
    with make_client() as client:
        signed_in = sign_in_owner(client)
        confirm(TEST_OWNER["email"])
        yield signed_in
    for limiter in (login_limiter, email_api.test_limiter, email_api.unsubscribe_limiter):
        limiter.reset()


@pytest.fixture
def member(owner):
    created = owner.post("/users", json=MEMBER)
    assert created.status_code == 201, created.text
    with make_client() as client:
        client.post("/auth/login", json={"email": MEMBER["email"], "password": MEMBER["temporary_password"]})
        client.post("/auth/change-password", json={
            "current_password": MEMBER["temporary_password"], "new_password": MEMBER_PASSWORD,
        })
        client.user_id = created.json()["id"]
        confirm(MEMBER["email"])
        yield client


def confirm(email, when=datetime(2026, 12, 1, tzinfo=timezone.utc), locally=False):
    """They typed in a code that was sent there. None: nobody has."""
    with owner_db() as db:
        person = db.scalar(select(models.User).where(models.User.email == email))
        person.email_confirmed_at, person.email_confirmed_locally = when, locally
        db.commit()


def turn_on(client, zone="UTC"):
    response = client.put("/email/settings", json={"weekly_summary": True, "time_zone": zone})
    assert response.status_code == 200, response.text
    return response.json()


def overdue_task(title=f"{MARKER} offsite backup", days=10):
    with owner_db() as db:
        db.add(models.RemediationAction(title=title, due_date=TODAY - timedelta(days=days), status="todo", priority="medium"))
        db.commit()


def silence(email: str, now: datetime, zone="UTC"):
    """Dismiss everything this person would see at that moment, for a quiet week."""
    with owner_db() as db:
        user = db.scalar(select(models.User).where(models.User.email == email))
        shown, _ = reminders.visible(db, user, now.astimezone(ZoneInfo(zone)).date(), now)
        for item in shown:
            db.add(models.ReminderState(user_id=user.id, key=item["key"], dismissed=True))
        db.commit()


def pref_of(email: str) -> models.EmailPreference | None:
    with owner_db() as db:
        user_id = db.scalar(select(models.User.id).where(models.User.email == email))
        return db.scalar(select(models.EmailPreference).where(models.EmailPreference.user_id == user_id))


def email_events(client):
    return client.get("/audit", params={"category": "email"}).json()["items"]


# -----------------------------------------
# Timing
# -----------------------------------------

def pref(zone="UTC", last_week=None):
    return models.EmailPreference(time_zone=zone, last_week=last_week)


def test_due_from_monday_8am_in_their_own_time_zone():
    done = WEEK  # everyone below has already had this week's email
    sunday_evening_utc = at(MONDAY + timedelta(days=6), 19, 30)  # Monday 08:30 next week in Auckland
    assert email_summaries.is_due(pref("Pacific/Auckland", done), sunday_evening_utc)
    assert not email_summaries.is_due(pref("UTC", done), sunday_evening_utc)        # still Sunday
    assert not email_summaries.is_due(pref("America/Los_Angeles", done), sunday_evening_utc)

    last_week = email_summaries.week_of(at(MONDAY - timedelta(days=7), 9))
    assert not email_summaries.is_due(pref("UTC", last_week), at(MONDAY, 7, 59))
    assert email_summaries.is_due(pref("UTC", last_week), at(MONDAY, 8, 0))
    assert not email_summaries.is_due(pref("America/New_York", last_week), at(MONDAY, 7, 59, "America/New_York"))
    assert email_summaries.is_due(pref("America/New_York", last_week), at(MONDAY, 8, 0, "America/New_York"))


def test_either_side_of_the_date_line():
    # Monday 08:00 in Kiritimati (UTC+14) is Sunday 18:00 UTC; in Pago Pago (UTC-11) it's Monday 19:00 UTC.
    last_week = email_summaries.week_of(at(MONDAY - timedelta(days=7), 9))
    early, late = pref("Pacific/Kiritimati", last_week), pref("Pacific/Pago_Pago", last_week)
    assert email_summaries.is_due(early, at(MONDAY, 8, zone="Pacific/Kiritimati"))
    assert not email_summaries.is_due(late, at(MONDAY, 8, zone="Pacific/Kiritimati"))
    assert email_summaries.is_due(late, at(MONDAY, 8, zone="Pacific/Pago_Pago"))
    week = email_summaries.week_of(at(MONDAY, 8, zone="Pacific/Kiritimati").astimezone(ZoneInfo("Pacific/Kiritimati")))
    assert week == WEEK


def test_catches_up_later_in_the_week_but_never_twice():
    this_week = email_summaries.week_of(at(MONDAY, 9))
    assert email_summaries.is_due(pref(), at(MONDAY + timedelta(days=3), 15))       # missed Monday: Thursday is fine
    assert not email_summaries.is_due(pref(last_week=this_week), at(MONDAY + timedelta(days=3), 15))
    assert email_summaries.is_due(pref(last_week=this_week), at(MONDAY + timedelta(days=7), 8))  # next week


def test_an_unknown_time_zone_falls_back_to_utc():
    assert not email_summaries.valid_time_zone("Mars/Olympus_Mons")
    assert email_summaries.valid_time_zone("Europe/London")
    assert email_summaries.is_due(pref("Mars/Olympus_Mons"), at(MONDAY, 8))


# -----------------------------------------
# Settings
# -----------------------------------------

def test_off_by_default_and_only_your_own(owner, member, mail):
    for client in (owner, member):
        settings = client.get("/email/settings").json()
        assert settings["weekly_summary"] is False and settings["available"] is True
    turn_on(member, "Europe/London")
    assert owner.get("/email/settings").json()["weekly_summary"] is False   # the owner's own is untouched
    assert member.get("/email/settings").json()["time_zone"] == "Europe/London"
    # There is no way to name another person: extra fields are refused.
    assert owner.put("/email/settings", json={
        "weekly_summary": True, "time_zone": "UTC", "user_id": member.user_id,
    }).status_code == 422
    assert pref_of(MEMBER["email"]).weekly_summary is True
    assert pref_of(TEST_OWNER["email"]).weekly_summary is False


def test_turning_on_needs_email_set_up(owner, no_mail):
    settings = owner.get("/email/settings").json()
    assert settings["available"] is False and "EMAIL_MODE" in settings["problem"]
    assert owner.put("/email/settings", json={"weekly_summary": True, "time_zone": "UTC"}).status_code == 409
    # Turning it off, or changing the time zone, still works.
    assert owner.put("/email/settings", json={"weekly_summary": False, "time_zone": "Asia/Tokyo"}).status_code == 200


@pytest.mark.parametrize("unproven", [{"when": None}, {"locally": True}])
def test_an_address_nobody_confirmed_gets_nothing(owner, mail, unproven):
    """A typing mistake at sign-up: the score would go to a stranger every week."""
    turn_on(owner)
    overdue_task()
    confirm(TEST_OWNER["email"], **unproven)
    due = at(MONDAY, 9)
    assert email_summaries.send_due(due)["sent"] == 0 and mail.sent == []
    assert email_summaries.plan(due) == [(TEST_OWNER["email"], "nothing, until they confirm this address")]
    settings = owner.get("/email/settings").json()
    assert settings["confirmed"] is False and settings["last_error"].startswith("Confirm your email address first")
    assert owner.post("/email/test").status_code == 409
    owner.put("/email/settings", json={"weekly_summary": False, "time_zone": "UTC"})  # off always works
    again = owner.put("/email/settings", json={"weekly_summary": True, "time_zone": "UTC"})
    assert again.status_code == 409 and mail.sent == []


def test_once_its_confirmed_this_weeks_still_goes_out(owner, mail):
    turn_on(owner)
    overdue_task()
    confirm(TEST_OWNER["email"], when=None)
    due = at(MONDAY, 9)
    email_summaries.send_due(due)
    confirm(TEST_OWNER["email"])
    assert email_summaries.send_due(due)["sent"] == 1 and len(mail.sent) == 1
    assert owner.get("/email/settings").json()["last_error"] is None


def test_owners_see_whose_address_isnt_confirmed(owner, member, mail, monkeypatch):
    def shown():
        return {one["email"]: one["email_unconfirmed"] for one in owner.get("/users").json()}

    confirm(MEMBER["email"], when=None)
    assert shown() == {TEST_OWNER["email"]: False, MEMBER["email"]: True}
    assert "email_proven" not in owner.get("/users").text
    monkeypatch.setenv("EMAIL_MODE", "off")  # where nobody could confirm it, there's nothing to say
    assert shown() == {TEST_OWNER["email"]: False, MEMBER["email"]: False}


def test_time_zone_must_be_real(owner, mail):
    response = owner.put("/email/settings", json={"weekly_summary": True, "time_zone": "Mars/Olympus_Mons"})
    assert response.status_code == 422


def test_changes_are_audited(owner, mail):
    turn_on(owner)
    owner.put("/email/settings", json={"weekly_summary": False, "time_zone": "UTC"})
    owner.put("/email/settings", json={"weekly_summary": False, "time_zone": "Asia/Tokyo"})  # no change: no event
    assert [e["action"] for e in email_events(owner)] == ["email.summary_off", "email.summary_on"]


def test_signed_out_visitors_get_nothing(owner):
    with make_client() as anonymous:
        assert anonymous.get("/email/settings").status_code == 401
        assert anonymous.post("/email/preview").status_code == 401
        assert anonymous.post("/email/test").status_code == 401


# -----------------------------------------
# What it says
# -----------------------------------------

def test_counts_only_never_titles(owner, mail):
    overdue_task()
    overdue_task(f"{MARKER} second", days=20)
    preview = owner.post("/email/preview").json()
    assert "2 overdue tasks" in flat(preview["text"]) and "2 overdue tasks" in flat(preview["html"])
    assert preview["would_send"] is True
    for part in (preview["subject"], preview["text"], preview["html"]):
        assert MARKER.lower() not in part.lower()
    assert TEST_OWNER["email"] in preview["text"]  # "you're getting this because…" names their own address only


def test_preview_page_has_its_own_strict_policy(owner, mail):
    overdue_task()
    page = owner.get("/email/preview.html")
    assert page.status_code == 200 and page.headers["content-type"].startswith("text/html")
    policy = page.headers["content-security-policy"]
    assert "default-src 'none'" in policy and "script" not in policy and "frame-ancestors 'self'" in policy
    assert page.headers["x-frame-options"] == "SAMEORIGIN"
    assert "overdue task" in page.text and MARKER.lower() not in page.text.lower()
    with make_client() as anonymous:
        assert anonymous.get("/email/preview.html").status_code == 401


def test_the_app_keeps_these_headers(owner, mail, tmp_path):
    """Through the full app server, the preview's own headers win over the app-wide ones."""
    from fastapi.testclient import TestClient

    from app.web import create_app

    with TestClient(create_app(None, auto_backup=False), headers={"X-Requested-With": "SecurityHub"}) as web:
        web.post("/api/auth/login", json={"email": TEST_OWNER["email"], "password": TEST_OWNER["password"]})
        page = web.get("/api/email/preview.html")
        assert page.status_code == 200
        assert page.headers["x-frame-options"] == "SAMEORIGIN"
        assert page.headers["content-security-policy"].startswith("default-src 'none'")
        assert web.get("/api/health").headers["x-frame-options"] == "DENY"


def test_dismissed_and_snoozed_reminders_are_left_out(owner, mail):
    overdue_task(f"{MARKER} one", days=10)
    overdue_task(f"{MARKER} two", days=20)
    items = [i for i in owner.get("/reminders", params={"today": TODAY.isoformat()}).json()["items"]
             if i["kind"] == "task_overdue"]
    assert len(items) == 2
    assert owner.post("/reminders/dismiss", json={"key": items[0]["key"]}).status_code == 204
    assert "1 overdue task" in flat(owner.post("/email/preview").json()["text"])
    until = (TODAY + timedelta(days=3)).isoformat()
    assert owner.post("/reminders/snooze", json={"key": items[1]["key"], "until": until}).status_code == 204
    assert "overdue task" not in owner.post("/email/preview").json()["text"]


def test_score_and_its_change_since_last_week(owner, mail):
    owner.post("/assessments", json={"control_key": "AC-01", "title": "MFA", "status": "in_place"})
    with owner_db() as db:
        db.add(models.ScoreSnapshot(recorded_at=models.utc_now() - timedelta(days=8), score=3, **{
            name: 0 for name in ("controls_points", "risks_points", "actions_points")
        }))
        db.commit()
    with owner_db() as db:
        user = db.scalar(select(models.User).where(models.User.email == TEST_OWNER["email"]))
        summary = email_summaries.build(db, user, email_summaries.preference(db, user), datetime.now(timezone.utc))
        db.rollback()
    assert summary.score is not None and summary.change == summary.score - 3
    text = owner.post("/email/preview").json()["text"]
    assert f"Security score: {summary.score} / 100" in text
    # Which parts moved, biggest first, and never what in them.
    assert summary.moved[:2] == ["risks up 25", "tasks up 15"] and summary.moved[2].startswith("checklist up ")
    assert "What moved: risks up 25, tasks up 15, checklist up" in text
    assert "MFA" not in text and "AC-01" not in text


def test_what_moved_is_left_out_when_the_parts_are_worth_something_else():
    before = models.ScoreSnapshot(score=40, controls_points=10, risks_points=20, actions_points=10, devices_points=None, network_points=None, accounts_points=None)
    same = models.ScoreSnapshot(score=35, controls_points=10, risks_points=20, actions_points=5, devices_points=None, network_points=None, accounts_points=None)
    joined = models.ScoreSnapshot(score=45, controls_points=8, risks_points=20, actions_points=10, devices_points=7, network_points=None, accounts_points=None)
    assert email_summaries._moved(before, same) == ["tasks down 5"]
    assert email_summaries._moved(before, before) == []
    assert email_summaries._moved(before, joined) == []


def answer_everything(but=0):
    """The whole checklist, in place, except the last `but` items."""
    with owner_db() as db:
        keys = score.BASELINES[score.current_profile(db)]
        for key in keys[: len(keys) - but]:
            db.add(models.ControlAssessment(control_key=key, title=key, status="in_place"))
        db.commit()
    return len(keys)


def quiet_summary(day):
    silence(TEST_OWNER["email"], at(day, 9))
    with owner_db() as db:
        user = db.scalar(select(models.User).where(models.User.email == TEST_OWNER["email"]))
        pref = email_summaries.preference(db, user)
        summary = email_summaries.build(db, user, pref, at(day, 9))
        message = email_summaries.compose(email_sender.settings(), user, summary, "token")
        db.rollback()
    assert summary.total == 0
    return message


@pytest.mark.parametrize("left", [None, 3, 1])
def test_a_quiet_month_isnt_all_clear_while_the_checklist_has_gaps(owner, mail, left):
    """Nothing answered at all, some left, and one left."""
    first_week = next(day for day in (MONDAY + timedelta(weeks=k) for k in range(1, 7)) if day.day <= 7)
    if left is None:
        with owner_db() as db:
            left = len(score.BASELINES[score.current_profile(db)])
    else:
        answer_everything(but=left)
    message = quiet_summary(first_week)
    assert message["Subject"] == "No reminders, but your checklist isn't finished"
    for kind in ("plain", "html"):
        said = flat(body(message, kind)).replace("&#x27;", "'")
        assert ("1 checklist item has no answer yet" if left == 1 else f"{left} checklist items have no answer yet") in said
        assert "Nothing needs your attention" not in said and "All clear" not in said


def test_quiet_weeks_send_nothing_except_a_monthly_all_clear(owner, mail):
    answer_everything()
    mondays = [MONDAY + timedelta(weeks=k) for k in range(1, 7)]
    first_week = next(day for day in mondays if day.day <= 7)
    later_week = next(day for day in mondays if day.day > 7)
    with owner_db() as db:
        user = db.scalar(select(models.User).where(models.User.email == TEST_OWNER["email"]))
        user_id = user.id
    for monday in (first_week, later_week):
        silence(TEST_OWNER["email"], at(monday, 9))
        with owner_db() as db:
            user = db.get(models.User, user_id)
            summary = email_summaries.build(db, user, email_summaries.preference(db, user), at(monday, 9))
            db.rollback()
        assert summary.total == 0
        assert summary.worth_sending is (monday == first_week)
        assert summary.all_clear is (monday == first_week)
        if summary.all_clear:
            assert email_summaries.subject_for(summary).startswith("All clear")


def test_names_and_html_are_escaped(owner, mail):
    owner.patch("/workspace", json={"name": "<script>alert(1)</script> & Co"})
    html = owner.post("/email/preview").json()["html"]
    assert "<script>" not in html and "&lt;script&gt;" in html


# -----------------------------------------
# Sending
# -----------------------------------------

def test_sends_once_a_week_to_people_who_turned_it_on(owner, member, mail):
    overdue_task()
    turn_on(owner)
    now = at(MONDAY, 9)
    assert email_summaries.send_due(now)["sent"] == 1          # Sam hasn't turned it on
    assert email_summaries.send_due(now + timedelta(hours=1))["sent"] == 0
    assert email_summaries.send_due(now + timedelta(days=3))["sent"] == 0
    assert email_summaries.send_due(now + timedelta(days=7))["sent"] == 1

    first = mail.sent[0]
    assert first["To"] == TEST_OWNER["email"]
    assert "overdue task" in body(first) and MARKER.lower() not in body(first, "html").lower()
    assert first["List-Unsubscribe"].startswith("<http://hub.test/#unsubscribe=")
    assert first.get_body(("html",)) is not None
    assert [e["action"] for e in email_events(owner)][:2] == ["email.summary_sent", "email.summary_sent"]


def test_quiet_week_is_marked_done_without_sending(owner, mail):
    turn_on(owner)
    later = next(MONDAY + timedelta(weeks=k) for k in range(1, 7) if (MONDAY + timedelta(weeks=k)).day > 7)
    silence(TEST_OWNER["email"], at(later, 9))
    totals = email_summaries.send_due(at(later, 9))
    assert totals["quiet"] == 1 and mail.sent == []
    assert pref_of(TEST_OWNER["email"]).last_week == email_summaries.week_of(at(later, 9))


def test_deactivated_and_deleted_people_get_nothing(owner, member, mail):
    overdue_task()
    turn_on(member)
    assert owner.patch(f"/users/{member.user_id}", json={"is_active": False}).status_code == 200
    assert email_summaries.send_due(at(MONDAY, 9))["sent"] == 0
    assert owner.delete(f"/users/{member.user_id}").status_code == 204
    assert pref_of(MEMBER["email"]) is None
    with owner_db() as db:
        assert db.scalars(select(models.EmailPreference)).all() == []


def test_nothing_is_marked_while_email_is_off(owner, mail, monkeypatch):
    overdue_task()
    turn_on(owner)
    for not_sent in ("off", "catch"):  # caught isn't sent
        monkeypatch.setenv("EMAIL_MODE", not_sent)
        assert email_summaries.send_due(at(MONDAY, 9)) == {"sent": 0, "quiet": 0, "failed": 0, "not_due": 0}
        assert pref_of(TEST_OWNER["email"]).last_week is None
    monkeypatch.setenv("EMAIL_MODE", "smtp")
    assert email_summaries.send_due(at(MONDAY, 10))["sent"] == 1


def test_a_failure_is_retried_and_audited_once(owner, mail):
    overdue_task()
    turn_on(owner)
    mail.fail = True
    assert email_summaries.send_due(at(MONDAY, 9))["failed"] == 1
    assert email_summaries.send_due(at(MONDAY, 10))["failed"] == 1
    saved = pref_of(TEST_OWNER["email"])
    assert saved.last_week is None and "refused" in saved.last_error
    assert owner.get("/email/settings").json()["last_error"] == saved.last_error
    assert [e["action"] for e in email_events(owner)].count("email.summary_failed") == 1

    mail.fail = False
    assert email_summaries.send_due(at(MONDAY, 11))["sent"] == 1
    assert pref_of(TEST_OWNER["email"]).last_error is None
    assert owner.get("/email/settings").json()["last_sent_at"] is not None


def test_one_persons_crash_doesnt_stop_the_others(owner, member, mail, monkeypatch):
    overdue_task()
    turn_on(owner)
    turn_on(member)
    real_build = email_summaries.build

    def build(db, user, pref, now):
        if user.email == TEST_OWNER["email"]:
            raise RuntimeError("boom")
        return real_build(db, user, pref, now)

    monkeypatch.setattr(email_summaries, "build", build)
    totals = email_summaries.send_due(at(MONDAY, 9))
    assert totals["failed"] == 1 and totals["sent"] + totals["quiet"] == 1


def test_test_email_goes_to_you_and_is_limited(owner, member, mail):
    assert owner.post("/email/test").status_code == 204
    assert member.post("/email/test").status_code == 204
    assert [m["To"] for m in mail.sent] == [TEST_OWNER["email"], MEMBER["email"]]
    assert mail.sent[0]["Subject"].startswith("Test: ")
    assert pref_of(TEST_OWNER["email"]).last_week is None  # a test doesn't use up the week
    owner.post("/email/test")
    owner.post("/email/test")
    assert owner.post("/email/test").status_code == 429
    assert member.post("/email/test").status_code == 204   # limits are per person


def test_test_email_failure_and_unavailable(owner, mail, monkeypatch):
    mail.fail = True
    assert owner.post("/email/test").status_code == 502
    assert pref_of(TEST_OWNER["email"]).last_error is None  # a test's error isn't kept as the weekly one
    monkeypatch.setenv("EMAIL_MODE", "off")
    assert owner.post("/email/test").status_code == 409


# -----------------------------------------
# Unsubscribe
# -----------------------------------------

def test_unsubscribe_link_turns_it_off(owner, mail):
    turn_on(owner)
    owner.post("/email/test")
    token = token_of(mail.sent[-1])
    with make_client() as anonymous:
        assert anonymous.post("/email/unsubscribe", json={"token": token}).status_code == 204
        assert anonymous.post("/email/unsubscribe", json={"token": token}).status_code == 204  # twice is fine
    assert owner.get("/email/settings").json()["weekly_summary"] is False
    events = email_events(owner)
    assert [e["action"] for e in events].count("email.unsubscribe") == 1
    with owner_db() as db:
        assert token.split(".", 1)[1] not in str(db.scalar(select(models.EmailPreference)).unsubscribe_hashes)


def test_wrong_or_borrowed_tokens_do_nothing(owner, member, mail):
    turn_on(owner)
    turn_on(member)
    owner.post("/email/test")
    member.post("/email/test")
    owner_token, member_token = token_of(mail.sent[0]), token_of(mail.sent[1])
    borrowed = f"{owner_token.split('.')[0]}.{member_token.split('.')[1]}"  # Sam's secret on the owner's id
    with make_client() as anonymous:
        for token in ("nonsense", f"{owner_token}x", borrowed, "999.abc", ".", owner_token.split(".")[0] + "."):
            response = anonymous.post("/email/unsubscribe", json={"token": token})
            assert response.status_code == 404, token
            assert "Account page" in response.json()["detail"]
    assert owner.get("/email/settings").json()["weekly_summary"] is True
    assert member.get("/email/settings").json()["weekly_summary"] is True


def test_only_recent_links_keep_working(owner, mail):
    turn_on(owner)
    owner.post("/email/test")
    oldest = token_of(mail.sent[0])
    email_api.test_limiter.reset()
    for _ in range(email_summaries.UNSUBSCRIBE_LINKS_KEPT):
        with owner_db() as db:
            user = db.scalar(select(models.User).where(models.User.email == TEST_OWNER["email"]))
            email_summaries.new_unsubscribe_token(email_summaries.preference(db, user))
            db.commit()
    with make_client() as anonymous:
        assert anonymous.post("/email/unsubscribe", json={"token": oldest}).status_code == 404


def test_guessing_tokens_is_rate_limited(owner, mail):
    with make_client() as anonymous:
        codes = [anonymous.post("/email/unsubscribe", json={"token": f"1.guess{n}"}).status_code for n in range(21)]
    assert codes[:20] == [404] * 20 and codes[20] == 429


# -----------------------------------------
# Mail settings
# -----------------------------------------

@pytest.fixture
def smtp_env(monkeypatch):
    for name in ("SMTP_PORT", "SMTP_SECURITY"):
        monkeypatch.delenv(name, raising=False)
    for name, value in SMTP.items():
        monkeypatch.setenv(name, value)
    return monkeypatch


def test_smtp_settings_from_the_environment(smtp_env):
    settings = email_sender.settings()
    assert (settings.host, settings.port, settings.security) == ("smtp.example.com", 587, "starttls")
    assert str(settings.sender) == "Security Hub <hub@example.com>"
    smtp_env.setenv("SMTP_SECURITY", "ssl")
    assert email_sender.settings().port == 465
    assert "s3cret-pass" not in str(email_sender.status())


@pytest.mark.parametrize("name, value, words", [
    ("SECURITY_HUB_URL", "", "SECURITY_HUB_URL"),
    ("SECURITY_HUB_URL", "javascript:alert(1)", "SECURITY_HUB_URL"),
    ("SECURITY_HUB_URL", "https://user:pw@hub.example.com", "SECURITY_HUB_URL"),
    ("SMTP_HOST", "", "SMTP_HOST"),
    ("SMTP_FROM", "", "SMTP_FROM"),
    ("SMTP_FROM", "Hub <hub@example.com>\r\nBcc: victim@example.com", "SMTP_FROM"),
    ("SMTP_SECURITY", "none", "only allowed"),
    ("SMTP_SECURITY", "maybe", "SMTP_SECURITY"),
    ("SMTP_PORT", "five", "SMTP_PORT"),
    ("EMAIL_MODE", "carrier-pigeon", "EMAIL_MODE"),
])
def test_bad_settings_are_refused_clearly(smtp_env, name, value, words):
    smtp_env.setenv(name, value)
    with pytest.raises(email_sender.EmailNotConfigured, match=words):
        email_sender.settings()
    assert email_sender.status()["available"] is False


def test_no_encryption_only_for_a_local_mail_server(smtp_env):
    smtp_env.setenv("SMTP_SECURITY", "none")
    smtp_env.setenv("SMTP_HOST", "localhost")
    assert email_sender.settings().security == "none"
