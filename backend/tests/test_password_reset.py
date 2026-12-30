""""Forgot your password?" (app/password_reset_api.py, app/known_browsers.py).

The rule that matters most: getting into someone's email is never enough to
take over their account if they use two-step sign-in.
"""

import logging
import re
import threading
import time
from datetime import timedelta

import pytest
from sqlalchemy import func, select, update

from app import (auth, data_key, email_codes, email_sender, known_browsers, manage, models, outbox, password_reset_api,
                 pwned_passwords, security, tenancy, two_step, two_step_api)
from tests.test_email_codes import OLIVE, PASSWORD, Session, at_home, browser, change, post, smtp, wrong  # noqa: F401

EMAIL = OLIVE["email"]
NEW = "a brand new long passphrase"


@pytest.fixture(autouse=True)
def fresh_limits():
    def reset():
        password_reset_api.reset()
        auth.current_password_limiter.reset()
        two_step_api.password_limiter.reset()
        two_step.reset()

    reset()
    yield
    reset()


@pytest.fixture
def olive(post, Session):  # noqa: F811
    """Signed in, with a confirmed address."""
    client = browser()
    assert client.post("/auth/signup", json=OLIVE).status_code == 201
    assert client.post("/auth/email/confirm", json={"code": post.code()}).status_code == 200
    yield client
    client.close()


@pytest.fixture
def stranger():
    """Another browser, signed in to nothing."""
    with browser() as client:
        yield client


def ask(client, email=EMAIL):
    return client.post("/auth/reset", json={"email": email})


def typed(client, code):
    return client.post("/auth/reset/code", json={"code": code})


def choose(client, password=NEW):
    return client.post("/auth/reset/password", json={"new_password": password})


def sign_in(client, password, email=EMAIL):
    return client.post("/auth/login", json={"email": email, "password": password})


def idle():
    assert outbox.outbox.wait_until_idle(5)


def code_for(client, post, email=EMAIL):  # noqa: F811
    before = len(post.sent)
    assert ask(client, email).status_code == 200
    idle()
    assert len(post.sent) == before + 1 and post.sent[-1]["Subject"] == "Your Security Hub password code"
    return post.code(email)


def turn_on_two_step(client):
    key = client.post("/auth/two-step/start", json={"password": PASSWORD}).json()["key"].replace(" ", "")
    step = two_step.current_step()
    codes = client.post("/auth/two-step/enable", json={"code": two_step.code_at(key, step)})
    assert codes.status_code == 200
    return key, codes.json()["codes"]


def rows(Session):  # noqa: F811
    with Session() as db:
        return list(db.scalars(select(models.EmailCode).filter_by(purpose="reset").order_by(models.EmailCode.id)))


# -----------------------------------------
# From start to finish
# -----------------------------------------

def test_a_forgotten_password_from_start_to_finish(olive, stranger, post, Session):  # noqa: F811
    asked = ask(stranger).json()
    assert asked["step"] == "code" and set(asked) == {"step", "reference", "expires_at"}
    code = post.code()
    assert f"Request {asked['reference']}, made at" in post.sent[-1].get_content()
    assert typed(stranger, code).json()["step"] == "password"
    assert stranger.get("/auth/reset").json()["step"] == "password"  # after a reload
    assert choose(stranger).status_code == 204

    # It changed the password, and signed nobody in.
    assert stranger.get("/auth/me").status_code == 401 and stranger.get("/auth/reset").json()["step"] == "email"
    assert "sh_session" not in stranger.cookies and "sh_reset" not in stranger.cookies
    assert olive.get("/auth/me").status_code == 401  # signed out everywhere
    assert sign_in(stranger, PASSWORD).status_code == 401 and sign_in(stranger, NEW).status_code == 200

    idle()
    assert post.sent[-1]["Subject"] == "Your Security Hub password was changed" and post.sent[-1]["To"] == EMAIL
    entries = {item["action"]: item for item in stranger.get("/audit").json()["items"]}
    assert entries["auth.password_reset"]["actor_email"] == EMAIL and "auth.reset_requested" in entries
    assert code not in str(entries) and NEW not in str(entries)
    assert rows(Session) == []


def test_with_two_step_on_the_email_is_not_enough(olive, stranger, post, Session):  # noqa: F811
    """Someone reading the emails can change the password. They still can't get in, or switch two-step off."""
    key, recovery = turn_on_two_step(olive)
    assert typed(stranger, code_for(stranger, post)).status_code == 200
    assert choose(stranger).status_code == 204
    assert stranger.get("/auth/me").status_code == 401

    answer = sign_in(stranger, NEW)
    assert answer.status_code == 200 and answer.json() == {"two_step_required": True}
    assert stranger.get("/auth/me").status_code == 401 and "sh_session" not in stranger.cookies
    assert stranger.post("/auth/login/two-step", json={"code": "000000"}).status_code == 400
    assert stranger.get("/auth/two-step").status_code == 401
    with Session() as db, tenancy.unscoped(db):
        user = db.scalar(select(models.User))
        assert two_step.enabled(user) and two_step.recovery_codes_left(db, user) == 10
        assert user.two_step_secret == key

    assert stranger.post("/auth/login/two-step", json={"code": recovery[0]}).status_code == 200  # the person can


def test_no_step_of_a_reset_ever_signs_anyone_in_or_shows_an_account(olive, stranger, post):  # noqa: F811
    code = code_for(stranger, post)
    for answer in (stranger.get("/auth/reset"), typed(stranger, code), choose(stranger)):
        assert "sh_session" not in answer.headers.get("set-cookie", "")
        assert EMAIL not in answer.text and "Olive" not in answer.text and "two_step" not in answer.text


# -----------------------------------------
# Never whether an account exists
# -----------------------------------------

def everything_said(client, email):
    asked = ask(client, email)
    idle()
    guesses = [typed(client, f"{number:08}") for number in range(6)]
    late = choose(client)
    shape = {name: type(value).__name__ for name, value in asked.json().items()}
    return [asked.status_code, shape, sorted(asked.cookies.keys())] + [(g.status_code, g.json()) for g in [*guesses, late]]


def test_every_kind_of_email_gets_the_same_answers(olive, post, Session):  # noqa: F811
    """Someone with an account, someone without, one that's switched off, and one that isn't confirmed."""
    with browser() as mo, browser() as bea:
        for client, name in ((mo, "mo"), (bea, "bea")):
            assert client.post("/auth/signup", json={**OLIVE, "email": f"{name}@example.com"}).status_code == 201
    with Session() as db, tenancy.unscoped(db):
        db.execute(update(models.User).where(models.User.email == "mo@example.com")
                   .values(is_active=False, email_confirmed_at=models.utc_now()).execution_options(synchronize_session=False))
        db.commit()
    idle()
    post.sent.clear()
    said = []
    for email in (EMAIL, "nobody@example.com", "mo@example.com", "bea@example.com"):
        password_reset_api.reset()
        with browser() as client:
            said.append(everything_said(client, email))
    assert said[0] == said[1] == said[2] == said[3]
    assert said[0][0] == 200 and "4 tries left" in str(said[0][3]) and "Too many wrong codes" in str(said[0][8])
    assert [message["To"] for message in post.sent] == [EMAIL]  # only the active, confirmed one


def test_the_page_never_looks_for_the_account(stranger, olive, post, Session, monkeypatch):  # noqa: F811
    """So how long it takes can't tell. The background job looks, after the answer."""
    waiting = []
    monkeypatch.setattr(outbox.outbox, "put", lambda make, waits, failed=None: waiting.append(make) or True)
    seen = []
    from sqlalchemy import event

    engine = Session.kw["bind"]

    def listen(_connection, _cursor, statement, *_rest):
        seen.append(statement)

    event.listen(engine, "before_cursor_execute", listen)
    try:
        ask(stranger), ask(stranger, "nobody@example.com")
        assert seen and not [statement for statement in seen if "users" in statement]
        seen.clear()
        waiting[0]()
        assert [statement for statement in seen if "FROM users" in statement]
    finally:
        event.remove(engine, "before_cursor_execute", listen)


def test_a_request_for_nobody_stores_nothing_about_it(stranger, post, Session, caplog, monkeypatch):  # noqa: F811
    monkeypatch.setattr(logging.getLogger("security_hub.email"), "disabled", False)
    with caplog.at_level(logging.DEBUG):
        ask(stranger, "secret.person@example.com")
        idle()
    [row] = rows(Session)
    assert (row.user_id, row.code_hash, row.new_address) == (None, None, None)
    assert not [record for record in caplog.records
                if not record.name.startswith("sqlalchemy") and "secret.person" in record.getMessage()]


def test_a_code_typed_before_its_email_was_even_made_is_just_wrong(olive, stranger, post, monkeypatch):  # noqa: F811
    monkeypatch.setattr(outbox.outbox, "put", lambda *args, **options: True)
    ask(stranger)
    assert "4 tries left" in typed(stranger, "12345678").json()["detail"]


# -----------------------------------------
# Only the browser that asked
# -----------------------------------------

def test_another_browser_is_sent_back_to_the_first_whether_the_code_is_right_or_not(olive, stranger, post):  # noqa: F811
    code = code_for(stranger, post)
    with browser() as other:
        said = [typed(other, attempt) for attempt in (code, wrong(code), "12", "hello")]
        assert {(answer.status_code, answer.json()["detail"]) for answer in said} == {(400, password_reset_api.OTHER_BROWSER)}
        assert "Finish in the browser where you asked for the code" in password_reset_api.OTHER_BROWSER
        assert choose(other).status_code == 400
        # With a request of its own, still not. And it hints at why.
        ask(other, "nobody@example.com")
        assert "If you asked in another browser, finish there" in typed(other, code).json()["detail"]
    assert typed(stranger, code).status_code == 200  # nothing that happened there spoiled it


def test_the_browsers_cookie_is_private_and_new_each_time(olive, stranger, post, Session):  # noqa: F811
    first = ask(stranger)
    token = stranger.cookies["sh_reset"]
    for part in ("HttpOnly", "SameSite=lax", "Path=/", "Max-Age=1800"):
        assert part.lower() in first.headers["set-cookie"].lower()
    assert token not in first.text and token not in str([row.browser_hash for row in rows(Session)])
    code = post.code()
    ask(stranger)
    assert stranger.cookies["sh_reset"] != token
    second = post.code()
    assert typed(stranger, code).status_code == 400 and typed(stranger, second).status_code == 200
    # Going back to the older cookie doesn't help.
    with browser() as other:
        other.cookies.set("sh_reset", token)
        assert typed(other, code).status_code == 400


def test_two_browsers_can_each_ask_and_neither_spoils_the_other(olive, stranger, post):  # noqa: F811
    """Otherwise anyone who knows your email could keep cancelling your code."""
    mine = code_for(stranger, post)
    with browser() as other:
        code_for(other, post)
        for _ in range(5):
            typed(other, wrong(mine))
        code_for(other, post)  # a second time, which cancels only that browser's first
    assert typed(stranger, mine).status_code == 200 and choose(stranger).status_code == 204


def test_signing_in_normally_doesnt_cancel_a_code(olive, stranger, post):  # noqa: F811
    code = code_for(stranger, post)
    with browser() as other:
        assert sign_in(other, PASSWORD).status_code == 200
    assert typed(stranger, code).status_code == 200


# -----------------------------------------
# What a code and the step after it allow
# -----------------------------------------

def test_five_tries_then_a_new_code_is_needed(olive, stranger, post):  # noqa: F811
    code = code_for(stranger, post)
    for _ in range(5):
        assert typed(stranger, wrong(code)).status_code == 400
    assert "Too many wrong codes" in typed(stranger, code).json()["detail"]
    assert choose(stranger).status_code == 400 and sign_in(stranger, PASSWORD).status_code == 200


def test_the_password_step_needs_the_code_first(olive, stranger, post):  # noqa: F811
    assert choose(stranger).status_code == 400
    code_for(stranger, post)
    assert choose(stranger).json()["detail"] == password_reset_api.START_AGAIN
    assert sign_in(stranger, PASSWORD).status_code == 200


def test_a_refused_password_doesnt_use_up_the_code(olive, stranger, post, monkeypatch):  # noqa: F811
    typed(stranger, code_for(stranger, post))
    assert choose(stranger, "short").status_code == 422
    assert choose(stranger, EMAIL).status_code == 422
    monkeypatch.setattr(pwned_passwords, "check", lambda password: "found" if password == "password1234" else "ok")
    assert choose(stranger, "password1234").status_code == 422
    assert choose(stranger).status_code == 204


def test_it_finishes_once(olive, stranger, post):  # noqa: F811
    typed(stranger, code_for(stranger, post))
    token = stranger.cookies["sh_reset"]
    assert choose(stranger).status_code == 204
    stranger.cookies.set("sh_reset", token)
    assert choose(stranger, "someone else's long passphrase").status_code == 400
    assert sign_in(stranger, NEW).status_code == 200


def test_two_finishes_at_the_same_moment_and_only_one_counts(olive, stranger, post, monkeypatch):  # noqa: F811
    """Both have passed every check before either saves."""
    typed(stranger, code_for(stranger, post))
    token, both, statuses = stranger.cookies["sh_reset"], threading.Barrier(2), []
    check = password_reset_api._check_password
    monkeypatch.setattr(password_reset_api, "_check_password", lambda *args: (check(*args), both.wait(10)))

    def finish(password):
        with browser() as client:
            client.cookies.set("sh_reset", token)
            statuses.append(choose(client, password).status_code)

    threads = [threading.Thread(target=finish, args=(f"long passphrase number {number}",)) for number in (1, 2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(20)
    assert sorted(statuses) == [204, 400]


def test_choosing_a_password_runs_out_after_15_minutes(olive, stranger, post, Session, monkeypatch):  # noqa: F811
    code = code_for(stranger, post)
    real = models.utc_now
    monkeypatch.setattr(email_codes, "_now", lambda: real() + timedelta(minutes=14))
    assert typed(stranger, code).status_code == 200  # a minute before the code runs out
    [row] = rows(Session)
    assert timedelta(minutes=28) < row.expires_at - real() < timedelta(minutes=30)
    monkeypatch.setattr(models, "utc_now", lambda: real() + timedelta(minutes=30))
    assert choose(stranger).json()["detail"] == password_reset_api.START_AGAIN


def test_a_code_dies_with_the_account_being_switched_off(olive, stranger, post, Session):  # noqa: F811
    typed(stranger, code_for(stranger, post))
    change(Session, models.User, is_active=False)
    assert choose(stranger).status_code == 400
    with Session() as db, tenancy.unscoped(db):
        assert db.scalar(select(models.User.is_active)) is False  # a reset never switches it back on


@pytest.mark.parametrize("how", ["themselves", "an owner", "the command line", "another reset"])
def test_any_password_change_cancels_waiting_codes(olive, stranger, post, Session, monkeypatch, how):  # noqa: F811
    """Someone who got a code from the emails can't undo the change afterwards."""
    if how == "an owner":
        token = olive.post("/invites", json={"role": "owner"}).json()["token"]
        with browser() as bea:
            assert bea.post("/invites/accept", json={"token": token, "name": "Bea", "email": "bea@example.com",
                                                     "password": PASSWORD}).status_code == 201
            idle()
            typed(stranger, code_for(stranger, post))
            [olive_id] = [person["id"] for person in bea.get("/users").json() if person["email"] == EMAIL]
            assert bea.post(f"/users/{olive_id}/reset-password", json={"temporary_password": NEW}).status_code == 200
            idle()
            assert (post.sent[-1]["Subject"], post.sent[-1]["To"]) == ("Your Security Hub password was changed", EMAIL)
            assert NEW not in post.sent[-1].get_content()
    else:
        typed(stranger, code_for(stranger, post))
        if how == "themselves":
            assert olive.post("/auth/change-password", json={"current_password": PASSWORD, "new_password": NEW}).status_code == 200
        elif how == "another reset":
            with browser() as other:
                typed(other, code_for(other, post))
                assert choose(other).status_code == 204
        else:
            monkeypatch.setattr(manage, "SessionLocal", Session)
            monkeypatch.setattr(manage.getpass, "getpass", lambda _question: NEW)
            assert manage.reset_password(EMAIL) == 0
    assert choose(stranger, "what the thief wanted 123").status_code == 400
    assert sign_in(stranger, NEW).status_code == 200


# -----------------------------------------
# What else a finished reset does
# -----------------------------------------

def test_it_clears_the_sign_in_lock(olive, stranger, post):  # noqa: F811
    for _ in range(5):
        sign_in(stranger, "a wrong password")
    assert sign_in(stranger, PASSWORD).status_code == 429
    typed(stranger, code_for(stranger, post))
    assert sign_in(stranger, PASSWORD).status_code == 429  # not before it's finished
    choose(stranger)
    assert sign_in(stranger, NEW).status_code == 200


@pytest.mark.parametrize("how", ["a reset", "themselves", "an owner", "the command line"])
def test_a_new_password_ends_sign_ins_that_are_halfway(olive, stranger, post, Session, monkeypatch, how):  # noqa: F811
    """Someone with the old password, waiting at the two-step screen."""
    _key, recovery = turn_on_two_step(olive)
    with browser() as halfway:
        assert sign_in(halfway, PASSWORD).json() == {"two_step_required": True}
        if how == "a reset":
            typed(stranger, code_for(stranger, post))
            assert choose(stranger).status_code == 204
        elif how == "themselves":
            assert olive.post("/auth/change-password", json={
                "current_password": PASSWORD, "new_password": NEW, "code": recovery[1]}).status_code == 200
        elif how == "an owner":
            token = olive.post("/invites", json={"role": "owner"}).json()["token"]
            assert stranger.post("/invites/accept", json={"token": token, "name": "Bea", "email": "bea@example.com",
                                                          "password": PASSWORD}).status_code == 201
            [olive_id] = [person["id"] for person in stranger.get("/users").json() if person["email"] == EMAIL]
            assert stranger.post(f"/users/{olive_id}/reset-password", json={"temporary_password": NEW}).status_code == 200
        else:
            monkeypatch.setattr(manage, "SessionLocal", Session)
            monkeypatch.setattr(manage.getpass, "getpass", lambda _question: NEW)
            assert manage.reset_password(EMAIL) == 0
        answer = halfway.post("/auth/login/two-step", json={"code": recovery[0]})
        assert answer.status_code == 401 and answer.json()["detail"] == "Enter your email and password again."
        assert halfway.get("/auth/me").status_code == 401
        # The code wasn't used up, and signing in with the new password works as before.
        assert sign_in(halfway, NEW).json() == {"two_step_required": True}
        assert halfway.post("/auth/login/two-step", json={"code": recovery[0]}).status_code == 200


def test_a_halfway_sign_in_never_shows_how_the_password_is_stored(olive, stranger, Session):  # noqa: F811
    turn_on_two_step(olive)
    sign_in(stranger, PASSWORD)
    [ticket] = two_step._tickets.values()
    assert ticket.password_hash and ticket.password_hash not in repr(ticket) + str(ticket)


def test_a_temporary_password_isnt_asked_for_again(olive, stranger, post, Session):  # noqa: F811
    change(Session, models.User, must_change_password=True)
    typed(stranger, code_for(stranger, post))
    choose(stranger)
    assert sign_in(stranger, NEW).json()["must_change_password"] is False


# -----------------------------------------
# Limits
# -----------------------------------------

def test_ten_requests_an_hour_from_one_place_whatever_the_email(olive, stranger, post):  # noqa: F811
    statuses = [ask(stranger, f"person{number}@example.com").status_code for number in range(11)]
    assert statuses == [200] * 10 + [429]
    with browser() as other:
        assert ask(other).status_code == 429  # a new browser at the same address


def test_thirty_guesses_an_hour_from_one_place(olive, post):  # noqa: F811
    statuses = []
    with browser() as client:
        for number in range(31):
            if number % 5 == 0:
                password_reset_api.asking_limiter.reset()
                ask(client, "nobody@example.com")
            statuses.append(typed(client, "12345678").status_code)
    assert statuses == [400] * 30 + [429]


@pytest.mark.parametrize("one, other, same", [
    ("2001:db8:1:2::5", "2001:db8:1:2:ffff:1:2:3", True), ("2001:db8:1:2::5", "2001:db8:1:3::5", False),
    ("::ffff:192.0.2.7", "192.0.2.7", True), ("192.0.2.7", "192.0.2.8", False),
    ("fe80::1%en0", "fe80::2", True), ("testclient", "testclient", True), ("unknown", "192.0.2.7", False),
])
def test_one_persons_ipv6_addresses_count_as_one_place(one, other, same):
    assert (security.network_of(one) == security.network_of(other)) is same


def test_the_limits_here_use_it(stranger, post, Session, monkeypatch):  # noqa: F811
    from fastapi.testclient import TestClient

    from app.main import app
    from tests.conftest import CSRF_HEADERS

    statuses = []
    for number in range(11):
        with TestClient(app, headers=CSRF_HEADERS, client=(f"2001:db8:1:2::{number + 1:x}", 50000)) as client:
            statuses.append(ask(client, "nobody@example.com").status_code)
    assert statuses == [200] * 10 + [429]


def test_an_account_gets_four_an_hour_and_nobody_is_told_theres_a_limit(olive, stranger, post):  # noqa: F811
    email_codes.reset()
    idle()
    post.sent.clear()
    answers = []
    for _ in range(6):
        password_reset_api.asking_limiter.reset()
        answers.append(ask(stranger))
        idle()
    assert len(post.sent) == 4
    assert {(answer.status_code, answer.json()["step"]) for answer in answers} == {(200, "code")}


def test_a_stranger_cant_use_up_the_emails_of_someone_on_their_own_browser(olive, stranger, post):  # noqa: F811
    email_codes.reset()
    for _ in range(6):
        password_reset_api.asking_limiter.reset()
        ask(stranger)
    idle()
    post.sent.clear()
    password_reset_api.asking_limiter.reset()
    assert olive.post("/auth/logout").status_code == 204
    for _ in range(5):
        ask(olive)
        idle()
    assert len(post.sent) == 3  # an allowance of its own, with a limit too
    assert typed(olive, post.code()).status_code in (200, 400)
    assert choose(stranger).status_code == 400


def test_the_daily_limits(olive, stranger, post, monkeypatch):  # noqa: F811
    now = [1000.0]
    monkeypatch.setattr("app.security.time.monotonic", lambda: now[0])
    email_codes.reset()
    post.sent.clear()
    for _hour in range(5):
        for client in (stranger, olive):
            for _ in range(5):
                password_reset_api.asking_limiter.reset()
                ask(client)
                time.sleep(0)
        # The fake clock stands still for the outbox too, so wait for what's due.
        idle()
        now[0] += 60 * 60 + 1
    assert len([message for message in post.sent if "password code" in message["Subject"]]) == 8 + 6


# -----------------------------------------
# The cookie of a browser that has signed in
# -----------------------------------------

class Request:
    def __init__(self, value):
        self.cookies = {known_browsers.COOKIE: value} if value else {}


def known(value):
    return known_browsers.accounts(Request(value))


def test_the_known_browser_cookie_is_signed_private_and_signs_nobody_in(olive, stranger, Session):  # noqa: F811
    with browser() as client:
        header = [value for value in sign_in(client, PASSWORD).headers.get_list("set-cookie") if value.startswith("sh_known=")][0]
        value = client.cookies["sh_known"]
    for part in ("HttpOnly", "SameSite=lax", "Path=/", f"Max-Age={180 * 24 * 3600}"):
        assert part.lower() in header.lower()
    assert "Secure" not in header and EMAIL not in header  # this test is over plain http
    with Session() as db, tenancy.unscoped(db):
        olive_id = db.scalar(select(models.User.id))
    assert known(value) == [olive_id]

    numbers, until, signature = value.split(".")
    for forged in (f"{olive_id + 1}.{until}.{signature}", f"{numbers}.{int(until) + 1}.{signature}",
                   f"{numbers}.{until}.{'0' * 64}", f"{numbers}.{until}", "", "x", "1" * 5000):
        assert known(forged) == []

    stranger.cookies.set("sh_known", value)
    assert stranger.get("/auth/me").status_code == 401 and stranger.get("/auth/status").json()["user"] is None


def test_the_cookies_are_only_sent_over_https_when_hosted(olive, post, monkeypatch):  # noqa: F811
    monkeypatch.setattr(known_browsers, "COOKIE_SECURE", True)
    monkeypatch.setattr(password_reset_api, "COOKIE_SECURE", True)
    with browser() as client:
        cookies = sign_in(client, PASSWORD).headers.get_list("set-cookie") + ask(client).headers.get_list("set-cookie")
    marked = {value.split("=")[0]: "secure" in value.lower() for value in cookies}
    assert marked["sh_known"] is True and marked["sh_reset"] is True


def test_the_known_browser_cookie_runs_out_and_stops_with_the_data_key(olive, Session, monkeypatch):  # noqa: F811
    value = olive.cookies["sh_known"]
    assert known(value)
    real, key = models.utc_now, data_key.load
    monkeypatch.setattr(models, "utc_now", lambda: real() + timedelta(days=181))
    assert known(value) == []
    monkeypatch.setattr(models, "utc_now", real)
    monkeypatch.setattr(data_key, "load", lambda: other)
    other = data_key.new_key("test", version=3)
    assert known(value) == []
    monkeypatch.setattr(data_key, "load", key)
    assert known(value)


def test_signing_in_works_when_the_cookie_cant_be_made(olive, stranger, monkeypatch):  # noqa: F811
    def gone():
        raise data_key.DataKeyMissing("no key")

    monkeypatch.setattr(data_key, "load", gone)
    assert sign_in(stranger, PASSWORD).status_code == 200 and "sh_known" not in stranger.cookies


def test_a_shared_browser_remembers_five_accounts(monkeypatch):
    class Kept:
        def set_cookie(self, _name, value, **_options):
            self.value = value

    kept = Kept()
    value = None
    for number in (1, 2, 3, 2, 4, 5, 6):
        known_browsers.remember(Request(value), kept, models.User(id=number))
        value = kept.value
    assert known(value) == [6, 5, 4, 2, 3]


# -----------------------------------------
# When it can't be sent
# -----------------------------------------

def test_with_email_off_it_says_so_for_every_email(olive, stranger, post, monkeypatch):  # noqa: F811
    monkeypatch.setenv("EMAIL_MODE", "off")
    assert stranger.get("/auth/status").json()["reset_by_email"] == "unavailable"
    answers = {(answer.status_code, answer.json()["detail"]) for answer in (ask(stranger), ask(stranger, "nobody@example.com"))}
    assert answers == {(409, password_reset_api.CANT_SEND)}


def test_too_many_waiting_emails_says_the_same_for_everyone(olive, stranger, post, monkeypatch):  # noqa: F811
    monkeypatch.setattr(outbox.outbox, "put", lambda *args, **options: False)
    assert [ask(stranger, email).status_code for email in (EMAIL, "nobody@example.com")] == [503, 503]
    assert "sh_reset" not in stranger.cookies


def test_a_mail_server_that_refuses_isnt_shown_because_it_would_tell(olive, stranger, post):  # noqa: F811
    post.refuse = True
    assert ask(stranger).json()["step"] == "code"
    idle()
    assert set(stranger.get("/auth/reset").json()) == {"step", "reference", "expires_at"}


def test_at_home_before_email_is_set_up_the_code_is_caught(at_home):  # noqa: F811
    from tests.test_email_codes import caught_code

    with browser() as client, browser() as other:
        assert client.post("/auth/setup", json=OLIVE).status_code == 201
        assert client.post("/auth/email/confirm", json={"code": caught_code()}).status_code == 200
        assert other.get("/auth/status").json()["reset_by_email"] == "caught"
        ask(other)
        assert typed(other, caught_code()).json()["step"] == "password"


def test_an_address_confirmed_on_this_computer_gets_no_reset_once_email_is_real(at_home, monkeypatch):  # noqa: F811
    from tests.test_email_codes import Post, caught_code

    with browser() as client, browser() as other:
        client.post("/auth/setup", json=OLIVE)
        client.post("/auth/email/confirm", json={"code": caught_code()})
        made = Post()
        smtp(monkeypatch)
        monkeypatch.setattr(email_sender, "current_sender", lambda: (email_sender.settings(), made))
        ask(other)
        idle()
        assert made.sent == []


# -----------------------------------------
# The emails
# -----------------------------------------

def test_what_the_code_email_says(olive, stranger, post):  # noqa: F811
    code_for(stranger, post)
    text = post.sent[-1].get_content()
    for part in ("It works for 15 minutes from when you asked, only in the browser where you asked for it", " UTC",
                 "Didn't ask for this? Ignore this email. Your password hasn't changed.", "Don't share this code"):
        assert part in text
    assert "http" not in text and "Olive" not in text and not post.sent[-1].is_multipart()


@pytest.mark.parametrize("confirmed", [True, False])
def test_changing_the_password_yourself_tells_your_confirmed_address(olive, post, Session, confirmed):  # noqa: F811
    if not confirmed:  # it could be a stranger's
        change(Session, models.User, email_confirmed_at=None)
    before = len(post.sent)
    assert olive.post("/auth/change-password", json={"current_password": PASSWORD, "new_password": NEW}).status_code == 200
    idle()
    told = post.sent[before:]
    assert len(told) == confirmed
    if told:
        text = told[0].get_content()
        assert re.search(r"was changed on \d{1,2} \w+ \d{4} at \d\d:\d\d UTC", text)
        assert "http" not in text and PASSWORD not in text and NEW not in text and "Olive" not in text


# -----------------------------------------
# Closing two ways around it
# -----------------------------------------

def test_change_password_limits_guesses_of_the_current_one(olive):
    def attempt(current):
        return olive.post("/auth/change-password", json={"current_password": current, "new_password": NEW})

    assert [attempt(f"a wrong guess {number}").status_code for number in range(6)] == [400] * 5 + [429]
    blocked = attempt(PASSWORD)
    assert blocked.status_code == 429 and int(blocked.headers["Retry-After"]) > 0  # even the right one
    auth.current_password_limiter.reset()
    assert attempt(PASSWORD).status_code == 200


def test_a_password_that_cant_be_used_isnt_a_wrong_guess(olive):
    for _ in range(6):
        assert olive.post("/auth/change-password", json={"current_password": PASSWORD, "new_password": "short"}).status_code == 422
    assert olive.post("/auth/change-password", json={"current_password": PASSWORD, "new_password": NEW}).status_code == 200


def test_count_of_rows_stays_small(olive, stranger, post, Session):  # noqa: F811
    """Requests that ran out are deleted hourly, also the ones for nobody."""
    for number in range(5):
        ask(stranger, f"nobody{number}@example.com")
    idle()
    change(Session, models.EmailCode, expires_at=models.utc_now() - timedelta(seconds=1))
    email_codes.clean_up()
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(models.EmailCode)) == 0
