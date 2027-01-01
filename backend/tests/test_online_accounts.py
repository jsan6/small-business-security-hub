"""The Accounts page: who sees what, what's kept, and that there's no place for a password."""

import json
import logging
import re
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app import models, online_accounts, sealing
from app.main import app
from tests.conftest import CSRF_HEADERS
from tests.test_network import PASSWORD, Place, places  # noqa: F401

BANK = {"kind": "bank", "name": "Made-up Savings", "sign_in": "kim@example.com", "importance": "high", "two_step": "text", "recovery": "yes"}


@pytest.fixture
def home(places) -> Place:  # noqa: F811
    return places("a")


def me(client):
    return client.get("/auth/me").json()["id"]


def add(client, **more):
    answer = client.post("/online-accounts", json={**BANK, **more})
    assert answer.status_code == 201, answer.text
    return answer.json()


def names(client):
    return [item["name"] for item in client.get("/online-accounts").json()["accounts"]]


def test_add_change_look_at_and_remove(home):
    made = add(home.owner)
    assert (made["name"], made["two_step"], made["codes_saved"], made["user_id"]) == ("Made-up Savings", "text", "unknown", None)
    url = f"/online-accounts/{made['id']}"
    changed = home.owner.patch(url, json={"two_step": "app", "sign_in": None}).json()
    assert (changed["two_step"], changed["sign_in"], changed["recovery"]) == ("app", None, "yes")
    with home.db() as db:
        db.get(models.OnlineAccount, made["id"]).reviewed_at -= timedelta(days=400)
        db.commit()
    before = home.owner.get("/online-accounts").json()["accounts"][0]["reviewed_at"]
    assert home.owner.patch(url, json={"reviewed": True}).json()["reviewed_at"] > before
    assert home.owner.delete(url).status_code == 204 and names(home.owner) == []
    assert home.owner.delete(url).status_code == 404


@pytest.mark.parametrize("more", [
    {"password": "hunter2hunter2"}, {"pin": "1234"}, {"recovery_codes": ["abc"]}, {"notes": "the password is"},
    {"codes_saved": "1234-5678"}, {"recovery": "my first pet"}, {"sign_in": "correct horse battery"}, {"sign_in": "Pa55word!"},
    {"name": ""}, {"name": "x" * 81}, {"name": "two\nlines"}, {"kind": "casino"}, {"number_lock": "1234"}, {"two_step": None},
])
def test_theres_no_place_for_a_secret(home, more):
    assert home.owner.post("/online-accounts", json={**BANK, **more}).status_code == 422
    number = add(home.owner)["id"]
    assert home.owner.patch(f"/online-accounts/{number}", json=more).status_code == 422
    assert names(home.owner) == ["Made-up Savings"]


def test_members_see_and_change_only_their_own(home):
    sam = home.member()
    sams, owners = me(sam), me(home.owner)
    mine = add(sam, name="Sam’s email", kind="email")
    assert mine["user_id"] == sams  # also without saying so
    others = add(home.owner, name="Owner bank", user_id=owners)
    nobodys = add(home.owner, name="Shared shop")
    given = add(home.owner, name="Sam’s bank", user_id=sams)
    assert names(sam) == ["Sam’s email", "Sam’s bank"]
    assert [person["id"] for person in sam.get("/online-accounts").json()["people"]] == [sams]
    for hidden in (others, nobodys):
        url = f"/online-accounts/{hidden['id']}"
        assert [sam.patch(url, json={"two_step": "no"}).status_code, sam.delete(url).status_code] == [404, 404]
    assert sam.post("/online-accounts", json={**BANK, "user_id": owners}).status_code == 403
    assert sam.patch(f"/online-accounts/{mine['id']}", json={"user_id": owners}).status_code == 403
    assert sam.patch(f"/online-accounts/{given['id']}", json={"two_step": "key"}).status_code == 200
    assert names(home.owner) == ["Sam’s email", "Owner bank", "Shared shop", "Sam’s bank"]
    assert "Owner bank" not in sam.post("/account/export", json={"password": PASSWORD}).text
    assert "Sam’s bank" in sam.post("/account/export", json={"password": PASSWORD}).text


def test_another_workspace_sees_and_changes_nothing(places):  # noqa: F811
    a, b = places("a"), places("b")
    mine = add(a.owner)
    assert b.owner.get("/online-accounts").json()["accounts"] == []
    url = f"/online-accounts/{mine['id']}"
    assert [b.owner.patch(url, json={"name": "Mine now"}).status_code, b.owner.delete(url).status_code] == [404, 404]
    assert b.owner.post("/online-accounts", json={**BANK, "user_id": me(a.owner)}).status_code == 422
    assert names(a.owner) == ["Made-up Savings"]


def test_only_when_signed_in(home):
    stranger = TestClient(app, headers=CSRF_HEADERS)
    number = add(home.owner)["id"]
    assert stranger.get("/online-accounts").status_code == 401
    assert stranger.post("/online-accounts", json=BANK).status_code == 401
    assert stranger.patch(f"/online-accounts/{number}", json={"two_step": "no"}).status_code == 401
    assert stranger.delete(f"/online-accounts/{number}").status_code == 401


def test_the_database_and_the_audit_log_dont_say_which_accounts(home, caplog, monkeypatch):
    caplog.set_level(logging.DEBUG)
    for name, logger in logging.root.manager.loggerDict.items():  # running migrations in a test turns loggers off
        if name.startswith("security_hub") and isinstance(logger, logging.Logger):
            monkeypatch.setattr(logger, "disabled", False)
    made = add(home.owner)
    home.owner.patch(f"/online-accounts/{made['id']}", json={"two_step": "no"})
    home.owner.delete(f"/online-accounts/{add(home.owner)['id']}")
    with home.db() as db:
        stored = db.execute(text("SELECT details FROM online_accounts")).scalar()
        assert sealing.MARK in json.dumps(stored)
        rows = [dict(item) for item in db.execute(text("SELECT * FROM online_accounts")).mappings()]
        # Random letters can spell "text", so the encrypted column only has to be encrypted, all of it.
        for item in rows:
            assert re.fullmatch(r'"?' + re.escape(sealing.MARK) + r'[A-Za-z0-9_:=.-]+"?', item.pop("details")), "not encrypted"
        row = json.dumps(rows, default=str)
        events = list(db.scalars(select(models.AuditEvent).where(models.AuditEvent.action.like("online_account.%"))))
        log = json.dumps([[event.action, event.summary, event.changes] for event in events])
    assert [event.action.split(".")[1] for event in events] == ["create", "update", "create", "delete"]
    for said in ("Savings", "kim@", "bank", "text"):
        assert said not in row.lower().replace("savings", "Savings") and said not in log and said not in caplog.text
    assert len(home.owner.get("/audit?category=online_account").json()["items"]) == 4


def test_the_list_isnt_endless(home, monkeypatch):
    monkeypatch.setattr(online_accounts, "MOST", 2)
    add(home.owner), add(home.owner)
    assert home.owner.post("/online-accounts", json=BANK).status_code == 409


def test_when_someone_leaves_their_accounts_stay_for_the_owner(home):
    sam = home.member()
    add(sam, name="Sam’s email")
    assert home.owner.delete(f"/users/{me(sam)}").status_code in (200, 204)
    (left,) = home.owner.get("/online-accounts").json()["accounts"]
    assert (left["name"], left["user_id"]) == ("Sam’s email", None)


def test_a_missing_key_is_said_and_nothing_is_overwritten(home, monkeypatch):
    number = add(home.owner)["id"]

    def unreadable(*_args, **_kwargs):
        raise sealing.Unreadable("online_accounts.details, record 1: needs version 1 of the data key, which isn't here")

    with monkeypatch.context() as patch:
        patch.setattr(sealing, "open_stored", unreadable)
        (shown,) = home.owner.get("/online-accounts").json()["accounts"]
        assert shown["unreadable"] and shown["name"] is None and shown["two_step"] is None
        assert home.owner.patch(f"/online-accounts/{number}", json={"two_step": "no"}).status_code == 409
    assert names(home.owner) == ["Made-up Savings"]


def test_a_phone_number_can_be_locked_and_an_older_account_says_not_known(home):
    made = add(home.owner, kind="carrier", number_lock="no")
    url = f"/online-accounts/{made['id']}"
    assert made["number_lock"] == "no" and home.owner.patch(url, json={"number_lock": "yes"}).json()["number_lock"] == "yes"
    with home.db() as db:  # as saved before this was asked
        account = db.get(models.OnlineAccount, made["id"])
        account.details = {key: value for key, value in account.details.items() if key != "number_lock"}
        db.commit()
    assert home.owner.get("/online-accounts").json()["accounts"][0]["number_lock"] == "unknown"
    assert home.owner.patch(url, json={"two_step": "app"}).json()["number_lock"] == "unknown"
