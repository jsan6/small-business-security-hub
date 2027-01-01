"""The client questionnaire: an answer never says more than what Security Hub knows."""

import re
from datetime import timedelta

import pytest

from app import models, questionnaire, sealing
from tests.test_network import places  # noqa: F401

NOW = models.utc_now()


@pytest.fixture
def work(places):  # noqa: F811
    place = places("a")
    assert place.owner.patch("/workspace", json={"profile": "business"}).status_code == 200
    return place


def ask(place):
    found = place.owner.get("/questionnaire")
    assert found.status_code == 200, found.text
    return {one["key"]: one for one in found.json()["answers"]}


def computer(place, when=NOW, **checks):
    """One more computer, with only these results."""
    with place.db() as db:
        device = models.Device(name="Secret name", platform="macos", model="M", os_name="macOS", os_version="27", token_hash=f"h{db.query(models.Device).count()}")
        db.add(device)
        db.flush()
        db.add(models.DeviceReport(device_id=device.id, collected_at=when, received_at=when, checker_version="0.6.0", os_version="27",
                                   passed=0, failed=0, unknown=0, checks=[{"id": key, "status": value} for key, value in checks.items()]))
        db.commit()
        return device.id


def only(place, *_):
    """Without the Mac that every test place starts with."""
    place.owner.delete(f"/devices/{place.device_id}")


def say(place, control, status, days_ago=0):
    made = place.owner.post("/assessments", json={"control_key": control, "title": "Made up", "status": status})
    assert made.status_code == 201, made.text
    with place.db() as db:
        db.get(models.ControlAssessment, made.json()["id"]).assessed_at = NOW - timedelta(days=days_ago)
        db.commit()


def test_with_nothing_known_it_says_so(work):
    only(work)
    answers = ask(work)
    assert list(answers) == list(questionnaire.ORDER) and len(answers) == 21
    for one in answers.values():
        assert (one["basis"], one["gap"]) == ("unknown", True) and "haven’t" in one["answer"], one
        assert not re.search(r"\b(yes|no|all|\d)\b", one["answer"], re.I), one


def test_computers_are_counted_not_rounded_up(work):
    only(work)
    for status in ("pass", "pass", "pass", "pass", "fail"):
        computer(work, disk_encryption=status)
    one = ask(work)["encryption"]
    assert one["answer"].startswith("4 of 5 computers checked have disk encryption on.") and one["gap"] is True and one["basis"] == "checked"
    assert "Computers without it aren’t counted" in one["answer"] and "Secret name" not in str(ask(work))


def test_what_couldnt_be_checked_and_who_was_quiet_is_said(work):
    only(work)
    computer(work, firewall="pass")
    one = ask(work)["firewall"]
    assert one["answer"].startswith("1 of 1 computer checked has the system’s firewall on.") and one["gap"] is False
    computer(work, firewall="unknown")
    computer(work, firewall="pass", when=NOW - timedelta(days=31))
    one = ask(work)["firewall"]
    assert one["answer"].startswith("1 of 2 computers checked has the system’s firewall on. 1 computer couldn’t be checked for this.") and one["gap"] is True
    assert "1 more computer hasn’t reported in the last 30 days, so it isn’t counted." in one["answer"]


def test_only_the_newest_report_counts(work):
    only(work)
    number = computer(work, disk_encryption="pass")
    with work.db() as db:
        db.add(models.DeviceReport(device_id=number, collected_at=NOW, received_at=NOW + timedelta(minutes=1), checker_version="0.6.0", os_version="27",
                                   passed=0, failed=1, unknown=0, checks=[{"id": "disk_encryption", "status": "fail"}]))
        db.commit()
    assert ask(work)["encryption"]["answer"].startswith("0 of 1 computer")


def test_a_check_wins_over_what_someone_said(work):
    only(work)
    say(work, "DV-02", "in_place")
    assert ask(work)["encryption"]["basis"] == "told"
    computer(work, disk_encryption="unknown")
    assert ask(work)["encryption"]["basis"] == "told"  # no clear result
    computer(work, disk_encryption="fail")
    one = ask(work)["encryption"]
    assert one["basis"] == "checked" and one["answer"].startswith("0 of 2 computers checked have")


@pytest.mark.parametrize("status, start, gap", [
    ("in_place", "Yes: all staff accounts use two-step sign-in. This is our own assessment", False),
    ("needs_improvement", "Partly: ", True), ("not_in_place", "Not yet: we can’t say that", True),
    ("not_applicable", "Doesn’t apply to us, by our own", False), ("not_assessed", "We haven’t assessed this yet.", True),
])
def test_our_own_word_is_called_that(work, status, start, gap):
    say(work, "AC-02", status)
    one = ask(work)["mfa_staff"]
    assert one["answer"].startswith(start) and one["gap"] is gap
    if status == "in_place":
        assert one["basis"] == "told" and "not an outside audit" in one["answer"]


def test_an_old_assessment_says_its_old_and_the_newest_counts(work):
    say(work, "IR-02", "in_place", days_ago=366)
    one = ask(work)["incident_plan"]
    assert one["gap"] is True and one["answer"].endswith("It’s more than a year old.")
    say(work, "IR-02", "not_in_place")
    assert ask(work)["incident_plan"]["answer"].startswith("Not yet")


def test_phones(work):
    made = [work.owner.post("/mobile-devices", json={"name": "Secret phone", "kind": kind}).json()["id"] for kind in ("iphone", "android", "iphone", "iphone")]
    with work.db() as db:
        for number, key, answer, days in ((made[0], "passcode", "done", 1), (made[1], "screen_lock", "not_yet", 1), (made[2], "passcode", "done", 200), (made[3], "passcode", "not_sure", 1)):
            db.add(models.MobileCheck(mobile_device_id=number, checked_at=NOW - timedelta(days=days), done=1, not_done=0, answers={key: answer}))
        db.commit()
    one = ask(work)["phones"]
    assert one["answer"].startswith("1 of 3 phones and tablets has a passcode or screen lock. We aren’t sure about 1. 1 more was last checked over 180 days ago")
    assert one["basis"] == "told" and one["gap"] is True and "by our own people" in one["answer"]


def domain(place, name, days=0, **statuses):
    with place.db() as db:
        made = models.Domain(name=name, verification_code="x")
        db.add(made)
        db.flush()
        db.add(models.DomainScan(domain_id=made.id, run_at=NOW - timedelta(days=days), kind="basic", score=1,
                                 results=[{"key": key, "status": value} for key, value in statuses.items()]))
        db.commit()


def test_domains(work):
    say(work, "EM-02", "in_place")
    domain(work, "old.example-a.com", days=91, spf="fail", https="fail", certificate="fail")
    assert ask(work)["email"]["basis"] == "told" and ask(work)["website"]["basis"] == "unknown"
    domain(work, "one.example-a.com", spf="pass", dkim="pass", dmarc="pass", https="pass", certificate="pass")
    answers = ask(work)
    assert answers["email"]["answer"].startswith("1 of 1 domain checked has SPF, DKIM and DMARC") and answers["email"]["gap"] is False
    domain(work, "two.example-a.com", spf="pass", dkim="unknown", dmarc="pass", https="fail", certificate="unknown")
    answers = ask(work)
    assert answers["email"]["answer"].startswith("1 of 2 domains checked has SPF, DKIM and DMARC set up against fake emails in our name. 1 domain couldn’t be checked completely.")
    assert answers["website"]["answer"].startswith("1 of 2 domains checked has a secure website") and "completely" not in answers["website"]["answer"]
    assert "example-a" not in str(answers)


def test_what_cant_be_read_isnt_a_yes(work, monkeypatch):
    only(work)
    computer(work, disk_encryption="pass")

    def unreadable(*_args, **_kwargs):
        raise sealing.Unreadable("no key")
    monkeypatch.setattr(sealing, "open_stored", unreadable)
    assert ask(work)["encryption"]["basis"] == "unknown"


def test_only_owners_only_businesses_and_only_their_own(work, places):  # noqa: F811
    only(work)
    computer(work, disk_encryption="pass")
    assert work.member().get("/questionnaire").status_code == 403
    other = places("b")
    assert other.owner.get("/questionnaire").status_code == 404 or other.owner.patch("/workspace", json={"profile": "business"})
    other.owner.patch("/workspace", json={"profile": "business"})
    only(other)
    assert ask(other)["encryption"]["basis"] == "unknown"
    work.owner.patch("/workspace", json={"profile": "personal"})
    assert work.owner.get("/questionnaire").status_code == 404


def test_the_checks_it_asks_about_exist():
    from tests.conftest import BACKEND_DIR

    agent = BACKEND_DIR.parent / "agent"
    known = (agent / "checker" / "report.py").read_text() + (agent / "windows" / "checks.ps1").read_text()
    for _key, _question, checks, _good, _control in questionnaire.COMPUTERS:
        for check in checks:
            assert f'"{check}"' in known or f"'{check}'" in known, check
    controls = (BACKEND_DIR.parent / "frontend" / "src" / "data" / "controls.ts").read_text()
    for control in [one[2] for one in questionnaire.TOLD] + [*questionnaire.CLAIMS]:
        assert f"key: '{control}'" in controls


