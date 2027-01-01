"""Downloading and restoring a backup need the password again, and the two-step code when it's on."""

import time

import pytest
from sqlalchemy import select

from app import backup, backup_api, deletion, models, two_step
from tests.conftest import TEST_OWNER, make_client, owner_db, sign_in_owner
from tests.databases import sqlite_only
from tests.test_two_step import clock  # noqa: F401

pytestmark = sqlite_only

RIGHT = TEST_OWNER["password"]
WRONG = "a wrong but long enough passphrase"
ADDED = "Added after the backup"


def forget():
    deletion.confirm_limiter.reset()
    two_step.reset()
    backup_api._permissions.clear()


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "backups"))
    forget()
    yield
    forget()


@pytest.fixture
def made(client):
    """A saved backup, and a risk added since: it's gone if the backup is ever restored."""
    name = client.post("/backups").json()["name"]
    assert client.post("/risks", json={"title": ADDED, "description": "d"}).status_code == 201
    yield name
    with owner_db() as db:
        two_step.turn_off(db, owner(db))
        db.commit()
    sign_in_owner(client)  # a restore signed everyone out
    for risk in client.get("/risks").json():
        if risk["title"] == ADDED:
            client.delete(f"/risks/{risk['id']}")


@pytest.fixture
def codes(client, clock):  # noqa: F811
    """Two-step on, before the backup is made. Gives an unused app code and recovery codes."""
    key = client.post("/auth/two-step/start", json={"password": RIGHT}).json()["key"].replace(" ", "")
    recovery = client.post("/auth/two-step/enable", json={"code": clock.code(key)}).json()["codes"]
    clock.tick()
    return {"app": lambda: clock.code(key), "recovery": recovery, "next": clock.tick}  # turned off again by `made`


def owner(db):
    return db.scalar(select(models.User).where(models.User.email == TEST_OWNER["email"]))


def file_of(name):
    return (backup.backup_dir() / name).read_bytes()


def download(client, name, **typed):
    return client.post(f"/backups/{name}/download", json=typed)


def permit(client, **typed):
    return client.post("/backups/restore/permission", json=typed)


def restore(client, name, permission=None, content=None):
    headers = {"X-Restore-Permission": permission} if permission else {}
    return client.post("/backups/restore", content=content or file_of(name), headers=headers)


def titles(client):
    return [risk["title"] for risk in client.get("/risks").json()]


def refused(client, name, status, says, **typed):
    """Neither works: no file comes back, no permission, and nothing is replaced."""
    for answer in (download(client, name, **typed), permit(client, **typed)):
        assert answer.status_code == status and says in answer.text, answer.text
        assert backup.SQLITE_HEADER not in answer.content and "permission\":" not in answer.text
    assert backup_api._permissions == {}
    assert restore(client, name).status_code == 409
    assert ADDED in titles(client)


# -----------------------------------------
# The password
# -----------------------------------------

def test_no_password(client, made):
    refused(client, made, 422, "password")
    refused(client, made, 400, "That password isn't right.", password="")


def test_a_wrong_password(client, made):
    refused(client, made, 400, "That password isn't right.", password=WRONG)


def test_the_right_password(client, made):
    downloaded = download(client, made, password=RIGHT)
    assert downloaded.status_code == 200 and downloaded.content == file_of(made)

    allowed = permit(client, password=RIGHT)
    assert allowed.status_code == 200 and allowed.headers["cache-control"] == "no-store"
    assert restore(client, made, allowed.json()["permission"]).status_code == 200
    sign_in_owner(client)
    assert ADDED not in titles(client)


def test_the_old_way_to_download_is_gone(client, made):
    answer = client.get(f"/backups/{made}")
    assert answer.status_code in (404, 405) and backup.SQLITE_HEADER not in answer.content


def test_wrong_passwords_are_limited_across_both(client, made):
    for ask in (lambda: download(client, made, password=WRONG), lambda: permit(client, password=WRONG)) * 2:
        assert ask().status_code == 400
    assert download(client, made, password=WRONG).status_code == 400
    assert permit(client, password=RIGHT).status_code == 429
    assert download(client, made, password=RIGHT).status_code == 429


# -----------------------------------------
# The two-step code
# -----------------------------------------

def test_no_code(client, codes, made):
    refused(client, made, 400, two_step.CODE_NEEDED, password=RIGHT)


def test_a_wrong_code(client, codes, made):
    refused(client, made, 400, "code", password=RIGHT, code="000000")
    refused(client, made, 400, "code", password=RIGHT, code="ABCD-EFGH-JKMN")


def test_a_right_code_with_a_wrong_password(client, codes, made):
    refused(client, made, 400, "That password isn't right.", password=WRONG, code=codes["app"]())


def test_the_right_codes(client, codes, made):
    assert download(client, made, password=RIGHT, code=codes["app"]()).content == file_of(made)
    # The same code doesn't work twice.
    assert permit(client, password=RIGHT, code=codes["app"]()).status_code == 400
    codes["next"]()
    allowed = permit(client, password=RIGHT, code=codes["app"]()).json()["permission"]
    assert restore(client, made, allowed).status_code == 200


def test_recovery_codes_work_once_each(client, codes, made):
    first, second = codes["recovery"][:2]
    assert download(client, made, password=RIGHT, code=first).content == file_of(made)
    assert permit(client, password=RIGHT, code=first).status_code == 400
    allowed = permit(client, password=RIGHT, code=second)
    assert allowed.status_code == 200
    assert permit(client, password=RIGHT, code=second).status_code == 400
    assert restore(client, made, allowed.json()["permission"]).status_code == 200


# -----------------------------------------
# The permission: one restore, 10 minutes, one person
# -----------------------------------------

def test_a_made_up_permission_is_refused(client, made):
    assert restore(client, made, "made-up").status_code == 409
    assert ADDED in titles(client)


def test_a_permission_works_for_one_restore(client, made):
    allowed = permit(client, password=RIGHT).json()["permission"]
    assert restore(client, made, allowed).status_code == 200
    sign_in_owner(client)
    assert restore(client, made, allowed).status_code == 409


def test_a_permission_ends_after_10_minutes(client, made, monkeypatch):
    allowed = permit(client, password=RIGHT).json()["permission"]
    now = time.monotonic()
    monkeypatch.setattr(backup_api.time, "monotonic", lambda: now + 10 * 60 + 1)
    assert restore(client, made, allowed).status_code == 409


def test_the_wrong_file_doesnt_use_it_up(client, made):
    allowed = permit(client, password=RIGHT).json()["permission"]
    assert restore(client, made, allowed, content=b"holiday photos").status_code == 400
    assert restore(client, made, allowed).status_code == 200


def test_a_permission_ends_when_the_password_changes(client, made):
    allowed = permit(client, password=RIGHT).json()["permission"]
    with owner_db() as db:
        user = owner(db)
        before, user.password_hash = user.password_hash, "changed"
        db.commit()
        try:
            assert restore(client, made, allowed).status_code == 409
        finally:
            user.password_hash = before
            db.commit()


def test_another_owner_and_a_member_cant_use_it(client, made):
    allowed = permit(client, password=RIGHT).json()["permission"]
    for role, status in (("owner", 409), ("member", 403)):
        email = f"restore.{role}@example.com"
        assert client.post("/users", json={
            "name": "Someone", "email": email, "temporary_password": "temporary pass 123", "role": role}).status_code == 201
        with make_client() as other:
            other.post("/auth/login", json={"email": email, "password": "temporary pass 123"})
            other.post("/auth/change-password", json={
                "current_password": "temporary pass 123", "new_password": "someone else's passphrase"})
            assert restore(other, made, allowed).status_code == status
            if role == "member":
                assert download(other, made, password="someone else's passphrase").status_code == 403
                assert permit(other, password="someone else's passphrase").status_code == 403


def test_the_permission_and_password_are_never_logged_or_kept(client, made, caplog):
    caplog.set_level("DEBUG")
    allowed = permit(client, password=RIGHT).json()["permission"]
    download(client, made, password=RIGHT)
    kept = caplog.text + client.get("/audit").text + str(backup_api._permissions)
    assert allowed not in kept and RIGHT not in kept


def test_a_shared_server_doesnt_offer_them(client, made, monkeypatch):
    monkeypatch.setenv("SECURITY_HUB_HOSTED", "1")
    assert download(client, made, password=RIGHT).status_code == 404
    assert permit(client, password=RIGHT).status_code == 404
    assert client.post("/backups/restore", content=b"x").status_code == 404
