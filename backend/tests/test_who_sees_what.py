"""The table "Who can see what" on the Account page says what the server really does.

It's in frontend/src/data/whoSeesWhat.json. Here an owner, a member and a family
helper really sign in and try to see and change what SOMEONE ELSE in the home added.
What happens makes the table, and the file must say the same. To print the table
the server makes: python -m pytest tests/test_who_sees_what.py -k matches
"""

import json
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path

import pytest

from app import models
from tests.test_helpers import as_home, helping, no_tries_left_over  # noqa: F401  (a fixture)
from tests.test_network import places  # noqa: F401
from tests.test_who_may_call import ADMINS, DEVICE, EVERYTHING, MEMBERS, OWING_A_PASSWORD, OWNERS, PUBLIC

FILE = Path(__file__).resolve().parents[2] / "frontend/src/data/whoSeesWhat.json"


@dataclass
class Row:
    # Addresses that show it. The text that gives away whose thing it is: {who} is "Owner" or "Member".
    # Without one, opening it at all is seeing it.
    reads: tuple[str, ...]
    mark: str | None = None
    # What someone tries to change: (method, address, body). {owner} and {member}: the number of their thing.
    change: tuple[str, str, dict] | None = None
    # Each one's own thing: how it's added.
    add: tuple[str, str, dict] | None = None
    also: tuple[str, ...] = field(default=())  # shown on the same page, for the same people


ROWS = {
    "score": Row(("/overview", "/dashboard", "/wrapped")),
    "things": Row(("/assets",), "{who} thing", ("PATCH", "/assets/{id}", {"notes": "x"}),
                  ("POST", "/assets", {"name": "{who} thing", "asset_type": "Laptop", "criticality": "low", "status": "active"}), ("/assets/{asset_id}",)),
    "answers": Row(("/assessments",), "{who} answer", ("PATCH", "/assessments/{id}", {"notes": "x"}),
                   ("POST", "/assessments", {"control_key": "{key}", "title": "{who} answer", "status": "in_place", "evidence_status": "not_provided"})),
    "risks": Row(("/risks",), "{who} risk", ("PATCH", "/risks/{id}", {"description": "x"}),
                 ("POST", "/risks", {"title": "{who} risk", "description": "Made up", "likelihood": "low", "impact": "low", "status": "open"})),
    "todos": Row(("/remediation",), "{who} to-do", ("PATCH", "/remediation/{id}", {"description": "x"}),
                 ("POST", "/remediation", {"title": "{who} to-do", "description": "{who} private words", "priority": "low", "status": "todo"})),
    "computers": Row(("/devices", "/domains"), None, ("PATCH", "/devices/{computer}", {"name": "New name"})),
    "phones": Row(("/mobile-devices",), "{who} phone", ("PATCH", "/mobile-devices/{id}", {"name": "{who} phone again"}),
                  ("POST", "/mobile-devices", {"name": "{who} phone", "kind": "iphone"}), ("/mobile-devices/checks",)),
    "accounts": Row(("/online-accounts",), "{who} bank", ("PATCH", "/online-accounts/{id}", {"name": "{who} bank again"}),
                    ("POST", "/online-accounts", {"kind": "bank", "name": "{who} bank"})),
    "network": Row(("/network",), None, ("PATCH", "/network", {"answers": {"guest": "yes"}})),
    "people": Row(("/users", "/sign-ins", "/audit", "/invites"), None, ("POST", "/invites", {"role": "member"})),
    "settings": Row(("/calendar", "/helpers"), None, ("PATCH", "/workspace", {"name": "New home name"}),
                    also=("/backups", "/questionnaire", "/leaving", "/usage/pages")),
    # Each one's own: nobody else, not even an owner.
    "private": Row(("/guides",), "{day}", ("PUT", "/guides/credit_freeze", {"done": [], "remind_on": None}),
                   ("PUT", "/guides/credit_freeze", {"done": [], "remind_on": "{day}"}),
                   ("/bad-day", "/bad-day/noticed", "/breach-watch", "/reminders", "/next-step", "/email/settings", "/email/preview.html", "/auth/email", "/auth/two-step", "/auth/sign-ins")),
}
# Nothing to show in a table about a home's own data.
LEFT_OUT = {
    "/workspace": "its name and kind, which everyone sees on every page",
    "/workspace/deletion": "whether it's about to be deleted",
    "/bad-day/who-knows": "the owners' names, for someone who was hacked to ask",
    "/helping": "the homes you help, not this one",
    "/helping/{link_id}": "what a helper sees: the third column",
    "/devices/install-command": "a command, no data",
    "/devices/{device_id}/update-command": "a command, no data",
    "/domains/{domain_id}/doors": "a part of a domain's page for owners",
}
NEEDS = {"/wrapped": {"month": f"{models.utc_now():%Y-%m}"}}
DAYS = {"Owner": 10, "Member": 20}


def day(who: str) -> str:
    return (models.utc_now().date() + timedelta(days=DAYS[who])).isoformat()


def filled(value, who: str):
    if isinstance(value, dict):
        return {key: filled(one, who) for key, one in value.items()}
    if not isinstance(value, str):
        return value
    return value.replace("{who}", who).replace("{key}", {"Owner": "PA-01", "Member": "PA-02"}[who]).replace("{day}", day(who))


@pytest.fixture
def table(places):  # noqa: F811
    """The table, as the server makes it."""
    home, other = as_home(places("a")), as_home(places("b"), "Helper house")
    clients = {"Owner": home.owner, "Member": home.member()}
    viewer = home.viewer()
    made = {}
    for name, row in ROWS.items():
        for who, client in clients.items():
            if row.add:
                method, path, body = row.add
                answer = client.request(method, path, json=filled(body, who))
                assert answer.status_code in (200, 201), (name, who, answer.text)
                made[name, who] = answer.json().get("id")
    home.agree()
    look = other.owner.get(f"/helping/{helping(home, other.owner)}")
    assert look.status_code == 200

    def sees(client, row, whose) -> bool:
        answers = [client.get(path, params=NEEDS.get(path)) for path in row.reads]
        assert {answer.status_code for answer in answers} <= {200, 403, 404}
        found = {answer.status_code == 200 and (row.mark is None or filled(row.mark, whose) in answer.text) for answer in answers}
        assert len(found) == 1, f"{row.reads} aren't for the same people, so they can't be one row"
        return found.pop()

    def changes(client, name, row, whose) -> bool:
        method, path, body = row.change
        path = path.replace("{id}", str(made.get((name, whose)))).replace("{computer}", str(home.device_id))
        answer = client.request(method, path, json=filled(body, whose))
        assert answer.status_code in (200, 201, 204, 403, 404), (name, answer.status_code, answer.text)
        return answer.status_code < 300

    def how_much(mine: bool, theirs: bool) -> str:
        return "all" if theirs else "own" if mine else "none"

    result = {}
    for name, row in ROWS.items():
        result[name] = {}
        for who, client in clients.items():
            someone_else = "Member" if who == "Owner" else "Owner"
            see = how_much(sees(client, row, who), sees(client, row, someone_else))
            if row.change is None:
                change = "none"
            elif name == "private":
                # The address has no number in it: it can only ever be your own. Theirs must still be as it was.
                assert changes(client, name, row, who)
                assert filled(row.mark, someone_else) in clients[someone_else].get(row.reads[0]).text
                change = "own"
                client.request(*row.add[:2], json=filled(row.add[2], who))
            else:
                change = how_much(changes(client, name, row, who), changes(client, name, row, someone_else))
            result[name][who.lower()] = {"see": see, "change": change}
        # The viewer: as much as a member sees of other people's things, and changes none of it.
        if name == "private":
            assert not sees(viewer, row, "Owner") and not sees(viewer, row, "Member")
            assert viewer.request(*row.add[:2], json=filled(row.add[2], "Member")).status_code == 200, "their own"
            assert filled(row.mark, "Member") in viewer.get(row.reads[0]).text
            result[name]["viewer"] = {"see": "own", "change": "own"}
        else:
            look_at = [sees(viewer, row, whose) for whose in clients]
            assert len(set(look_at)) == 1, name
            assert row.change is None or not any(changes(viewer, name, row, whose) for whose in clients), name
            assert row.add is None or viewer.request(*row.add[:2], json=filled(row.add[2], "Member")).status_code == 403, name
            result[name]["viewer"] = {"see": "all" if look_at[0] else "none", "change": "none"}
            if name == "accounts":  # one an owner put on the list for them
                me = viewer.get("/auth/status").json()["user"]["id"]
                theirs = home.owner.post("/online-accounts", json={"kind": "bank", "name": "Viewer bank", "user_id": me})
                assert theirs.status_code in (200, 201), theirs.text
                assert "Viewer bank" in viewer.get("/online-accounts").text
                assert viewer.patch(f"/online-accounts/{theirs.json()['id']}", json={"name": "Mine"}).status_code == 403
                result[name]["viewer"]["see"] = "own"
        # The helper: what the look shows, and nothing by any other way.
        helper = other.owner
        for whose in clients:
            if row.mark and name != "private":
                assert not sees(helper, row, whose), name
                assert not changes(helper, name, row, whose), name
        shown = look.json()["score"] is not None if name == "score" else bool(row.mark) and filled(row.mark, "Owner") in look.text
        if name == "todos":
            assert "Owner private words" not in look.text
        result[name]["helper"] = {"see": ("all" if name == "score" else "part") if shown else "none", "change": "none"}
    return result


def test_the_table_matches_what_the_server_does(table):
    assert json.loads(FILE.read_text()) == table, "whoSeesWhat.json should say:\n" + json.dumps(table, indent=2)


def test_everything_that_can_be_looked_at_is_in_the_table_or_left_out_on_purpose():
    """A new page fails here until someone decides which row says who sees it."""
    looked_at = {address.removeprefix("GET ") for address in MEMBERS | OWNERS if address.startswith("GET ")}
    in_table = {path for row in ROWS.values() for path in row.reads + row.also}
    assert in_table | set(LEFT_OUT) == looked_at
    assert not in_table & set(LEFT_OUT)
    for row in ROWS.values():  # one row, one kind of reader
        assert len({f"GET {path}" in OWNERS for path in row.reads + row.also}) == 1, row
    assert MEMBERS | OWNERS | PUBLIC | DEVICE | OWING_A_PASSWORD | ADMINS == EVERYTHING
