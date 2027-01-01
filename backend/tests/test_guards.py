"""What a request may carry, what an error may say back, and what browsers are told (guards.py, web.py)."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from app import guards, security, serve
from tests.conftest import CSRF_HEADERS, make_client
from tests.databases import sqlite_only
from tests.test_backup import allowed

DEVELOPMENT = {"Origin": "http://localhost:5173"}


@pytest.fixture
def web(tmp_path, migrated_database):
    from app.web import create_app

    (tmp_path / "index.html").write_text("<title>Security Hub</title>")
    return TestClient(create_app(tmp_path, auto_backup=False), headers=CSRF_HEADERS)


def pieces(size, piece=64 * 1024):
    """A body sent bit by bit, with no Content-Length to go by."""
    for _ in range(size // piece):
        yield b"x" * piece


def test_a_huge_request_is_refused_before_its_read(web):
    for anyone in (make_client(), web):
        path = "/auth/login" if anyone is not web else "/api/auth/login"
        limit = guards.MAX_BODY_BYTES
        assert anyone.post(path, content=b"x" * (limit + 1)).status_code == 413
        assert anyone.post(path, content=b"x" * limit).status_code == 422  # allowed, and then it isn't a sign-in
        # Without saying how big it is.
        assert anyone.post(path, content=pieces(limit * 2)).status_code == 413
    # Even the largest thing the forms allow is far below it.
    assert guards.MAX_BODY_BYTES >= 1024 * 1024


def send(pieces, limit=10, headers=(), path="/anything", root=""):
    """Run the limit on its own, with a body that really arrives in pieces (the test client joins them)."""
    waiting = [{"type": "http.request", "body": piece, "more_body": at < len(pieces) - 1} for at, piece in enumerate(pieces)]
    got, answers = [], []

    async def receive():
        return waiting.pop(0)

    async def answer(message):
        answers.append(message)

    async def app(scope, receive, send):
        while True:
            message = await receive()
            got.append(message["body"])
            if not message["more_body"]:
                return

    scope = {"type": "http", "path": path, "root_path": root, "headers": list(headers)}
    asyncio.run(guards.BodyLimit(app, limit)(scope, receive, answer))
    return b"".join(got), len(waiting), [message["status"] for message in answers if "status" in message]


def test_a_body_in_pieces_arrives_whole_or_not_at_all():
    assert send([b"abc", b"def", b"ghij"]) == (b"abcdefghij", 0, [])
    # Refused as soon as it's too much: the last two pieces are never read.
    assert send([b"abcdef", b"ghijkl", b"mn", b"op"]) == (b"", 2, [413])
    # Refused by its stated size alone, and a small stated size isn't believed.
    assert send([b"abc", b"def"], headers=[(b"content-length", b"11")]) == (b"", 2, [413])
    assert send([b"abcdef", b"ghijkl"], headers=[(b"content-length", b"2")]) == (b"", 0, [413])


def test_only_restoring_a_backup_may_be_larger():
    assert send([b"abcdef", b"ghijkl"], path="/backups/restore") == (b"abcdefghijkl", 0, [])
    assert send([b"abcdef", b"ghijkl"], path="/api/backups/restore", root="/api") == (b"abcdefghijkl", 0, [])
    for path in ("/backups", "/backups/restore/more", "/backups/restore/permission", "/other/backups/restore"):
        assert send([b"abcdef", b"ghijkl"], path=path)[2] == [413], path


@sqlite_only  # restoring only exists for SQLite files; the test above covers the limit on both
def test_restoring_a_backup_keeps_its_own_larger_limit(client, web):
    big = b"not a database" * (guards.MAX_BODY_BYTES // 10)
    permission = allowed(client)
    refused = client.post("/backups/restore", content=big, headers=permission)
    assert refused.status_code == 400, refused.text  # read whole, and then it isn't a backup
    web.cookies = client.cookies
    assert web.post("/api/backups/restore", content=big, headers=permission).status_code == 400
    assert web.post("/api/backups/restore", content=big).status_code == 409  # not without the password again


def test_an_error_never_repeats_what_was_sent():
    secret = "a password in the wrong place"
    answer = make_client().post("/auth/login", json={"email": "a@example.com", "password": [secret]})
    assert answer.status_code == 422 and answer.json()["detail"][0]["msg"]
    assert secret not in answer.text
    assert all(set(problem) == {"type", "loc", "msg"} for problem in answer.json()["detail"])


def test_only_development_trusts_the_other_port(client, web):
    assert client.get("/health", headers=DEVELOPMENT).headers["access-control-allow-origin"] == DEVELOPMENT["Origin"]
    assert "access-control-allow-origin" not in client.get("/health", headers={"Origin": "https://evil.example"}).headers

    answer = web.get("/api/health", headers=DEVELOPMENT)
    assert answer.status_code == 200 and not [name for name in answer.headers if name.startswith("access-control")]
    asked = web.options("/api/assets", headers={**DEVELOPMENT, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "x-requested-with"})
    assert not [name for name in asked.headers if name.startswith("access-control")]


@pytest.mark.parametrize("path", ["/", "/api/health", "/api/nothing-here"])
def test_browsers_are_told_to_be_strict(web, path):
    headers = web.get(path).headers
    assert headers["x-content-type-options"] == "nosniff" and headers["x-frame-options"] == "DENY"
    assert headers["referrer-policy"] == "same-origin"
    assert headers["cross-origin-resource-policy"] == headers["cross-origin-opener-policy"] == "same-origin"
    for thing in ("camera", "microphone", "geolocation", "payment", "usb"):
        assert f"{thing}=()" in headers["permissions-policy"]
    policy = headers["content-security-policy"]
    assert "unsafe" not in policy and "default-src 'self'" in policy and "frame-ancestors 'none'" in policy
    # Only over HTTPS: a browser that heard it over http:// would have to ignore it anyway.
    assert "strict-transport-security" not in headers
    web.base_url = "https://testserver"
    assert web.get(path).headers["strict-transport-security"] == "max-age=31536000"


@pytest.mark.parametrize("proxy, secure, warned", [("10.0.0.1", False, True), ("10.0.0.1", True, False), (None, False, False)])
def test_a_proxy_without_a_secure_cookie_is_pointed_out(migrated_database, tmp_path, monkeypatch, capsys, proxy, secure, warned):
    ran = {}
    monkeypatch.setattr("uvicorn.run", lambda app, **options: ran.update(options))
    monkeypatch.setattr(security, "COOKIE_SECURE", secure)
    (tmp_path / "index.html").write_text("")
    args = serve._parse_args(["--no-browser", *(["--forwarded-allow-ips", proxy] if proxy else [])])
    assert serve._run(args, tmp_path) == 0
    assert ("COOKIE_SECURE=true" in capsys.readouterr().out) is warned
    assert ran["server_header"] is False
