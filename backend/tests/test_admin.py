"""The server admin: granted only on the command line, sees totals only,
and gets no access to other workspaces' records."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app import auth, backup, manage, models, tenancy
from app.database import get_db
from app.main import app
from app.security import login_limiter
from tests.conftest import CSRF_HEADERS

PASSWORD = "a long and unusual passphrase"


def account(letter: str) -> dict:
    return {"name": f"Owner {letter}", "email": f"owner.{letter.lower()}@example.com", "password": PASSWORD}


@pytest.fixture
def server(tmp_path, monkeypatch):
    """Two workspaces on a database of their own: A (personal) and B (business), each with records."""
    path = tmp_path / "admin.db"
    backup.upgrade_file(path)
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    Session = sessionmaker(bind=engine, autoflush=False)

    def isolated_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    monkeypatch.setenv("SECURITY_HUB_HOSTED", "1")
    monkeypatch.setenv("SIGNUP_MODE", "open")  # these tests sign up freely
    monkeypatch.setattr(manage, "SessionLocal", Session)
    app.dependency_overrides[get_db] = isolated_db
    for limiter in (login_limiter, auth.signup_limiter):
        limiter.reset()
    try:
        with TestClient(app, headers=CSRF_HEADERS) as a, TestClient(app, headers=CSRF_HEADERS) as b:
            for client, letter, profile in ((a, "A", "personal"), (b, "B", "business")):
                assert client.post("/auth/signup", json=account(letter)).status_code == 201
                client.patch("/workspace", json={"name": f"secret-{letter} home", "profile": profile})
                client.post("/assets", json={"name": f"secret-{letter} laptop", "asset_type": "Laptop"})
                client.post("/risks", json={"title": f"secret-{letter} risk", "description": "d"})
                client.post("/mobile-devices", json={"name": f"secret-{letter} iPhone", "kind": "iphone"})
                client.post("/users", json={
                    "name": f"secret-{letter} member", "email": f"member.{letter.lower()}@example.com",
                    "temporary_password": "temporary pass 123",
                })
            yield {"a": a, "b": b, "Session": Session}
    finally:
        app.dependency_overrides.pop(get_db, None)
        for limiter in (login_limiter, auth.signup_limiter):
            limiter.reset()
        engine.dispose()


def make_admin(email="owner.a@example.com") -> int:
    return manage.set_admin(email, True)


def test_nobody_is_an_admin_to_begin_with(server):
    me = server["a"].get("/auth/me").json()
    assert me["is_admin"] is False
    assert server["a"].get("/auth/status").json()["user"]["is_admin"] is False
    # Owners and members get 404, as if the page didn't exist.
    response = server["a"].get("/admin/overview")
    assert response.status_code == 404 and response.json() == {"detail": "Not Found"}
    with TestClient(app, headers=CSRF_HEADERS) as anonymous:
        assert anonymous.get("/admin/overview").status_code == 401


def test_only_the_command_line_grants_it(server, capsys):
    a = server["a"]
    user_id = a.get("/auth/me").json()["id"]
    member_id = next(u["id"] for u in a.get("/users").json() if u["role"] == "member")
    # No request that changes an account accepts it.
    assert a.patch(f"/users/{user_id}", json={"is_admin": True}).status_code == 422
    assert a.patch(f"/users/{member_id}", json={"is_admin": True}).status_code == 422
    assert a.post("/users", json={
        "name": "x", "email": "x@example.com", "temporary_password": "temporary pass 123", "is_admin": True,
    }).status_code == 422
    with TestClient(app, headers=CSRF_HEADERS) as c:
        assert c.post("/auth/signup", json={**account("C"), "is_admin": True}).status_code == 422
    assert a.get("/auth/me").json()["is_admin"] is False

    assert make_admin() == 0
    assert "is now an admin" in capsys.readouterr().out
    assert a.get("/auth/me").json()["is_admin"] is True
    assert a.get("/admin/overview").status_code == 200
    assert make_admin() == 0 and "already" in capsys.readouterr().out
    assert manage.set_admin("nobody@example.com", True) == 1

    assert manage.set_admin("owner.a@example.com", False) == 0
    assert a.get("/admin/overview").status_code == 404
    actions = [e["action"] for e in a.get("/audit", params={"category": "user"}).json()["items"]]
    assert actions[:2] == ["user.admin_removed", "user.admin_granted"]


def test_the_people_list_never_shows_who_is_admin(server):
    make_admin("owner.b@example.com")
    for client in (server["a"], server["b"]):
        for person in client.get("/users").json():
            assert "is_admin" not in person


def test_overview_counts_across_workspaces_and_nothing_else(server):
    make_admin()
    overview = server["a"].get("/admin/overview")
    assert overview.json() == {
        "workspaces": 2, "personal_workspaces": 1, "business_workspaces": 1,
        "accounts": 4, "active_accounts": 4, "new_accounts_7_days": 4, "new_accounts_30_days": 4,
    }
    text = overview.text.lower()
    for marker in ("secret-a", "secret-b", "@example.com", "owner b", "laptop", "iphone"):
        assert marker not in text


def test_counts_follow_deactivation(server):
    make_admin()
    b = server["b"]
    member = next(u for u in b.get("/users").json() if u["role"] == "member")
    b.patch(f"/users/{member['id']}", json={"is_active": False})
    overview = server["a"].get("/admin/overview").json()
    assert overview["accounts"] == 4 and overview["active_accounts"] == 3


def test_being_admin_opens_no_other_workspace(server):
    make_admin()
    a, b = server["a"], server["b"]
    b_asset = b.get("/assets").json()["items"][0]["id"]
    b_risk = b.get("/risks").json()[0]["id"]
    for path in ("/assets", "/risks", "/mobile-devices", "/users", "/audit", "/workspace", "/overview"):
        response = a.get(path)
        assert response.status_code == 200, path
        assert "secret-b" not in response.text.lower(), path
    assert a.get(f"/assets/{b_asset}").status_code == 404
    assert a.patch(f"/risks/{b_risk}", json={"title": "changed"}).status_code == 404
    assert [risk["title"] for risk in b.get("/risks").json()] == ["secret-B risk"]


def test_a_deactivated_admin_loses_it(server):
    make_admin("owner.b@example.com")
    with server["Session"]() as db, tenancy.unscoped(db):
        db.execute(models.User.__table__.update().where(models.User.email == "owner.b@example.com").values(is_active=False))
        db.commit()
        assert db.scalar(select(models.User.is_admin).where(models.User.email == "owner.b@example.com")) is True
    assert server["b"].get("/admin/overview").status_code == 401
