"""The limits on guessing (app/security.py LoginLimiter): who counts as one place, and what's remembered."""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import security
from app.main import app
from app.security import LoginLimiter, network_of
from tests.conftest import CSRF_HEADERS


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(security.time, "monotonic", lambda: now[0])
    return now


@pytest.mark.parametrize("one, other, same", [
    ("2001:db8:1:2::5", "2001:db8:1:2:ffff:1:2:3", True),
    ("2001:db8:1:2::5", "2001:db8:1:3::5", False),
    ("::ffff:192.0.2.7", "192.0.2.7", True),
    ("192.0.2.7", "192.0.2.8", False),
    ("fe80::1%en0", "fe80::2", True),
    ("unknown", "192.0.2.7", False),
])
def test_one_persons_ipv6_addresses_count_as_one_place(one, other, same):
    assert (network_of(one) == network_of(other)) is same
    assert network_of(network_of(one)) == network_of(one)

    limiter = LoginLimiter(max_per_email=100, max_per_client=3)
    for number in range(3):
        limiter.record_failure(f"{number}@example.com", one)
    assert (limiter.retry_after("new@example.com", other) > 0) is same


def test_moving_between_ipv6_addresses_no_longer_gives_more_sign_in_guesses(client):
    """20 per place in 15 minutes, each for another email. Every address used is a new one."""
    security.login_limiter.reset()
    statuses = []
    for number in range(21):
        with TestClient(app, headers=CSRF_HEADERS, client=(f"2001:db8:1:2::{number + 1:x}", 50000)) as stranger:
            statuses.append(stranger.post("/auth/login", json={
                "email": f"nobody{number}@example.com", "password": "a wrong password"}).status_code)
    security.login_limiter.reset()
    assert statuses == [401] * 20 + [429]


def test_what_has_run_out_is_forgotten(clock):
    limiter = LoginLimiter(window_seconds=15 * 60)
    for number in range(500):
        limiter.record_failure(f"madeup{number}@example.com", f"192.0.2.{number % 250}")
    assert len(limiter._failures) == 750
    clock[0] += 15 * 60 + 1
    limiter.record_failure("olive@example.com", "198.51.100.1")
    assert set(limiter._failures) == {"email:olive@example.com", "client:198.51.100.1"}


def test_what_still_counts_is_kept(clock):
    limiter = LoginLimiter(window_seconds=15 * 60)
    for _ in range(5):
        limiter.record_failure("olive@example.com", "192.0.2.1")
        clock[0] += 60
    for minute in range(9):  # other people keep failing, so it tidies up along the way
        clock[0] += 60
        limiter.record_failure(f"madeup{minute}@example.com", "192.0.2.2")
        assert limiter.email_retry_after("olive@example.com") > 0
    clock[0] += 90
    limiter.record_failure("another@example.com", "192.0.2.3")
    assert limiter.email_retry_after("olive@example.com") == 0
    assert len(limiter._failures["email:olive@example.com"]) == 4  # the first has run out, the rest still count


def test_a_long_limit_isnt_cut_short_by_tidying_up(clock):
    limiter = LoginLimiter(window_seconds=24 * 60 * 60, max_per_email=1)
    limiter.record_failure("olive@example.com", "192.0.2.1")
    for _hour in range(23):
        clock[0] += 60 * 60
        limiter.record_failure("another@example.com", "192.0.2.2")
    assert limiter.email_retry_after("olive@example.com") > 0


def test_asking_about_someone_doesnt_remember_them():
    limiter = LoginLimiter()
    for number in range(50):
        assert limiter.retry_after(f"{number}@example.com", f"192.0.2.{number}") == 0
        assert limiter.email_retry_after(f"{number}@example.com") == 0
    assert not limiter._failures


def test_every_limit_is_made_with_it():
    """So a new limit gets both of these without anyone having to think of it."""
    for file in Path(security.__file__).parent.glob("*.py"):
        for name, made in re.findall(r"^(\w*limiter)\s*=\s*(\w+)\(", file.read_text(), re.M):
            assert made == "LoginLimiter", f"{file.name}: {name}"
