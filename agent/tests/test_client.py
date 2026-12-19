"""Pairing, sending and the Keychain, without touching the real Keychain or a real server.

HTTP tests use a throwaway server on 127.0.0.1 from the standard library.
"""

import json
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from checker import client
from checker.client import ClientError


# -----------------------------------------
# Server addresses
# -----------------------------------------

@pytest.mark.parametrize("given, expected", [
    ("https://hub.example.com", "https://hub.example.com"),
    ("https://hub.example.com/", "https://hub.example.com"),
    ("https://hub.example.com/api", "https://hub.example.com"),   # pasted with /api: fine
    (" http://localhost:5173 ", "http://localhost:5173"),
    ("http://127.0.0.1:8000", "http://127.0.0.1:8000"),
    ("http://[::1]:8000", "http://[::1]:8000"),
])
def test_server_addresses(given, expected):
    assert client.normalize_server(given) == expected


@pytest.mark.parametrize("given", [
    "http://hub.example.com",          # token would cross the network unencrypted
    "http://192.168.1.20:8000",
    "hub.example.com",
    "ftp://hub.example.com",
    "https://user:pass@hub.example.com",
    "https://hub.example.com/?x=1",
    'https://hub.example.com/"',
])
def test_unsafe_or_odd_addresses_are_refused(given):
    with pytest.raises(ClientError):
        client.normalize_server(given)


# -----------------------------------------
# The Keychain (a fake `security` tool)
# -----------------------------------------

class FakeSecurity:
    """Records each call and answers like /usr/bin/security."""

    def __init__(self, item=None):
        self.item = item  # (server, token) or None
        self.calls = []

    def __call__(self, args, **kwargs):
        assert args[0] == "/usr/bin/security"
        assert kwargs["shell"] is False
        self.calls.append((args, kwargs.get("input")))
        command = args[1]
        if command == "-i":
            line = kwargs["input"]
            server = line.split('-a "')[1].split('"')[0]
            token = line.split('-w "')[1].split('"')[0]
            self.item = (server, token)
            return subprocess.CompletedProcess(args, 0, "", "")
        if command == "delete-generic-password":
            if self.item is None:
                return subprocess.CompletedProcess(args, 44, "", "could not be found")
            self.item = None
            return subprocess.CompletedProcess(args, 0, "password has been deleted.\n", "")
        if command == "find-generic-password":
            if self.item is None:
                return subprocess.CompletedProcess(args, 44, "", "could not be found")
            if "-w" in args:
                return subprocess.CompletedProcess(args, 0, self.item[1] + "\n", "")
            attrs = (
                'keychain: "/Users/x/Library/Keychains/login.keychain-db"\nclass: "genp"\nattributes:\n'
                f'    "acct"<blob>="{self.item[0]}"\n    "svce"<blob>="{client.KEYCHAIN_SERVICE}"\n'
            )  # the format recorded from `security find-generic-password` on macOS 27
            return subprocess.CompletedProcess(args, 0, attrs, "")
        raise AssertionError(f"unexpected security command {args}")


def test_token_goes_in_through_stdin_never_the_command_line():
    fake = FakeSecurity()
    client.save_pairing("http://localhost:5173", "shd_secret-token", fake)
    for args, _ in fake.calls:
        assert all("shd_secret-token" not in arg for arg in args)
    add = next(stdin for args, stdin in fake.calls if args[1] == "-i")
    assert '-s "Security Hub device checker"' in add and '-w "shd_secret-token"' in add
    assert client.load_pairing(fake) == ("http://localhost:5173", "shd_secret-token")


def test_pairing_again_replaces_the_old_item():
    fake = FakeSecurity(item=("https://old.example.com", "shd_old"))
    client.save_pairing("https://new.example.com", "shd_new", fake)
    assert fake.calls[0][0][1] == "delete-generic-password"
    assert client.load_pairing(fake) == ("https://new.example.com", "shd_new")


def test_not_paired_and_forget():
    fake = FakeSecurity()
    assert client.load_pairing(fake) is None
    assert client.forget_pairing(fake) is False
    fake.item = ("http://localhost:5173", "shd_x")
    assert client.forget_pairing(fake) is True
    assert client.load_pairing(fake) is None


def test_odd_tokens_are_not_saved():
    with pytest.raises(ClientError):
        client.save_pairing("http://localhost:5173", 'shd_bad" -A', FakeSecurity())


# -----------------------------------------
# HTTP against a throwaway local server
# -----------------------------------------

class Handler(BaseHTTPRequestHandler):
    seen = []
    replies = {}

    def do_POST(self):  # noqa: N802
        body = self.rfile.read(int(self.headers["Content-Length"]))
        Handler.seen.append({"path": self.path, "headers": dict(self.headers), "body": json.loads(body)})
        status, payload, extra = Handler.replies.get(self.path, (404, {"detail": "Not Found"}, {}))
        self.send_response(status)
        for name, value in extra.items():
            self.send_header(name, value)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(payload).encode())

    def log_message(self, *args):
        pass


@pytest.fixture
def server():
    Handler.seen, Handler.replies = [], {}
    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()
    httpd.server_close()


REPORT = {"checker_version": "0.1.0", "checks": []}


def test_pair_then_send(server):
    Handler.replies["/api/devices/pair"] = (201, {"device_id": 7, "name": "MacBook Neo", "token": "shd_tok"}, {})
    Handler.replies["/api/devices/reports"] = (201, {"device_id": 7}, {})
    keychain = FakeSecurity()

    paired = client.pair(server + "/", "k7qm-3xpd", REPORT, run=keychain)
    assert paired == {"server": server, "name": "MacBook Neo", "device_id": 7}
    first = Handler.seen[0]
    assert first["body"] == {"code": "k7qm-3xpd", "report": REPORT}
    assert first["headers"]["X-Requested-With"] == "SecurityHub"
    assert "Authorization" not in first["headers"]

    assert client.send(REPORT, run=keychain) == server
    sent = Handler.seen[1]
    assert sent["path"] == "/api/devices/reports"
    assert sent["headers"]["Authorization"] == "Bearer shd_tok"
    assert sent["body"] == REPORT  # exactly the printed report, nothing added


def test_server_errors_come_back_in_plain_words(server):
    Handler.replies["/api/devices/pair"] = (400, {"detail": "That pairing code isn't valid."}, {})
    with pytest.raises(ClientError, match="That pairing code isn't valid"):
        client.pair(server, "BAD", REPORT, run=FakeSecurity())


def test_a_removed_device_is_told_to_pair_again(server):
    Handler.replies["/api/devices/reports"] = (401, {"detail": "This device isn't paired"}, {})
    with pytest.raises(ClientError, match="Pair it again"):
        client.send(REPORT, run=FakeSecurity(item=(server, "shd_gone")))


def test_redirects_are_refused_so_the_token_stays_put(server):
    Handler.replies["/api/devices/reports"] = (307, {}, {"Location": "https://elsewhere.example.com/steal"})
    with pytest.raises(ClientError, match="redirected"):
        client.send(REPORT, run=FakeSecurity(item=(server, "shd_tok")))
    assert len(Handler.seen) == 1


def test_not_paired_yet():
    with pytest.raises(ClientError, match="isn't paired yet"):
        client.send(REPORT, run=FakeSecurity())


def test_unreachable_server():
    with pytest.raises(ClientError, match="Couldn't reach"):
        client.post_json("http://127.0.0.1:9/api/devices/reports", REPORT, timeout=2)


def test_a_failed_keychain_save_says_what_to_do(server):
    Handler.replies["/api/devices/pair"] = (201, {"device_id": 7, "name": "Mac", "token": "shd_tok"}, {})

    def broken_keychain(args, **kwargs):
        if args[1] == "-i":
            return subprocess.CompletedProcess(args, 1, "", "User interaction is not allowed.")
        return subprocess.CompletedProcess(args, 44, "", "")

    with pytest.raises(ClientError, match="remove it there and pair again"):
        client.pair(server, "CODE1234", REPORT, run=broken_keychain)
