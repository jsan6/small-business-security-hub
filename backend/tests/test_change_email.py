"""Changing your email address (app/email_address_api.py), and `manage set-email`.

Whoever changes it can sign in as you afterwards, so it takes everything:
your password, your two-step code, and a code sent to the new address.
"""

import re

import pytest
from sqlalchemy import select

from app import email_codes, manage, models, tenancy, two_step
from tests.test_email_codes import OLIVE, PASSWORD, Session, at_home, browser, change, post, smtp, wrong  # noqa: F401
from tests.test_password_reset import (EMAIL, NEW, choose, code_for, fresh_limits, idle, olive, sign_in,  # noqa: F401
                                       stranger, turn_on_two_step, typed)

NEW_EMAIL = "olive.new@example.com"
TOLD = "Your Security Hub email address was changed"


def ask(client, new=NEW_EMAIL, password=PASSWORD, code=None):
    return client.post("/auth/email/change", json={"new_email": new, "current_password": password, "code": code})


def finish(client, code):
    return client.post("/auth/email/change/confirm", json={"code": code})


def user(Session):  # noqa: F811
    with Session() as db, tenancy.unscoped(db):
        return db.scalar(select(models.User).order_by(models.User.id).limit(1))


# -----------------------------------------
# From start to finish
# -----------------------------------------

def test_changing_it_from_start_to_finish(olive, stranger, post, Session):  # noqa: F811
    assert sign_in(stranger, PASSWORD).status_code == 200
    asked = ask(olive, " Olive.NEW@example.com ")
    assert asked.status_code == 200
    changing = asked.json()["changing"]
    assert changing["new_email"] == NEW_EMAIL and changing["tries_left"] == 5
    code = post.code(NEW_EMAIL)
    text = post.sent[-1].get_content()
    assert f"Request {changing['reference']}, made at" in text and "http" not in text
    assert EMAIL not in text and "Olive" not in text  # it may be a stranger's mailbox

    # Nothing has changed yet.
    assert user(Session).email == EMAIL and olive.get("/auth/email").json()["confirmed"] is True

    done = finish(olive, code).json()
    assert (done["email"], done["confirmed"], done["changing"]) == (NEW_EMAIL, True, None)
    assert olive.get("/auth/me").json()["email"] == NEW_EMAIL
    assert stranger.get("/auth/me").status_code == 401  # signed out everywhere else
    assert sign_in(stranger, PASSWORD).status_code == 401
    assert sign_in(stranger, PASSWORD, NEW_EMAIL).status_code == 200

    # The old address hears of it, without the new one.
    idle()
    told = post.sent[-1]
    assert (told["Subject"], told["To"]) == (TOLD, EMAIL)
    text = told.get_content()
    assert re.search(r"was changed on \d{1,2} \w+ \d{4} at \d\d:\d\d UTC", text) and "right away" in text
    assert NEW_EMAIL not in told.as_string() and "http" not in text and "Olive" not in text and code not in text


# -----------------------------------------
# Taking over an account
# -----------------------------------------

@pytest.mark.parametrize("missing", ["password", "two-step", "both codes", "the new address"])
def test_each_part_is_needed(olive, post, Session, missing):  # noqa: F811
    """Someone at a computer that was left signed in, with everything but one thing."""
    _key, recovery = turn_on_two_step(olive)
    before = len(post.sent)
    if missing == "password":
        assert ask(olive, password="a wrong password", code=recovery[0]).status_code == 400
    elif missing == "two-step":
        assert ask(olive).json()["detail"] == two_step.CODE_NEEDED
    elif missing == "both codes":
        assert ask(olive, code="000000").status_code == 400
    else:
        assert ask(olive, code=recovery[0]).status_code == 200
        assert finish(olive, wrong(post.code(NEW_EMAIL))).status_code == 400
    idle()
    if missing != "the new address":
        assert len(post.sent) == before and olive.get("/auth/email").json()["changing"] is None
        assert finish(olive, "12345678").status_code == 400
    assert user(Session).email == EMAIL


def test_with_everything_two_step_is_still_on_afterwards(olive, stranger, post):  # noqa: F811
    _key, recovery = turn_on_two_step(olive)
    assert ask(olive, code=recovery[0]).status_code == 200
    assert finish(olive, post.code(NEW_EMAIL)).status_code == 200
    assert sign_in(stranger, PASSWORD, NEW_EMAIL).json() == {"two_step_required": True}


def test_guessing_the_password_here_counts_with_changing_it(olive):  # noqa: F811
    assert [ask(olive, password=f"wrong guess {n}").status_code for n in range(3)] == [400] * 3
    body = {"current_password": "wrong again", "new_password": NEW}
    assert [olive.post("/auth/change-password", json=body).status_code for _ in range(3)] == [400, 400, 429]
    assert ask(olive).status_code == 429


def test_nobody_signed_out_or_with_a_temporary_password_can(olive, stranger, Session):  # noqa: F811
    for answer in (ask(stranger), finish(stranger, "12345678"), stranger.delete("/auth/email/change")):
        assert answer.status_code == 401
    change(Session, models.User, must_change_password=True)
    assert ask(olive).status_code == 403


def test_a_code_is_only_for_its_own_purpose_and_address(olive, post, Session):  # noqa: F811
    change(Session, models.User, email_confirmed_at=None)
    olive.post("/auth/email/send-code")
    confirming = post.code(EMAIL)
    ask(olive)
    changing = post.code(NEW_EMAIL)
    assert finish(olive, confirming).status_code == 400
    assert olive.post("/auth/email/confirm", json={"code": changing}).status_code == 400
    change(Session, models.EmailCode, new_address="somebody.else@example.com")  # someone altered the database
    assert finish(olive, changing).status_code == 400
    assert user(Session).email == EMAIL


def test_five_tries_and_a_new_request_replaces_the_one_before(olive, post):  # noqa: F811
    ask(olive)
    first = post.code(NEW_EMAIL)
    ask(olive, "another@example.com")
    second = post.code("another@example.com")
    assert finish(olive, first).status_code == 400
    for _ in range(4):
        finish(olive, wrong(second))
    assert finish(olive, second).status_code == 400
    assert olive.get("/auth/me").json()["email"] == EMAIL


def test_a_password_change_in_the_meantime_stops_it(olive, stranger, post):  # noqa: F811
    """The thief asked to change it; the real person changes the password."""
    sign_in(stranger, PASSWORD)
    ask(stranger)
    code = post.code(NEW_EMAIL)
    assert olive.post("/auth/change-password", json={"current_password": PASSWORD, "new_password": NEW}).status_code == 200
    assert finish(olive, code).status_code == 400 and olive.get("/auth/me").json()["email"] == EMAIL


def test_afterwards_no_older_code_or_halfway_sign_in_works(olive, stranger, post, Session):  # noqa: F811
    _key, recovery = turn_on_two_step(olive)
    typed(stranger, code_for(stranger, post))  # a reset, one step from the end
    with browser() as halfway:
        assert sign_in(halfway, PASSWORD).json() == {"two_step_required": True}
        ask(olive, code=recovery[0])
        assert finish(olive, post.code(NEW_EMAIL)).status_code == 200
        assert halfway.post("/auth/login/two-step", json={"code": recovery[1]}).status_code == 401
    assert choose(stranger).status_code == 400
    with Session() as db:
        assert db.scalar(select(models.EmailCode)) is None


# -----------------------------------------
# An address that already has an account
# -----------------------------------------

def test_a_taken_address_gets_the_same_answer_and_only_its_mailbox_is_told(olive, post, Session):  # noqa: F811
    with browser() as other:
        assert other.post("/auth/signup", json={**OLIVE, "email": "bea@example.com"}).status_code == 201
    idle()
    taken, free = ask(olive, "bea@example.com"), None
    idle()
    assert "already has an account of its own" in post.sent[-1].get_content() and post.sent[-1]["To"] == "bea@example.com"
    assert EMAIL not in post.sent[-1].as_string() and not re.search(r"\d{8}", post.sent[-1].get_content())
    wrong_taken = finish(olive, "12345678")
    free = ask(olive)
    idle()
    wrong_free = finish(olive, wrong(post.code(NEW_EMAIL)))

    def shape(answer):
        body = answer.json()
        return answer.status_code, {**body, "changing": sorted(body["changing"])}

    assert shape(taken) == shape(free)
    assert (wrong_taken.status_code, wrong_taken.json()) == (wrong_free.status_code, wrong_free.json())
    assert user(Session).email == EMAIL


def test_an_address_that_was_taken_in_the_meantime(olive, post, Session):  # noqa: F811
    ask(olive)
    code = post.code(NEW_EMAIL)
    with browser() as other:
        assert other.post("/auth/signup", json={**OLIVE, "email": NEW_EMAIL}).status_code == 201
    answer = finish(olive, code)
    assert answer.status_code == 409 and "account of its own" in answer.json()["detail"]
    assert user(Session).email == EMAIL and olive.get("/auth/me").status_code == 200


def test_two_people_finishing_with_the_same_address_at_the_same_moment(olive, post, Session, monkeypatch):  # noqa: F811
    """It looked free, and wasn't any more when it was saved. The database lets one through."""
    from app import email_address_api

    ask(olive)
    code = post.code(NEW_EMAIL)
    with browser() as other:
        assert other.post("/auth/signup", json={**OLIVE, "email": NEW_EMAIL}).status_code == 201
    monkeypatch.setattr(email_address_api, "_has_account", lambda *_: False)
    answer = finish(olive, code)
    assert answer.status_code == 409 and "account of its own" in answer.json()["detail"]
    assert user(Session).email == EMAIL and olive.get("/auth/me").status_code == 200


# -----------------------------------------
# Refused, limited, stopped
# -----------------------------------------

@pytest.mark.parametrize("bad", ["not an address", "x,victim@example.com", "a@b", EMAIL, "Olive@Example.com"])
def test_addresses_that_cant_be_used(olive, post, bad):  # noqa: F811
    before = len(post.sent)
    assert ask(olive, bad).status_code == 422
    idle()
    assert len(post.sent) == before


def test_its_emails_count_towards_the_same_limit(olive, post):  # noqa: F811
    email_codes.reset()
    assert [ask(olive, f"person{n}@example.com").status_code for n in range(5)] == [200] * 4 + [429]


def test_it_can_be_stopped(olive, post):  # noqa: F811
    ask(olive)
    code = post.code(NEW_EMAIL)
    assert olive.delete("/auth/email/change").json()["changing"] is None
    assert finish(olive, code).status_code == 400
    assert olive.get("/auth/email").json()["confirmed"] is True


def test_with_email_off_it_says_who_can_help(olive, monkeypatch):  # noqa: F811
    monkeypatch.setenv("EMAIL_MODE", "off")
    answer = ask(olive)
    assert answer.status_code == 409 and "Whoever runs it" in answer.json()["detail"]


def test_an_old_address_that_wasnt_confirmed_is_told_too(olive, post, Session):  # noqa: F811
    change(Session, models.User, email_confirmed_at=None)
    ask(olive)
    finish(olive, post.code(NEW_EMAIL))
    idle()
    assert (post.sent[-1]["Subject"], post.sent[-1]["To"]) == (TOLD, EMAIL)


def test_a_change_with_a_caught_code_has_to_be_confirmed_again_once_email_is_real(at_home, monkeypatch):  # noqa: F811
    from tests.test_email_codes import caught_code

    with browser() as client:
        client.post("/auth/setup", json=OLIVE)
        ask(client)
        assert finish(client, caught_code()).json()["confirmed"] is True
        smtp(monkeypatch)
        assert client.get("/auth/email").json()["confirmed"] is False


def test_the_owner_sees_it_in_the_audit_log(olive, post):  # noqa: F811
    ask(olive)
    finish(olive, post.code(NEW_EMAIL))
    done = [entry for entry in olive.get("/audit").json()["items"] if entry["action"] == "auth.email_changed"]
    assert len(done) == 1 and EMAIL in done[0]["summary"] and NEW_EMAIL in done[0]["summary"]


# -----------------------------------------
# The command line
# -----------------------------------------

@pytest.fixture
def command(Session, monkeypatch):  # noqa: F811
    monkeypatch.setattr(manage, "SessionLocal", Session)
    return lambda *words: manage.main(["set-email", *words])


def test_set_email_puts_an_address_back_and_ends_every_session(olive, stranger, post, command, Session, capsys):  # noqa: F811
    _key, recovery = turn_on_two_step(olive)
    typed(stranger, code_for(stranger, post))
    ask(olive, "thief@example.com", code=recovery[0])
    code = post.code("thief@example.com")
    sent = len(post.sent)
    assert command(EMAIL.upper(), " Olive.New@example.com") == 0
    said = capsys.readouterr().out
    assert "signed out everywhere" in said and f"reset-password {NEW_EMAIL}" in said

    now = user(Session)
    assert (now.email, now.email_confirmed_at) == (NEW_EMAIL, None)
    assert olive.get("/auth/me").status_code == 401 and choose(stranger).status_code == 400
    assert sign_in(olive, PASSWORD, NEW_EMAIL).json() == {"two_step_required": True}  # two-step stays on
    assert olive.post("/auth/login/two-step", json={"code": recovery[1]}).status_code == 200
    assert finish(olive, code).status_code == 400
    idle()
    assert len(post.sent) == sent  # it isn't the site, and sends nothing
    assert "user.email_changed" in [entry["action"] for entry in olive.get("/audit").json()["items"]]


def test_set_email_refuses_what_cant_work(olive, command, Session, capsys):  # noqa: F811
    with browser() as other:
        other.post("/auth/signup", json={**OLIVE, "email": "bea@example.com"})
    for words, why in ((("nobody@example.com", NEW_EMAIL), "No account"), ((EMAIL, "bea@example.com"), "Another account"),
                       ((EMAIL, EMAIL), "already uses"), ((EMAIL, "x,y@example.com"), "isn't an email address")):
        assert command(*words) == 1
        assert why in capsys.readouterr().out
    assert user(Session).email == EMAIL and olive.get("/auth/me").status_code == 200
