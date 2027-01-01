"""Two-step sign-in: codes, recovery codes, the halfway ticket, limits,
alerts, sensitive actions, owners and secrecy.

A controllable clock (two_step.current_step) makes real codes without
waiting 30 seconds between steps.
"""

import base64
import logging
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import sessionmaker

from app import auth, invites, manage, models, reminders, sealing, signup_links, tenancy, two_step, two_step_api
from app.database import get_db
from app.main import app
from app.security import login_limiter
from tests.conftest import CSRF_HEADERS
from tests.databases import new_database

PASSWORD = "a long and unusual passphrase"
NEW_PASSWORD = "another long and unusual passphrase"
OWNER = {"name": "Olive Owner", "email": "olive@example.com", "password": PASSWORD, "profile": "business"}
MEMBER = {"name": "Mo Member", "email": "mo@example.com", "password": PASSWORD}
LIMITERS = (login_limiter, auth.signup_limiter, signup_links.link_limiter, invites.invite_limiter,
            two_step_api.password_limiter)


class Clock:
    def __init__(self):
        self.step = 1_000_000

    def code(self, secret, ahead=0):
        return two_step.code_at(secret, self.step + ahead)

    def tick(self, steps=1):
        self.step += steps


@pytest.fixture
def clock(monkeypatch):
    fake = Clock()
    monkeypatch.setattr(two_step, "current_step", lambda now=None: fake.step)
    return fake


@pytest.fixture
def server(monkeypatch, clock):
    """A shared server on its own database, with an owner (Olive) signed in."""
    engine = new_database()
    Session = sessionmaker(bind=engine, autoflush=False)

    def isolated_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    monkeypatch.setenv("SECURITY_HUB_HOSTED", "1")
    monkeypatch.setenv("SIGNUP_MODE", "invite")
    monkeypatch.setattr(manage, "SessionLocal", Session)
    app.dependency_overrides[get_db] = isolated_db
    for limiter in LIMITERS:
        limiter.reset()
    two_step.reset()
    owner = TestClient(app, headers=CSRF_HEADERS)
    try:
        assert owner.post("/auth/setup", json=OWNER).status_code == 201
        assert manage.set_admin(OWNER["email"], True) == 0
        yield {"owner": owner, "Session": Session, "clock": clock}
    finally:
        owner.close()
        app.dependency_overrides.pop(get_db, None)
        for limiter in LIMITERS:
            limiter.reset()
        two_step.reset()
        engine.dispose()


def client():
    return TestClient(app, headers=CSRF_HEADERS)


def secret_of(server, email):
    with server["Session"]() as db, tenancy.unscoped(db):
        return db.scalar(select(models.User).where(models.User.email == email)).two_step_secret


def turn_on(server, signed_in, email=OWNER["email"], password=PASSWORD):
    started = signed_in.post("/auth/two-step/start", json={"password": password})
    assert started.status_code == 200, started.text
    secret = secret_of(server, email)
    enabled = signed_in.post("/auth/two-step/enable", json={"code": server["clock"].code(secret)})
    assert enabled.status_code == 200, enabled.text
    server["clock"].tick()
    return secret, enabled.json()["codes"]


def used_for(server, days, email=OWNER["email"]):
    """Two-step has been on for this long."""
    with server["Session"]() as db, tenancy.unscoped(db):
        db.execute(update(models.User).where(models.User.email == email)
                   .values(two_step_enabled_at=models.utc_now() - timedelta(days=days)))
        db.commit()


def add_member(server):
    token = server["owner"].post("/invites", json={}).json()["token"]
    member = client()
    assert member.post("/invites/accept", json={"token": token, **MEMBER}).status_code == 201
    return member


def password_step(email=OWNER["email"], password=PASSWORD):
    c = client()
    response = c.post("/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return c, response


def sign_in(server, email, secret, password=PASSWORD):
    c, response = password_step(email, password)
    assert response.json() == {"two_step_required": True}
    done = c.post("/auth/login/two-step", json={"code": server["clock"].code(secret)})
    assert done.status_code == 200, done.text
    server["clock"].tick()
    return c


# -----------------------------------------
# Codes
# -----------------------------------------

@pytest.mark.parametrize("seconds, expected", [
    (59, "94287082"), (1111111109, "07081804"), (1111111111, "14050471"),
    (1234567890, "89005924"), (2000000000, "69279037"), (20000000000, "65353130"),
])
def test_the_official_rfc_6238_examples(seconds, expected):
    secret = base64.b32encode(b"12345678901234567890").decode()
    assert two_step.code_at(secret, seconds // 30, digits=8) == expected


def test_a_step_either_side_is_accepted_for_clock_drift(clock):
    secret = two_step.new_secret()
    assert two_step.matching_step(secret, clock.code(secret, -1), None) == clock.step - 1
    assert two_step.matching_step(secret, clock.code(secret, +1), None) == clock.step + 1
    assert two_step.matching_step(secret, clock.code(secret, -2), None) is None
    assert two_step.matching_step(secret, clock.code(secret, +2), None) is None
    assert two_step.matching_step(secret, "12 34", None) is None


def test_a_code_cant_be_used_twice(server):
    secret, _codes = turn_on(server, server["owner"])
    code = server["clock"].code(secret)
    c, _ = password_step()
    assert c.post("/auth/login/two-step", json={"code": code}).status_code == 200
    again, _ = password_step()
    assert again.post("/auth/login/two-step", json={"code": code}).status_code == 400


def test_recovery_codes_are_tidied_before_hashing():
    assert two_step.normalise_recovery_code("7kq4 m2xd-9wph") == "7KQ4M2XD9WPH"
    assert two_step.hash_recovery_code("7kq4 m2xd 9wph") == two_step.hash_recovery_code("7KQ4-M2XD-9WPH")


# -----------------------------------------
# Turning it on
# -----------------------------------------

def test_turning_it_on_needs_the_password_and_a_working_code(server):
    owner = server["owner"]
    assert owner.post("/auth/two-step/start", json={"password": "wrong"}).status_code == 400
    started = owner.post("/auth/two-step/start", json={"password": PASSWORD})
    assert started.status_code == 200
    assert started.headers["cache-control"] == "no-store"
    body = started.json()
    secret = secret_of(server, OWNER["email"])
    assert body["key"].replace(" ", "") == secret
    assert body["qr_image"].startswith("data:image/svg+xml") and "xmlns" in body["qr_image"]
    assert body["setup_link"].startswith("otpauth://totp/")

    assert owner.post("/auth/two-step/enable", json={"code": "000000"}).status_code == 400
    assert owner.get("/auth/two-step").json()["enabled"] is False   # a typo can't lock anyone out

    enabled = owner.post("/auth/two-step/enable", json={"code": server["clock"].code(secret)})
    assert enabled.status_code == 200 and enabled.headers["cache-control"] == "no-store"
    codes = enabled.json()["codes"]
    assert len(codes) == 10 and len(set(codes)) == 10
    assert all(len(code) == 14 and code.count("-") == 2 for code in codes)
    assert owner.get("/auth/two-step").json() == {
        "enabled": True, "enabled_at": owner.get("/auth/two-step").json()["enabled_at"], "recovery_codes_left": 10,
        "setup_pending": False,
    }
    assert owner.post("/auth/two-step/start", json={"password": PASSWORD}).status_code == 409


def test_turning_it_on_signs_out_other_devices(server):
    other = client()
    assert other.post("/auth/login", json={"email": OWNER["email"], "password": PASSWORD}).status_code == 200
    turn_on(server, server["owner"])
    assert other.get("/auth/me").status_code == 401
    assert server["owner"].get("/auth/me").status_code == 200


# -----------------------------------------
# Signing in
# -----------------------------------------

def test_signing_in_needs_the_code_and_the_ticket_is_a_private_cookie(server):
    secret, _codes = turn_on(server, server["owner"])
    c, response = password_step()
    assert response.json() == {"two_step_required": True}
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{two_step.TICKET_COOKIE}=")
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie and "Max-Age=300" in cookie
    assert "session" not in cookie
    # The ticket is in its cookie only, never the body.
    assert c.cookies.get(two_step.TICKET_COOKIE) not in response.text
    assert c.get("/auth/me").status_code == 401

    done = c.post("/auth/login/two-step", json={"code": server["clock"].code(secret)})
    assert done.status_code == 200 and done.json()["email"] == OLIVE
    assert c.get("/auth/me").status_code == 200


OLIVE = OWNER["email"]


def _fill(path: str) -> str:
    return "/".join("1" if part.startswith("{") else part for part in path.split("/"))


def test_the_ticket_reaches_no_other_route(server):
    """Every route answers the ticket exactly as it answers someone signed out."""
    turn_on(server, server["owner"])
    with_ticket, _ = password_step()
    ticket = with_ticket.cookies.get(two_step.TICKET_COOKIE)
    assert ticket
    checked = 0
    # Every route the API has, from its own description of itself.
    for route_path, operations in app.openapi()["paths"].items():
        if route_path == "/auth/login/two-step":
            continue
        for method in (m.upper() for m in operations):
            path = _fill(route_path)
            body = {} if method in {"POST", "PUT", "PATCH"} else None
            nobody = client().request(method, path, json=body).status_code
            ticket_only = client()
            ticket_only.cookies.set(two_step.TICKET_COOKIE, ticket)
            answer = ticket_only.request(method, path, json=body).status_code
            assert answer == nobody, f"{method} {route_path}: {answer} with the ticket, {nobody} without"
            assert not (200 <= answer < 300 and route_path.startswith(("/auth/me", "/users", "/audit")))
            checked += 1
    assert checked > 50
    # And the ticket still works where it's meant to.
    code = server["clock"].code(secret_of(server, OLIVE))
    assert with_ticket.post("/auth/login/two-step", json={"code": code}).status_code == 200


def test_a_recovery_code_works_once_and_can_be_typed_loosely(server):
    _secret, codes = turn_on(server, server["owner"])
    typed = codes[0].lower().replace("-", " ")
    c, _ = password_step()
    done = c.post("/auth/login/two-step", json={"code": typed})
    assert done.status_code == 200
    assert c.get("/auth/two-step").json()["recovery_codes_left"] == 9
    again, _ = password_step()
    assert again.post("/auth/login/two-step", json={"code": codes[0]}).status_code == 400


def test_someone_elses_recovery_code_is_refused_and_stays_unused(server):
    _secret, olive_codes = turn_on(server, server["owner"])
    member = add_member(server)
    turn_on(server, member, email=MEMBER["email"])

    mo, _ = password_step(MEMBER["email"])
    assert mo.post("/auth/login/two-step", json={"code": olive_codes[0]}).status_code == 400
    with server["Session"]() as db:
        unused = db.scalar(select(models.RecoveryCode.used_at).where(
            models.RecoveryCode.code_hash == two_step.hash_recovery_code(olive_codes[0])))
    assert unused is None
    olive, _ = password_step()
    assert olive.post("/auth/login/two-step", json={"code": olive_codes[0]}).status_code == 200


def test_a_ticket_stops_after_5_wrong_codes(server):
    secret, _codes = turn_on(server, server["owner"])
    c, _ = password_step()
    for left in (4, 3, 2, 1):
        wrong = c.post("/auth/login/two-step", json={"code": "000000"})
        assert wrong.status_code == 400 and f"{left} tr" in wrong.json()["detail"]
    assert c.post("/auth/login/two-step", json={"code": "000000"}).status_code == 401
    # Even the right code doesn't revive it.
    assert c.post("/auth/login/two-step", json={"code": server["clock"].code(secret)}).status_code == 401

    with server["Session"]() as db, tenancy.unscoped(db):
        outcomes = list(db.scalars(select(models.LoginEvent.outcome).order_by(models.LoginEvent.id)))
        failed = list(db.scalars(select(models.AuditEvent.summary).where(
            models.AuditEvent.action == "auth.two_step_failed").order_by(models.AuditEvent.id)))
    assert outcomes[-5:] == ["wrong_code"] * 4 + ["code_locked"]
    assert len(failed) == 5 and "sign-in stopped" in failed[-1]


def test_starting_again_from_the_password_cant_be_used_to_keep_guessing(server):
    secret, _codes = turn_on(server, server["owner"])
    wrong = 0
    blocked = None
    for _attempt in range(5):
        c, _ = password_step()
        for _ in range(two_step.TICKET_TRIES):
            answer = c.post("/auth/login/two-step", json={"code": "000000"})
            if answer.status_code == 429:
                blocked = wrong
                break
            wrong += 1
        if blocked is not None:
            break
    assert blocked == 10
    # Blocked even with the right code, until the hour is up.
    c, _ = password_step()
    assert c.post("/auth/login/two-step", json={"code": server["clock"].code(secret)}).status_code == 429


def test_an_expired_ticket_needs_the_password_again(server, monkeypatch):
    secret, _codes = turn_on(server, server["owner"])
    c, _ = password_step()
    later = two_step.time.monotonic() + two_step.TICKET_SECONDS + 1
    monkeypatch.setattr(two_step.time, "monotonic", lambda: later)
    assert c.post("/auth/login/two-step", json={"code": server["clock"].code(secret)}).status_code == 401


# -----------------------------------------
# "Someone knows your password"
# -----------------------------------------

def alerts(server, email, now):
    with server["Session"]() as db:
        with tenancy.unscoped(db):
            user = db.scalar(select(models.User).where(models.User.email == email))
        tenancy.use_workspace(db, user.workspace_id)
        return [item for item in reminders.current(db, user, date.today(), now) if item["kind"] == "two_step_alert"]


def test_a_wrong_code_after_the_right_password_raises_an_alert_once_an_hour(server):
    secret, _codes = turn_on(server, server["owner"])
    now = models.utc_now()
    assert alerts(server, OLIVE, now) == []

    c, _ = password_step()
    c.post("/auth/login/two-step", json={"code": "000000"})
    found = alerts(server, OLIVE, now)
    assert len(found) == 1
    assert found[0]["severity"] == "urgent" and found[0]["page"] == "Change password"
    assert found[0]["title"] == "Someone entered your password correctly but not your two-step code"
    assert "If this wasn't you, change your password now." in found[0]["detail"]

    # Shown in the bell, and dismissing it holds for the rest of that hour.
    olive = sign_in(server, OLIVE, secret)
    shown = [i for i in olive.get("/reminders").json()["items"] if i["kind"] == "two_step_alert"]
    assert [i["key"] for i in shown] == [found[0]["key"]]
    assert olive.post("/reminders/dismiss", json={"key": found[0]["key"]}).status_code == 204
    more, _ = password_step()
    more.post("/auth/login/two-step", json={"code": "000000"})
    assert [i for i in olive.get("/reminders").json()["items"] if i["kind"] == "two_step_alert"] == []

    # A try in a later hour brings it back.
    with server["Session"]() as db, tenancy.unscoped(db):
        db.execute(update(models.LoginEvent).where(models.LoginEvent.outcome == "wrong_code")
                   .values(occurred_at=models.utc_now() + timedelta(hours=1)))
        db.commit()
    shown = [i for i in olive.get("/reminders").json()["items"] if i["kind"] == "two_step_alert"]
    assert len(shown) == 1 and shown[0]["key"] != found[0]["key"]


def test_the_alert_is_in_sign_in_history_and_the_audit_log(server):
    secret, _codes = turn_on(server, server["owner"])
    c, _ = password_step()
    c.post("/auth/login/two-step", json={"code": "000000"})
    olive = sign_in(server, OLIVE, secret)
    history = [e["outcome"] for e in olive.get("/auth/sign-ins").json()]
    assert "wrong_code" in history and history[0] == "success"
    actions = [e["action"] for e in olive.get("/audit").json()["items"]]
    assert "auth.two_step_failed" in actions and "auth.two_step_on" in actions


def test_a_reminder_to_turn_it_on_until_its_on(server):
    def off_reminders():
        return [i for i in server["owner"].get("/reminders").json()["items"] if i["kind"] == "two_step_off"]
    assert [i["page"] for i in off_reminders()] == ["Two-step sign-in"]
    turn_on(server, server["owner"])
    assert off_reminders() == []


# -----------------------------------------
# Sensitive actions need the code
# -----------------------------------------

def test_changing_the_password_needs_the_code_and_keeps_two_step_on(server):
    secret, _codes = turn_on(server, server["owner"])
    owner = server["owner"]
    change = {"current_password": PASSWORD, "new_password": NEW_PASSWORD}
    assert owner.post("/auth/change-password", json=change).json()["detail"] == two_step.CODE_NEEDED
    assert owner.post("/auth/change-password", json={**change, "code": "000000"}).status_code == 400
    done = owner.post("/auth/change-password", json={**change, "code": server["clock"].code(secret)})
    assert done.status_code == 200
    server["clock"].tick()
    assert owner.get("/auth/two-step").json()["enabled"] is True
    # And the next sign-in still asks for a code.
    _c, response = password_step(password=NEW_PASSWORD)
    assert response.json() == {"two_step_required": True}


def test_leaving_needs_the_code(server):
    member = add_member(server)
    secret, _codes = turn_on(server, member, email=MEMBER["email"])
    assert member.post("/account/leave", json={"password": PASSWORD}).status_code == 400
    assert member.post("/account/leave", json={"password": PASSWORD, "code": server["clock"].code(secret)}).status_code == 204
    with server["Session"]() as db:
        assert db.scalar(select(models.RecoveryCode.id).limit(1)) is None  # their codes went with them


def test_deleting_the_workspace_needs_the_code_and_removes_the_codes(server):
    secret, _codes = turn_on(server, server["owner"])
    owner = server["owner"]
    name = owner.get("/workspace/deletion").json()["confirm_name"]
    assert owner.post("/workspace/delete", json={"confirm_name": name, "password": PASSWORD}).status_code == 400
    done = owner.post("/workspace/delete", json={"confirm_name": name, "password": PASSWORD,
                                                 "code": server["clock"].code(secret)})
    assert done.status_code == 204
    with server["Session"]() as db:
        assert db.scalar(select(models.RecoveryCode.id).limit(1)) is None


def test_turning_it_off_needs_password_and_code(server):
    secret, _codes = turn_on(server, server["owner"])
    owner = server["owner"]
    assert owner.post("/auth/two-step/disable", json={"password": "wrong", "code": server["clock"].code(secret)}).status_code == 400
    assert owner.post("/auth/two-step/disable", json={"password": PASSWORD, "code": "000000"}).status_code == 400
    assert owner.post("/auth/two-step/disable", json={"password": PASSWORD, "code": server["clock"].code(secret)}).status_code == 200
    assert secret_of(server, OLIVE) is None
    with server["Session"]() as db:
        assert db.scalar(select(models.RecoveryCode.id).limit(1)) is None
    _c, response = password_step()
    assert response.json()["email"] == OLIVE   # straight in again


def test_new_recovery_codes_replace_the_old_ones(server):
    secret, old = turn_on(server, server["owner"])
    owner = server["owner"]
    made = owner.post("/auth/two-step/recovery-codes", json={"password": PASSWORD, "code": server["clock"].code(secret)})
    assert made.status_code == 200 and made.headers["cache-control"] == "no-store"
    server["clock"].tick()
    new = made.json()["codes"]
    c, _ = password_step()
    assert c.post("/auth/login/two-step", json={"code": old[0]}).status_code == 400
    assert c.post("/auth/login/two-step", json={"code": new[0]}).status_code == 200


# -----------------------------------------
# Owners, and the command line
# -----------------------------------------

def member_id(server):
    return next(u["id"] for u in server["owner"].get("/users").json() if u["email"] == MEMBER["email"])


def test_an_owner_can_turn_it_off_for_a_member(server):
    member = add_member(server)
    turn_on(server, member, email=MEMBER["email"])
    people = {u["email"]: u for u in server["owner"].get("/users").json()}
    assert people[MEMBER["email"]]["two_step_enabled_at"] and people[OLIVE]["two_step_enabled_at"] is None

    path = f"/users/{member_id(server)}/two-step/disable"
    assert member.post(path, json={}).status_code == 403
    # Not without two-step of their own: then getting into the owner's email would be enough.
    refused = server["owner"].post(path, json={})
    assert refused.status_code == 403 and "Turn on two-step sign-in for yourself first" in refused.json()["detail"]
    assert secret_of(server, MEMBER["email"]) is not None and member.get("/auth/me").status_code == 200

    secret, _codes = turn_on(server, server["owner"])
    used_for(server, days=4)
    done = server["owner"].post(path, json={"code": server["clock"].code(secret)})
    assert done.status_code == 200 and done.json()["two_step_enabled_at"] is None
    assert member.get("/auth/me").status_code == 401   # signed out
    actions = [e["action"] for e in server["owner"].get("/audit").json()["items"]]
    assert "user.two_step_off" in actions


def test_an_owner_with_two_step_on_needs_their_own_code(server):
    member = add_member(server)
    turn_on(server, member, email=MEMBER["email"])
    secret, _codes = turn_on(server, server["owner"])
    used_for(server, days=4)
    path = f"/users/{member_id(server)}/two-step/disable"
    assert server["owner"].post(path, json={}).json()["detail"] == two_step.CODE_NEEDED
    assert server["owner"].post(path, json={"code": "000000"}).status_code == 400
    assert server["owner"].post(path, json={"code": server["clock"].code(secret)}).status_code == 200


def test_turning_it_on_just_now_isnt_enough_to_turn_it_off_for_someone_else(server):
    """The attack: get into an owner's email, reset their password, turn two-step on, and then off for everyone else."""
    member = add_member(server)
    turn_on(server, member, email=MEMBER["email"])
    secret, _codes = turn_on(server, server["owner"])
    path = f"/users/{member_id(server)}/two-step/disable"
    for days in (0, 2.9):
        used_for(server, days=days)
        refused = server["owner"].post(path, json={"code": server["clock"].code(secret)})
        assert refused.status_code == 403 and "less than 3 days ago" in refused.json()["detail"]
        assert "recovery codes" in refused.json()["detail"]
    assert secret_of(server, MEMBER["email"]) is not None and member.get("/auth/me").status_code == 200
    used_for(server, days=3.1)
    assert server["owner"].post(path, json={"code": server["clock"].code(secret)}).status_code == 200


@pytest.mark.parametrize("typed", ["²²²²²²", "①②③④⑤⑥", "１２３４５x", "١٢٣٤٥٦"])
def test_odd_digits_are_a_wrong_code_and_not_a_crash(server, typed):
    turn_on(server, server["owner"])
    c, _ = password_step()
    got = c.post("/auth/login/two-step", json={"code": typed})
    assert got.status_code == 400 and got.json()["detail"].startswith("That code isn't right.")


def test_a_code_typed_with_other_digits_works(server):
    secret, _codes = turn_on(server, server["owner"])
    c, _ = password_step()
    arabic = server["clock"].code(secret).translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))
    assert c.post("/auth/login/two-step", json={"code": arabic}).status_code == 200


def test_an_owner_cant_reach_another_workspaces_members(server):
    link = server["owner"].post("/admin/signup-links", json={"label": "B"}).json()["token"]
    other = client()
    assert other.post("/auth/signup", json={"name": "Bea", "email": "bea@example.com", "password": PASSWORD,
                                             "profile": "personal", "signup_token": link}).status_code == 201
    turn_on(server, other, email="bea@example.com")
    with server["Session"]() as db, tenancy.unscoped(db):
        bea = db.scalar(select(models.User.id).where(models.User.email == "bea@example.com"))
    assert server["owner"].post(f"/users/{bea}/two-step/disable", json={}).status_code == 404
    assert secret_of(server, "bea@example.com") is not None


def test_the_command_line_can_turn_it_off(server, capsys):
    turn_on(server, server["owner"])
    assert manage.main(["disable-two-step", OLIVE]) == 0
    assert "off" in capsys.readouterr().out
    assert secret_of(server, OLIVE) is None
    _c, response = password_step()
    assert response.json()["email"] == OLIVE


# -----------------------------------------
# Keeping the secret secret
# -----------------------------------------

def test_the_secret_and_codes_appear_nowhere_after_setup(server, caplog, monkeypatch):
    caplog.set_level(logging.DEBUG)
    # The tests' alembic.ini logging setup disables existing loggers; the app's own startup doesn't.
    monkeypatch.setattr(two_step.logger, "disabled", False)
    member = add_member(server)
    secret, codes = turn_on(server, server["owner"])
    owner = server["owner"]
    seen = []
    for path in ("/auth/me", "/auth/two-step", "/users", "/audit", "/sign-ins", "/auth/sign-ins",
                 "/reminders", "/auth/status"):
        seen.append(owner.get(path).text)
    for path in ("/account/export", "/workspace/export", "/audit/export.csv"):  # these ask for the password and a code
        downloaded = owner.post(path, json={"password": PASSWORD, "code": server["clock"].code(secret)})
        assert downloaded.status_code == 200, downloaded.text
        server["clock"].tick()
        seen.append(downloaded.text)
    seen.append(owner.post("/auth/two-step/enable", json={"code": "000000"}).text)
    seen.append(owner.post("/auth/change-password", json={"current_password": PASSWORD,
                                                          "new_password": NEW_PASSWORD, "code": "999999"}).text)
    c, response = password_step()
    seen.append(response.text)
    seen.append(c.post("/auth/login/two-step", json={"code": "000000"}).text)
    seen.append(member.get("/auth/me").text)
    everything = "\n".join(seen + [caplog.text])
    for secret_text in [secret, two_step.grouped(secret), secret.lower()] + codes + [c.replace("-", "") for c in codes]:
        assert secret_text not in everything, secret_text
    # Recovery codes are stored only as hashes.
    with server["Session"]() as db:
        stored = " ".join(db.scalars(select(models.RecoveryCode.code_hash)))
    for code in codes:
        assert code not in stored and code.replace("-", "") not in stored


# -----------------------------------------
# On a shared server
# -----------------------------------------

def test_secrets_are_encrypted_and_hosted_mode_wont_start_if_they_shouldnt_be_trusted(server):
    turn_on(server, server["owner"])
    with server["Session"]() as db, tenancy.unscoped(db):
        assert sealing.is_sealed(db.scalar(select(models.User.two_step_secret_stored).where(models.User.email == OLIVE)))
        assert sealing.why_not_ready(db) is None
        db.execute(models.EncryptionKey.__table__.delete())
        assert "won't start" in sealing.why_not_ready(db)    # a warning wouldn't be enough
        db.rollback()


# -----------------------------------------
# Leaving for the authenticator app and coming back
# -----------------------------------------

def age_setup(server, email, minutes):
    """Pretend the pending setup was started this many minutes ago."""
    with server["Session"]() as db, tenancy.unscoped(db):
        db.execute(update(models.User).where(models.User.email == email)
                   .values(two_step_started_at=models.utc_now() - timedelta(minutes=minutes)))
        db.commit()


def test_starting_again_within_15_minutes_shows_the_same_key(server, caplog, monkeypatch):
    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(two_step.logger, "disabled", False)
    owner = server["owner"]
    first = owner.post("/auth/two-step/start", json={"password": PASSWORD}).json()
    assert owner.get("/auth/two-step").json()["setup_pending"] is True

    # The page reloaded while the person was in their app: Continue, password again.
    assert owner.post("/auth/two-step/start", json={"password": "wrong"}).status_code == 400
    age_setup(server, OLIVE, 14)
    again = owner.post("/auth/two-step/start", json={"password": PASSWORD}).json()
    assert again["key"] == first["key"] and again["qr_image"] == first["qr_image"]

    # A code from the key saved the first time turns it on.
    first_key = first["key"].replace(" ", "")
    turned_on = owner.post("/auth/two-step/enable", json={"code": server["clock"].code(first_key)})
    assert turned_on.status_code == 200
    status = owner.get("/auth/two-step").json()
    assert status["enabled"] is True and status["setup_pending"] is False

    # Once it's on, the key is never shown again, and it was never logged.
    assert owner.post("/auth/two-step/start", json={"password": PASSWORD}).status_code == 409
    assert first_key not in owner.get("/auth/two-step").text and first_key not in owner.get("/auth/me").text
    assert first_key not in caplog.text and first["key"] not in caplog.text


def test_after_15_minutes_starting_again_makes_a_new_key(server):
    owner = server["owner"]
    first = owner.post("/auth/two-step/start", json={"password": PASSWORD}).json()
    age_setup(server, OLIVE, 16)
    assert owner.get("/auth/two-step").json()["setup_pending"] is False
    second = owner.post("/auth/two-step/start", json={"password": PASSWORD}).json()
    assert second["key"] != first["key"]
    # The old key no longer turns it on; the new one does.
    old = first["key"].replace(" ", "")
    assert owner.post("/auth/two-step/enable", json={"code": server["clock"].code(old)}).status_code == 400
    new = second["key"].replace(" ", "")
    assert owner.post("/auth/two-step/enable", json={"code": server["clock"].code(new)}).status_code == 200


def test_the_hourly_job_clears_abandoned_setups_only(server):
    member = add_member(server)
    turn_on(server, member, email=MEMBER["email"])                  # two-step on: never touched
    on_secret = secret_of(server, MEMBER["email"])
    link = server["owner"].post("/admin/signup-links", json={"label": "B"}).json()["token"]
    bea = client()
    assert bea.post("/auth/signup", json={"name": "Bea", "email": "bea@example.com", "password": PASSWORD,
                                           "profile": "personal", "signup_token": link}).status_code == 201

    server["owner"].post("/auth/two-step/start", json={"password": PASSWORD})
    bea.post("/auth/two-step/start", json={"password": PASSWORD})
    age_setup(server, OLIVE, 16)                                    # abandoned
    age_setup(server, "bea@example.com", 10)                         # still in progress
    # Even an account with two-step on and an old start time is left alone.
    age_setup(server, MEMBER["email"], 60)

    with server["Session"]() as db:
        assert two_step.clear_abandoned_setups(db) == 1
        db.commit()
    assert secret_of(server, OLIVE) is None
    assert secret_of(server, "bea@example.com") is not None
    assert secret_of(server, MEMBER["email"]) == on_secret

    # A pending secret with no start time (made before start times existed) counts as abandoned.
    with server["Session"]() as db, tenancy.unscoped(db):
        db.execute(update(models.User).where(models.User.email == "bea@example.com").values(two_step_started_at=None))
        db.commit()
    with server["Session"]() as db:
        assert two_step.clear_abandoned_setups(db) == 1
        db.commit()
    assert secret_of(server, "bea@example.com") is None
    assert secret_of(server, MEMBER["email"]) == on_secret
