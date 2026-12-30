"""Things SQLite lets through and PostgreSQL doesn't: the answer must be the same on both.

The whole suite runs on each database in CI. These tests cover the places where
one would give a server error, or a different answer from the other.
"""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import event, select
from sqlalchemy.engine import Engine

from app import email_summaries, login_events, login_events_api, models, reminders, signup_links, wrapped
from app.audit import Audit, request_details
from app.database import NullCharacterError
from tests.conftest import TEST_OWNER, make_client, owner_db

TOO_BIG = [2**31, 9_999_999_999, 2**63, 10**30]
RISK = {"description": "d", "likelihood": "low", "impact": "low"}


# -----------------------------------------
# Null characters
# -----------------------------------------

@pytest.mark.parametrize("method, path, kwargs", [
    ("post", "/risks", {"json": {**RISK, "title": "Hidden\x00character"}}),
    ("post", "/risks", {"json": {**RISK, "title": "ok", "description": "a\x00b"}}),
    ("post", "/assets", {"json": {"name": "Lap\x00top", "asset_type": "laptop"}}),
    ("patch", "/workspace", {"json": {"name": "Us\x00"}}),
    ("get", "/assets", {"params": {"search": "\x00"}}),
    ("get", "/audit", {"params": {"q": "a\x00"}}),
    ("post", "/auth/login", {"json": {"email": "a\x00b@example.com", "password": "x"}}),
])
def test_null_characters_get_a_clear_message(client, method, path, kwargs):
    answer = getattr(client, method)(path, **kwargs)
    assert answer.status_code == 422, answer.text
    assert answer.json() == {"detail": NullCharacterError.message}


def test_text_that_only_looks_like_a_null_character_is_fine(client):
    created = client.post("/risks", json={**RISK, "title": r"The text \u0000 and \x00"})
    assert created.status_code == 201 and created.json()["title"] == r"The text \u0000 and \x00"


# -----------------------------------------
# Ids too big for the column
# -----------------------------------------

@pytest.mark.parametrize("big", TOO_BIG)
@pytest.mark.parametrize("method, path, body", [
    ("patch", "/assets/{}", {"name": "x"}), ("delete", "/assets/{}", None),
    ("patch", "/assessments/{}", {"notes": "x"}), ("delete", "/assessments/{}", None),
    ("patch", "/risks/{}", {"title": "x"}), ("delete", "/risks/{}", None),
    ("patch", "/remediation/{}", {"title": "x"}), ("delete", "/remediation/{}", None),
    ("post", "/remediation", {"title": "x", "risk_id": "BIG"}),
    ("patch", "/users/{}", {"name": "x"}), ("delete", "/users/{}", None),
    ("patch", "/devices/{}", {"name": "x"}), ("delete", "/devices/{}", None),
    ("delete", "/domains/{}", None), ("delete", "/mobile-devices/{}", None),
    ("post", "/mobile-devices", {"name": "x", "kind": "iphone", "owner_user_id": "BIG"}),
    ("delete", "/invites/{}", None),
])
def test_ids_too_big_for_the_column_are_not_found(client, method, path, body, big):
    def ask(id_):
        sent = {k: id_ if v == "BIG" else v for k, v in body.items()} if body else None
        answer = client.request(method, path.format(id_), json=sent)
        return answer.status_code, answer.json()["detail"].replace(str(id_), "ID")

    unused = ask(999_999)  # an ordinary id that no row has
    assert unused[0] in (404, 422)
    assert ask(big) == unused


@pytest.mark.parametrize("big", TOO_BIG)
def test_filters_with_too_big_ids_find_nothing(client, big):
    assert client.get("/remediation", params={"risk_id": big}).json() == []
    assert client.get("/audit", params={"actor_user_id": big}).json()["items"] == []


def test_the_biggest_possible_id_still_works(client):
    with owner_db() as db:
        db.add(models.Risk(id=2**31 - 1, title="Last one", status="open", **RISK))
        db.commit()
    assert client.patch(f"/risks/{2**31 - 1}", json={"title": "Renamed"}).json()["title"] == "Renamed"
    assert client.delete(f"/risks/{2**31 - 1}").status_code == 204


# -----------------------------------------
# Text longer than its column
# -----------------------------------------

@pytest.mark.parametrize("path, body", [
    ("/risks", {**RISK, "title": "x" * 201}),
    ("/assets", {"name": "x" * 161, "asset_type": "laptop"}),
    ("/remediation", {"title": "x", "owner": "x" * 161}),
    ("/domains", {"name": "x" * 254}),
])
def test_text_too_long_for_its_column_gets_a_clear_message(client, path, body):
    answer = client.post(path, json=body)
    assert answer.status_code == 422
    assert "at most" in answer.json()["detail"][0]["msg"]


def test_text_exactly_as_long_as_its_column_is_saved(client):
    title = "é" * 200  # counted in characters, not bytes
    assert client.post("/risks", json={**RISK, "title": title}).json()["title"] == title


class _Request:
    def __init__(self, host):
        self.client = type("Client", (), {"host": host})()
        self.headers = {"user-agent": "x" * 5000}


def test_what_the_server_fills_in_itself_is_cut_to_fit(client, monkeypatch):
    request = _Request("fe80::1%" + "a" * 200)
    monkeypatch.setattr(login_events, "locate", lambda ip: ("c" * 120, "US"))
    with owner_db() as db:
        owner = db.scalar(select(models.User))
        entry = Audit(db, owner, *request_details(request)).log("test.long", "s" * 5000)
        sign_in = login_events.record(db, request, "failed", owner)
        db.commit()
        assert len(entry.ip_address) == 64 and len(entry.summary) == 300 and len(entry.user_agent) == 300
        assert len(sign_in.ip_address) == 64
        db.delete(entry)
        db.delete(sign_in)
        db.commit()


def test_an_email_that_grows_when_lowercased_is_refused(client):
    email = "İ" * 125 + "@" + "x" * 120 + ".example"  # 254 characters, 379 in lower case
    answer = client.post("/users", json={
        "name": "X", "email": email, "role": "member", "temporary_password": "correct horse battery",
    })
    assert answer.status_code == 422 and "valid email" in answer.text


# -----------------------------------------
# Capital letters
# -----------------------------------------

def test_emails_ignore_capitals(client):
    with make_client() as other:
        assert other.post("/auth/login", json={
            "email": f"  {TEST_OWNER['email'].upper()} ", "password": TEST_OWNER["password"],
        }).status_code == 200
    again = client.post("/users", json={
        "name": "Twin", "email": TEST_OWNER["email"].title(), "role": "member",
        "temporary_password": "another good passphrase",
    })
    assert again.status_code == 409


@pytest.mark.parametrize("search", ["École", "école", "ÉCOLE", "éCOLE"])
def test_searches_ignore_capitals_in_every_alphabet(client, search):
    if not client.get("/assets", params={"search": "laptop de"}).json()["items"]:
        client.post("/assets", json={"name": "Laptop de l'École", "asset_type": "laptop", "owner": "ÉCOLE Zoë"})
        client.post("/risks", json={**RISK, "title": "Réseau de l'École"})

    assert [a["name"] for a in client.get("/assets", params={"search": search}).json()["items"]] == ["Laptop de l'École"]
    found = client.get("/audit", params={"q": f"réseau de l'{search}"}).json()["items"]
    assert [e["summary"] for e in found] == ['Created risk "Réseau de l\'École"']
    # Accents still count: only capitals are ignored.
    assert client.get("/assets", params={"search": "ecole"}).json()["items"] == []


# Every character LIKE treats specially, and the ones used to mark them.
ODD_NAMES = ["Kiosk 100% ready", "Kiosk web_1", "Kiosk web-1", "Kiosk web11", r"Kiosk C:\temp", "Kiosk and/or", "Kiosk É_5% new"]


@pytest.mark.parametrize("search, found", [
    ("%", ["Kiosk 100% ready", "Kiosk É_5% new"]),
    ("_", ["Kiosk web_1", "Kiosk É_5% new"]),
    ("100%", ["Kiosk 100% ready"]),
    ("web_1", ["Kiosk web_1"]),
    ("WEB_1", ["Kiosk web_1"]),
    ("k%w", []),
    ("%%", []),
    ("__", []),
    ("\\", [r"Kiosk C:\temp"]),
    (r"\t", [r"Kiosk C:\temp"]),
    (r"\%", []),
    ("/", ["Kiosk and/or"]),
    ("/%", []),
    ("/_", []),
    ("é_5%", ["Kiosk É_5% new"]),
    ("kiosk", ODD_NAMES),
    ("  web-1 ", ["Kiosk web-1"]),
])
def test_searches_look_for_exactly_what_was_typed(client, search, found):
    for name in ODD_NAMES:
        if not any(a["name"] == name for a in client.get("/assets", params={"limit": 100}).json()["items"]):
            client.post("/assets", json={"name": name, "asset_type": "kiosk"})
            client.post("/risks", json={**RISK, "title": name})

    page = client.get("/assets", params={"search": search, "asset_type": "kiosk"}).json()
    assert [a["name"] for a in page["items"]] == found
    assert page["total"] == len(found)

    logged = client.get("/audit", params={"q": search, "category": "risk", "limit": 100}).json()["items"]
    assert [e["summary"] for e in reversed(logged) if "Kiosk" in e["summary"]] == [f'Created risk "{name}"' for name in found]


@pytest.mark.parametrize("field", ["manufacturer", "model", "owner"])
def test_every_searched_field_looks_for_exactly_what_was_typed(client, field):
    for value in ("a_b", "axb"):
        client.post("/assets", json={"name": f"{field} {value}", "asset_type": field, field: value})
    found = client.get("/assets", params={"search": "a_b", "asset_type": field}).json()["items"]
    assert [a[field] for a in found] == ["a_b"]


def test_the_audit_log_searches_emails_for_exactly_what_was_typed(client):
    # The owner's email has no "_", so only summaries that do may be found.
    name, domain = TEST_OWNER["email"].split("@")
    assert client.get("/audit", params={"q": TEST_OWNER["email"].upper()}).json()["items"]
    assert client.get("/audit", params={"q": f"{name}_{domain}"}).json()["items"] == []


# -----------------------------------------
# Times
# -----------------------------------------

def test_times_are_utc_whatever_zone_they_were_given_in(client):
    moment = datetime(2026, 7, 4, 23, 30, tzinfo=timezone(timedelta(hours=-7)))
    with owner_db() as db:
        db.add(models.Risk(title="Zoned", status="open", created_at=moment, updated_at=datetime(2026, 7, 5, 6, 30), **RISK))
        db.commit()
    with owner_db() as db:
        saved = db.scalar(select(models.Risk).where(models.Risk.title == "Zoned"))
        assert saved.created_at == moment and saved.created_at.utcoffset() == timedelta(0)
        assert saved.created_at.day == 5  # the UTC date, which is what the code reads
        assert saved.updated_at == moment  # no time zone means UTC
        db.delete(saved)
        db.commit()


# -----------------------------------------
# Order
# -----------------------------------------

def _statements(run):
    seen = []

    def note(_connection, _cursor, statement, *_rest):
        seen.append(" ".join(statement.split()))

    event.listen(Engine, "before_cursor_execute", note)
    try:
        run()
    finally:
        event.remove(Engine, "before_cursor_execute", note)
    return seen


def test_lists_people_see_say_what_order_they_want(client):
    """Without ORDER BY, PostgreSQL returns a row in a new place after it's edited."""
    with owner_db() as db:
        owner = db.scalar(select(models.User))
        now = datetime.now(timezone.utc)
        statements = _statements(lambda: (
            reminders.current(db, owner, now.date(), now),
            client.get("/domains"),
            client.get("/sign-ins"),
            email_summaries.plan(now),
            signup_links.log_expired(db),
        ))

    listed = {
        "remediation_actions": "remediation_actions.id", "risks": "risks.id",
        "control_assessments": "control_assessments.id", "devices": "devices.id",
        "mobile_devices": "mobile_devices.id", "domains": "domains.id",
        "workspaces": "workspaces.id", "login_events": "login_events.", "signup_links": "signup_links.id",
    }
    for table, tiebreaker in listed.items():
        lists = [
            s for s in statements
            if s.startswith("SELECT") and f"FROM {table}" in s and "LIMIT" not in s
            and (table == "login_events" or not s.startswith("SELECT count("))
        ]
        assert lists, f"no list of {table} was read"
        for statement in lists:
            order = statement.partition(" ORDER BY ")[2]
            assert tiebreaker in order, f"{table} has no fixed order: {statement}"


def test_an_edited_row_keeps_its_place(client):
    """The same thing seen from outside, for reminders due on the same day."""
    today = datetime.now(timezone.utc).date()
    ids = [client.post("/remediation", json={"title": f"Same day {n}", "due_date": str(today)}).json()["id"]
           for n in range(3)]

    def order():
        return [r["title"] for r in client.get("/reminders").json()["items"] if "Same day" in r["title"]]

    before = order()
    client.patch(f"/remediation/{ids[0]}", json={"description": "edited " * 50})
    assert len(before) == 3 and order() == before
    for id_ in ids:
        client.delete(f"/remediation/{id_}")


def test_wrapped_breaks_ties_the_same_way_every_time(client):
    """Two people whose names differ only in capitals, with as many closed each."""
    with owner_db() as db:
        people = [models.User(email=f"twin{n}@example.com", name=name, password_hash="x", role="member")
                  for n, name in enumerate(("Twin", "TWIN"))]
        db.add_all(people)
        db.flush()

        def closers(order):
            events = [models.AuditEvent(actor_user_id=p.id, changes={"status": ["todo", "done"]}) for p in order]
            return [c["name"] for c in wrapped._top_closers(db, events)]

        assert closers(people) == closers(people[::-1]) == ["Twin", "TWIN"]
        db.rollback()
