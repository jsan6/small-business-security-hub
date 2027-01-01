"""Downloading your data, or the audit log, needs the password again, and the two-step code when it's on.
Someone at a computer that was left signed in gets nothing."""

import pytest
from sqlalchemy import select

from app import deletion, models, tenancy
from tests.conftest import CSRF_HEADERS
from tests.test_two_step import MEMBER, PASSWORD, add_member, client, clock, server, turn_on  # noqa: F401

EXPORTS = ["/workspace/export", "/account/export", "/audit/export.csv"]
LOGGED = ("user.workspace_export", "user.account_export", "audit.export")
WRONG = "a wrong but long enough passphrase"


@pytest.fixture(autouse=True)
def fresh():
    deletion.confirm_limiter.reset()
    yield
    deletion.confirm_limiter.reset()


def logged(server):  # noqa: F811
    with server["Session"]() as db, tenancy.unscoped(db):
        return db.scalars(select(models.AuditEvent.action).where(models.AuditEvent.action.in_(LOGGED))).all()


def refused(server, answer, status, says):  # noqa: F811
    assert answer.status_code == status and says in answer.text, answer.text
    assert "content-disposition" not in answer.headers and "example.com" not in answer.text
    assert logged(server) == []  # nothing was downloaded, so nothing says so


@pytest.mark.parametrize("path", EXPORTS)
def test_the_password_is_needed_and_the_old_way_is_gone(server, path):  # noqa: F811
    owner = server["owner"]
    assert owner.get(path).status_code == 405
    refused(server, owner.post(path), 422, "")
    refused(server, owner.post(path, json={}), 422, "password")
    refused(server, owner.post(path, json={"password": ""}), 400, "That password isn't right.")
    refused(server, owner.post(path, json={"password": WRONG}), 400, "That password isn't right.")
    # A password in the address would end up in logs: it doesn't count.
    refused(server, owner.post(path, params={"password": PASSWORD}), 422, "")

    downloaded = owner.post(path, json={"password": PASSWORD})
    assert downloaded.status_code == 200 and "attachment" in downloaded.headers["content-disposition"]
    assert "example.com" in downloaded.text and PASSWORD not in downloaded.text
    assert len(logged(server)) == 1


@pytest.mark.parametrize("path", EXPORTS)
def test_the_code_is_needed_too_and_works_once(server, path):  # noqa: F811
    owner = server["owner"]
    secret, _ = turn_on(server, owner)
    code = server["clock"].code(secret)
    refused(server, owner.post(path, json={"password": PASSWORD}), 400, "code")
    refused(server, owner.post(path, json={"password": PASSWORD, "code": "000000" if code != "000000" else "111111"}), 400, "code")
    refused(server, owner.post(path, json={"password": WRONG, "code": code}), 400, "That password isn't right.")
    assert owner.post(path, json={"password": PASSWORD, "code": code}).status_code == 200
    assert owner.post(path, json={"password": PASSWORD, "code": code}).status_code == 400


def test_wrong_passwords_run_out_across_all_three(server):  # noqa: F811
    owner = server["owner"]
    for path in (EXPORTS * 2)[:5]:
        refused(server, owner.post(path, json={"password": WRONG}), 400, "That password isn't right.")
    for path in EXPORTS:
        refused(server, owner.post(path, json={"password": PASSWORD}), 429, "Too many wrong passwords")


def test_who_may_download_what_hasnt_changed(server):  # noqa: F811
    member = add_member(server)
    for path in ("/workspace/export", "/audit/export.csv"):
        refused(server, member.post(path, json={"password": MEMBER["password"]}), 403, "owner")
    assert member.post("/account/export", json={"password": WRONG}).status_code == 400
    assert member.post("/account/export", json={"password": MEMBER["password"]}).status_code == 200


@pytest.mark.parametrize("path", EXPORTS)
def test_visitors_and_other_sites_get_nothing(server, path):  # noqa: F811
    visitor = client()
    assert visitor.post(path, json={"password": PASSWORD}).status_code == 401
    owner = server["owner"]
    headers = {name: "" for name in CSRF_HEADERS}
    assert owner.post(path, json={"password": PASSWORD}, headers=headers).status_code == 403
