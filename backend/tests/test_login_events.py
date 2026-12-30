"""Sign-in history: what's recorded, new-device alerts, the owner view and the 90-day clean-up."""

from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app import login_events, models, tenancy
from app.database import SessionLocal
from app.security import login_limiter
from tests.conftest import CSRF_HEADERS, TEST_OWNER, make_client, owner_db, sign_in_owner, wipe_database

CHROME_WINDOWS = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
CHROME_WINDOWS_NEWER = CHROME_WINDOWS.replace("131.0.0.0", "132.0.0.0")
FIREFOX_LINUX = "Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0"
SAFARI_IPHONE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1"
)
SAFARI_IPAD = (
    "Mozilla/5.0 (iPad; CPU OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
)
ANDROID_PHONE = (
    "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Mobile Safari/537.36"
)
ANDROID_TABLET = "Mozilla/5.0 (Linux; Android 14; SM-X710) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
SAFARI_MAC = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/18.1 Safari/605.1.15"
)

MEMBER = {"name": "Sam Member", "email": "sam@example.com", "temporary_password": "temporary pass 123"}
MEMBER_PASSWORD = "sam's own long passphrase"


@pytest.fixture
def owner(migrated_database, monkeypatch):
    """An owner on a freshly wiped database. No location file unless a test adds one."""
    wipe_database()
    login_limiter.reset()
    monkeypatch.setattr(login_events, "_last_clean_up", None)
    monkeypatch.setenv("GEOIP_DATABASE", "/nonexistent/GeoLite2-City.mmdb")
    with make_client() as client:
        yield sign_in_owner(client)
    login_limiter.reset()


def sign_in(email, password, user_agent=CHROME_WINDOWS):
    from fastapi.testclient import TestClient
    from app.main import app

    # Lower-case: TestClient adds "user-agent: testclient" unless that exact key is there.
    with TestClient(app, headers={**CSRF_HEADERS, "user-agent": user_agent}) as client:
        return client.post("/auth/login", json={"email": email, "password": password})


def add_member(owner):
    created = owner.post("/users", json=MEMBER)
    assert created.status_code == 201, created.text
    with make_client() as member:
        member.post("/auth/login", json={"email": MEMBER["email"], "password": MEMBER["temporary_password"]})
        member.post("/auth/change-password", json={
            "current_password": MEMBER["temporary_password"], "new_password": MEMBER_PASSWORD,
        })
    return created.json()


def all_events():
    with SessionLocal() as db, tenancy.unscoped(db):
        return db.scalars(select(models.LoginEvent).order_by(models.LoginEvent.id)).all()


def everything_stored() -> str:
    """Every value in the sign-in and audit tables, as one string to search."""
    with SessionLocal() as db, tenancy.unscoped(db):
        rows = [*db.scalars(select(models.LoginEvent)), *db.scalars(select(models.AuditEvent))]
        return "\n".join(
            repr({column.key: getattr(row, column.key) for column in row.__table__.columns}) for row in rows
        )


# -----------------------------------------
# Reading the browser's User-Agent
# -----------------------------------------

@pytest.mark.parametrize("user_agent, expected", [
    (CHROME_WINDOWS, ("Chrome", "Windows", "computer")),
    (FIREFOX_LINUX, ("Firefox", "Linux", "computer")),
    (SAFARI_MAC, ("Safari", "macOS", "computer")),
    (SAFARI_IPHONE, ("Mobile Safari", "iOS", "phone")),
    (SAFARI_IPAD, ("Mobile Safari", "iOS", "tablet")),
    (ANDROID_PHONE, ("Chrome Mobile", "Android", "phone")),
    (ANDROID_TABLET, ("Chrome", "Android", "tablet")),
    ("curl/8.7.1", ("curl", None, "unknown")),
    ("", (None, None, "unknown")),
    (None, (None, None, "unknown")),
])
def test_describe_reads_browser_system_and_device_type(user_agent, expected):
    assert login_events.describe(user_agent) == expected


# -----------------------------------------
# Location, from a local file only
# -----------------------------------------

def test_location_is_skipped_without_a_file_and_sign_in_still_works(owner, monkeypatch):
    monkeypatch.setenv("GEOIP_DATABASE", "/nonexistent/GeoLite2-City.mmdb")
    assert login_events.locate("8.8.8.8") == (None, None)
    assert sign_in(TEST_OWNER["email"], TEST_OWNER["password"]).status_code == 200


def test_a_damaged_location_file_is_skipped(owner, tmp_path, monkeypatch):
    damaged = tmp_path / "GeoLite2-City.mmdb"
    damaged.write_bytes(b"not a MaxMind database")
    monkeypatch.setenv("GEOIP_DATABASE", str(damaged))
    login_events._open.cache_clear()
    assert login_events.locate("8.8.8.8") == (None, None)
    assert sign_in(TEST_OWNER["email"], TEST_OWNER["password"]).status_code == 200


@pytest.mark.parametrize("address", ["127.0.0.1", "192.168.1.20", "10.0.0.5", "::1", "testclient", "", None])
def test_local_and_unusable_addresses_are_never_looked_up(address, monkeypatch):
    def must_not_open(*_args):
        raise AssertionError("opened the location file")

    monkeypatch.setattr(login_events, "_open", must_not_open)
    assert login_events.locate(address) == (None, None)


# -----------------------------------------
# What's recorded
# -----------------------------------------

def test_a_successful_sign_in_is_recorded(owner, monkeypatch):
    monkeypatch.setattr(login_events, "locate", lambda ip: ("Austin", "US"))
    assert sign_in(TEST_OWNER["email"], TEST_OWNER["password"], FIREFOX_LINUX).status_code == 200

    event = all_events()[-1]
    assert (event.outcome, event.browser, event.os, event.device_type) == ("success", "Firefox", "Linux", "computer")
    assert (event.city, event.country, event.ip_address) == ("Austin", "US", "testclient")
    assert event.user_id is not None and event.workspace_id is not None

    mine = owner.get("/auth/sign-ins").json()
    assert mine[0]["browser"] == "Firefox" and mine[0]["city"] == "Austin"


def test_failed_attempts_are_recorded_with_their_reason(owner):
    member = add_member(owner)
    assert sign_in(MEMBER["email"], "not the password").status_code == 401
    owner.patch(f"/users/{member['id']}", json={"is_active": False})
    assert sign_in(MEMBER["email"], MEMBER_PASSWORD).status_code == 401

    outcomes = [e.outcome for e in all_events() if e.user_id == member["id"]]
    assert outcomes[-2:] == ["wrong_password", "deactivated"]


def test_an_unknown_email_belongs_to_no_one_and_the_typed_email_is_not_kept(owner):
    # People sometimes type their password into the email box.
    assert sign_in("my secret passphrase typed here", "whatever it is").status_code == 401

    event = all_events()[-1]
    assert event.outcome == "unknown_account"
    assert event.user_id is None and event.workspace_id is None
    stored = {column.key: getattr(event, column.key) for column in event.__table__.columns}
    assert "my secret passphrase" not in repr(stored)
    # Nor in the audit log, which used to keep it in the entry's email and description.
    assert "my secret passphrase" not in everything_stored()
    with SessionLocal() as db, tenancy.unscoped(db):
        entry = db.scalars(select(models.AuditEvent).order_by(models.AuditEvent.id.desc())).first()
    assert (entry.action, entry.workspace_id, entry.actor_email) == ("auth.login_failed", None, None)
    assert entry.summary == "Failed sign-in with an email that has no account"
    # Nobody sees it in the app.
    assert "unknown_account" not in owner.get("/sign-ins").text


def whole_database() -> str:
    """Every value in every table, as one string to search."""
    with SessionLocal() as db, tenancy.unscoped(db):
        return "\n".join(
            repr(row)
            for table in models.Base.metadata.sorted_tables
            for row in db.execute(select(table)).all()
        )


@pytest.mark.parametrize("typed", ["Hunter2-Correct-Horse!", "my.Passw0rd@typed-in-the-wrong-box"])
def test_a_password_typed_as_the_email_is_stored_nowhere(owner, caplog, typed):
    caplog.set_level("DEBUG")
    assert sign_in(typed, "whatever").status_code == 401

    # Emails are lower-cased when typed, so look for both forms, and for a
    # recognisable piece in case only part of it were kept.
    stored = whole_database().lower()
    for form in (typed.lower(), typed.lower()[:10]):
        assert form not in stored, form
        assert form not in caplog.text.lower(), form
    # The attempt itself is still recorded, without it.
    assert all_events()[-1].outcome == "unknown_account"


def test_a_wrong_password_for_a_real_account_names_the_account_not_the_typing(owner):
    add_member(owner)
    # Same account, typed with different case and spaces.
    assert sign_in(f"  {MEMBER['email'].upper()} ", "not the password").status_code == 401
    with SessionLocal() as db, tenancy.unscoped(db):
        entry = db.scalars(select(models.AuditEvent).where(models.AuditEvent.action == "auth.login_failed")).one()
    assert entry.workspace_id is not None
    assert entry.actor_email == MEMBER["email"]
    assert entry.summary == f"Failed sign-in for {MEMBER['email']}"


def test_blocked_attempts_are_recorded_once_per_lock_out(owner):
    member = add_member(owner)
    for _ in range(5):
        sign_in(MEMBER["email"], "wrong guess")
    for _ in range(20):
        assert sign_in(MEMBER["email"], "wrong guess").status_code == 429

    outcomes = [e.outcome for e in all_events() if e.user_id == member["id"]]
    assert outcomes.count("wrong_password") == 5
    assert outcomes.count("rate_limited") == 1


def test_no_password_is_ever_stored(owner):
    add_member(owner)
    wrong = "a wrong guess that must not be kept"
    sign_in(MEMBER["email"], wrong)
    sign_in(MEMBER["email"], MEMBER_PASSWORD)
    sign_in("nobody@example.com", "another password for nobody")
    for _ in range(6):
        sign_in(TEST_OWNER["email"], "lockout guess phrase")

    stored = everything_stored()
    for secret in (wrong, MEMBER_PASSWORD, MEMBER["temporary_password"], TEST_OWNER["password"],
                   "another password for nobody", "lockout guess phrase"):
        assert secret not in stored, secret


# -----------------------------------------
# New devices
# -----------------------------------------

def test_new_devices_are_marked_and_audited(owner, monkeypatch):
    # The owner's first recorded sign-in (setup) is never "new".
    assert all_events()[0].new_device is False

    sign_in(TEST_OWNER["email"], TEST_OWNER["password"], CHROME_WINDOWS)
    sign_in(TEST_OWNER["email"], TEST_OWNER["password"], CHROME_WINDOWS)
    # A browser update isn't a new device.
    sign_in(TEST_OWNER["email"], TEST_OWNER["password"], CHROME_WINDOWS_NEWER)
    events = all_events()
    assert [e.new_device for e in events[-3:]] == [True, False, False]  # testclient -> Chrome is new

    sign_in(TEST_OWNER["email"], TEST_OWNER["password"], FIREFOX_LINUX)
    assert all_events()[-1].new_device is True

    # A new country is new, even on a browser seen before.
    monkeypatch.setattr(login_events, "locate", lambda ip: (None, "DE"))
    sign_in(TEST_OWNER["email"], TEST_OWNER["password"], FIREFOX_LINUX)
    assert all_events()[-1].new_device is True
    sign_in(TEST_OWNER["email"], TEST_OWNER["password"], FIREFOX_LINUX)
    assert all_events()[-1].new_device is False

    # Failed attempts are never "new".
    sign_in(TEST_OWNER["email"], "wrong", SAFARI_IPHONE)
    assert all_events()[-1].new_device is False

    audit = owner.get("/audit", params={"category": "auth"}).json()["items"]
    summaries = [e["summary"] for e in audit if e["action"] == "auth.new_device"]
    assert "Signed in from a new device: Firefox on Linux" in summaries
    # The audit entry never says where.
    assert not any("DE" in s for s in summaries)

    mine = owner.get("/auth/sign-ins").json()
    assert any(e["new_device"] for e in mine)


# -----------------------------------------
# Who sees what
# -----------------------------------------

# -----------------------------------------
# "Was this you?" in the bell
# -----------------------------------------

def browser(user_agent, email=MEMBER["email"], password=MEMBER_PASSWORD):
    """Signed in, and staying signed in, on a browser of this kind."""
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app, headers={**CSRF_HEADERS, "user-agent": user_agent})
    assert client.post("/auth/login", json={"email": email, "password": password}).status_code == 200
    return client


def asked(client):
    return [item for item in client.get("/reminders").json()["items"] if item["kind"] == "new_sign_in"]


def confirmations():
    with owner_db() as db:
        return db.scalars(select(models.AuditEvent).where(models.AuditEvent.action == "auth.new_device_confirmed")).all()


@pytest.fixture
def laptop(owner):
    """Sam's usual browser, with Sam's first sign-ins (before there was anything to compare with) forgotten."""
    add_member(owner)
    with owner_db() as db:
        db.query(models.LoginEvent).delete()
        db.commit()
    return browser(CHROME_WINDOWS)


def test_your_other_devices_ask_about_a_new_sign_in(owner, laptop):
    assert asked(laptop) == []
    phone = browser(SAFARI_IPHONE)

    [question] = asked(laptop)
    assert question["title"] == "New sign-in: Mobile Safari on iOS"
    assert question["severity"] == "urgent" and question["page"] == "Change password"
    assert question["detail"].startswith("Was this you?") and "change your password now" in question["detail"]
    # Nobody else's bell, not even the owner's.
    assert asked(owner) == []

    # The new device can't see the question, or answer it.
    assert asked(phone) == []
    key = {"key": question["key"]}
    assert phone.post("/reminders/dismiss", json=key).status_code == 403
    until = (models.utc_now().date() + timedelta(days=7)).isoformat()
    assert phone.post("/reminders/snooze", json={**key, "until": until}).status_code == 403
    # Nor by signing in there again.
    assert browser(SAFARI_IPHONE).post("/reminders/dismiss", json=key).status_code == 403
    assert [item["key"] for item in asked(laptop)] == [question["key"]]
    assert confirmations() == []

    # "Yes, it was me."
    assert laptop.post("/reminders/dismiss", json=key).status_code == 204
    assert asked(laptop) == []
    [entry] = confirmations()
    assert entry.summary == "Said the sign-in from Mobile Safari on iOS was them"
    assert entry.actor_email == MEMBER["email"]


def test_someone_else_cant_answer_it(owner, laptop):
    browser(SAFARI_IPHONE)
    [question] = asked(laptop)
    assert owner.post("/reminders/dismiss", json={"key": question["key"]}).status_code == 403
    assert len(asked(laptop)) == 1 and confirmations() == []


def test_it_asks_for_a_week_and_only_about_new_places(owner, laptop):
    browser(SAFARI_IPHONE)
    browser(SAFARI_IPHONE)          # again: not new
    browser(CHROME_WINDOWS_NEWER)   # an update: not new
    assert len(asked(laptop)) == 1
    with owner_db() as db:
        db.execute(update(models.LoginEvent).where(models.LoginEvent.new_device)
                   .values(occurred_at=models.utc_now() - timedelta(days=7, minutes=1)))
        db.commit()
    assert asked(laptop) == []


def test_the_same_kind_of_browser_in_a_new_country_is_asked_about(owner, laptop, monkeypatch):
    with owner_db() as db:  # the laptop has always been in Canada
        db.execute(update(models.LoginEvent).values(country="CA"))
        db.commit()
    monkeypatch.setattr(login_events, "locate", lambda ip: ("Lyon", "FR"))
    abroad = browser(CHROME_WINDOWS)
    [question] = asked(laptop)
    assert "near Lyon, FR" in question["detail"]
    assert asked(abroad) == []


def test_a_burst_of_new_sign_ins_doesnt_fill_the_bell(owner, laptop):
    for user_agent in (SAFARI_IPHONE, FIREFOX_LINUX, SAFARI_MAC, ANDROID_PHONE):
        browser(user_agent)
    assert [item["title"] for item in asked(laptop)] == [
        "New sign-in: Chrome Mobile on Android", "New sign-in: Safari on macOS", "New sign-in: Firefox on Linux"]


def test_the_weekly_email_counts_it_without_saying_what_it_is(owner, laptop):
    from app import email_summaries

    browser(SAFARI_IPHONE)
    with owner_db() as db:
        sam = db.scalar(select(models.User).where(models.User.email == MEMBER["email"]))
        summary = email_summaries.build(db, sam, models.EmailPreference(user_id=sam.id, time_zone="UTC"), models.utc_now())
    lines = [(line.count, line.label) for *_, found in summary.sections for line in found]
    assert (1, "new sign-in to check") in lines


def test_people_see_only_their_own_sign_ins(owner):
    add_member(owner)
    sign_in(MEMBER["email"], MEMBER_PASSWORD, SAFARI_IPHONE)
    with make_client() as member:
        member.post("/auth/login", json={"email": MEMBER["email"], "password": MEMBER_PASSWORD})
        mine = member.get("/auth/sign-ins").json()
        assert mine
        with owner_db() as db:
            sam = db.scalar(select(models.User).where(models.User.email == MEMBER["email"]))
            ids = {e.id for e in db.scalars(select(models.LoginEvent).where(models.LoginEvent.user_id == sam.id))}
        assert {e["id"] for e in mine} <= ids
        # Members can't see the workspace view.
        assert member.get("/sign-ins").status_code == 403
    with make_client() as anonymous:
        assert anonymous.get("/auth/sign-ins").status_code == 401
        assert anonymous.get("/sign-ins").status_code == 401


def test_owners_see_repeated_failures(owner):
    add_member(owner)
    for _ in range(3):
        sign_in(MEMBER["email"], "wrong guess")
    view = owner.get("/sign-ins").json()
    flagged = view["repeated_failures"]
    assert [(f["email"], f["failures"], f["locked_for_seconds"]) for f in flagged] == [(MEMBER["email"], 3, 0)]
    assert {item["user_email"] for item in view["items"]} >= {MEMBER["email"], TEST_OWNER["email"]}

    for _ in range(3):
        sign_in(MEMBER["email"], "wrong guess")
    flagged = owner.get("/sign-ins").json()["repeated_failures"]
    assert flagged[0]["failures"] == 6  # 5 wrong, then one blocked
    assert flagged[0]["locked_for_seconds"] > 0

    only_failures = owner.get("/sign-ins", params={"outcome": "wrong_password"}).json()["items"]
    assert only_failures and {i["outcome"] for i in only_failures} == {"wrong_password"}
    failed = owner.get("/sign-ins", params={"failed_only": True}).json()["items"]
    assert {i["outcome"] for i in failed} == {"wrong_password", "rate_limited"}


def test_removing_a_person_removes_their_sign_in_history(owner):
    member = add_member(owner)
    assert any(e.user_id == member["id"] for e in all_events())
    assert owner.delete(f"/users/{member['id']}").status_code == 204
    assert not any(e.user_id == member["id"] for e in all_events())


# -----------------------------------------
# 90 days
# -----------------------------------------

def test_records_older_than_90_days_are_deleted_and_old_sign_in_audit_details_cleared(owner):
    now = models.utc_now()
    with owner_db() as db:
        owner_id = db.scalar(select(models.User.id))
        db.add_all([
            models.LoginEvent(user_id=owner_id, outcome="success", occurred_at=now - timedelta(days=91), ip_address="203.0.113.9"),
            models.LoginEvent(user_id=owner_id, outcome="success", occurred_at=now - timedelta(days=89), ip_address="203.0.113.8"),
            models.AuditEvent(action="auth.login", summary="Signed in", occurred_at=now - timedelta(days=91),
                              ip_address="203.0.113.9", user_agent="old browser"),
            models.AuditEvent(action="auth.login", summary="Signed in", occurred_at=now - timedelta(days=89),
                              ip_address="203.0.113.8", user_agent="recent browser"),
            models.AuditEvent(action="asset.create", summary="Created asset", occurred_at=now - timedelta(days=91),
                              ip_address="203.0.113.7", user_agent="asset browser"),
        ])
        db.commit()

    assert login_events.clean_up() == 1

    with SessionLocal() as db, tenancy.unscoped(db):
        kept = {e.ip_address for e in db.scalars(select(models.LoginEvent))}
        assert "203.0.113.9" not in kept and "203.0.113.8" in kept
        audit = {e.summary + "|" + (e.user_agent or "-"): e.ip_address for e in db.scalars(select(models.AuditEvent))}
    # The old sign-in entry stays (who and when), without its network details.
    assert audit["Signed in|-"] is None
    assert audit["Signed in|recent browser"] == "203.0.113.8"
    # Only sign-in entries are touched.
    assert audit["Created asset|asset browser"] == "203.0.113.7"


def test_sign_ins_for_an_email_with_no_account_go_after_30_days(owner):
    now = models.utc_now()
    with owner_db() as db:
        owner_id = db.scalar(select(models.User.id))
        db.add_all([
            models.LoginEvent(outcome="unknown_account", occurred_at=now - timedelta(days=31), ip_address="198.51.100.1"),
            models.LoginEvent(outcome="unknown_account", occurred_at=now - timedelta(days=29), ip_address="198.51.100.2"),
            models.LoginEvent(user_id=owner_id, outcome="wrong_password", occurred_at=now - timedelta(days=31),
                              ip_address="198.51.100.3"),
            # A failure on a real account is in its workspace: kept like other audit entries.
            models.AuditEvent(action="auth.login_failed", summary="real account, old",
                              occurred_at=now - timedelta(days=31)),
        ])
        db.commit()
    with SessionLocal() as db, tenancy.unscoped(db):
        db.add_all([
            models.AuditEvent(action="auth.login_failed", summary="no account, old", occurred_at=now - timedelta(days=31)),
            models.AuditEvent(action="auth.login_failed", summary="no account, recent", occurred_at=now - timedelta(days=29)),
        ])
        db.commit()

    login_events.clean_up()

    with SessionLocal() as db, tenancy.unscoped(db):
        kept_ips = {e.ip_address for e in db.scalars(select(models.LoginEvent))}
        kept_audit = {e.summary for e in db.scalars(select(models.AuditEvent))}
    assert "198.51.100.1" not in kept_ips
    assert {"198.51.100.2", "198.51.100.3"} <= kept_ips
    assert "no account, old" not in kept_audit
    assert {"no account, recent", "real account, old"} <= kept_audit


def test_clean_up_also_runs_with_sign_ins(owner, monkeypatch):
    with owner_db() as db:
        db.execute(update(models.LoginEvent).values(occurred_at=models.utc_now() - timedelta(days=100)))
        db.commit()
    monkeypatch.setattr(login_events, "_last_clean_up", None)
    sign_in(TEST_OWNER["email"], TEST_OWNER["password"])
    assert all(e.occurred_at > models.utc_now() - timedelta(days=1) for e in all_events())
