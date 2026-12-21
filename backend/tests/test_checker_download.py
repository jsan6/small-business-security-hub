import hashlib
import io
import zipfile

import pytest

from app import checker_download
from tests.conftest import make_client

SERVER = "https://hub.example.com"
CODE = "K7QM-3XPD"


def zip_names(content: bytes) -> list[str]:
    return zipfile.ZipFile(io.BytesIO(content)).namelist()


def command(client, **params):
    query = {"platform": "macos", "code": CODE, "server": SERVER, **params}
    return client.get("/devices/install-command", params=query)


def test_the_mac_checker_downloads_without_signing_in():
    with make_client() as anyone:
        response = anyone.get("/checker/macos.zip")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    assert 'filename="securityhub-checker-macos.zip"' in response.headers["content-disposition"]
    names = zip_names(response.content)
    assert {"check.py", "README.md", "checker/__init__.py", "checker/macos.py", "checker/client.py"} <= set(names)
    # The checker only: no tests, caches or anything else from the folder.
    assert not [name for name in names if "test" in name or "pycache" in name or name.endswith(".pyc")]


def test_the_windows_checker_downloads_without_signing_in():
    with make_client() as anyone:
        response = anyone.get("/checker/windows.zip")
    assert response.status_code == 200
    names = zip_names(response.content)
    assert set(names) == {
        "README.md", "check.ps1", "checks.ps1", "client.ps1", "schedule.ps1", "supported_windows.ps1",
    }


def test_the_zip_is_the_same_every_time():
    first, second = checker_download.build_zip("windows"), checker_download.build_zip("windows")
    assert first == second
    for info in zipfile.ZipFile(io.BytesIO(first)).infolist():
        assert info.date_time == (1980, 1, 1, 0, 0, 0)
        assert (info.external_attr >> 16) & 0o111 == 0  # nothing marked executable


@pytest.mark.parametrize("name", ["linux.zip", "macos", "windows.tar", "..%2Fbackend.zip"])
def test_only_the_two_checkers_can_be_downloaded(name):
    with make_client() as anyone:
        assert anyone.get(f"/checker/{name}").status_code == 404


def test_a_copy_without_the_checker_says_so(client, monkeypatch, tmp_path):
    monkeypatch.setattr(checker_download, "AGENT_DIR", tmp_path)
    with make_client() as anyone:
        response = anyone.get("/checker/macos.zip")
    assert response.status_code == 404
    assert "doesn't include the device checker" in response.json()["detail"]
    assert command(client).status_code == 404


def test_the_mac_command_fetches_checks_and_pairs(client):
    response = command(client)
    assert response.status_code == 200, response.text
    body = response.json()
    with make_client() as anyone:
        download = anyone.get("/checker/macos.zip").content
    assert body["sha256"] == hashlib.sha256(download).hexdigest()
    assert body["size"] == len(download)
    assert body["version"] == "0.1.0"
    text = body["command"]
    assert f'curl -fsS -o "$z" "{SERVER}/api/checker/macos.zip"' in text
    assert f'= "{body["sha256"]}" ]; then' in text
    assert f"--pair {CODE} --server {SERVER} && python3" in text
    assert text.endswith('--schedule; else rm -f "$z"; echo "The download didn\'t match what Security Hub expected, '
                         'so nothing was installed."; false; fi')
    assert "Application Support/SecurityHub/checker" in text


def test_the_windows_command_fetches_checks_and_pairs(client):
    body = command(client, platform="windows").json()
    text = body["command"]
    assert f'-Uri "{SERVER}/api/checker/windows.zip"' in text
    assert f'.Hash -eq "{body["sha256"].upper()}"' in text
    assert f"-Pair {CODE} -Server {SERVER}; if ($LASTEXITCODE -eq 0)" in text
    assert "-Schedule" in text
    assert "$env:LOCALAPPDATA\\SecurityHub\\checker" in text


def test_the_schedule_is_optional(client):
    for platform in ("macos", "windows"):
        text = command(client, platform=platform, schedule="false").json()["command"]
        assert "chedule" not in text


def test_a_lower_case_code_is_accepted(client):
    assert CODE in command(client, code=" k7qm-3xpd ").json()["command"]


@pytest.mark.parametrize("server", [
    "https://hub.example.com; rm -rf ~",
    'https://hub.example.com"',
    "https://hub.example.com/path",
    "https://user@hub.example.com",
    "https://hub.example.com/$(whoami)",
    "ftp://hub.example.com",
    "hub.example.com",
    "http://hub.example.com",          # over the network, http would expose the token
    "http://127.example.com",          # a name, not this computer
])
def test_unsafe_or_insecure_addresses_are_refused(client, server):
    assert command(client, server=server).status_code == 422


@pytest.mark.parametrize("server", ["http://localhost:5173", "http://127.0.0.1:8000", "http://[::1]:8000", "https://hub.example.com:8443/"])
def test_local_and_https_addresses_are_accepted(client, server):
    response = command(client, server=server)
    assert response.status_code == 200, response.text
    assert server.rstrip("/") + "/api/checker/macos.zip" in response.json()["command"]


@pytest.mark.parametrize("code", ["K7QM3XPD", "K7QM-3XP", "K7QM-3XP;", "K0QM-3XPD", "$(id)-AAAA"])
def test_anything_but_a_pairing_code_is_refused(client, code):
    assert command(client, code=code).status_code == 422


def test_only_owners_get_install_commands(client):
    client.post("/users", json={
        "name": "Install Member", "email": "install.member@example.com", "temporary_password": "temporary pass 123",
    })
    with make_client() as member:
        member.post("/auth/login", json={"email": "install.member@example.com", "password": "temporary pass 123"})
        member.post("/auth/change-password", json={
            "current_password": "temporary pass 123", "new_password": "member own passphrase",
        })
        assert command(member).status_code == 403
    with make_client() as anyone:
        assert command(anyone).status_code == 401
