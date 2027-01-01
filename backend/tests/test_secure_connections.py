"""Connections this server makes itself: email goes only to the real mail server, and only in secret.

Against real encrypted servers on this computer, with certificates made here.
"""

import socketserver
import ssl
import threading
from datetime import datetime, timedelta, timezone

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from app import domain_network, email_sender
from tests.test_sending_email import CODE, NAMES, PASSWORD, an_email, own_place, smtp  # noqa: F401  (own_place: fixture)


def certificate(folder, name="localhost", days=30):
    """A certificate that vouches for itself, and its private key, in one file."""
    key = ec.generate_private_key(ec.SECP256R1())
    who = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now = datetime.now(timezone.utc)
    made = (
        x509.CertificateBuilder().subject_name(who).issuer_name(who).public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=60)).not_valid_after(now + timedelta(days=days))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    file = folder / f"{name}.{days}.pem"
    file.write_bytes(made.public_bytes(serialization.Encoding.PEM) + key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return file


class SecretServer(socketserver.ThreadingTCPServer):
    """Mail over an encrypted connection, from the start ("ssl") or once asked ("starttls"). Keeps every line."""
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, file, kind, offers=True):
        super().__init__(("127.0.0.1", 0), Talk)
        self.kind, self.offers, self.lines = kind, offers, []
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.load_cert_chain(file)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def handle_error(self, request, client_address):
        pass  # a client that hangs up is what some of these tests are about


class Talk(socketserver.BaseRequestHandler):
    def handle(self):
        server, sock, secret = self.server, self.request, False
        if server.kind == "ssl":
            sock, secret = server.context.wrap_socket(sock, server_side=True), True
        read = sock.makefile("rb")

        def reply(text):
            sock.sendall(f"{text}\r\n".encode())

        reply("220 test")
        while line := read.readline():
            word = line.strip().split(b" ")[0].upper()
            server.lines.append((secret, line.decode().strip()))
            if word == b"EHLO":
                more = "" if secret or not server.offers else "250-STARTTLS\r\n"
                reply(f"250-test\r\n{more}250 AUTH PLAIN LOGIN")
            elif word == b"STARTTLS":
                reply("220 go on")
                sock, secret = server.context.wrap_socket(sock, server_side=True), True
                read = sock.makefile("rb")
            elif word == b"AUTH":
                reply("235 ok")
            elif word == b"DATA":
                reply("354 go on")
                while (part := read.readline()) not in (b".\r\n", b""):
                    server.lines.append((secret, part.decode().strip()))
                reply("250 kept")
            elif word == b"QUIT":
                return reply("221 bye")
            else:
                reply("250 ok")
        sock.close()


@pytest.fixture
def mail(monkeypatch):
    made = []

    def start(file, kind, **options):
        server = SecretServer(file, kind, **options)
        made.append(server)
        for name, value in {**smtp(server), "SMTP_HOST": "localhost", "SMTP_SECURITY": kind}.items():
            monkeypatch.setenv(name, value)
        return server, email_sender.current_sender()[1]

    yield start
    for server in made:
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize("kind", ["ssl", "starttls"])
def test_the_login_and_the_email_only_travel_encrypted(mail, monkeypatch, tmp_path, kind):
    file = certificate(tmp_path)
    monkeypatch.setenv("SSL_CERT_FILE", str(file))  # this computer trusts it
    server, sender = mail(file, kind)
    sender.send(an_email())
    private = [secret for secret, line in server.lines if line.upper().startswith(("AUTH", "MAIL", "RCPT", "TO:")) or CODE in line]
    assert len(private) == 5 and all(private)


@pytest.mark.parametrize("kind", ["ssl", "starttls"])
@pytest.mark.parametrize("wrong", ["nobody vouches for it", "another name", "ran out"])
def test_a_mail_server_that_cant_prove_who_it_is_gets_nothing(mail, monkeypatch, tmp_path, kind, wrong):
    file = certificate(tmp_path, name="other.example.com" if wrong == "another name" else "localhost",
                       days=-1 if wrong == "ran out" else 30)
    if wrong != "nobody vouches for it":
        monkeypatch.setenv("SSL_CERT_FILE", str(file))
    server, sender = mail(file, kind)
    with pytest.raises(email_sender.SendFailed) as failed:
        sender.send(an_email())
    assert PASSWORD not in str(failed.value)
    assert not any(secret or line.upper().startswith(("AUTH", "MAIL", "RCPT")) for secret, line in server.lines)


def test_a_mail_server_without_encryption_is_refused_not_used_in_the_open(mail, tmp_path):
    """Also what it looks like when someone in between hides the offer."""
    server, sender = mail(certificate(tmp_path), "starttls", offers=False)
    with pytest.raises(email_sender.SendFailed) as failed:
        sender.send(an_email())
    assert failed.value.final  # trying again won't help
    assert [line.split()[0].upper() for _secret, line in server.lines] in (["EHLO"], ["EHLO", "QUIT"])


# -----------------------------------------
# The domain check
# -----------------------------------------

class Page(socketserver.BaseRequestHandler):
    def handle(self):
        with self.server.context.wrap_socket(self.request, server_side=True) as sock:
            self.server.asked.append(sock.recv(4096).decode())
            sock.sendall(b"HTTP/1.1 200 OK\r\nX-One: a\r\nX-One: b\r\nContent-Length: 5\r\n\r\nhello")


@pytest.fixture
def site(monkeypatch):
    made = []

    def start(file):
        server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Page)
        server.handle_error = lambda *_: None
        server.asked, server.context = [], ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        server.context.load_cert_chain(file)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        monkeypatch.setitem(domain_network.DEFAULT_PORTS, "https", server.server_address[1])
        made.append(server)
        return server

    yield start
    for server in made:
        server.shutdown()
        server.server_close()


def look(host="localhost"):
    return domain_network.DomainNetwork().request("127.0.0.1", host, "https", "/", 1024)


def test_the_domain_check_reads_a_page_and_when_its_certificate_runs_out(site, monkeypatch, tmp_path):
    file = certificate(tmp_path, days=12)
    monkeypatch.setenv("SSL_CERT_FILE", str(file))
    server = site(file)
    found = look()
    assert (found.status, found.body, found.headers["x-one"]) == (200, b"hello", "a, b")
    assert timedelta(days=11) < found.certificate_expires_at - datetime.now(timezone.utc) < timedelta(days=12)
    assert "Host: localhost" in server.asked[0]


@pytest.mark.parametrize("wrong", ["nobody vouches for it", "another name", "ran out"])
def test_the_domain_check_calls_a_bad_certificate_bad(site, monkeypatch, tmp_path, wrong):
    file = certificate(tmp_path, days=-1 if wrong == "ran out" else 30)
    if wrong != "nobody vouches for it":
        monkeypatch.setenv("SSL_CERT_FILE", str(file))
    server = site(file)
    with pytest.raises(domain_network.CertificateInvalid):
        look("other.example.com" if wrong == "another name" else "localhost")
    assert server.asked == []


def test_the_domain_check_doesnt_call_a_broken_server_a_bad_certificate(monkeypatch):
    class Hello(socketserver.BaseRequestHandler):
        def handle(self):
            self.request.sendall(b"this isn't encryption\r\n")

    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), Hello) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        monkeypatch.setitem(domain_network.DEFAULT_PORTS, "https", server.server_address[1])
        with pytest.raises(domain_network.FetchFailed) as failed:
            look()
        server.shutdown()
    assert not isinstance(failed.value, domain_network.CertificateInvalid)
