"""Codes sent by email, and confirming your address (app/email_codes.py, app/email_address_api.py).

Nothing is sent: a fake sender keeps the emails.
"""

import logging
import re
import threading
from contextlib import contextmanager
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import sessionmaker

from app import (auth, caught_emails, data_key, database, deletion, email_codes, email_login, email_sender, invites,
                 models, outbox, signup_links, tenancy, web)
from app.database import get_db
from app.main import app
from app.security import login_limiter
from tests.conftest import CSRF_HEADERS
from tests.databases import new_database

PASSWORD = "a long and unusual passphrase"
OLIVE = {"name": "Olive", "email": "olive@example.com", "password": PASSWORD, "profile": "business"}
URL = "https://hub.example.com"


class Post:
    """A mail server that keeps everything, or refuses."""

    def __init__(self):
        self.sent, self.refuse = [], False

    def send(self, message):
        if self.refuse:
            raise email_sender.SendFailed("The mail server refused.", final=True)
        email_sender._check_one_recipient(message)
        self.sent.append(message)

    def last(self, to="olive@example.com"):
        assert outbox.outbox.wait_until_idle(5)
        assert self.sent and self.sent[-1]["To"] == to
        return self.sent[-1].get_content()

    def code(self, to="olive@example.com"):
        [code] = re.findall(r"\b\d{8}\b", self.last(to))
        return code


def smtp(monkeypatch):
    for name, value in {"EMAIL_MODE": "smtp", "SECURITY_HUB_URL": URL, "SMTP_HOST": "mail.example.com",
                        "SMTP_FROM": "Security Hub <hub@example.com>"}.items():
        monkeypatch.setenv(name, value)


@contextmanager
def own_outbox(monkeypatch):
    """Closing a test browser stops the test site, and that stops the outbox without waiting for the
    email it's sending. Here it does wait, so the email can't turn up later on, or in the next test."""
    box = outbox.Outbox()
    stop = box.stop

    def stop_and_wait():
        sending = box._thread
        stop()
        if sending is not None:
            sending.join(10)
            assert not sending.is_alive()

    monkeypatch.setattr(box, "stop", stop_and_wait)
    monkeypatch.setattr(outbox, "outbox", box)
    yield
    box.stop()


@pytest.fixture
def post(monkeypatch):
    smtp(monkeypatch)
    made = Post()
    monkeypatch.setattr(email_sender, "current_sender", lambda: (email_sender.settings(), made))
    with own_outbox(monkeypatch):
        yield made


@pytest.fixture
def Session(monkeypatch):
    """A shared server on a database of its own."""
    engine = new_database()
    Made = sessionmaker(bind=engine, autoflush=False)

    def isolated_db():
        with Made() as db:
            yield db

    monkeypatch.setenv("SECURITY_HUB_HOSTED", "1")
    monkeypatch.setenv("SIGNUP_MODE", "open")
    monkeypatch.setattr(database, "SessionLocal", Made)
    app.dependency_overrides[get_db] = isolated_db

    def reset():
        email_codes.reset()
        for limiter in (login_limiter, auth.signup_limiter, invites.invite_limiter, signup_links.link_limiter,
                        deletion.confirm_limiter):
            limiter.reset()

    reset()
    yield Made
    app.dependency_overrides.pop(get_db, None)
    reset()
    engine.dispose()


def browser():
    return TestClient(app, headers=CSRF_HEADERS)


@pytest.fixture
def olive(post, Session):
    """Just signed up. The first code is on its way, and nothing waits for it."""
    client = browser()
    assert client.post("/auth/signup", json=OLIVE).status_code == 201
    post.last()
    yield client
    client.close()


def type_code(client, code):
    return client.post("/auth/email/confirm", json={"code": code})


def wrong(code):
    return f"{(int(code) + 1) % 10 ** 8:08}"


def row_of(Session, **where):
    with Session() as db:
        return db.scalar(select(models.EmailCode).filter_by(**where).order_by(models.EmailCode.id.desc()).limit(1))


def change(Session, model, **values):
    with Session() as db, tenancy.unscoped(db):
        db.execute(update(model).values(**values).execution_options(synchronize_session=False))
        db.commit()


# -----------------------------------------
# Confirming
# -----------------------------------------

def test_signing_up_sends_a_code_and_typing_it_confirms_the_address(olive, post, Session):
    state = olive.get("/auth/email").json()
    assert state["email"] == "olive@example.com" and state["confirmed"] is False and state["delivery"] == "sent"
    assert state["waiting"]["tries_left"] == 5 and state["waiting"]["not_sent"] is False
    assert state["waiting"]["reference"] in post.last()  # the same on the page and in the email

    code = post.code()
    assert code not in olive.get("/auth/email").text
    assert olive.get("/dashboard").status_code == 200  # not confirming blocks nothing

    done = type_code(olive, f" {code[:4]} {code[4:]} ")
    assert done.status_code == 200 and done.json()["confirmed"] is True and done.json()["waiting"] is None
    assert olive.get("/auth/email").json()["confirmed"] is True
    entries = [item["summary"] for item in olive.get("/audit").json()["items"] if item["action"] == "auth.email_confirmed"]
    assert entries == ["Confirmed their email address"]

    # Nothing more to do, and it can't be used to send email.
    before = len(post.sent)
    assert olive.post("/auth/email/send-code").status_code == 409
    assert outbox.outbox.wait_until_idle(5) and len(post.sent) == before


def test_what_the_email_says(olive, post):
    text = post.last()
    message = post.sent[-1]
    assert message["Subject"] == "Confirm your email for Security Hub" and not message.is_multipart()
    assert "works for 15 minutes from when you asked" in text and " UTC" in text and "Nobody from Security Hub will ask" in text
    # No links, no pictures, and nobody's name: whoever has the address may not be the person.
    assert "http" not in text and "Olive" not in text and "<" not in text


def test_joining_with_an_invite_sends_one_too(olive, post):
    token = olive.post("/invites", json={"role": "member"}).json()["token"]
    with browser() as mo:
        assert mo.post("/invites/accept", json={"token": token, "name": "Mo", "email": "mo@example.com",
                                                "password": PASSWORD}).status_code == 201
        assert type_code(mo, post.code("mo@example.com")).json()["confirmed"] is True
    assert olive.get("/auth/email").json()["confirmed"] is False


def test_the_first_account_gets_one_too(post, Session):
    with browser() as client:
        assert client.post("/auth/setup", json=OLIVE).status_code == 201
        assert type_code(client, post.code()).status_code == 200


def test_you_must_be_signed_in(post, Session):
    with browser() as visitor:
        for answer in (visitor.get("/auth/email"), visitor.post("/auth/email/send-code"), type_code(visitor, "12345678")):
            assert answer.status_code == 401


# -----------------------------------------
# What a code allows
# -----------------------------------------

def test_five_tries_and_then_even_the_right_code_fails(olive, post):
    code = post.code()
    for left in ("4 tries left", "3 tries left", "2 tries left", "1 try left"):
        answer = type_code(olive, wrong(code))
        assert answer.status_code == 400 and left in answer.json()["detail"]
    assert "Too many wrong codes" in type_code(olive, wrong(code)).json()["detail"]
    assert "Too many wrong codes" in type_code(olive, code).json()["detail"]
    assert olive.get("/auth/email").json()["confirmed"] is False

    assert olive.post("/auth/email/send-code").status_code == 200  # a new one works
    assert type_code(olive, post.code()).status_code == 200


def test_a_slip_doesnt_use_up_a_try(olive, post):
    for typed in ("1234567", "123456789", "abcdefgh", "١٢٣٤٥٦٧٨", "-"):
        assert type_code(olive, typed).json()["detail"] == email_codes.NOT_8_DIGITS
    assert olive.get("/auth/email").json()["waiting"]["tries_left"] == 5


def test_many_guesses_at_the_same_moment_still_get_five(olive, post, Session, monkeypatch):
    """Each has read the row before any of them has used a try."""
    code = post.code()
    with Session() as db:
        user_id = db.scalar(select(models.EmailCode.user_id))
    answers = []

    def guess():
        with Session() as db:
            row = email_codes.waiting(db, db_user(db, user_id), "confirm")
            ready.wait()
            try:
                email_codes.spend(db, row, "olive@example.com", wrong(code))
            except email_codes.Wrong as error:
                answers.append(str(error))

    ready = threading.Barrier(9)
    threads = [threading.Thread(target=guess) for _ in range(9)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(20)
    assert len(answers) == 9 and row_of(Session).tries_left == 0
    assert sum("left" in answer for answer in answers) <= 5
    assert "Too many" in type_code(olive, code).json()["detail"]


def db_user(db, user_id):
    with tenancy.unscoped(db):
        return db.get(models.User, user_id)


def test_a_code_works_once(olive, post, Session):
    code = post.code()
    row = row_of(Session)
    with Session() as db:
        email_codes.spend(db, row, "olive@example.com", code)
        db.commit()
    with Session() as db, pytest.raises(email_codes.Wrong, match="run out"):
        email_codes.spend(db, row, "olive@example.com", code)
    assert "run out" in type_code(olive, code).json()["detail"]


def test_a_code_runs_out_after_15_minutes(olive, post, Session, monkeypatch):
    code = post.code()
    real = models.utc_now
    row = row_of(Session)
    assert row.expires_at - row.created_at == timedelta(minutes=15)
    monkeypatch.setattr(email_codes, "_now", lambda: real() + timedelta(minutes=15, seconds=1))
    assert "run out" in type_code(olive, code).json()["detail"]
    monkeypatch.setattr(email_codes, "_now", lambda: real() + timedelta(minutes=14))
    assert type_code(olive, code).status_code == 200


def test_a_new_code_replaces_the_one_before(olive, post, Session):
    first = post.code()
    assert olive.post("/auth/email/send-code").status_code == 200
    second = post.code()
    assert first != second
    assert type_code(olive, first).status_code == 400
    assert type_code(olive, second).status_code == 200


def test_an_email_still_on_its_way_never_carries_the_code_of_a_newer_request(olive, post, Session):
    """Each request keeps a number of its own until it has run out."""
    numbers = {row_of(Session).id}
    for _ in range(3):
        olive.post("/auth/email/send-code")
        numbers.add(row_of(Session).id)
    assert len(numbers) == 4 and outbox.outbox.wait_until_idle(5)
    sent, code = len(post.sent), post.code()
    email_codes.send(min(numbers))  # an old one, late
    assert outbox.outbox.wait_until_idle(5) and len(post.sent) == sent
    assert type_code(olive, code).status_code == 200


def test_a_code_is_only_for_its_own_account_address_and_purpose(olive, post, Session):
    code = post.code()
    with browser() as other:
        assert other.post("/auth/signup", json={**OLIVE, "email": "other@example.com"}).status_code == 201
        theirs = post.code("other@example.com")
        assert type_code(other, code).status_code == 400
        # Even with someone else's hash copied onto your row.
        with Session() as db:
            mine = db.scalar(select(models.EmailCode).where(models.EmailCode.user_id == row_of(Session).user_id))
            hers = db.scalar(select(models.EmailCode).where(models.EmailCode.id != mine.id))
            hers.code_hash = mine.code_hash
            db.commit()
        assert type_code(olive, theirs).status_code == 400

    fresh = olive.post("/auth/email/send-code")
    assert fresh.status_code == 200
    code = post.code()
    row = row_of(Session)
    with Session() as db, pytest.raises(email_codes.Wrong):
        email_codes.spend(db, row, "someone.else@example.com", code)  # the address has changed since
    change(Session, models.EmailCode, purpose="other")
    row = row_of(Session)
    with Session() as db, pytest.raises(email_codes.Wrong):
        email_codes.spend(db, row, "olive@example.com", code)


# -----------------------------------------
# Never the code itself
# -----------------------------------------

def test_the_code_is_never_stored_logged_or_guessable_from_the_database(olive, post, Session, caplog, monkeypatch):
    monkeypatch.setattr(logging.getLogger("security_hub.email"), "disabled", False)
    with caplog.at_level(logging.DEBUG):
        olive.post("/auth/email/send-code")
        code = post.code()
        type_code(olive, wrong(code))
    assert code not in caplog.text and "olive@example.com" not in "".join(
        record.getMessage() for record in caplog.records if record.name.startswith("security_hub"))
    row = row_of(Session)
    stored = " ".join(str(getattr(row, column.name)) for column in models.EmailCode.__table__.columns)
    assert code not in stored and len(row.code_hash) == 64

    # With another data key, the same code gives another hash: the database alone isn't enough to try them all.
    assert row.code_hash == email_codes._hash(row, "olive@example.com", code)
    key = data_key.load()
    monkeypatch.setattr(data_key, "load", lambda: data_key.new_key("test"))
    assert row.code_hash != email_codes._hash(row, "olive@example.com", code)
    assert key.text() not in stored


def test_codes_are_random_and_keep_their_zeros(olive, post, Session, monkeypatch):
    asked = []
    monkeypatch.setattr(email_codes.secrets, "randbelow", lambda below: asked.append(below) or 42)
    olive.post("/auth/email/send-code")
    assert post.code() == "00000042" and asked == [10 ** 8]
    assert type_code(olive, "00000042").status_code == 200


def test_downloads_have_no_hashes(olive, post, Session):
    change(Session, models.EmailCode, browser_hash="b" * 64)
    row = row_of(Session)
    for path in ("/workspace/export", "/account/export"):
        answer = olive.post(path, json={"password": PASSWORD})
        assert answer.status_code == 200
        shown = answer.text
        assert row.code_hash not in shown and "b" * 64 not in shown
    assert {"code_hash", "browser_hash"} <= deletion.SECRET_COLUMNS


# -----------------------------------------
# How many emails
# -----------------------------------------

def test_four_an_hour_and_eight_a_day_for_one_account(olive, post, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr("app.security.time.monotonic", lambda: now[0])
    email_codes.reset()
    statuses = []
    for _hour in range(3):
        statuses.append([olive.post("/auth/email/send-code").status_code for _ in range(5)])
        now[0] += 60 * 60 + 1
    assert statuses == [[200, 200, 200, 200, 429], [200, 200, 200, 200, 429], [429] * 5]
    refused = olive.post("/auth/email/send-code")
    assert refused.status_code == 429 and int(refused.headers["Retry-After"]) > 60 * 60
    now[0] += 24 * 60 * 60
    assert olive.post("/auth/email/send-code").status_code == 200


def test_refused_requests_send_nothing_and_keep_the_code_that_works(olive, post):
    for _ in range(3):
        olive.post("/auth/email/send-code")
    code, sent = post.code(), len(post.sent)
    assert olive.post("/auth/email/send-code").status_code == 429
    assert outbox.outbox.wait_until_idle(5) and len(post.sent) == sent
    assert type_code(olive, code).status_code == 200


# -----------------------------------------
# When email isn't set up, or fails
# -----------------------------------------

def test_with_email_off_signing_up_works_and_the_page_says_it_cant_send(post, Session, monkeypatch):
    monkeypatch.setenv("EMAIL_MODE", "off")
    with browser() as client:
        assert client.post("/auth/signup", json=OLIVE).status_code == 201
        state = client.get("/auth/email").json()
        assert state["delivery"] == "unavailable" and state["waiting"] is None
        assert client.post("/auth/email/send-code").status_code == 409
    assert outbox.outbox.wait_until_idle(5) and post.sent == []


def test_a_refused_email_is_shown_on_the_page(olive, post):
    post.refuse = True
    olive.post("/auth/email/send-code")
    assert outbox.outbox.wait_until_idle(5)
    assert olive.get("/auth/email").json()["waiting"]["not_sent"] is True
    post.refuse = False
    olive.post("/auth/email/send-code")
    assert outbox.outbox.wait_until_idle(5)
    assert olive.get("/auth/email").json()["waiting"]["not_sent"] is False


def test_an_older_account_with_an_address_that_isnt_plain_gets_nothing(olive, post, Session):
    sent = len(post.sent)
    change(Session, models.User, email="x,victim@example.com")
    assert olive.get("/auth/email").json()["delivery"] == "unavailable"
    assert olive.post("/auth/email/send-code").status_code == 409
    assert outbox.outbox.wait_until_idle(5) and len(post.sent) == sent


def test_nothing_is_sent_to_an_account_that_was_switched_off_meanwhile(olive, post, Session):
    row, sent = row_of(Session), len(post.sent)
    change(Session, models.User, is_active=False)
    email_codes.send(row.id)
    assert outbox.outbox.wait_until_idle(5) and len(post.sent) == sent


# -----------------------------------------
# At home, before email is set up
# -----------------------------------------

@pytest.fixture
def at_home(Session, monkeypatch, tmp_path):
    monkeypatch.delenv("SECURITY_HUB_HOSTED")
    monkeypatch.delenv("EMAIL_MODE", raising=False)
    monkeypatch.setenv(caught_emails.FOLDER_VARIABLE, str(tmp_path / "caught"))
    monkeypatch.setattr(email_login, "path", lambda: tmp_path / "email.login")
    monkeypatch.setattr(data_key, "_skip_in_time_machine", lambda path: None)
    with own_outbox(monkeypatch):
        yield


def caught_code():
    assert outbox.outbox.wait_until_idle(5)
    return re.findall(r"\b\d{8}\b", caught_emails._files()[-1].read_text())[0]


def test_a_caught_code_only_counts_until_email_is_set_up(at_home, monkeypatch):
    """It shows that you can read this computer's files, not that the address is yours."""
    with browser() as client:
        assert client.post("/auth/setup", json=OLIVE).status_code == 201
        assert client.get("/auth/email").json()["delivery"] == "caught"
        assert type_code(client, caught_code()).json()["confirmed"] is True
        assert client.get("/auth/email").json()["confirmed"] is True

        smtp(monkeypatch)
        state = client.get("/auth/email").json()
        assert state["confirmed"] is False and state["delivery"] == "sent"
        assert client.post("/auth/email/send-code").status_code == 200


def test_a_code_caught_before_email_was_set_up_doesnt_work_after(at_home, monkeypatch):
    with browser() as client:
        client.post("/auth/setup", json=OLIVE)
        code = caught_code()
        smtp(monkeypatch)
        assert type_code(client, code).status_code == 400
        assert client.get("/auth/email").json()["confirmed"] is False


def test_a_real_confirmation_keeps_counting(olive, post, Session, monkeypatch):
    assert type_code(olive, post.code()).status_code == 200
    with Session() as db, tenancy.unscoped(db):
        user = db.scalar(select(models.User))
        assert user.email_confirmed_locally is False
        monkeypatch.setenv("EMAIL_MODE", "off")
        assert email_codes.confirmed(user) is True


def test_the_bell_asks_only_where_a_code_can_be_sent(olive, post, Session, monkeypatch):
    def asked():
        return [item for item in olive.get("/reminders").json()["items"] if item["kind"] == "email_unconfirmed"]

    [item] = asked()
    assert item["page"] == "Your email address" and item["severity"] == "info"
    monkeypatch.setenv("EMAIL_MODE", "off")
    assert asked() == []
    monkeypatch.setenv("EMAIL_MODE", "smtp")
    assert type_code(olive, post.code()).status_code == 200
    assert asked() == []


# -----------------------------------------
# Nothing left behind
# -----------------------------------------

def test_codes_that_ran_out_are_deleted_hourly(olive, post, Session):
    row = row_of(Session)
    assert email_codes.clean_up() == 0 and row_of(Session) is not None
    change(Session, models.EmailCode, expires_at=models.utc_now() - timedelta(seconds=1))
    email_codes._not_sent.add(row.id)
    assert email_codes.clean_up() == 1 and row_of(Session) is None and not email_codes._not_sent


def test_the_hourly_job_does_it(monkeypatch):
    import asyncio

    done = []
    monkeypatch.setattr(email_codes, "clean_up", lambda: done.append(1))
    for module, name in ((web.score, "record_now"), (web.login_events, "clean_up"), (web.two_step, "clean_up"),
                         (web.signup_links, "log_expired_now"), (web.caught_emails, "clean_up")):
        monkeypatch.setattr(module, name, lambda: None)
    monkeypatch.setattr(web.email_summaries, "send_due", lambda: {"sent": 0, "failed": 0})

    async def one_round():
        task = asyncio.create_task(web._hourly_tasks(False))
        while not done:
            await asyncio.sleep(0.01)
        task.cancel()

    asyncio.run(asyncio.wait_for(one_round(), 10))
    assert done == [1]


def test_deleting_a_workspace_or_an_account_takes_the_codes_with_it(olive, post, Session):
    with browser() as mo:
        token = olive.post("/invites", json={"role": "member"}).json()["token"]
        mo.post("/invites/accept", json={"token": token, "name": "Mo", "email": "mo@example.com", "password": PASSWORD})
        post.last("mo@example.com")
        assert mo.post("/account/leave", json={"password": PASSWORD}).status_code == 204
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(models.EmailCode)) == 1
    name = olive.get("/workspace/deletion").json()["confirm_name"]
    assert olive.post("/workspace/delete", json={"confirm_name": name, "password": PASSWORD}).status_code == 204
    assert row_of(Session) is None
