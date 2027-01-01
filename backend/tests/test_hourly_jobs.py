"""The jobs that run every hour while Security Hub is open (web.py): one that fails must not stop the others."""

import asyncio
import logging

import pytest

from app import backup, caught_emails, email_codes, email_summaries, login_events, score, signup_links, two_step, web

JOBS = {
    "backups": (backup, "ensure_recent_backup"),
    "score": (score, "record_now"),
    "sign-ins": (login_events, "clean_up"),
    "two-step": (two_step, "clean_up"),
    "sign-up links": (signup_links, "log_expired_now"),
    "caught emails": (caught_emails, "clean_up"),
    "email codes": (email_codes, "clean_up"),
    "summaries": (email_summaries, "send_due"),
}


@pytest.fixture
def hours(monkeypatch):
    """Run the jobs for some hours in no time, and say which ran."""
    ran = []

    def replace(name, broken):
        module, function = JOBS[name]

        def job():
            ran.append(name)
            if broken:
                raise RuntimeError(f"{name} is broken")
            return {"sent": 0, "failed": 0} if name == "summaries" else None
        monkeypatch.setattr(module, function, job)

    def run(count=1, broken=(), auto_backup=True):
        for name in JOBS:
            replace(name, name in broken)
        waits = []

        async def no_wait(seconds):
            waits.append(seconds)
            if len(waits) == count:
                raise asyncio.CancelledError

        monkeypatch.setattr(web.asyncio, "sleep", no_wait)
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(web._hourly_tasks(auto_backup))
        assert waits == [3600] * count
        return ran

    monkeypatch.setattr(web.logger, "disabled", False)
    return run


def test_every_job_runs_every_hour(hours):
    assert hours(count=3) == [*JOBS] * 3


@pytest.mark.parametrize("broken", JOBS)
def test_one_broken_job_stops_no_other_and_is_tried_again(hours, caplog, broken):
    with caplog.at_level(logging.INFO, "security_hub"):
        assert hours(count=2, broken=[broken]) == [*JOBS] * 2
    # Said in the server's window each time, with the reason.
    assert [str(record.exc_info[1]) for record in caplog.records if record.exc_info] == [f"{broken} is broken"] * 2


def test_all_of_them_broken_still_isnt_the_end(hours):
    assert hours(count=2, broken=[*JOBS]) == [*JOBS] * 2


def test_without_automatic_backups_only_the_backup_is_left_out(hours):
    assert hours(auto_backup=False) == [name for name in JOBS if name != "backups"]
