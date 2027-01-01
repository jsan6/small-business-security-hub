"""Family helper: nothing without a yes from both sides, nothing but the score and to-dos, and every look on record."""

import json
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app import deletion, email_sender, helpers, models
from app.main import app
from tests.conftest import CSRF_HEADERS
from tests.test_network import PASSWORD, Place, places  # noqa: F401

WRONG_CODE = "That code doesn't work. Codes work once, for 2 days. Ask for a new one."


@pytest.fixture(autouse=True)
def no_tries_left_over():
    for limiter in (helpers.code_limiter, deletion.confirm_limiter):
        limiter.reset()
    yield
    for limiter in (helpers.code_limiter, deletion.confirm_limiter):
        limiter.reset()


def proven(place):
    """Everyone here typed in a code that was sent to their address."""
    with place.db() as db:
        for person in db.scalars(select(models.User)):
            person.email_confirmed_at, person.email_confirmed_locally = models.utc_now(), False
        db.commit()
    return place


def as_home(place, name="Rivera household"):
    proven(place)
    assert place.owner.patch("/workspace", json={"profile": "personal", "name": name}).status_code == 200
    return place


@pytest.fixture
def two(places):  # noqa: F811
    """(the home that gets help, the helper's own home)"""
    home = as_home(places("a"))
    with home.db() as db:
        db.add(models.ControlAssessment(control_key="PA-01", title="Made up", status="in_place", evidence_status="not_provided", notes="PRIVATE note"))
        db.add(models.RemediationAction(title="Turn on two-step sign-in", description="PRIVATE description", owner="PRIVATE owner", due_date=date(2027, 2, 1), priority="high", status="open"))
        db.add(models.RemediationAction(title="Already done", status="done", priority="low"))
        db.add(models.Asset(name="PRIVATE laptop", asset_type="Laptop", criticality="high", status="active"))
        db.add(models.Risk(title="PRIVATE risk", description="PRIVATE risk words", likelihood="high", impact="high", status="open"))
        db.commit()
    return home, as_home(places("b"), "Helper house")


def invite(home, **more):
    return home.owner.post("/helpers", json={"password": PASSWORD, **more})


def offer(helper, code):
    return helper.post("/helping", json={"code": code})


def helping(home, helper, confirm=True) -> int:
    answer = offer(helper, invite(home).json()["code"])
    assert answer.status_code == 201, answer.text
    if confirm:
        assert home.owner.post(f"/helpers/{answer.json()['id']}/confirm").status_code == 204
    return answer.json()["id"]


def log(home):
    return [(item["action"], item["summary"]) for item in home.owner.get("/audit").json()["items"] if "helper" in item["action"]]


def bell(client):
    return [item for item in client.get("/reminders").json()["items"] if item["kind"] == "helper_waiting"]


@pytest.mark.parametrize("locally", [None, True])
def test_a_made_up_address_cant_offer_to_help(two, monkeypatch, locally):
    """The attack: sign up with the address of someone the home trusts, and use a code you saw."""
    home, other = two
    with other.db() as db:
        for person in db.scalars(select(models.User)):
            person.email_confirmed_at = models.utc_now() if locally else None
            person.email_confirmed_locally = bool(locally)
        db.commit()
    code = invite(home).json()["code"]
    monkeypatch.setattr(email_sender, "delivery", lambda: "sent")
    refused = offer(other.owner, code)
    assert refused.status_code == 409 and refused.json()["detail"] == "Confirm your email address first, on the Account page."
    monkeypatch.setattr(email_sender, "delivery", lambda: "unavailable")
    assert "can't send email yet" in offer(other.owner, code).json()["detail"]
    assert home.owner.get("/helpers").json()["helpers"][0]["state"] == "invited"  # the code still works for the right person
    proven(other)
    assert offer(other.owner, code).status_code == 201


def test_a_code_then_a_yes_then_a_look(two):
    home, other = two
    code = invite(home).json()["code"]
    assert len(code) == 14 and home.owner.get("/helpers").json()["helpers"][0]["state"] == "invited"
    assert offer(other.owner, f" {code.lower()} ").json()["state"] == "waiting"
    (link,) = home.owner.get("/helpers").json()["helpers"]
    url = f"/helping/{link['id']}"
    # Typed, but no yes yet: nothing, not even whose home it is.
    assert link["state"] == "waiting" and "@" in link["email"]
    assert other.owner.get(url).status_code == 403
    assert other.owner.get("/helping").json()["homes"] == [{"id": link["id"], "state": "waiting", "name": None}]
    assert [item["page"] for item in bell(home.owner)] == ["Family helper"]  # its own section, not Backups
    assert "Is it them?" in bell(home.owner)[0]["title"]
    assert home.owner.post(f"/helpers/{link['id']}/confirm").status_code == 204
    assert bell(home.owner) == []
    seen = other.owner.get(url).json()
    assert seen["name"] == "Rivera household" and seen["score"] == home.owner.get("/overview").json()["score"]["score"]
    assert seen["tasks"] == [{"title": "Turn on two-step sign-in", "due_date": "2027-02-01", "priority": "high"}]


def test_a_look_has_exactly_these_things_in_it(two):
    home, other = two
    url = f"/helping/{helping(home, other.owner)}"
    answer = other.owner.get(url)
    assert set(answer.json()) == {"name", "score", "parts", "tasks", "more_tasks"}
    assert all(set(part) == {"part", "points", "most"} for part in answer.json()["parts"])
    assert all(set(task) == {"title", "due_date", "priority"} for task in answer.json()["tasks"])
    assert "PRIVATE" not in answer.text and "@" not in answer.text


def test_bad_days_accounts_and_secrets_stay_out(two):
    home, other = two
    number = helping(home, other.owner)
    before = other.owner.get(f"/helping/{number}").json()
    assert home.owner.put("/bad-day", json={"happened": ["email"], "accounts": ["google"], "can_sign_in": "no", "in_us": True, "marks": {}, "finished": False, "tell_owner": None}).status_code == 200
    assert home.owner.post("/online-accounts", json={"kind": "bank", "name": "Secret bank"}).status_code == 201
    assert other.owner.get(f"/helping/{number}").json() == before


def test_helping_gives_nothing_else_of_that_home(two):
    home, other = two
    helping(home, other.owner)
    for path in ("/assets", "/risks", "/remediation", "/online-accounts", "/audit", "/users", "/mobile-devices", "/helpers"):
        answer = other.owner.get(path)
        assert answer.status_code == 200 and "PRIVATE" not in answer.text and "Turn on two-step" not in answer.text, path
    with home.db() as db:
        task = db.scalar(select(models.RemediationAction.id))
    assert other.owner.delete(f"/remediation/{task}").status_code == 404
    for method in ("PUT", "PATCH", "POST"):
        assert other.owner.request(method, "/helping/1", json={}).status_code == 405


def test_every_look_is_in_that_homes_log_without_the_helpers_address(two):
    home, other = two
    number = helping(home, other.owner)
    for _ in range(3):
        other.owner.get(f"/helping/{number}")
    email = other.owner.get("/auth/me").json()["email"]
    assert log(home)[:3] == [("user.helper_looked", f"{email} looked at the score and to-dos")] * 3
    assert home.owner.get("/helpers").json()["helpers"][0]["looked_at"]
    with home.db() as db:
        rows = list(db.scalars(select(models.AuditEvent).where(models.AuditEvent.actor_email == email)))
        assert len(rows) == 4 and all(row.ip_address is None and row.user_agent is None for row in rows)
    assert not any("looked" in summary for _action, summary in log(other))  # it's the home's log, not the helper's


@pytest.mark.parametrize("who", ["home", "helper"])
def test_either_side_ends_it_and_it_stops_at_once(two, who):
    home, other = two
    number = helping(home, other.owner)
    answer = home.owner.delete(f"/helpers/{number}") if who == "home" else other.owner.delete(f"/helping/{number}")
    assert answer.status_code == 204
    assert other.owner.get(f"/helping/{number}").status_code == 404
    assert other.owner.get("/helping").json()["homes"] == [] and home.owner.get("/helpers").json()["helpers"] == []
    assert log(home)[0][0] == "user.helper_ended"


def test_only_the_one_who_was_confirmed(two, places):  # noqa: F811
    home, other = two
    number = helping(home, other.owner)
    stranger = places("c").owner
    for client in (stranger, other.member(), home.owner):
        assert client.get(f"/helping/{number}").status_code == 404 and client.delete(f"/helping/{number}").status_code == 404
    assert stranger.delete(f"/helpers/{number}").status_code == 404 and stranger.post(f"/helpers/{number}/confirm").status_code == 404
    assert other.owner.post(f"/helpers/{number}/confirm").status_code == 404
    nobody = TestClient(app, headers=CSRF_HEADERS)
    assert [nobody.get(path).status_code for path in ("/helpers", "/helping", f"/helping/{number}")] == [401] * 3


def test_the_helper_cant_say_yes_for_them(two):
    home, other = two
    number = helping(home, other.owner, confirm=False)
    assert other.owner.post(f"/helpers/{number}/confirm").status_code == 404
    assert other.owner.get(f"/helping/{number}").status_code == 403


def test_only_an_owner_chooses_with_their_password(two):
    home, other = two
    member = home.member()
    assert member.post("/helpers", json={"password": PASSWORD}).status_code == 403 and member.get("/helpers").status_code == 403
    assert invite(home, password="not the right one").status_code == 400
    number = helping(home, other.owner, confirm=False)
    assert member.post(f"/helpers/{number}/confirm").status_code == 403 and member.delete(f"/helpers/{number}").status_code == 403
    assert bell(member) == []


def test_a_code_works_once_for_two_days_and_says_nothing(two, places):  # noqa: F811
    home, other = two
    code = invite(home).json()["code"]
    assert offer(other.owner, code).status_code == 201
    third = proven(places("c")).owner
    assert offer(third, code).status_code == 400
    late = invite(home).json()
    with home.db() as db:
        db.get(models.HelperLink, late["id"]).code_expires_at = models.utc_now() - timedelta(seconds=1)
        db.commit()
    assert [offer(third, one).json()["detail"] for one in (late["code"], "AAAA-AAAA-AAAA", "")] == [WRONG_CODE] * 3
    assert len(home.owner.get("/helpers").json()["helpers"]) == 1  # the old code is gone


def test_guessing_is_slowed_down(two):
    _home, other = two
    assert [offer(other.owner, f"AAAA-AAAA-{n:04}").status_code for n in range(11)] == [400] * 10 + [429]


def test_not_your_own_home_and_not_twice(two):
    home, other = two
    assert offer(home.owner, invite(home).json()["code"]).status_code == 409
    helping(home, other.owner)
    assert offer(other.owner, invite(home).json()["code"]).status_code == 409
    for _ in range(2):
        invite(home)
    assert invite(home).status_code == 409  # five, with the open codes


def test_only_for_homes_on_a_shared_server(two, monkeypatch):
    home, other = two
    number = helping(home, other.owner)
    home.owner.patch("/workspace", json={"profile": "business", "name": "Now a shop"})
    assert other.owner.get(f"/helping/{number}").status_code == 403
    assert invite(home).status_code == 409 and home.owner.get("/helpers").json()["available"] is False
    assert home.owner.delete(f"/helpers/{number}").status_code == 204  # ending always works
    as_home(home)
    number = helping(home, other.owner)
    monkeypatch.delenv("SECURITY_HUB_HOSTED")
    assert invite(home).status_code == 409 and other.owner.get(f"/helping/{number}").status_code == 403


def test_it_goes_when_the_helpers_account_goes(two):
    home, other = two
    member = other.member()
    proven(other)
    helping(home, member)
    assert other.owner.delete(f"/users/{member.get('/auth/me').json()['id']}").status_code in (200, 204)
    assert home.owner.get("/helpers").json()["helpers"] == []


def test_the_code_isnt_kept_or_logged(two):
    home, _other = two
    code = invite(home).json()["code"]
    with home.db() as db:
        kept = json.dumps([dict(row) for row in db.execute(text("SELECT * FROM helper_links")).mappings()], default=str)
    everything = kept + home.owner.get("/audit").text + home.owner.post("/workspace/export", json={"password": PASSWORD}).text
    assert code not in everything and code.replace("-", "") not in everything and helpers._hash(code) not in everything.replace(kept, "")


@pytest.mark.parametrize("whose", ["home", "helper"])
def test_it_goes_when_either_workspace_is_deleted(two, whose):
    home, other = two
    helping(home, other.owner)
    place = home if whose == "home" else other
    name = place.owner.get("/workspace/deletion").json()["confirm_name"]
    assert place.owner.post("/workspace/delete", json={"confirm_name": name, "password": PASSWORD}).status_code in (200, 204)
    if whose == "home":
        assert other.owner.get("/helping").json()["homes"] == []
    else:
        assert home.owner.get("/helpers").json()["helpers"] == []


def test_two_people_with_one_code_at_the_same_moment(two, places, monkeypatch):  # noqa: F811
    from contextlib import contextmanager

    home, other = two
    code = invite(home).json()
    first, real = places("c").owner.get("/auth/me").json()["id"], helpers._their_home

    @contextmanager
    def someone_was_faster(db, workspace_id):
        with home.db() as theirs:
            theirs.execute(text("UPDATE helper_links SET helper_user_id = :who"), {"who": first})
            theirs.commit()
        with real(db, workspace_id) as session:
            yield session

    monkeypatch.setattr(helpers, "_their_home", someone_was_faster)
    assert offer(other.owner, code["code"]).status_code == 400
    with home.db() as db:
        assert db.scalar(select(models.HelperLink.helper_user_id)) == first


def test_a_used_codes_hash_is_forgotten(two):
    home, other = two
    helping(home, other.owner, confirm=False)
    with home.db() as db:
        assert db.scalar(select(models.HelperLink)).code_hash is None
