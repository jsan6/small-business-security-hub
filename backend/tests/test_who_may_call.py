"""Every address of the API, and who may call it.

A new address that isn't listed here must be for anyone who is signed in. If
it's meant for fewer people, or for people who haven't signed in, these tests
fail until it's added on purpose.
"""

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app import manage
from app.database import get_db
from app.main import app
from app.web import create_app
from tests.conftest import CSRF_HEADERS
from tests.test_two_step import OWNER, PASSWORD, add_member, client, clock, server  # noqa: F401  (fixtures)

# No sign-in. Those with a secret in a link or a code check it themselves.
PUBLIC = {
    "GET /", "GET /health", "GET /privacy", "GET /checker/{name}", "GET /auth/status",
    "POST /auth/setup", "POST /auth/signup", "POST /auth/signup-links/check",
    "POST /auth/login", "POST /auth/login/two-step", "POST /auth/logout",
    "GET /auth/reset", "POST /auth/reset", "POST /auth/reset/code", "POST /auth/reset/password",
    "POST /invites/check", "POST /invites/accept", "POST /email/unsubscribe", "POST /devices/pair",
}
# A paired computer's own token, not a person's.
DEVICE = {
    "POST /devices/reports", "POST /network/check-in", "POST /network/scans/{scan_id}", "POST /network/doors/{check_id}",
}
# Even someone who still has to replace a temporary password.
OWING_A_PASSWORD = {
    "GET /auth/me", "POST /auth/change-password", "GET /auth/password-warning", "POST /auth/password-warning/dismiss",
}
OWNERS = {
    "GET /users", "POST /users", "PATCH /users/{user_id}", "DELETE /users/{user_id}",
    "POST /users/{user_id}/reset-password", "POST /users/{user_id}/two-step/disable",
    "GET /invites", "POST /invites", "DELETE /invites/{invite_id}",
    "GET /audit", "POST /audit/export.csv", "GET /sign-ins", "PATCH /workspace",
    "GET /backups", "POST /backups", "POST /backups/{name}/download",
    "POST /backups/restore/permission", "POST /backups/restore",
    "POST /devices/pairing-codes", "GET /devices/install-command", "PATCH /devices/{device_id}",
    "DELETE /devices/{device_id}", "GET /devices/{device_id}/update-command",
    "POST /domains", "DELETE /domains/{domain_id}", "POST /domains/{domain_id}/verify", "POST /domains/{domain_id}/scans",
    "GET /domains/{domain_id}/doors", "PATCH /domains/{domain_id}/doors", "POST /domains/{domain_id}/doors", "PUT /domains/{domain_id}/certificate-watch",
    "GET /network", "POST /network/agree", "PATCH /network", "DELETE /network", "POST /network/scans",
    "POST /network/devices/answers", "POST /network/devices/assets", "POST /network/devices/people",
    "PATCH /network/devices/{number}", "POST /network/devices/{number}/join",
    "POST /network/devices/{number}/doors", "PATCH /network/devices/{number}/doors",
    "POST /network/people", "PATCH /network/people/{number}", "DELETE /network/people/{number}",
    "GET /helpers", "POST /helpers", "POST /helpers/{link_id}/confirm", "DELETE /helpers/{link_id}",
    "GET /questionnaire", "GET /leaving", "POST /leaving", "PATCH /leaving/{number}", "DELETE /leaving/{number}",
    "GET /calendar", "POST /calendar", "PATCH /calendar/{key}", "DELETE /calendar", "GET /usage/pages",
}
ADMINS = {
    "GET /admin/overview", "GET /admin/usage", "GET /admin/signup-links", "POST /admin/signup-links",
    "DELETE /admin/signup-links/{link_id}", "GET /admin/feedback", "PATCH /admin/feedback/{feedback_id}",
    "DELETE /admin/feedback/{feedback_id}",
}


def addresses(routes=None) -> set[str]:
    found = set()
    for route in app.routes if routes is None else routes:
        if isinstance(route, APIRoute):
            found |= {f"{method} {route.path}" for method in route.methods}
        elif included := getattr(route, "original_router", None):
            found |= addresses(included.routes)
    return found


EVERYTHING = addresses()
MEMBERS = EVERYTHING - PUBLIC - DEVICE - OWING_A_PASSWORD - OWNERS - ADMINS


def call(who: TestClient, address: str, **options) -> int:
    method, path = address.split(" ")
    for part in ("name", *(name for name in path.replace("}", "{").split("{")[1::2])):
        path = path.replace(f"{{{part}}}", "987654")
    return who.request(method, path, **({"json": {}} if method != "GET" else {}), **options).status_code


def answers(who: TestClient, which: set[str], expected: int) -> dict[str, int]:
    """The ones that answered something else."""
    got = {address: call(who, address) for address in sorted(which)}
    return {address: status for address, status in got.items() if status != expected}


def test_the_lists_are_about_addresses_that_exist():
    assert len(EVERYTHING) > 100, "the addresses weren't found, so the tests below would check nothing"
    for which in (PUBLIC, DEVICE, OWING_A_PASSWORD, OWNERS, ADMINS):
        assert which <= EVERYTHING, which - EVERYTHING


def test_without_signing_in_everything_else_is_refused(server):  # noqa: F811
    assert answers(client(), EVERYTHING - PUBLIC, 401) == {}


def test_a_member_is_refused_what_owners_and_admins_do(server):  # noqa: F811
    member = add_member(server)
    assert answers(member, OWNERS, 403) == {}
    # "Not found", so they don't even learn that it's there.
    assert answers(member, ADMINS, 404) == {}
    assert member.get("/auth/me").status_code == 200


# What someone who may only look can still change: things about themselves. A new address isn't here,
# so it's closed to them. Adding one is a decision: does it change anything that others see?
VIEWERS_TOO = {
    "DELETE /auth/email/change", "DELETE /bad-day", "DELETE /breach-watch/code", "DELETE /breach-watch/{watch_id}", "DELETE /guides/{guide}",
    "DELETE /helping/{link_id}", "POST /helping",  # another home, never this one
    "PATCH /auth/me", "PATCH /breach-watch/{watch_id}", "POST /account/export", "POST /account/leave", "POST /auth/email/change",
    "POST /auth/email/change/confirm", "POST /auth/email/confirm", "POST /auth/email/send-code", "POST /auth/sign-out-others",
    "POST /auth/two-step/disable", "POST /auth/two-step/enable", "POST /auth/two-step/recovery-codes", "POST /auth/two-step/start",
    "POST /breach-watch", "POST /breach-watch/code", "POST /email/preview", "POST /email/test", "POST /feedback",
    "POST /reminders/dismiss", "POST /reminders/restore", "POST /reminders/restore-all", "POST /reminders/snooze",
    "POST /usage", "POST /usage/pages", "PUT /bad-day", "PUT /email/settings", "PUT /guides/{guide}",
}


def add_viewer(server):
    token = server["owner"].post("/invites", json={"role": "viewer"}).json()["token"]
    viewer = client()
    accepted = viewer.post("/invites/accept", json={"token": token, "name": "Vera Viewer", "email": "vera@example.com", "password": PASSWORD})
    assert accepted.status_code == 201 and accepted.json()["role"] == "viewer"
    return viewer


def test_a_viewer_changes_nothing_but_their_own_settings(server):  # noqa: F811
    viewer, changes = add_viewer(server), {address for address in MEMBERS if not address.startswith("GET ")}
    assert VIEWERS_TOO <= changes, VIEWERS_TOO - changes
    assert answers(viewer, changes - VIEWERS_TOO, 403) == {}
    assert answers(viewer, OWNERS, 403) == {}
    assert answers(viewer, ADMINS, 404) == {}
    # And no more than that is closed: they aren't refused what's their own, or looking.
    mine = {address: call(viewer, address) for address in sorted(VIEWERS_TOO - {"POST /account/leave"})}
    assert 403 not in mine.values() and 401 not in mine.values(), mine


def test_a_viewer_sees_what_a_member_sees(server):  # noqa: F811
    viewer, member = add_viewer(server), add_member(server)
    looks = sorted(address for address in MEMBERS if address.startswith("GET "))
    assert {address: call(viewer, address) for address in looks} == {address: call(member, address) for address in looks}


def test_a_viewer_is_refused_through_the_whole_site_too(server, tmp_path):  # noqa: F811
    """There the addresses start with /api, which mustn't open or close anything else."""
    (tmp_path / "index.html").write_text("<title>x</title>")
    site = TestClient(create_app(tmp_path, auto_backup=False), headers=CSRF_HEADERS, cookies=add_viewer(server).cookies)
    assert site.post("/api/risks", json={"title": "x", "description": "x"}).status_code == 403
    assert "only" not in site.post("/api/risks", json={}).json()["detail"] and "Ask an owner" in site.post("/api/risks", json={}).json()["detail"]
    assert site.patch("/api/auth/me", json={"name": "Vera V"}).status_code == 200
    assert site.get("/api/risks").status_code == 200


def test_becoming_a_viewer_takes_effect_at_once(server):  # noqa: F811
    member = add_member(server)
    risk = {"title": "x", "description": "x", "likelihood": "low", "impact": "low", "status": "open"}
    assert member.post("/risks", json=risk).status_code == 201
    number = member.get("/auth/me").json()["id"]
    assert server["owner"].patch(f"/users/{number}", json={"role": "viewer"}).status_code == 200
    assert member.post("/risks", json=risk).status_code == 403
    me = server["owner"].get("/auth/me").json()["id"]
    assert server["owner"].patch(f"/users/{me}", json={"role": "viewer"}).status_code == 422, "the last owner stays one"


def test_an_owner_isnt_an_admin(server):  # noqa: F811
    assert manage.set_admin(OWNER["email"], False) == 0
    assert answers(server["owner"], ADMINS, 404) == {}
    assert server["owner"].get("/users").status_code == 200


def test_a_temporary_password_opens_nothing_until_its_replaced(server):  # noqa: F811
    new = {"name": "Nia New", "email": "nia@example.com", "temporary_password": "temporary pass 123", "role": "owner"}
    assert server["owner"].post("/users", json=new).status_code == 201
    nia = client()
    assert nia.post("/auth/login", json={"email": new["email"], "password": new["temporary_password"]}).status_code == 200
    assert answers(nia, MEMBERS | OWNERS | ADMINS, 403) == {}
    assert nia.get("/auth/me").status_code == 200


def test_no_other_site_can_change_anything_in_someones_name(server):  # noqa: F811
    """Another site can make a browser send the cookie, but not this header."""
    elsewhere = TestClient(app, cookies=server["owner"].cookies)
    assert elsewhere.get("/auth/me").status_code == 200
    changes = {address for address in EVERYTHING if not address.startswith("GET ")}
    assert answers(elsewhere, changes, 403) == {}
    assert server["owner"].get("/auth/me").status_code == 200


def test_looking_never_signs_anyone_in_or_changes_who_they_are(server):  # noqa: F811
    """A link on another site can make a browser GET any of these."""
    mine = dict(server["owner"].cookies)
    for address in sorted(address for address in EVERYTHING if address.startswith("GET ")):
        call(server["owner"], address)
    assert dict(server["owner"].cookies) == mine
    assert server["owner"].get("/auth/me").json()["email"] == OWNER["email"]
