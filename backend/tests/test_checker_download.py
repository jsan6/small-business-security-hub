import hashlib
import io
import zipfile
from datetime import date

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
    assert body["version"] == checker_download.checker_version("macos")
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


# -----------------------------------------
# Keeping installed checkers up to date
# -----------------------------------------

# Each released version's fingerprint. Installed checkers are told about an
# update only when the version goes up, so changing the checker's files
# without a new version would leave every device on the old ones. When this
# fails: raise CHECKER_VERSION (agent/checker/__init__.py) or
# $script:CheckerVersion (agent/windows/checks.ps1), and add the new line.
FINGERPRINTS = {
    "macos": {
        "0.2.0": "51fbf9ac453958729aa1cf442d3215fba6efaf8805cc8ccc374010ec307ca015",
        "0.3.0": "9bff830b844a7cc2ac4f857d426dcc342b816cd0dbd54b14ea8d082c3d03053e",
        "0.4.0": "9da64b6001a79f439163b4c4c0f67f353ef348180f461cf58fccfd69ac6c6362",
        "0.5.0": "b27dda2723fee52aba29857c1b02a5cab287028811740454f1cc69e7c67df3ef",
        "0.6.0": "6578527c905704aa9e42c8556c6c4f33065a1c818958c4354b224ba86b0967b5",
    },
    "windows": {"0.2.0": "465efe834123f2ce885733a399eb688da1b9bcadefeee3e86678eed46ba9a56d"},
}


@pytest.mark.parametrize("platform", ["macos", "windows"])
def test_changing_the_checker_means_a_new_version(platform):
    version = checker_download.checker_version(platform)
    fingerprint = hashlib.sha256(checker_download.build_zip(platform)).hexdigest()
    assert FINGERPRINTS[platform].get(version) == fingerprint, (
        f"The {platform} checker's files changed, so give it a new version "
        f"(it's {version}) and record {fingerprint} for it in FINGERPRINTS."
    )


@pytest.mark.parametrize("reported, offered, expected", [
    ("0.1.0", "0.2.0", "0.2.0"),
    ("0.2.0", "0.2.0", None),
    ("0.3.0", "0.2.0", None),       # a newer checker than this server's: nothing to offer
    ("0.1.9", "0.1.10", "0.1.10"),  # numbers, not text
    ("custom", "0.2.0", None),      # anything odd is never called outdated
    (None, "0.2.0", None),
])
def test_which_versions_are_outdated(monkeypatch, reported, offered, expected):
    monkeypatch.setattr(checker_download, "checker_version", lambda platform: offered)
    assert checker_download.available_update("macos", reported) == expected


def pair_device(client, version, platform="macos"):
    from tests.test_devices import REPORT, pair
    report = {**REPORT, "checker_version": version, "platform": platform}
    if platform == "windows":
        report["device"] = {**REPORT["device"], "os_name": "Windows 11", "os_version": "25H2 (build 26200.1)"}
    device_id, _ = pair(client, report=report)
    return device_id


def listed(client, device_id):
    return next(item for item in client.get("/devices").json() if item["id"] == device_id)


def test_devices_on_an_older_checker_are_flagged(client):
    current = checker_download.checker_version("macos")
    old = pair_device(client, "0.1.0")
    fresh = pair_device(client, current)
    assert listed(client, old)["checker_update"] == current
    assert listed(client, fresh)["checker_update"] is None


def test_owners_are_reminded_once_per_version(client):
    old = pair_device(client, "0.1.0")
    current = checker_download.checker_version("macos")
    reminders = client.get("/reminders", params={"today": date.today().isoformat()}).json()["items"]
    mine = [item for item in reminders if item["kind"] == "device_outdated" and item["key"] == f"device:{old}:checker:{current}"]
    assert len(mine) == 1 and mine[0]["severity"] == "info" and mine[0]["page"] == "Devices"
    assert f"0.1.0 to {current}" in mine[0]["title"]


def test_the_update_command_keeps_the_pairing(client):
    device_id = pair_device(client, "0.1.0")
    response = client.get(f"/devices/{device_id}/update-command", params={"server": SERVER})
    assert response.status_code == 200, response.text
    body = response.json()
    text = body["command"]
    assert body["version"] == checker_download.checker_version("macos")
    assert f'= "{body["sha256"]}" ]; then' in text
    assert 'python3 "$d/check.py" --send && python3 "$d/check.py" --schedule;' in text
    assert "--pair" not in text and "--server" not in text


def test_the_update_command_follows_the_devices_platform(client):
    device_id = pair_device(client, "0.1.0", platform="windows")
    text = client.get(f"/devices/{device_id}/update-command", params={"server": SERVER, "schedule": "false"}).json()["command"]
    assert '"$d\\check.ps1" -Send }' in text
    assert "-Pair" not in text and "-Schedule" not in text


def test_update_commands_are_checked_like_install_commands(client):
    device_id = pair_device(client, "0.1.0")
    assert client.get(f"/devices/{device_id}/update-command", params={"server": "http://hub.example.com"}).status_code == 422
    assert client.get("/devices/999999/update-command", params={"server": SERVER}).status_code == 404
    with make_client() as anyone:
        assert anyone.get(f"/devices/{device_id}/update-command", params={"server": SERVER}).status_code == 401
