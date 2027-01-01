"""Watching a certificate: only for a domain that's proved, off until asked for, and only on this computer here."""

import socket
import ssl
import threading
from datetime import datetime, timedelta, timezone

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from sqlalchemy import select

from app import certificate_watch, database, domain_network, models
from app.domain_network import CertificateInvalid, DomainNetwork, FetchFailed, LookupFailed
from tests import test_domain_checks as domains
from tests.conftest import make_client, owner_db
from tests.test_domain_checks import DOMAIN, MEMBER, network, owner, two_workspaces  # noqa: F401

DAY = timedelta(days=1)


def soon(days):
    return datetime.now(timezone.utc).replace(microsecond=0) + days * DAY + timedelta(hours=1)


class Sites(domains.FakeNetwork):
    """Also answers with a certificate's date, and remembers who asked where."""

    def __init__(self):
        super().__init__()
        self.expires, self.looked = soon(90), []

    def certificate_expires(self, address, host):
        self.looked.append((address, host))
        if isinstance(self.expires, Exception):
            raise self.expires
        return self.expires


@pytest.fixture
def network():  # noqa: F811
    from app import domains_api
    from app.main import app

    fake = Sites()
    app.dependency_overrides[domains_api.get_domain_network] = lambda: fake
    yield fake
    app.dependency_overrides.pop(domains_api.get_domain_network, None)


def turn(client, domain, on=True):
    return client.put(f"/domains/{domain['id']}/certificate-watch", json={"on": on})


def watched(client):
    return client.get("/domains").json()[0]["certificate_watch"]


def later(**time):
    """As if that long had passed."""
    with owner_db() as db:
        for watch in db.scalars(select(models.CertificateWatch)):
            watch.next_at = watch.next_at and watch.next_at - timedelta(**time)
        db.commit()


@pytest.fixture
def mine(owner, network):  # noqa: F811
    domain = domains.verified(owner, network)
    assert watched(owner) is None and certificate_watch.run_due(network) == 0 and network.looked == []
    assert turn(owner, domain).json()["certificate_watch"] == {"checked_at": None, "expires_at": None, "problem": None}
    return domain


def test_it_looks_once_a_week_and_every_day_in_the_last_month(owner, network, mine):  # noqa: F811
    assert certificate_watch.run_due(network) == 1
    assert network.looked == [(domains.PUBLIC_IP, DOMAIN)] and network.requests == []  # no page asked for
    assert watched(owner)["expires_at"][:10] == str(network.expires.date()) and watched(owner)["problem"] is None
    assert certificate_watch.run_due(network) == 0
    later(days=6, hours=23)
    assert certificate_watch.run_due(network) == 0
    network.expires = soon(20)
    later(hours=1)
    assert certificate_watch.run_due(network) == 1
    later(hours=23)
    assert certificate_watch.run_due(network) == 0
    later(hours=1)
    assert certificate_watch.run_due(network) == 1


def test_the_bell_follows_the_newest_look(owner, network, mine):  # noqa: F811
    network.pages[("https", DOMAIN, "/")] = domains.RawResponse(200, {}, b"", soon(5))
    domains.scan(owner, mine)
    assert domains._certificate_reminders(owner)[0]["severity"] == "urgent"
    certificate_watch.run_due(network)  # renewed since
    assert domains._certificate_reminders(owner) == []
    network.expires = soon(15)
    later(days=7)
    certificate_watch.run_due(network)
    (found,) = domains._certificate_reminders(owner)
    assert found["severity"] == "warning" and "expires in 15 days" in found["title"]


def test_an_invalid_one_is_urgent_and_no_answer_isnt_called_expired(owner, network, mine):  # noqa: F811
    certificate_watch.run_due(network)
    good = watched(owner)["expires_at"]
    network.expires = FetchFailed("Couldn't connect")
    later(days=7)
    certificate_watch.run_due(network)
    assert watched(owner)["problem"] == "no_answer" and watched(owner)["expires_at"] == good
    assert domains._certificate_reminders(owner) == []
    network.expires = CertificateInvalid("certificate has expired")
    later(days=1)
    certificate_watch.run_due(network)
    (found,) = domains._certificate_reminders(owner)
    assert found["severity"] == "urgent" and "isn't valid" in found["title"]
    network.expires = soon(90)
    later(days=1)
    certificate_watch.run_due(network)
    assert domains._certificate_reminders(owner) == [] and watched(owner)["problem"] is None


def test_without_the_record_it_stops_and_says_so(owner, network, mine):  # noqa: F811
    network.txt_records[DOMAIN] = LookupFailed("no answer")
    assert certificate_watch.run_due(network) == 1 and network.looked == []
    assert watched(owner) is not None  # DNS didn't answer: that proves nothing
    network.txt_records[DOMAIN] = ["something else"]
    later(days=1)
    certificate_watch.run_due(network)
    domain = owner.get("/domains").json()[0]
    assert network.looked == [] and domain["certificate_watch"] is None and domain["verified_at"] is None
    assert domains.actions()[-1] == "domain.verification_lost"
    assert turn(owner, mine).status_code == 403


def test_losing_the_proof_by_hand_stops_it_too(owner, network, mine):  # noqa: F811
    network.txt_records[DOMAIN] = []
    assert owner.post(f"/domains/{mine['id']}/verify").status_code == 422
    assert watched(owner) is None and certificate_watch.run_due(network) == 0


def test_a_private_address_is_never_connected_to(owner, network, mine):  # noqa: F811
    network.hosts[DOMAIN] = ["192.168.1.10"]
    certificate_watch.run_due(network)
    assert network.looked == [] and watched(owner)["problem"] == "refused"


def test_only_for_a_proved_domain_and_only_for_owners(owner, network):  # noqa: F811
    domain = domains.add(owner)
    assert turn(owner, domain).status_code == 403
    network.publish_record(domain)
    owner.post(f"/domains/{domain['id']}/verify")
    assert owner.post("/users", json=MEMBER).status_code == 201
    with make_client() as member:
        member.post("/auth/login", json={"email": MEMBER["email"], "password": MEMBER["temporary_password"]})
        member.post("/auth/change-password", json={"current_password": MEMBER["temporary_password"], "new_password": "a whole new passphrase 9"})
        assert turn(member, domain).status_code == 403
    assert turn(owner, domain).status_code == turn(owner, domain).status_code == 200
    assert turn(owner, domain, on=False).json()["certificate_watch"] is None
    assert domains.actions().count("domain.certificate_watch") == 2  # asking twice is one change
    assert turn(owner, domain).status_code == 200
    assert owner.delete(f"/domains/{domain['id']}").status_code == 204
    assert certificate_watch.run_due(network) == 0


def test_one_that_goes_wrong_doesnt_stop_the_others(owner, network, mine, monkeypatch):  # noqa: F811
    other = domains.verified(owner, network, "second-shop.com")
    network.hosts["second-shop.com"] = [domains.PUBLIC_IP]
    turn(owner, other)
    real = network.certificate_expires
    monkeypatch.setattr(network, "certificate_expires", lambda address, host: 1 / 0 if host == DOMAIN else real(address, host))
    certificate_watch.run_due(network)
    assert [host for _, host in network.looked] == ["second-shop.com"]


def test_each_workspace_has_its_own(two_workspaces, network, monkeypatch):  # noqa: F811
    from app.database import get_db
    from app.main import app

    a, b, in_a, in_b = two_workspaces
    session = next(app.dependency_overrides[get_db]())
    monkeypatch.setattr(database, "SessionLocal", lambda: type(session)(bind=session.get_bind(), autoflush=False))
    network.publish_record(in_a)
    assert a.post(f"/domains/{in_a['id']}/verify").status_code == 200
    assert turn(b, in_a).status_code == 404 and turn(b, in_b).status_code == 403
    assert turn(a, in_a).status_code == 200
    assert certificate_watch.run_due(network) == 1
    assert watched(a)["expires_at"] and watched(b) is None
    assert turn(b, in_a, on=False).status_code == 404 and watched(a)


# -----------------------------------------
# A real connection, to this computer only
# -----------------------------------------

@pytest.fixture
def server(tmp_path, monkeypatch):
    """A secure server on 127.0.0.1 with a certificate made here, and a way to trust it."""
    def start(days, name=DOMAIN):
        key = ec.generate_private_key(ec.SECP256R1())
        who, until = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)]), soon(days)
        made = (x509.CertificateBuilder().subject_name(who).issuer_name(who).public_key(key.public_key())
                .serial_number(x509.random_serial_number()).not_valid_before(until - 400 * DAY).not_valid_after(until)
                .add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), critical=False)
                .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
                .add_extension(x509.KeyUsage(True, False, False, False, False, True, True, False, False), critical=True)
                .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
                .sign(key, hashes.SHA256()))
        file = tmp_path / "made.pem"
        file.write_bytes(made.public_bytes(serialization.Encoding.PEM) + key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(file)
        listening = socket.create_server(("127.0.0.1", 0))
        opened.append(listening)

        def answer():
            try:
                with listening.accept()[0] as one, context.wrap_socket(one, server_side=True) as secure:
                    try:
                        heard.append(secure.recv(100))
                    except OSError:  # hung up, without a word
                        heard.append(b"")
            except OSError:
                pass
        threading.Thread(target=answer, daemon=True).start()
        monkeypatch.setitem(domain_network.DEFAULT_PORTS, "https", listening.getsockname()[1])
        real = ssl.create_default_context
        monkeypatch.setattr(domain_network.ssl, "create_default_context", lambda: real(cafile=str(file)))
        return until

    opened, heard = [], []
    start.heard = heard
    yield start
    for one in opened:
        one.close()


def test_a_real_certificates_date_and_no_request(server):
    until = server(12)
    assert DomainNetwork().certificate_expires("127.0.0.1", DOMAIN) == until
    for _ in range(100):
        if server.heard:
            break
        threading.Event().wait(0.02)
    assert server.heard == [b""]  # closed without asking for anything


@pytest.mark.parametrize("days, name", [(-2, DOMAIN), (50, "somebody-else.com")])
def test_an_expired_one_or_one_for_another_name_isnt_valid(server, days, name):
    server(days, name)
    with pytest.raises(CertificateInvalid):
        DomainNetwork().certificate_expires("127.0.0.1", DOMAIN)


def test_nobody_answering(server):
    server(50)
    domain_network.DEFAULT_PORTS["https"] = 1
    with pytest.raises(FetchFailed) as found:
        DomainNetwork().certificate_expires("127.0.0.1", DOMAIN)
    assert not isinstance(found.value, CertificateInvalid)
