"""Send feedback: what's saved, what's never saved (link tokens), the limits,
and that only the server's admin can read it, as plain text."""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app import auth, backup, manage, models, tenancy, web
from app.database import get_db
from app.feedback import feedback_limiter
from app.main import app
from app.security import login_limiter
from tests.conftest import CSRF_HEADERS

PASSWORD = "a long and unusual passphrase"
LIMITERS = (login_limiter, auth.signup_limiter, feedback_limiter)
FRONTEND_SRC = Path(__file__).resolve().parents[2] / "frontend" / "src"


def account(letter: str, profile: str) -> dict:
    return {
        "name": f"Owner {letter}", "email": f"owner.{letter.lower()}@example.com",
        "password": PASSWORD, "profile": profile,
    }


def new_client():
    return TestClient(app, headers=CSRF_HEADERS)


@pytest.fixture
def server(tmp_path, monkeypatch):
    """The admin's own workspace, plus workspace B (business) with an owner and a member."""
    path = tmp_path / "feedback.db"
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
    for limiter in LIMITERS:
        limiter.reset()
    try:
        with new_client() as admin, new_client() as owner, new_client() as member:
            assert admin.post("/auth/signup", json=account("A", "personal")).status_code == 201
            assert manage.set_admin("owner.a@example.com", True) == 0

            assert owner.post("/auth/signup", json=account("B", "business")).status_code == 201
            owner.patch("/workspace", json={"name": "Acme Ltd"})
            owner.post("/users", json={
                "name": "Member B", "email": "member.b@example.com", "temporary_password": "temporary pass 123",
            })
            member.post("/auth/login", json={"email": "member.b@example.com", "password": "temporary pass 123"})
            assert member.post("/auth/change-password", json={
                "current_password": "temporary pass 123", "new_password": "member own password",
            }).status_code == 200
            yield {"admin": admin, "owner": owner, "member": member, "Session": Session}
    finally:
        app.dependency_overrides.pop(get_db, None)
        for limiter in LIMITERS:
            limiter.reset()
        engine.dispose()


def send(client, message="The devices page is great", page="Devices"):
    return client.post("/feedback", json={"message": message, "page": page})


def stored(server) -> list[models.Feedback]:
    with server["Session"]() as db:
        return list(db.scalars(select(models.Feedback).order_by(models.Feedback.id)).all())


# -----------------------------------------
# Sending
# -----------------------------------------

def test_members_and_owners_can_send_and_everything_listed_is_saved(server):
    assert send(server["member"], "Hard to find the Wi-Fi check", "Security Assessments").status_code == 201
    assert send(server["owner"]).status_code == 201
    with server["Session"]() as db, tenancy.unscoped(db):
        member = db.scalar(select(models.User).where(models.User.email == "member.b@example.com"))
        first = db.scalar(select(models.Feedback).order_by(models.Feedback.id))
        assert (first.message, first.page, first.account_type) == (
            "Hard to find the Wi-Fi check", "Security Assessments", "business",
        )
        assert (first.user_id, first.workspace_id) == (member.id, member.workspace_id)
        assert first.created_at is not None and first.status == "new"


def test_the_response_says_only_that_it_was_received(server):
    response = send(server["member"])
    assert response.json() == {"received": True}


def test_signed_out_visitors_cant_send(server):
    with new_client() as visitor:
        assert send(visitor).status_code == 401
    assert stored(server) == []


@pytest.mark.parametrize("sent, kept", [
    ("Devices", "Devices"),
    ("/", "/"),
    ("/?token=abc123", "/"),
    ("/#invite=SECRETINVITE", "/"),
    ("Account#signup=SECRETSIGNUP", "Account"),
    ("/settings?x=1#invite=SECRET", "/settings"),
    ("#signup=SECRET", "Unknown"),
    ("", "Unknown"),
    ("x" * 300, "x" * 100),
    ("Devices\n\x00", "Devices"),
])
def test_only_the_page_is_kept_never_a_query_or_anything_after_hash(server, sent, kept):
    assert send(server["member"], page=sent).status_code == 201
    assert stored(server)[-1].page == kept


def test_link_tokens_never_reach_the_feedback_table(server):
    secrets = ("SECRETINVITE123", "SECRETSIGNUP456", "SECRETQUERY789")
    send(server["member"], page=f"/?t={secrets[2]}#invite={secrets[0]}")
    send(server["member"], page=f"Devices#signup={secrets[1]}")
    with server["Session"]() as db:
        rows = db.execute(select(models.Feedback.__table__)).all()
    dump = repr(rows)
    assert all(secret not in dump for secret in secrets)


@pytest.mark.parametrize("message", ["", "   ", "\n\t \n", "\x00"])
def test_empty_messages_are_refused(server, message):
    response = send(server["member"], message)
    assert response.status_code == 422
    assert "Write a message first" in response.text
    assert stored(server) == []


def test_messages_are_limited_to_2000_characters(server):
    assert send(server["member"], "x" * 2001).status_code == 422
    assert send(server["member"], "x" * 50_000).status_code == 422
    assert stored(server) == []
    assert send(server["member"], "  " + "x" * 2000 + "  ").status_code == 201  # trimmed first
    assert len(stored(server)[0].message) == 2000


def test_sending_is_limited_per_person(server):
    codes = [send(server["member"], f"Message {n}").status_code for n in range(11)]
    assert codes[:10] == [201] * 10 and codes[10] == 429
    assert len(stored(server)) == 10
    # Someone else (from the same test address) can still send.
    assert send(server["owner"]).status_code == 201


# -----------------------------------------
# Reading it: the admin only
# -----------------------------------------

def test_owners_members_and_visitors_cant_see_feedback(server):
    send(server["member"])
    item_id = stored(server)[0].id
    for client in (server["owner"], server["member"]):
        # 404, like the other admin pages: they don't advertise themselves.
        assert client.get("/admin/feedback").status_code == 404
        assert client.patch(f"/admin/feedback/{item_id}", json={"status": "read"}).status_code == 404
        assert client.delete(f"/admin/feedback/{item_id}").status_code == 404
    with new_client() as visitor:
        assert visitor.get("/admin/feedback").status_code == 401
        assert visitor.delete(f"/admin/feedback/{item_id}").status_code == 401
    assert stored(server)[0].status == "new"


def test_the_admin_sees_who_sent_it_and_from_where(server):
    send(server["member"], "Hard to find the Wi-Fi check", "Security Assessments")
    send(server["admin"], "My own note", "Overview")
    page = server["admin"].get("/admin/feedback").json()
    assert page["counts"] == {"new": 2, "read": 0, "resolved": 0}
    newest, oldest = page["items"]
    assert newest["message"] == "My own note" and newest["account_type"] == "personal"
    assert oldest == {
        **oldest,
        "message": "Hard to find the Wi-Fi check",
        "page": "Security Assessments",
        "account_type": "business",
        "status": "new",
        "sender_name": "Member B",
        "sender_email": "member.b@example.com",
        "workspace_name": "Acme Ltd",
    }


def test_the_admin_can_mark_feedback_read_or_resolved(server):
    send(server["member"], "first")
    send(server["member"], "second")
    first, second = (item.id for item in stored(server))
    admin = server["admin"]
    assert admin.patch(f"/admin/feedback/{first}", json={"status": "read"}).status_code == 204
    assert admin.patch(f"/admin/feedback/{second}", json={"status": "resolved"}).status_code == 204
    page = admin.get("/admin/feedback").json()
    assert page["counts"] == {"new": 0, "read": 1, "resolved": 1}
    assert {item["message"]: item["status"] for item in page["items"]} == {"first": "read", "second": "resolved"}
    assert all(item["status_changed_at"] for item in page["items"])
    # Filtered by status, and back to new.
    assert [i["message"] for i in admin.get("/admin/feedback", params={"status": "resolved"}).json()["items"]] == ["second"]
    assert admin.patch(f"/admin/feedback/{second}", json={"status": "new"}).status_code == 204
    # Only these three, and only for feedback that exists.
    assert admin.patch(f"/admin/feedback/{first}", json={"status": "deleted"}).status_code == 422
    assert admin.patch(f"/admin/feedback/{first}", json={"status": "read", "message": "edited"}).status_code == 422
    assert admin.patch("/admin/feedback/9999", json={"status": "read"}).status_code == 404
    assert stored(server)[0].message == "first"


def test_the_admin_can_delete_feedback_and_its_audited_without_the_message(server):
    send(server["member"], "please delete this private note")
    item_id = stored(server)[0].id
    admin = server["admin"]
    assert admin.delete(f"/admin/feedback/{item_id}").status_code == 204
    assert stored(server) == []
    assert admin.delete(f"/admin/feedback/{item_id}").status_code == 404
    events = admin.get("/audit", params={"category": "admin"}).json()["items"]
    deleted = [e for e in events if e["action"] == "admin.feedback_deleted"]
    assert len(deleted) == 1 and deleted[0]["summary"] == f"Deleted feedback #{item_id}"
    assert "private note" not in str(events)


def test_feedback_goes_with_the_account_that_sent_it(server):
    send(server["member"], "from the member")
    send(server["owner"], "from the owner")
    member_id = next(u["id"] for u in server["owner"].get("/users").json() if u["role"] == "member")
    assert server["owner"].delete(f"/users/{member_id}").status_code == 204
    assert [item.message for item in stored(server)] == ["from the owner"]


# -----------------------------------------
# Plain text, never HTML
# -----------------------------------------

HOSTILE = '<script>alert("x")</script><img src=x onerror="alert(1)"> & <b>bold</b>'


def test_messages_come_back_exactly_as_typed_as_json_text(server):
    """The API never turns a message into HTML: it's a JSON string, unchanged."""
    send(server["member"], HOSTILE, page="<b>Devices</b>")
    response = server["admin"].get("/admin/feedback")
    assert response.headers["content-type"].startswith("application/json")
    item = response.json()["items"][0]
    assert item["message"] == HOSTILE
    assert item["page"] == "<b>Devices</b>"


def test_the_frontend_never_renders_raw_html():
    """React shows {text} as text. Only these could turn a message into HTML,
    so none of them may appear anywhere in the app's code."""
    raw_html = re.compile(r"dangerouslySetInnerHTML|\.innerHTML|\.outerHTML|insertAdjacentHTML|document\.write|createContextualFragment")
    files = [
        path for path in FRONTEND_SRC.rglob("*")
        if path.suffix in {".ts", ".tsx"} and "dev" not in path.relative_to(FRONTEND_SRC).parts
    ]
    assert files, "the frontend code wasn't found"
    offenders = [str(path) for path in files if raw_html.search(path.read_text(encoding="utf-8"))]
    assert offenders == []

    # The admin's Feedback page puts the message in as a text child.
    page = (FRONTEND_SRC / "components" / "AdminFeedback.tsx").read_text(encoding="utf-8")
    assert "{item.message}" in page


def test_the_page_policy_blocks_inline_scripts_as_a_second_line():
    """Even if markup got through, the app's Content-Security-Policy runs no inline script."""
    policy = dict(part.split(" ", 1) for part in web.CONTENT_SECURITY_POLICY.split("; "))
    assert policy["script-src"] == "'self'"
    assert policy["object-src"] == "'none'"
