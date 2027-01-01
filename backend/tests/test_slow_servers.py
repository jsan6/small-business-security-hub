"""A web server that answers very slowly can't keep Security Hub busy: there's one limit for the whole answer.

Every server here is a pretend one on this computer (127.0.0.1).
"""

import datetime as dt
import ipaddress
import socket
import ssl
import threading
import time

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from app import domain_network, server_doors
from app.domain_network import DomainNetwork, FetchFailed

HOST = "slow.example.com"
LIMIT = 1.0
GIVES_UP = 20.0  # the pretend server stops by itself, so a broken limit fails instead of hanging

STATUS = b"HTTP/1.1 200 OK\r\n"
SLOW = {
    "first line": (b"HTTP/1.1 200 ", b"O"),
    "headers": (STATUS + b"X-Slow: ", b"a"),
    "page": (STATUS + b"Content-Length: 4000\r\n\r\n", b"a"),
    "page without a length": (STATUS + b"\r\n", b"a"),
}


class SlowServer:
    def __init__(self, start: bytes, then: bytes, tls: ssl.SSLContext | None = None):
        self.start, self.then, self.tls = start, then, tls
        self.sent = 0
        self.hung_up = threading.Event()  # set when the other side ended it, not when we gave up
        self.listening = socket.create_server(("127.0.0.1", 0))
        self.port = self.listening.getsockname()[1]
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()

    def serve(self):
        try:
            connection, _ = self.listening.accept()
            if self.tls:
                connection = self.tls.wrap_socket(connection, server_side=True)
            with connection:
                connection.recv(4096)
                connection.sendall(self.start)
                until = time.monotonic() + GIVES_UP
                while time.monotonic() < until:
                    connection.sendall(self.then)
                    self.sent += 1
                    time.sleep(0.05)
        except OSError:
            self.hung_up.set()


@pytest.fixture
def slow(monkeypatch):
    servers = []

    def start(scheme, first, then, tls=None):
        server = SlowServer(first, then, tls)
        servers.append(server)
        monkeypatch.setitem(domain_network.DEFAULT_PORTS, scheme, server.port)
        return server

    monkeypatch.setattr(domain_network, "ANSWER_TIMEOUT", LIMIT)
    yield start
    for server in servers:
        server.listening.close()


@pytest.fixture(scope="module")
def certificate(tmp_path_factory):
    """A made-up certificate for the pretend server, and a context that trusts only that one."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, HOST)])
    now = dt.datetime.now(dt.timezone.utc)
    made = (
        x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(days=1)).not_valid_after(now + dt.timedelta(days=30))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(HOST), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(key.public_key()), False)
        .add_extension(x509.KeyUsage(True, False, False, False, False, True, True, False, False), True)
        .sign(key, hashes.SHA256())
    )
    folder = tmp_path_factory.mktemp("certificate")
    (folder / "cert.pem").write_bytes(made.public_bytes(serialization.Encoding.PEM))
    (folder / "key.pem").write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(folder / "cert.pem", folder / "key.pem")
    return server, ssl.create_default_context(cafile=str(folder / "cert.pem"))


def refused_in_time(ask, server):
    began = time.monotonic()
    with pytest.raises(FetchFailed, match="took too long"):
        ask()
    took = time.monotonic() - began
    assert LIMIT * 0.9 < took < GIVES_UP / 2, took
    assert server.sent > 3  # it was answering all the time, so it wasn't the limit for a silent server
    assert server.hung_up.wait(GIVES_UP / 2)  # and it noticed that we left


@pytest.mark.parametrize("part", SLOW)
def test_a_slow_answer_ends_in_time(slow, part):
    server = slow("http", *SLOW[part])
    refused_in_time(lambda: DomainNetwork().request("127.0.0.1", HOST, "http", "/", 1000), server)


@pytest.mark.parametrize("part", SLOW)
def test_a_slow_encrypted_answer_ends_in_time(slow, certificate, monkeypatch, part):
    ours, theirs = certificate
    monkeypatch.setattr(domain_network.ssl, "create_default_context", lambda: theirs)
    server = slow("https", *SLOW[part], tls=ours)
    refused_in_time(lambda: DomainNetwork().request("127.0.0.1", HOST, "https", "/", 1000), server)


def test_a_slow_server_cant_hold_up_the_check_of_its_doors(slow, monkeypatch):
    """The proof that a server is yours is read from that server, before any door is tried."""
    server = slow("http", *SLOW["headers"])
    with socket.create_server(("127.0.0.1", 0)) as unused:
        nobody = unused.getsockname()[1]
    monkeypatch.setitem(domain_network.DEFAULT_PORTS, "https", nobody)
    monkeypatch.setattr(server_doors, "public_address", lambda network, host: "127.0.0.1")
    monkeypatch.setattr(server_doors, "_checkable", lambda address: True)
    began = time.monotonic()
    with pytest.raises(server_doors.NotProved):
        server_doors.proved_address(server_doors.ServerNetwork(), HOST, "code")
    assert time.monotonic() - began < GIVES_UP / 2
    assert server.sent > 3 and server.hung_up.wait(GIVES_UP / 2)


def test_a_quick_answer_leaves_no_timer_behind(slow):
    server = slow("http", STATUS + b"Content-Length: 5\r\n\r\nhello", b"")
    answer = DomainNetwork().request("127.0.0.1", HOST, "http", "/", 1000)
    assert (answer.status, answer.body) == (200, b"hello")
    assert not [t for t in threading.enumerate() if isinstance(t, threading.Timer) and not t.finished.is_set()]
    assert server.port


def test_the_limits_are_short():
    assert domain_network.READ_TIMEOUT <= domain_network.ANSWER_TIMEOUT <= 10
