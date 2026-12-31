"""Many wrong passwords or codes at the same moment get no more tries than one by one.

Every request is sent from its own thread, and each check is slowed down a
little, so they truly overlap. What counts is how many were *checked*: a
refused one tells the sender nothing about the password.
"""

import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import pytest

from app import auth, deletion, email_codes, security, two_step, two_step_api
from app.security import LoginLimiter
from tests.test_two_step import OWNER, PASSWORD, add_member, client, clock, password_step, server, turn_on  # noqa: F401

AT_ONCE = 40
WRONG = "a wrong but long enough passphrase"
NEW = "another long and unusual passphrase"


@pytest.fixture(autouse=True)
def fresh_limits(server, monkeypatch):  # noqa: F811
    # So changing the email address is offered. Every password below is wrong, so nothing is sent.
    for name, value in {"EMAIL_MODE": "smtp", "SECURITY_HUB_URL": "https://hub.example.com", "SMTP_HOST": "mail.example.com",
                        "SMTP_FROM": "Security Hub <hub@example.com>"}.items():
        monkeypatch.setenv(name, value)
    limits = (auth.current_password_limiter, deletion.confirm_limiter)
    for limiter in limits:
        limiter.reset()
    email_codes.reset()
    yield
    for limiter in limits:
        limiter.reset()
    email_codes.reset()


@pytest.fixture
def checked(monkeypatch):
    """How many passwords and codes were really compared, by what was typed."""
    counts, lock = Counter(), threading.Lock()

    def counting(real, typed, what):
        def check(*args, **kwargs):
            with lock:
                counts[what, args[typed]] += 1
            time.sleep(0.03)
            return real(*args, **kwargs)
        return check

    slow = counting(security.verify_password, 1, "password")
    for module in (auth, deletion, two_step_api):
        monkeypatch.setattr(module, "verify_password", slow)
    monkeypatch.setattr(two_step, "check_code", counting(two_step.check_code, 2, "code"))
    monkeypatch.setattr(two_step, "matching_step", counting(two_step.matching_step, 1, "app code"))
    return counts


def at_once(request, times=AT_ONCE):
    """The answers, counted by status. All threads start together."""
    start = threading.Barrier(times)

    def one(number):
        start.wait(10)
        return request(number)

    with ThreadPoolExecutor(times) as pool:
        return Counter(answer.status_code for answer in pool.map(one, range(times)))


def borrowed(signed_in):
    """Another browser window with the same cookies: one client for each thread."""
    copy = client()
    copy.cookies.update(signed_in.cookies)
    return copy


# -----------------------------------------
# Passwords
# -----------------------------------------

def test_40_wrong_passwords_at_once_get_5_tries(checked):
    answers = at_once(lambda n: client().post("/auth/login", json={"email": OWNER["email"], "password": WRONG}))
    assert checked["password", WRONG] == 5
    assert answers == {401: 5, 429: 35}
    assert client().post("/auth/login", json={"email": OWNER["email"], "password": PASSWORD}).status_code == 429


def test_40_different_emails_at_once_from_one_address_get_20_tries(checked):
    answers = at_once(lambda n: client().post("/auth/login", json={"email": f"made-up{n}@example.com", "password": WRONG}))
    assert checked["password", WRONG] == 20
    assert answers == {401: 20, 429: 20}


ASKING_AGAIN = {
    "changing the password": ("POST", "/auth/change-password", {"current_password": WRONG, "new_password": NEW}),
    "changing the email address": ("POST", "/auth/email/change", {"current_password": WRONG, "new_email": "new@example.com"}),
    "turning on two-step": ("POST", "/auth/two-step/start", {"password": WRONG}),
    "deleting the workspace": ("POST", "/workspace/delete", {"confirm_name": "", "password": WRONG}),
}


@pytest.mark.parametrize("method, path, body", ASKING_AGAIN.values(), ids=ASKING_AGAIN)
def test_40_wrong_passwords_at_once_where_its_asked_again(server, checked, method, path, body):  # noqa: F811
    if "confirm_name" in body:
        body = {**body, "confirm_name": server["owner"].get("/workspace/deletion").json()["confirm_name"]}
    answers = at_once(lambda n: borrowed(server["owner"]).request(method, path, json=body))
    assert checked["password", WRONG] == 5
    assert answers == {400: 5, 429: 35}


def test_40_wrong_passwords_at_once_when_leaving(server, checked):  # noqa: F811
    member = add_member(server)
    answers = at_once(lambda n: borrowed(member).post("/account/leave", json={"password": WRONG}))
    assert checked["password", WRONG] == 5
    assert answers == {400: 5, 429: 35}


@pytest.mark.parametrize("path", ["/auth/two-step/disable", "/auth/two-step/recovery-codes"])
def test_40_wrong_passwords_at_once_with_two_step_on(server, checked, path):  # noqa: F811
    turn_on(server, server["owner"])
    answers = at_once(lambda n: borrowed(server["owner"]).post(path, json={"password": WRONG, "code": "000000"}))
    assert checked["password", WRONG] == 5 and checked["code", "000000"] == 0
    assert answers == {400: 5, 429: 35}


# -----------------------------------------
# Two-step and recovery codes
# -----------------------------------------

@pytest.mark.parametrize("wrong", ["000000", "ABCD-EFGH-JKMN"], ids=["a two-step code", "a recovery code"])
def test_40_wrong_codes_at_once_get_5_tries(server, checked, wrong):  # noqa: F811
    turn_on(server, server["owner"])
    halfway, _ = password_step()
    checked.clear()
    answers = at_once(lambda n: borrowed(halfway).post("/auth/login/two-step", json={"code": wrong}))
    assert checked["code", wrong] == 5
    assert answers == {400: 4, 401: 36}
    with server["Session"]() as db, two_step.tenancy.unscoped(db):
        outcomes = Counter(event.outcome for event in db.query(two_step.models.LoginEvent))
    assert (outcomes["wrong_code"], outcomes["code_locked"]) == (4, 1)


@pytest.mark.parametrize("wrong", ["000000", "ABCD-EFGH-JKMN"], ids=["a two-step code", "a recovery code"])
def test_40_wrong_codes_at_once_where_its_asked_again_get_10_an_hour(server, checked, wrong):  # noqa: F811
    turn_on(server, server["owner"])
    checked.clear()
    answers = at_once(lambda n: borrowed(server["owner"]).post(
        "/auth/two-step/recovery-codes", json={"password": PASSWORD, "code": wrong}))
    assert checked["code", wrong] == 10
    assert answers == {400: 10, 429: 30}


def test_40_wrong_codes_at_once_while_turning_it_on(server, checked):  # noqa: F811
    assert server["owner"].post("/auth/two-step/start", json={"password": PASSWORD}).status_code == 200
    answers = at_once(lambda n: borrowed(server["owner"]).post("/auth/two-step/enable", json={"code": "000000"}))
    assert checked["app code", "000000"] == 10
    assert answers == {400: 10, 429: 30}


# -----------------------------------------
# Nobody is kept out who wasn't before
# -----------------------------------------

def test_right_passwords_at_the_same_moment_all_work(server, checked):  # noqa: F811
    """Even with one try left: the others wait for it, instead of being refused."""
    for _ in range(4):
        client().post("/auth/login", json={"email": OWNER["email"], "password": WRONG})
    answers = at_once(lambda n: client().post("/auth/login", json={"email": OWNER["email"], "password": PASSWORD}), 8)
    assert answers == {200: 8}


def test_right_passwords_never_count(server):  # noqa: F811
    for _ in range(25):  # more than the 5 for an email and the 20 for an address
        assert server["owner"].post("/auth/two-step/start", json={"password": PASSWORD}).status_code == 200


def test_a_right_code_works_on_the_fifth_and_last_try(server, clock):  # noqa: F811
    secret, _ = turn_on(server, server["owner"])
    clock.tick()
    halfway, _ = password_step()
    for left in (4, 3, 2, 1):
        assert f" {left} " in halfway.post("/auth/login/two-step", json={"code": "000000"}).json()["detail"]
    assert halfway.post("/auth/login/two-step", json={"code": clock.code(secret)}).status_code == 200
    assert halfway.get("/auth/me").status_code == 200


def test_the_next_one_gets_in_as_soon_as_a_check_ends():
    limiter, waited = LoginLimiter(max_per_email=1), []

    def another():
        with limiter.trying("olive@example.com") as attempt:
            waited.append(attempt.wait)

    thread = threading.Thread(target=another, daemon=True)
    with limiter.trying("olive@example.com"):
        thread.start()
        thread.join(0.2)
        assert thread.is_alive() and not waited  # waiting, not refused
    thread.join(10)  # far less than LONGEST_CHECK
    assert waited == [0]


def test_a_fault_while_checking_counts_against_nobody():
    limiter = LoginLimiter()
    for _ in range(30):
        with pytest.raises(OSError):
            with limiter.trying("olive@example.com", "192.0.2.1") as attempt:
                assert attempt.wait == 0
                raise OSError("the database went away")
    assert limiter.email_retry_after("olive@example.com") == 0
    assert not limiter._checking and not limiter._failures


def test_waiting_for_a_check_that_never_ends_is_refused_in_the_end(monkeypatch):
    monkeypatch.setattr(LoginLimiter, "LONGEST_CHECK", 0.05)
    limiter = LoginLimiter(max_per_email=1)
    with limiter.trying("olive@example.com"):
        with limiter.trying("olive@example.com") as second:
            assert second.wait == 1
    with limiter.trying("olive@example.com") as third:
        assert third.wait == 0
