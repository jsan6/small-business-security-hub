"""Handing out the device checker, so any computer can be added from the Devices page.

    GET /checker/macos.zip      the Mac checker (agent/check.py and agent/checker/)
    GET /checker/windows.zip    the Windows checker (agent/windows/)
    GET /devices/install-command?platform=...&code=...&server=...   owners only
    GET /devices/{id}/update-command?server=...                      owners only

Updating is the same download and check, unpacked over the installed copy,
then a report sent with the device's existing pairing: nothing is paired
again. It's a command a person chooses to run. The checker never updates
itself, so Security Hub can't make new code run on a device on its own.

The zips are built from this copy's own agent/ folder on each request. Their
bytes depend only on the files (fixed dates, sorted names), so the SHA-256
the Devices page shows is the one the download will have.

The downloads need no sign-in: they hold only the checker's code, which is the
same for everyone and contains nothing about any workspace. What lets a device
in is the one-time pairing code, as before.

The install command is pasted into a terminal, so everything put into it is
checked against a strict pattern first: the server address, the code and the
fingerprint can't carry quotes, spaces or other shell syntax.
"""

import functools
import hashlib
import io
import ipaddress
import os
import re
import zipfile
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from . import models, schemas
from .auth import require_owner
from .database import BACKEND_DIR, get_db

Platform = Literal["macos", "windows"]

AGENT_DIR = Path(os.getenv("CHECKER_DIR", BACKEND_DIR.parent / "agent"))

# Where the install command puts the checker on each kind of computer: a
# fixed place in the person's own folders, so the daily schedule keeps working
# wherever (or whether) the Security Hub project is on that computer.
MAC_INSTALL_DIR = '$HOME/Library/Application Support/SecurityHub/checker'
WINDOWS_INSTALL_DIR = '$env:LOCALAPPDATA\\SecurityHub\\checker'

_ZIP_DATE = (1980, 1, 1, 0, 0, 0)  # the earliest a zip can say; the same every time

# The address Security Hub is open at, as the browser sees it: scheme, host
# and optional port, nothing else.
_SERVER = re.compile(r"^(https?)://(\[[0-9A-Fa-f:.]+\]|[A-Za-z0-9.-]+)(:[0-9]{1,5})?$")
_CODE = re.compile(r"^[A-Z2-9]{4}-[A-Z2-9]{4}$")

router = APIRouter(tags=["devices"])


class CheckerMissing(Exception):
    pass


def _files(platform: str) -> list[tuple[str, Path]]:
    """(name in the zip, file on disk) for one checker: its code and README, no tests."""
    if platform == "macos":
        found = [("check.py", AGENT_DIR / "check.py"), ("README.md", AGENT_DIR / "README.md")]
        found += [(f"checker/{path.name}", path) for path in (AGENT_DIR / "checker").glob("*.py")]
    else:
        folder = AGENT_DIR / "windows"
        found = [(path.name, path) for path in folder.glob("*.ps1")]
        found.append(("README.md", folder / "README.md"))
    main = "check.py" if platform == "macos" else "check.ps1"
    if not any(name == main and path.is_file() for name, path in found):
        raise CheckerMissing(platform)
    return sorted((name, path) for name, path in found if path.is_file())


def build_zip(platform: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, path in _files(platform):
            info = zipfile.ZipInfo(name, date_time=_ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16  # rw-r--r--, nothing executable
            archive.writestr(info, path.read_bytes())
    return buffer.getvalue()


@functools.lru_cache(maxsize=8)
def _version_in(path: Path, _changed: int, pattern: str) -> str:
    """Read again only when the file changes: it's asked for once per computer on the list."""
    match = re.search(pattern, path.read_text())
    return match.group(1) if match else "unknown"


def checker_version(platform: str) -> str:
    if platform == "macos":
        path, pattern = AGENT_DIR / "checker" / "__init__.py", r'CHECKER_VERSION = "([^"]+)"'
    else:
        path, pattern = AGENT_DIR / "windows" / "checks.ps1", r"\$script:CheckerVersion = '([^']+)'"
    return _version_in(path, path.stat().st_mtime_ns, pattern)


def _is_local(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False  # a name like 127.example.com isn't this computer


def check_server(server: str) -> str:
    """The page's own address, checked so it's safe to put in a command."""
    server = server.rstrip("/")
    match = _SERVER.match(server)
    if not match:
        raise HTTPException(422, "That isn't a plain web address (scheme, host and port only).")
    scheme, host = match.group(1), match.group(2).lower()
    if scheme == "http" and not _is_local(host):
        raise HTTPException(
            422,
            "This page is open over http://, so the checker would refuse to send its token. "
            "Open Security Hub over https:// first (see the README).",
        )
    return server


def parse_version(text: str | None) -> tuple[int, ...] | None:
    """(0, 2, 0) from "0.2.0"; None for anything else, which is never called outdated."""
    if not text or not re.fullmatch(r"[0-9]{1,6}(\.[0-9]{1,6}){0,3}", text):
        return None
    return tuple(int(part) for part in text.split("."))


def available_update(platform: str, reported: str | None) -> str | None:
    """The version this Security Hub serves, if it's newer than the one a device reported."""
    try:
        latest = checker_version(platform)
    except OSError:  # this copy has no checker to offer
        return None
    have, offer = parse_version(reported), parse_version(latest)
    if have is None or offer is None or offer <= have:
        return None
    return latest


def install_command(
    platform: str, server: str, code: str | None, sha256: str, schedule: bool, network: bool = False,
) -> str:
    """The one command to paste on a device: download, check, unpack, then pair.

    With no code it's the update command: the same, but the last step sends a
    report with the device's existing pairing instead of pairing again.
    network: also let the Network page ask this Mac to scan (network_api.py).
    """
    if (code is not None and not _CODE.match(code)) or not re.fullmatch(r"[0-9a-f]{64}", sha256):
        raise ValueError("unexpected code or fingerprint")
    url = f"{server}/api/checker/{platform}.zip"
    mismatch = "The download didn't match what Security Hub expected, so nothing was installed."

    if platform == "macos":
        run = 'python3 "$d/check.py"'
        then = f" && {run} --schedule" if schedule else ""
        then += f" && {run} --network-on" if network else ""
        return (
            f'd="{MAC_INSTALL_DIR}" && z="$(mktemp)" && curl -fsS -o "$z" "{url}" && '
            f'if [ "$(shasum -a 256 "$z" | cut -d" " -f1)" = "{sha256}" ]; then '
            f'mkdir -p "$d" && unzip -oq "$z" -d "$d" && rm -f "$z" && '
            f"{run} {f'--pair {code} --server {server}' if code else '--send'}{then}; "
            f'else rm -f "$z"; echo "{mismatch}"; false; fi'
        )

    run = 'powershell -NoProfile -ExecutionPolicy Bypass -File "$d\\check.ps1"'
    then = f"; if ($LASTEXITCODE -eq 0) {{ {run} -Schedule }}" if schedule else ""
    return (
        f'$ProgressPreference = "SilentlyContinue"; $d = "{WINDOWS_INSTALL_DIR}"; '
        f'$z = Join-Path $env:TEMP "securityhub-checker.zip"; Remove-Item $z -ErrorAction SilentlyContinue; '
        f'Invoke-WebRequest -UseBasicParsing -MaximumRedirection 0 -Uri "{url}" -OutFile $z; '
        f'if ((Test-Path $z) -and (Get-FileHash $z -Algorithm SHA256).Hash -eq "{sha256.upper()}") {{ '
        f"Expand-Archive -Path $z -DestinationPath $d -Force; Remove-Item $z; "
        f"{run} {f'-Pair {code} -Server {server}' if code else '-Send'}{then} }} "
        f'else {{ Write-Host "{mismatch}" }}'
    )


@router.get("/checker/{name}", response_class=Response)
def download_checker(name: str):
    platform = name.removesuffix(".zip")
    if not name.endswith(".zip") or platform not in ("macos", "windows"):
        raise HTTPException(404, "Not Found")
    try:
        content = build_zip(platform)
    except CheckerMissing:
        raise HTTPException(404, "This copy of Security Hub doesn't include the device checker.") from None
    return Response(
        content,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="securityhub-checker-{platform}.zip"'},
    )


def _command(platform: str, server: str, code: str | None, schedule: bool, network: bool) -> dict:
    if network and platform != "macos":
        raise HTTPException(422, "Only a Mac can scan your network for now.")
    try:
        content = build_zip(platform)
    except CheckerMissing:
        raise HTTPException(404, "This copy of Security Hub doesn't include the device checker.") from None
    sha256 = hashlib.sha256(content).hexdigest()
    return {
        "platform": platform,
        "command": install_command(platform, server, code, sha256, schedule, network),
        "sha256": sha256,
        "version": checker_version(platform),
        "size": len(content),
    }


@router.get("/devices/install-command", response_model=schemas.InstallCommand)
def get_install_command(
    platform: Platform,
    code: str = Query(max_length=20),
    server: str = Query(max_length=300),
    schedule: bool = True,
    network: bool = False,
    _owner: models.User = Depends(require_owner),
):
    server = check_server(server)
    code = code.strip().upper()
    if not _CODE.match(code):
        raise HTTPException(422, "That isn't a pairing code.")
    return _command(platform, server, code, schedule, network)


@router.get("/devices/{device_id}/update-command", response_model=schemas.InstallCommand)
def get_update_command(
    device_id: int,
    server: str = Query(max_length=300),
    schedule: bool = True,
    network: bool = False,
    db: Session = Depends(get_db),
    _owner: models.User = Depends(require_owner),
):
    device = db.get(models.Device, device_id)  # only this workspace's devices (tenancy.py)
    if device is None:
        raise HTTPException(404, "Device not found")
    return _command(device.platform, check_server(server), None, schedule, network)
