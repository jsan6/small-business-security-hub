"""Doors on a server: only one you proved is yours, at that exact address, and proved again every time.

Nothing here touches the internet. The only real connections are to this
computer itself (127.0.0.1), to a door the test opens.
"""

import re
import errno
import socket
import threading
from datetime import timedelta

import pytest
from sqlalchemy import select, text

from app import domains_api, models, server_doors, tenancy
from app.database import SessionLocal
from app.domain_network import FetchFailed, LookupFailed, RawResponse
from app.main import app
from tests.conftest import BACKEND_DIR, owner_db
from tests.test_domain_checks import DOMAIN, PUBLIC_IP, FakeNetwork, actions, add, verified
from tests.test_domain_checks import owner  # noqa: F401

YES = {"this_server_is_mine": True}


class FakeServer(FakeNetwork):
    """The domain checks' made-up internet, with doors."""

    def __init__(self):
        super().__init__()
        self.doors: dict[int, str] = {80: "open", 443: "open"}
        self.knocked: list[tuple[str, int]] = []
        self.pauses = 0

    def knock(self, address, door):
        self.knocked.append((address, door))
        return self.doors.get(door, "closed")

    def pause(self):
        self.pauses += 1

    def put_file(self, domain, scheme="https", status=200, headers=None, body=None):
        content = f"{domain['verification_record']}\n".encode() if body is None else body
        self.pages[(scheme, domain["name"], server_doors.FILE)] = RawResponse(status, headers or {"server": "nginx"}, content)


@pytest.fixture
def network():
    fake = FakeServer()
    app.dependency_overrides[domains_api.get_domain_network] = lambda: fake
    app.dependency_overrides[domains_api.get_server_network] = lambda: fake
    yield fake
    app.dependency_overrides.pop(domains_api.get_domain_network, None)
    app.dependency_overrides.pop(domains_api.get_server_network, None)


@pytest.fixture
def server(owner, network):  # noqa: F811
    """A verified domain whose server has the file."""
    domain = verified(owner, network)
    network.put_file(domain)
    return domain


def check(client, domain, body=YES):
    return client.post(f"/domains/{domain['id']}/doors", json=body)


def later(**ago):
    with SessionLocal() as db, tenancy.unscoped(db):
        for row in db.scalars(select(models.ServerDoorCheck)):
            if row.started_at:
                row.started_at -= timedelta(**ago)
        db.commit()


# -----------------------------------------
# From a yes to results
# -----------------------------------------

def test_from_the_yes_to_the_results(owner, network, server):  # noqa: F811
    before = owner.get(f"/domains/{server['id']}/doors").json()
    assert before["found"] is None and before["again_in"] == 0 and before["should_be_open"] == [80, 443]
    network.doors |= {5432: "open", 22: "silent"}
    found = check(owner, server).json()
    assert found["found"]["open"] == [80, 443, 5432] and found["found"]["unexpected"] == [5432]
    assert (found["found"]["address"], found["found"]["answered"]) == (PUBLIC_IP, True)
    # Each door on the list once, one after the other, at the address that has the file.
    assert network.knocked == [(PUBLIC_IP, door) for door in server_doors.DOORS]
    assert network.pauses == len(server_doors.DOORS) - 1
    assert 3500 < found["again_in"] <= 3600
    assert "domain.doors" in actions()


@pytest.mark.parametrize("body", [{}, {"this_server_is_mine": False}, {**YES, "address": "8.8.8.8"}, {**YES, "doors": [25]}])
def test_nothing_without_a_yes(owner, network, server, body):  # noqa: F811
    assert check(owner, server, body).status_code == 422 and network.knocked == []


# -----------------------------------------
# Is it yours?
# -----------------------------------------

def test_a_domain_that_isnt_verified(owner, network):  # noqa: F811
    domain = add(owner)
    network.put_file(domain)
    assert check(owner, domain).status_code == 403 and network.knocked == []


def test_a_dns_record_alone_isnt_enough(owner, network):  # noqa: F811
    """A name can point at anyone's server."""
    domain = verified(owner, network)
    refused = check(owner, domain)
    assert refused.status_code == 422 and server_doors.FILE in refused.json()["detail"] and network.knocked == []
    assert check(owner, domain).status_code == 422  # not one door was tried: no hour to wait


@pytest.mark.parametrize("name,change", [
    ("another code", {"body": b"securityhub-verify=00000000000000000000000000000000"}),
    ("a page that mentions the code", {"body": None, "status": 404}),
    ("a redirect", {"status": 302, "headers": {"location": "https://elsewhere.com/"}}),
    ("empty", {"body": b""}),
])
def test_a_file_that_proves_nothing(owner, network, server, name, change):  # noqa: F811
    network.put_file(server, **change)
    assert check(owner, server).status_code == 422 and network.knocked == [], name


def test_a_page_around_the_code_proves_nothing(owner, network, server):  # noqa: F811
    network.put_file(server, body=f"Not found: {server['verification_record']}".encode())
    assert check(owner, server).status_code == 422 and network.knocked == []


def test_the_file_is_read_at_the_address_that_is_checked(owner, network, server):  # noqa: F811
    network.requests.clear()
    check(owner, server)
    assert {request["address"] for request in network.requests} == {address for address, _ in network.knocked} == {PUBLIC_IP}
    assert {request["path"] for request in network.requests} == {server_doors.FILE}


def test_without_https_the_file_counts_too(owner, network, server):  # noqa: F811
    network.pages[("https", DOMAIN, server_doors.FILE)] = FetchFailed("no https")
    network.put_file(server, scheme="http")
    assert check(owner, server).status_code == 200


@pytest.mark.parametrize("headers", [
    {"server": "cloudflare"}, {"cf-ray": "abc"}, {"via": "1.1 x.CloudFront.net"}, {"server": "Vercel"},
    {"x-github-request-id": "1"}, {"server": "Netlify"}, {"x-served-by": "cache-ams"},
])
def test_an_address_many_websites_share_is_refused(owner, network, server, headers):  # noqa: F811
    network.put_file(server, headers=headers)
    refused = check(owner, server)
    assert refused.status_code == 422 and "many websites share" in refused.json()["detail"] and network.knocked == []


def test_one_address_that_is_shared_over_http_only(owner, network, server):  # noqa: F811
    network.put_file(server, scheme="http", headers={"server": "cloudflare"}, status=301)
    assert check(owner, server).status_code == 422 and network.knocked == []


def test_its_proved_again_every_time(owner, network, server):  # noqa: F811
    assert check(owner, server).status_code == 200
    later(hours=2)
    network.knocked.clear()
    network.pages.pop(("https", DOMAIN, server_doors.FILE))
    assert check(owner, server).status_code == 422 and network.knocked == []
    network.put_file(server)
    network.txt_records[DOMAIN] = []
    assert check(owner, server).status_code == 409 and network.knocked == []
    assert owner.get("/domains").json()[0]["verified_at"] is None
    assert check(owner, server).status_code == 403


def test_when_dns_doesnt_answer_nothing_is_checked_and_nothing_is_lost(owner, network, server):  # noqa: F811
    network.txt_records[DOMAIN] = LookupFailed("timeout")
    assert check(owner, server).status_code == 503 and network.knocked == []
    assert owner.get("/domains").json()[0]["verified_at"] is not None


@pytest.mark.parametrize("addresses", [
    ["192.168.0.1"], ["127.0.0.1"], ["10.0.0.4"], ["169.254.169.254"], [PUBLIC_IP, "10.0.0.4"], ["::1"], ["2606:4700::1111"], [],
])
def test_only_a_public_address(owner, network, server, addresses):  # noqa: F811
    network.hosts[DOMAIN] = addresses
    assert check(owner, server).status_code == 422 and network.knocked == []


@pytest.mark.parametrize("address", ["127.0.0.1", "192.168.0.1", "10.0.0.1", "169.254.169.254", "::1", "::ffff:10.0.0.1", "localhost", ""])
def test_the_last_check_before_a_connection(address, monkeypatch):
    monkeypatch.setattr(socket, "create_connection", lambda *_a, **_k: pytest.fail("it connected"))
    with pytest.raises(ValueError):
        server_doors.ServerNetwork().knock(address, 443)


@pytest.mark.parametrize("error,means", [
    (ConnectionRefusedError(errno.ECONNREFUSED, ""), "closed"), (ConnectionResetError(errno.ECONNRESET, ""), "closed"),
    (TimeoutError(), "silent"), (OSError(errno.EHOSTUNREACH, ""), "silent"),
    (OSError(errno.ENETUNREACH, ""), None), (OSError(errno.ENETDOWN, ""), None), (OSError(errno.EMFILE, ""), None),
])
def test_what_a_failed_connection_means(monkeypatch, error, means):
    def fails(*_a, **_k):
        raise error

    monkeypatch.setattr(socket, "create_connection", fails)
    if means:
        assert server_doors.ServerNetwork().knock(PUBLIC_IP, 443) == means
    else:
        with pytest.raises(server_doors.CouldntConnect):
            server_doors.ServerNetwork().knock(PUBLIC_IP, 443)


def test_our_own_error_is_never_a_result(owner, network, server, monkeypatch):  # noqa: F811
    def knock(address, door):
        raise server_doors.CouldntConnect()

    monkeypatch.setattr(network, "knock", knock)
    refused = check(owner, server)
    assert refused.status_code == 503 and "says nothing about" in refused.json()["detail"]
    assert owner.get(f"/domains/{server['id']}/doors").json()["found"] is None


@pytest.mark.parametrize("door", [25, 9100, 0, 65536])
def test_never_a_door_that_isnt_on_the_list(door, monkeypatch):
    monkeypatch.setattr(socket, "create_connection", lambda *_a, **_k: pytest.fail("it connected"))
    with pytest.raises(ValueError):
        server_doors.ServerNetwork().knock(PUBLIC_IP, door)


def test_a_real_connection_sends_nothing():
    """To this computer itself, and nothing else."""
    received = []
    with socket.create_server(("127.0.0.1", 0)) as listening:
        listening.settimeout(5)
        door = listening.getsockname()[1]

        def answer():
            connection, _ = listening.accept()
            with connection:
                connection.settimeout(5)
                received.append(connection.recv(100))

        thread = threading.Thread(target=answer)
        thread.start()
        assert server_doors.ServerNetwork()._connect("127.0.0.1", door) == "open"
        thread.join(10)
    assert received == [b""]
    assert server_doors.ServerNetwork()._connect("127.0.0.1", door) == "closed"


# -----------------------------------------
# Not too often, and by whom
# -----------------------------------------

def test_once_an_hour(owner, network, server):  # noqa: F811
    check(owner, server)
    network.knocked.clear()
    refused = check(owner, server)
    assert refused.status_code == 429 and int(refused.headers["Retry-After"]) > 3500
    later(minutes=59)
    assert check(owner, server).status_code == 429 and network.knocked == []
    later(minutes=2)
    assert check(owner, server).status_code == 200


def test_the_hour_is_taken_before_the_server_is_touched(owner, network, server, monkeypatch):  # noqa: F811
    seen = []
    monkeypatch.setattr(network, "knock", lambda _address, door: seen.append(check(owner, server).status_code) or "closed" if door == 21 else "closed")
    assert check(owner, server).status_code == 200 and seen == [429]


def test_two_clicks_at_the_same_moment_are_one_check(owner, network, server):  # noqa: F811
    """Both got past the first look at the clock: only one of them may go on."""
    now = models.utc_now()
    with owner_db() as db:
        assert server_doors.claim(db, server["id"], 1, now) is True
        db.commit()
        assert server_doors.claim(db, server["id"], 1, now) is False
        assert server_doors.claim(db, server["id"], 1, now + timedelta(minutes=61)) is True


def test_a_check_that_breaks_still_counts(owner, network, server, monkeypatch):  # noqa: F811
    monkeypatch.setattr(network, "knock", lambda *_args: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        check(owner, server)
    monkeypatch.undo()
    assert check(owner, server).status_code == 429


def test_trying_to_prove_it_has_a_limit(owner, network):  # noqa: F811
    domain = verified(owner, network)
    codes = {check(owner, domain).status_code for _ in range(25)}
    assert codes == {422, 429} and network.knocked == []


def test_members_and_other_workspaces(owner, network, server):  # noqa: F811
    from tests.conftest import make_client

    owner.post("/users", json={"name": "M", "email": "m@example.com", "temporary_password": "temporary pass 123"})
    with make_client() as member:
        member.post("/auth/login", json={"email": "m@example.com", "password": "temporary pass 123"})
        member.post("/auth/change-password", json={"current_password": "temporary pass 123", "new_password": "a long and unusual one"})
        url = f"/domains/{server['id']}/doors"
        assert member.get("/domains").status_code == 200
        assert [member.get(url).status_code, member.post(url, json=YES).status_code,
                member.patch(url, json={"should_be_open": []}).status_code] == [403] * 3
    assert network.knocked == []
    assert owner.get("/domains/999/doors").status_code == 404


# -----------------------------------------
# What should be open
# -----------------------------------------

def test_this_server_only_443(owner, network, server):  # noqa: F811
    url = f"/domains/{server['id']}/doors"
    assert owner.patch(url, json={"should_be_open": [443]}).status_code == 409  # nothing checked yet
    check(owner, server)
    assert owner.patch(url, json={"should_be_open": [443]}).json()["found"]["unexpected"] == [80]
    later(hours=2)
    assert check(owner, server).json()["found"]["unexpected"] == [80]  # remembered
    assert owner.patch(url, json={"should_be_open": [80, 443]}).json()["found"]["unexpected"] == []
    assert owner.patch(url, json={"should_be_open": [25]}).status_code == 422


def bell(client):
    return [item for item in client.get("/reminders").json()["items"] if item["kind"] == "network_door"]


def test_the_bell_says_it_once_for_each_door(owner, network, server):  # noqa: F811
    network.doors[5432] = "open"
    check(owner, server)
    (item,) = bell(owner)
    assert item["title"] == f"{DOMAIN} has a door open: a database" and item["page"] == "Domain check"
    owner.post("/reminders/dismiss", json={"key": item["key"]})
    later(hours=2)
    network.doors[22] = "open"
    check(owner, server)
    assert [item["title"] for item in bell(owner)] == [f"{DOMAIN} has a door open: remote sign-in (SSH)"]
    owner.patch(f"/domains/{server['id']}/doors", json={"should_be_open": [22, 80, 443]})
    assert bell(owner) == []


def test_results_are_encrypted_and_go_with_the_domain(owner, network, server):  # noqa: F811
    network.doors[5432] = "open"
    check(owner, server)
    with owner_db() as db:
        stored = str(db.execute(text("SELECT results FROM server_door_checks")).scalar_one())
        assert "shd1." in stored and PUBLIC_IP not in stored and "open" not in stored
    assert owner.delete(f"/domains/{server['id']}").status_code == 204
    with owner_db() as db:
        assert db.execute(text("SELECT count(*) FROM server_door_checks")).scalar_one() == 0


def test_the_page_has_words_for_every_kind_of_door():
    words = (BACKEND_DIR.parent / "frontend" / "src" / "data" / "serverDoors.ts").read_text(encoding="utf-8")
    assert set(re.findall(r"^  (\w+): \{$", words, re.M)) == set(server_doors.DOORS.values())


# -----------------------------------------
# Removing the domain
# -----------------------------------------

def test_removing_the_domain_removes_what_was_found(owner, network, server):  # noqa: F811
    network.doors[5432] = "open"
    assert check(owner, server).json()["found"]["unexpected"] == [5432]
    assert "5432" in owner.get("/reminders").text
    assert owner.delete(f"/domains/{server['id']}").status_code == 204
    with SessionLocal() as db, tenancy.unscoped(db):
        assert not list(db.scalars(select(models.ServerDoorCheck)))
    assert "5432" not in owner.get("/reminders").text


def test_removing_the_domain_during_its_check(owner, network, server):  # noqa: F811
    def pause():
        if network.knocked == [(PUBLIC_IP, next(iter(server_doors.DOORS)))]:
            assert owner.delete(f"/domains/{server['id']}").status_code == 204

    network.pause = pause
    assert check(owner, server).status_code == 404
    with SessionLocal() as db, tenancy.unscoped(db):
        assert not list(db.scalars(select(models.ServerDoorCheck)))
