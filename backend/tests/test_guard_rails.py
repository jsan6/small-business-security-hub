"""Last lines of defence that nothing reaches while the rest of the app is right.

So they need tests of their own: if one stopped working, nothing else would show it.
"""

import shutil
import sqlite3

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import backup, data_key, manage, models, tenancy, two_step, two_step_api
from app.main import app
from tests.conftest import CSRF_HEADERS, client  # noqa: F401  (fixture)
from tests.databases import sqlite_only
from tests.test_backup import allowed
from tests.test_two_step import (  # noqa: F401  (fixtures)
    MEMBER, OLIVE, PASSWORD, add_member, clock, member_id, secret_of, server, turn_on, used_for,
)


# -----------------------------------------
# Workspaces: a mistake in the code must stop, not mix up two customers
# -----------------------------------------

@pytest.fixture
def two(server):  # noqa: F811
    """Two workspaces with a risk each, and a way to open a session in one, in none, or in all."""
    ids, risks = [], []
    for title in ("a", "b"):
        with server["Session"]() as db:
            workspace = models.Workspace()
            db.add(workspace)
            db.flush()
            tenancy.use_workspace(db, workspace.id)
            risk = models.Risk(title=title, description="d", likelihood="low", impact="low")
            db.add(risk)
            db.commit()
            ids.append(workspace.id)
            risks.append(risk.id)
    return {"Session": server["Session"], "ids": ids, "risks": risks}


def titles(two):
    with two["Session"]() as db, tenancy.unscoped(db):
        return {risk.id: (risk.title, risk.workspace_id) for risk in db.scalars(select(models.Risk))}


def both(two):
    return {risk: (title, workspace) for risk, title, workspace in zip(two["risks"], "ab", two["ids"], strict=True)}


def bs_risk(two, db):
    """B's risk, in a session that has since been tied to A."""
    with tenancy.unscoped(db):
        risk = db.get(models.Risk, two["risks"][1])
    return risk


@pytest.mark.parametrize("how", ["change", "delete"])
def test_a_record_from_another_workspace_cant_be_saved_or_deleted(two, how):
    with two["Session"]() as db:
        risk = bs_risk(two, db)
        tenancy.use_workspace(db, two["ids"][0])
        if how == "change":
            risk.title = "changed by A"
        else:
            db.delete(risk)
        with pytest.raises(tenancy.IsolationError, match="belongs to another workspace"):
            db.commit()
    assert titles(two) == both(two)


@pytest.mark.parametrize("how", ["change", "delete", "add"])
def test_nothing_is_saved_before_a_workspace_is_chosen(two, how):
    with two["Session"]() as db:
        risk = bs_risk(two, db)
        if how == "change":
            risk.title = "changed by nobody"
        elif how == "delete":
            db.delete(risk)
        else:
            db.add(models.Risk(title="new", description="d", likelihood="low", impact="low", workspace_id=two["ids"][0]))
        with pytest.raises(tenancy.IsolationError, match="without a workspace"):
            db.commit()
    assert titles(two) == both(two)


def test_a_record_cant_move_to_another_workspace(two):
    with two["Session"]() as db:
        tenancy.use_workspace(db, two["ids"][0])
        db.get(models.Risk, two["risks"][0]).workspace_id = two["ids"][1]
        with pytest.raises(tenancy.IsolationError, match="can't move"):
            db.commit()
    # Not even for code that may look at everyone's.
    with two["Session"]() as db, tenancy.unscoped(db):
        db.get(models.Risk, two["risks"][0]).workspace_id = two["ids"][1]
        with pytest.raises(tenancy.IsolationError, match="can't move"):
            db.commit()
    assert titles(two) == both(two)


def test_code_that_needs_a_workspace_says_so_without_one(two):
    with two["Session"]() as db:
        with pytest.raises(tenancy.IsolationError):
            tenancy.require_workspace(db)
        tenancy.use_workspace(db, two["ids"][0])
        assert tenancy.require_workspace(db) == two["ids"][0]


# -----------------------------------------
# Two-step sign-in, from someone else's open browser
# -----------------------------------------

WRONG = {"password": "not my password at all", "code": "000000"}


@pytest.mark.parametrize("path", ["/auth/two-step/disable", "/auth/two-step/recovery-codes"])
def test_the_password_cant_be_guessed_by_changing_two_step(server, path):  # noqa: F811
    owner = server["owner"]
    secret, _codes = turn_on(server, owner)
    assert [owner.post(path, json=WRONG).status_code for _ in range(5)] == [400] * 5
    # Then not even the right one, for a while.
    right = {"password": PASSWORD, "code": server["clock"].code(secret)}
    refused = owner.post(path, json=right)
    assert refused.status_code == 429 and int(refused.headers["retry-after"]) > 0
    assert secret_of(server, OLIVE) == secret
    # Waiting is what helps.
    two_step_api.password_limiter.reset()
    assert owner.post(path, json=right).status_code == 200


def test_the_code_cant_be_guessed_while_turning_it_on(server):  # noqa: F811
    owner = server["owner"]
    assert owner.post("/auth/two-step/enable", json={"code": "123456"}).status_code == 409  # not started
    assert owner.post("/auth/two-step/start", json={"password": PASSWORD}).status_code == 200
    right = server["clock"].code(secret_of(server, OLIVE))
    wrong = "000000" if right != "000000" else "111111"
    got = [owner.post("/auth/two-step/enable", json={"code": wrong}).status_code for _ in range(10)]
    assert got == [400] * 10
    refused = owner.post("/auth/two-step/enable", json={"code": right})
    assert (refused.status_code, refused.json()["detail"]) == (429, two_step.TOO_MANY)
    assert owner.get("/auth/two-step").json()["enabled"] is False


def test_what_isnt_on_cant_be_turned_off_or_given_new_codes(server):  # noqa: F811
    owner = server["owner"]
    add_member(server)
    for path in ("/auth/two-step/disable", "/auth/two-step/recovery-codes"):
        assert owner.post(path, json={"password": PASSWORD, "code": "123456"}).status_code == 409
    secret, _codes = turn_on(server, owner)
    me = next(person["id"] for person in owner.get("/users").json() if person["email"] == OLIVE)
    # Their own goes through the Account page, which asks for the password too.
    own = owner.post(f"/users/{me}/two-step/disable", json={"code": server["clock"].code(secret)})
    assert own.status_code == 422 and secret_of(server, OLIVE) == secret
    used_for(server, days=4)
    none = owner.post(f"/users/{member_id(server)}/two-step/disable", json={"code": server["clock"].code(secret)})
    assert none.status_code == 409 and MEMBER["email"] not in none.text


# -----------------------------------------
# The first account
# -----------------------------------------

def test_the_first_account_takes_over_what_was_here_before_accounts(server):  # noqa: F811
    """Someone who used Security Hub before it had accounts must find their records again."""
    with server["Session"]() as db, tenancy.unscoped(db):
        for model in (models.UserSession, models.LoginEvent, models.AuditEvent, models.WorkspaceSettings, models.User):
            for row in db.scalars(select(model)):
                db.delete(row)
        db.flush()
        place = db.scalar(select(models.Workspace.id))
        db.add(models.Asset(name="From before", asset_type="Laptop", workspace_id=place))
        db.commit()
    first = TestClient(app, headers=CSRF_HEADERS)
    new = {"name": "Fay First", "email": "fay@example.com", "password": PASSWORD, "profile": "personal"}
    assert first.post("/auth/setup", json=new).status_code == 201
    assert [asset["name"] for asset in first.get("/assets").json()["items"]] == ["From before"]
    assert first.get("/workspace").json()["profile"] == "personal"
    # And nobody can do it a second time.
    assert TestClient(app, headers=CSRF_HEADERS).post("/auth/setup", json={**new, "email": "two@example.com"}).status_code == 409


# -----------------------------------------
# Restoring: a backup that can't be used changes nothing
# -----------------------------------------

@pytest.fixture
def copy(client, tmp_path, monkeypatch):  # noqa: F811
    """A backup of the test site, to spoil."""
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "backups"))
    client.post("/risks", json={"title": "Still here", "description": "d"})
    file = tmp_path / "copy.db"
    shutil.copyfile(backup.create_backup("manual").path, file)
    return file


def unchanged(client):  # noqa: F811
    """Still signed in, with the records there, and nothing left of the upload."""
    assert "Still here" in [risk["title"] for risk in client.get("/risks").json()]
    assert list(backup.backup_dir().glob(".upload-*")) == []


def restoring(client, content):  # noqa: F811
    """What the file itself is refused for, after the password again. Without that, it isn't even looked at."""
    assert client.post("/backups/restore", content=b"any file").status_code == 409
    answer = client.post("/backups/restore", content=content, headers=allowed(client))
    unchanged(client)
    return answer.status_code, answer.json()["detail"]


@sqlite_only
@pytest.mark.parametrize("harm", ["cut short", "overwritten inside"])
def test_a_damaged_backup_is_refused(client, copy, harm):  # noqa: F811
    whole = copy.read_bytes()
    if harm == "cut short":
        spoiled = whole[:len(whole) // 2]
    else:
        spoiled = whole[:4096 * 3] + b"\xa5" * 4096 * 4 + whole[4096 * 7:]
    assert restoring(client, spoiled) == (400, "This backup is damaged and can't be restored.")


@sqlite_only
def test_a_backup_whose_key_isnt_here_is_refused_and_says_which(client, copy):  # noqa: F811
    """Restored anyway, its two-step secrets and more could never be read again."""
    with sqlite3.connect(copy) as connection:
        connection.execute("UPDATE encryption_keys SET fingerprint = 'AAAA-BBBB-CCCC-DDDD'")
    status, said = restoring(client, copy.read_bytes())
    assert status == 400 and "AAAA-BBBB-CCCC-DDDD" in said and data_key.FOUND_COMMAND in said


@sqlite_only
def test_a_database_that_was_never_set_up_isnt_a_backup(client, copy):  # noqa: F811
    with sqlite3.connect(copy) as connection:
        connection.execute("DELETE FROM alembic_version")
    assert restoring(client, copy.read_bytes()) == (400, "This file isn't a Security Hub backup.")


@sqlite_only
def test_too_large_is_noticed_even_if_the_size_isnt_said(client, copy, monkeypatch):  # noqa: F811
    monkeypatch.setattr(backup, "MAX_RESTORE_BYTES", 1000)
    pieces = (b"x" * 400 for _ in range(4))
    assert restoring(client, pieces)[0] == 413


@sqlite_only
def test_the_command_asks_before_it_replaces_everything(client, copy, monkeypatch, capsys):  # noqa: F811
    asked = []
    for typed in ("", "yes", "restore"):
        monkeypatch.setattr("builtins.input", lambda question, typed=typed: asked.append(question) or typed)
        assert manage.main(["restore", str(copy)]) == 1
        assert "Nothing changed." in capsys.readouterr().out
        unchanged(client)
    assert asked == ["Type RESTORE to continue: "] * 3
    # Nor for a file that isn't there, or can't be used.
    assert manage.main(["restore", str(copy) + ".typo", "--yes"]) == 1
    copy.write_bytes(b"not a backup")
    assert manage.main(["restore", str(copy), "--yes"]) == 1
    assert "isn't a Security Hub backup" in capsys.readouterr().err
    unchanged(client)


@sqlite_only
def test_and_goes_on_when_its_typed(client, copy, monkeypatch):  # noqa: F811
    client.post("/risks", json={"title": "Since the backup", "description": "d"})
    monkeypatch.setattr("builtins.input", lambda _question: "RESTORE")
    assert manage.main(["restore", str(copy)]) == 0
    assert client.get("/risks").status_code == 401  # everyone is signed out
