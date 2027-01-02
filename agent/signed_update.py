"""Signed updates for the Mac checker. SWITCHED OFF: no key exists, and nobody's checker has this file.

The plan is docs/plans/sign-the-checker.md. It isn't part of the download
(backend/app/checker_download.py lists what is), so installed checkers, their
version and today's update command are exactly as before. KEYS is empty, and
without a key every update is refused before anything is asked of a server.

What it will do once there are keys:

    python3 "…/check.py" --update

It asks the Security Hub this Mac is paired with for three files, and checks
them in this order. Anything wrong ends it, with nothing changed.

    1. macos.version.sig   is over macos.version, by a key this checker knows
    2. macos.version       is for this platform
    3.                     is newer than what's installed
    4. macos.zip           has the SHA-256 that macos.version says

Then it's unpacked beside the installed checker, started once to see that it
runs, and only then swapped in. Until the swap, the old one isn't touched.

Nothing is sent but the request for the files: no token, no device name.
"""

from __future__ import annotations

import ctypes
import hashlib
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable, Dict, Optional, Sequence, Tuple

# The public halves of the release key and the spare key, as in "ssh-ed25519 AAAA…".
# A public key is no secret. Only the owner makes the keys, by hand (see the plan).
# Never read from a file, a setting or a server: whoever could change that could choose the key.
KEYS: Tuple[str, ...] = ()

PLATFORM = "macos"
NAMESPACE = "security-hub-checker"  # so a signature made for something else doesn't count here
SSH_KEYGEN = "/usr/bin/ssh-keygen"  # part of macOS
INSTALL_AGAIN = "Nothing was changed. This Mac keeps the checker it has."

# More than enough, so a server can't fill the disk or the memory.
MOST_BYTES = {"macos.version": 1_000, "macos.version.sig": 5_000, "macos.zip": 5_000_000}
MOST_UNPACKED = 20_000_000

_VERSION_FILE = re.compile(
    rb"security-hub-checker 1\n"
    rb"platform ([a-z]{1,20})\n"
    rb"version ([0-9]{1,6}(?:\.[0-9]{1,6}){0,3})\n"
    rb"sha256 ([0-9a-f]{64})\n"
    rb"date ([0-9]{4}-[0-9]{2}-[0-9]{2})\n"
)
_KEY = re.compile(r"(?:sk-)?(?:ssh|ecdsa)-[a-z0-9@.-]+ [A-Za-z0-9+/]+={0,2}")
_IN_THE_ZIP = re.compile(r"check\.py|README\.md|checker/[a-z_]+\.py")
# What may be in the installed folder besides that, left behind by macOS or Python.
_LEFTOVERS = re.compile(r"\.DS_Store|(?:checker/)?__pycache__(?:/.*)?|checker")


class Refused(Exception):
    """Why there's no update, in plain words. Nothing was changed."""


def version_file(platform: str, version: str, sha256: str, date: str) -> bytes:
    """What gets signed for a release. Written one way only, so it can only be read one way."""
    text = f"security-hub-checker 1\nplatform {platform}\nversion {version}\nsha256 {sha256}\ndate {date}\n".encode()
    if not _VERSION_FILE.fullmatch(text):
        raise ValueError("that can't be written in a version file")
    return text


# -----------------------------------------
# The checks, in order
# -----------------------------------------

def check_signature(signed: bytes, signature: bytes, keys: Sequence[str], run: Callable = subprocess.run) -> None:
    if not keys:
        raise Refused("This checker doesn't know any key yet, so it can't check an update.")
    if not all(_KEY.fullmatch(key) for key in keys):
        raise Refused("This checker's own list of keys is damaged.")
    with tempfile.TemporaryDirectory(prefix="securityhub-") as folder:  # only this account can open it
        known, sig = Path(folder, "known"), Path(folder, "sig")
        known.write_text("".join(f'release namespaces="{NAMESPACE}" {key}\n' for key in keys))
        sig.write_bytes(signature)
        try:
            answer = run([SSH_KEYGEN, "-Y", "verify", "-f", str(known), "-I", "release", "-n", NAMESPACE, "-s", str(sig)],
                         input=signed, capture_output=True, timeout=30, shell=False)
        except (OSError, subprocess.SubprocessError):
            raise Refused("This Mac couldn't check the signature.") from None
    if answer.returncode != 0:
        raise Refused("The update isn't signed with a key this checker knows.")


def read_version_file(signed: bytes) -> Tuple[str, str, str]:
    """(platform, version, sha256). Only for a file whose signature was right."""
    match = _VERSION_FILE.fullmatch(signed)
    if not match:
        raise Refused("The update's version file can't be read.")
    platform, version, sha256, _date = (part.decode() for part in match.groups())
    return platform, version, sha256


def _numbers(version: str) -> Tuple[int, ...]:
    found = [int(part) for part in version.split(".")]
    return tuple(found + [0] * (4 - len(found)))  # 0.7 is 0.7.0


def check_release(signed: bytes, signature: bytes, installed: str, keys: Sequence[str]) -> Tuple[str, str]:
    """(version, sha256) of a release that may be installed here."""
    check_signature(signed, signature, keys)
    platform, version, sha256 = read_version_file(signed)
    if platform != PLATFORM:
        raise Refused("That update is for another kind of computer.")
    if _numbers(version) == _numbers(installed):
        raise Refused(f"This is the newest one: {installed}.")
    if _numbers(version) < _numbers(installed):
        raise Refused(f"That update ({version}) is older than what's installed ({installed}).")
    return version, sha256


def check_download(content: bytes, sha256: str, version: str) -> Dict[str, bytes]:
    """The files in it, once it's the download that was signed."""
    if hashlib.sha256(content).hexdigest() != sha256:
        raise Refused("The download isn't the one that was signed.")
    # From here on it's what the release key signed. What's left are mistakes, not attacks, but they'd hurt as much.
    files: Dict[str, bytes] = {}
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            entries = archive.infolist()
            if sum(entry.file_size for entry in entries) > MOST_UNPACKED:
                raise Refused("The download is much bigger than a checker.")
            for entry in entries:
                if not _IN_THE_ZIP.fullmatch(entry.filename) or entry.filename in files:
                    raise Refused("The download has a file in it that doesn't belong there.")
                files[entry.filename] = archive.read(entry)
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError):
        raise Refused("The download is damaged.") from None
    if "check.py" not in files or f'CHECKER_VERSION = "{version}"'.encode() not in files.get("checker/__init__.py", b""):
        raise Refused("The download isn't the version it says.")
    return files


# -----------------------------------------
# Putting it in place
# -----------------------------------------

def check_folder(installed: Path) -> None:
    """Only a folder with nothing but an installed checker in it is ever replaced."""
    if installed.is_symlink() or not (installed / "check.py").is_file():
        raise Refused("The checker isn't in its usual folder.")
    for found in installed.rglob("*"):
        name = found.relative_to(installed).as_posix()
        if found.is_symlink() or not (_IN_THE_ZIP.fullmatch(name) or _LEFTOVERS.fullmatch(name)):
            raise Refused(f"There's something else in the checker's folder ({name}), so it wasn't replaced.")


def _swap(one: Path, other: Path) -> None:
    """Exchange two folders. On a Mac in one step, so there's never a moment without a checker."""
    if sys.platform == "darwin":
        try:
            rename = ctypes.CDLL(None, use_errno=True).renamex_np
            if rename(os.fsencode(one), os.fsencode(other), 2) == 0:  # RENAME_SWAP
                return
        except (OSError, AttributeError):
            pass  # an old kind of disk: in two steps, below
    aside = one.with_name(one.name + ".old")
    os.rename(one, aside)
    try:
        os.rename(other, one)
    except OSError:
        os.rename(aside, one)
        raise
    os.rename(aside, other)


def _starts(folder: Path) -> bool:
    try:
        return subprocess.run([sys.executable, str(folder / "check.py"), "--help"], capture_output=True, timeout=60,
                              stdin=subprocess.DEVNULL, shell=False).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def put_in_place(files: Dict[str, bytes], installed: Path, swap: Callable[[Path, Path], None] = _swap) -> None:
    check_folder(installed)
    beside = Path(tempfile.mkdtemp(prefix=".checker-new-", dir=installed.parent))  # the same disk, so it can be swapped
    try:
        (beside / "checker").mkdir()
        for name, content in files.items():
            (beside / name).write_bytes(content)
        os.chmod(beside, 0o755)
        if not _starts(beside):
            raise Refused("The new checker doesn't start on this Mac.")
        swap(installed, beside)
    except OSError as error:
        raise Refused(f"The new checker couldn't be put in place: {error.strerror or error}.") from None
    finally:
        shutil.rmtree(beside, ignore_errors=True)  # the old one after a swap, the new one if it was refused


# -----------------------------------------
# All of it
# -----------------------------------------

class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # then it's an error, like any other answer that isn't the file


def fetch(server: str, name: str) -> bytes:
    """One file from this Mac's own Security Hub. It's only bytes until the checks above say otherwise."""
    most = MOST_BYTES[name]
    try:
        with urllib.request.build_opener(_NoRedirects()).open(f"{server}/api/checker/{name}", timeout=30) as answer:
            content = answer.read(most + 1)
    except urllib.error.HTTPError as error:
        if error.code == 404 and name != "macos.zip":
            raise Refused("Your Security Hub has no signed update to offer.") from None
        raise Refused(f"Your Security Hub didn't hand out the update ({error.code}).") from None
    except (urllib.error.URLError, OSError):
        raise Refused(f"Couldn't reach Security Hub at {server}.") from None
    if len(content) > most:
        raise Refused("The update is much bigger than it should be.")
    return content


def update(server: str, installed: Path, version: str, keys: Optional[Sequence[str]] = None,
           get: Callable[[str, str], bytes] = fetch) -> str:
    """Update the checker in that folder. The new version, or Refused with nothing changed."""
    keys = KEYS if keys is None else keys
    if not keys:
        raise Refused("Signed updates aren't switched on yet. Use the command on the Devices page.")
    check_folder(installed)
    signed = get(server, "macos.version")
    new, sha256 = check_release(signed, get(server, "macos.version.sig"), version, keys)
    # Only now: the big one, once there's a reason to.
    put_in_place(check_download(get(server, "macos.zip"), sha256, new), installed)
    return new


def main(installed: Path, version: str, pairing: Callable[[], Optional[Tuple[str, str]]]) -> int:
    """For check.py --update, once the first signed release has it."""
    try:
        if not KEYS:
            update("", installed, version)
        paired = pairing()
        if paired is None:
            raise Refused("This Mac isn't paired with a Security Hub.")
        print(f"Updated from {version} to {update(paired[0], installed, version)}.")
        return 0
    except Refused as why:
        print(f"{why} {INSTALL_AGAIN}", file=sys.stderr)
        return 1
