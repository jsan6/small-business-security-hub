"""Signed updates: every wrong one is refused, and then the old checker is still there and works.

The keys are made here, for one test run, in its own temporary folder, and go with it.
No real key exists. The server is a throwaway one on 127.0.0.1.
"""

import hashlib
import io
import subprocess
import sys
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

import signed_update as su
from checker import CHECKER_VERSION

AGENT = Path(__file__).parents[1]
NEW = "99.1.0"


def make_key(folder: Path, name: str) -> Path:
    subprocess.run([su.SSH_KEYGEN, "-q", "-t", "ed25519", "-N", "", "-C", "", "-f", str(folder / name)], check=True, capture_output=True)
    return folder / name


@pytest.fixture(scope="module")
def keys(tmp_path_factory):
    folder = tmp_path_factory.mktemp("made-up-keys")
    return {name: make_key(folder, name) for name in ("release", "spare", "thief")}


def public(key: Path) -> str:
    return key.with_suffix(".pub").read_text().strip()


def sign(content: bytes, key: Path, folder: Path, namespace=su.NAMESPACE) -> bytes:
    path = folder / "to-sign"
    path.write_bytes(content)
    path.with_suffix(".sig").unlink(missing_ok=True)
    subprocess.run([su.SSH_KEYGEN, "-q", "-Y", "sign", "-f", str(key), "-n", namespace, str(path)], check=True, capture_output=True)
    return path.with_suffix(".sig").read_bytes()


def checker_files(version: str) -> dict:
    files = {"check.py": (AGENT / "check.py").read_bytes(), "README.md": b"made up"}
    files.update({f"checker/{path.name}": path.read_bytes() for path in (AGENT / "checker").glob("*.py")})
    files["checker/__init__.py"] = files["checker/__init__.py"].replace(CHECKER_VERSION.encode(), version.encode())
    return files


def zipped(files: dict) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


class Release:
    """What a server hands out. Right at first; each test makes one thing wrong."""

    def __init__(self, keys, folder):
        self.keys, self.folder = keys, folder
        self.files = {}
        self.make()

    def make(self, version=NEW, platform="macos", key="release", files=None, namespace=su.NAMESPACE):
        content = zipped(files or checker_files(version))
        signed = su.version_file(platform, version, hashlib.sha256(content).hexdigest(), "2027-02-01")
        self.files = {"macos.zip": content, "macos.version": signed,
                      "macos.version.sig": sign(signed, self.keys[key], self.folder, namespace)}


@pytest.fixture
def release(keys, tmp_path):
    return Release(keys, tmp_path)


@pytest.fixture
def server(release):
    asked = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append((self.path, dict(self.headers)))
            answer = release.files.get(self.path.rsplit("/", 1)[1])
            if isinstance(answer, str):  # sent elsewhere
                self.send_response(302)
                self.send_header("Location", answer)
                self.end_headers()
                return
            self.send_response(200 if answer is not None else 404)
            self.end_headers()
            self.wfile.write(answer or b"")

        def log_message(self, *args):
            pass

    http = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=http.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    http.asked = asked
    http.url = f"http://127.0.0.1:{http.server_port}"
    yield http
    http.shutdown()
    http.server_close()


@pytest.fixture
def installed(tmp_path):
    folder = tmp_path / "SecurityHub" / "checker"
    (folder / "checker").mkdir(parents=True)
    for name, content in checker_files(CHECKER_VERSION).items():
        (folder / name).write_bytes(content)
    (folder.parent / "network.json").write_text("the network's memory")
    return folder


def look(folder: Path) -> dict:
    return {path.relative_to(folder).as_posix(): path.read_bytes() for path in folder.rglob("*") if path.is_file()}


@pytest.fixture
def update(server, installed, keys):
    return lambda known=("release", "spare"): su.update(server.url, installed, CHECKER_VERSION, [public(keys[name]) for name in known])


@pytest.fixture
def refused(update, installed, server):
    """Refused for that reason, with the old checker exactly as it was, and running."""
    def check(why, **options):
        before = look(installed.parent)
        with pytest.raises(su.Refused, match=why):
            update(**options)
        assert look(installed.parent) == before
        assert [path.name for path in sorted(installed.parent.iterdir())] == ["checker", "network.json"], "nothing is left lying around"
        assert subprocess.run([sys.executable, str(installed / "check.py"), "--help"], capture_output=True).returncode == 0
        return [path for path, _ in server.asked]
    return check


# -----------------------------------------
# The right one
# -----------------------------------------

@pytest.mark.parametrize("key", ["release", "spare"])
def test_a_signed_newer_version_is_installed(update, release, installed, server, key):
    release.make(key=key)
    assert update() == NEW
    assert look(installed) == checker_files(NEW)
    assert [path.name for path in sorted(installed.parent.iterdir())] == ["checker", "network.json"]
    assert (installed.parent / "network.json").read_text() == "the network's memory"
    assert [path for path, _ in server.asked] == ["/api/checker/macos.version", "/api/checker/macos.version.sig", "/api/checker/macos.zip"]
    for _, headers in server.asked:  # nothing about this Mac goes along
        assert not {"authorization", "cookie"} & {name.lower() for name in headers}


def test_where_folders_cant_be_exchanged_in_one_step(installed, monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    su.put_in_place(checker_files(NEW), installed)
    assert look(installed) == checker_files(NEW)


# -----------------------------------------
# The five that must fail, and their relatives
# -----------------------------------------

def test_a_changed_download(refused, release):
    release.files["macos.zip"] = zipped({**checker_files(NEW), "check.py": b"print('not ours')"})
    refused("isn't the one that was signed")


def test_a_wrong_key(refused, release):
    release.make(key="thief")
    asked = refused("isn't signed with a key this checker knows")
    assert "/api/checker/macos.zip" not in asked, "the download isn't even asked for"


def test_a_key_that_was_replaced(refused, update, release):
    """After the release key is stolen: the next version knows only the spare one."""
    refused("isn't signed with a key", known=("spare",))


@pytest.mark.parametrize("version, why", [("0.1.0", "older"), ("0.5.99", "older"), (CHECKER_VERSION, "newest"), (CHECKER_VERSION + ".0", "newest")])
def test_an_older_version_or_the_same(refused, release, version, why):
    release.make(version=version)
    assert "/api/checker/macos.zip" not in refused(why)


def test_ten_is_more_than_nine():
    assert su._numbers("0.10") > su._numbers("0.9.9") and su._numbers("1") > su._numbers("0.99.99")


def test_the_other_platform(refused, release):
    release.make(platform="windows")
    refused("another kind of computer")


@pytest.mark.parametrize("signature", [None, b"", b"nonsense", b"-----BEGIN SSH SIGNATURE-----\nAAAA\n-----END SSH SIGNATURE-----\n"])
def test_no_signature(refused, release, signature):
    release.files["macos.version.sig"] = signature
    refused("no signed update" if signature is None else "isn't signed with a key")


def test_a_real_signature_over_something_else(refused, release):
    """Someone changes the version file, and keeps the signature of the real one."""
    release.files["macos.version"] = release.files["macos.version"].replace(NEW.encode(), b"99.2.0")
    refused("isn't signed with a key")


def test_a_real_signature_made_for_another_purpose(refused, release):
    release.make(namespace="git")
    refused("isn't signed with a key")


@pytest.mark.parametrize("more", [b"version 99.9.9\n", b"\n", b" "])
def test_a_signed_file_that_could_be_read_in_two_ways(refused, release, keys, tmp_path, more):
    signed = release.files["macos.version"] + more
    release.files.update({"macos.version": signed, "macos.version.sig": sign(signed, keys["release"], tmp_path)})
    refused("can't be read")


# -----------------------------------------
# Mistakes, in a release that is really signed
# -----------------------------------------

@pytest.mark.parametrize("name", ["../outside.py", "/tmp/outside.py", "checker/../../outside.py", "checker/deep/er.py", "run.sh", "Check.py"])
def test_files_that_dont_belong(refused, release, name):
    release.make(files={**checker_files(NEW), name: b"x"})
    refused("doesn't belong there")


def test_a_version_that_isnt_the_one_inside(refused, release):
    release.make(files=checker_files("99.0.0"))
    refused("isn't the version it says")


def test_a_download_that_isnt_a_zip(refused, release, keys, tmp_path):
    signed = su.version_file("macos", NEW, hashlib.sha256(b"no zip").hexdigest(), "2027-02-01")
    release.files = {"macos.zip": b"no zip", "macos.version": signed, "macos.version.sig": sign(signed, keys["release"], tmp_path)}
    refused("damaged")


def test_one_that_doesnt_start(refused, release):
    release.make(files={**checker_files(NEW), "check.py": b"import nothing_like_this"})
    refused("doesn't start")


def test_a_swap_that_fails_halfway(installed, monkeypatch):
    before, real = look(installed), su.os.rename

    def rename(one, other):
        if Path(one).name.startswith(".checker-new-"):
            raise OSError(28, "No space left on device")
        return real(one, other)

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(su.os, "rename", rename)
    with pytest.raises(su.Refused, match="No space left"):
        su.put_in_place(checker_files(NEW), installed)
    assert look(installed) == before
    assert [path.name for path in sorted(installed.parent.iterdir())] == ["checker", "network.json"]


# -----------------------------------------
# The folder, and the server
# -----------------------------------------

def test_a_folder_with_something_else_in_it_is_left_alone(refused, installed, server):
    (installed / "my notes.txt").write_text("mine")
    assert refused("something else") == [], "nothing was asked for"


def test_a_project_folder_is_left_alone():
    with pytest.raises(su.Refused, match="something else"):
        su.check_folder(AGENT)


def test_a_folder_that_points_elsewhere(installed, tmp_path):
    link = tmp_path / "link"
    link.symlink_to(installed)
    with pytest.raises(su.Refused, match="usual folder"):
        su.check_folder(link)


def test_what_macos_and_python_leave_behind_is_fine(update, installed):
    (installed / ".DS_Store").write_bytes(b"x")
    (installed / "checker" / "__pycache__").mkdir()
    (installed / "checker" / "__pycache__" / "client.cpython-39.pyc").write_bytes(b"x")
    assert update() == NEW


@pytest.mark.parametrize("name", list(su.MOST_BYTES))
def test_a_file_without_end(refused, release, monkeypatch, name):
    monkeypatch.setitem(su.MOST_BYTES, name, 50)
    refused("much bigger")


def test_a_server_that_sends_it_elsewhere(refused, release):
    release.files["macos.version"] = "http://example.com/macos.version"
    refused("didn't hand out")


def test_a_server_that_isnt_there(installed, keys):
    with pytest.raises(su.Refused, match="Couldn't reach"):
        su.update("http://127.0.0.1:9", installed, CHECKER_VERSION, [public(keys["release"])])


# -----------------------------------------
# Switched off
# -----------------------------------------

def test_its_switched_off(server, installed, capsys):
    """No key is in the code, so nothing can be installed this way, and nothing is asked for."""
    assert su.KEYS == ()
    with pytest.raises(su.Refused, match="aren't switched on"):
        su.update(server.url, installed, CHECKER_VERSION)
    assert server.asked == []
    with pytest.raises(su.Refused, match="doesn't know any key"):
        su.check_signature(b"", b"", ())
    assert su.main(installed, CHECKER_VERSION, lambda: pytest.fail("not even the pairing is read")) == 1
    assert "Nothing was changed" in capsys.readouterr().err


def test_nobodys_checker_has_it():
    """Not in the download, and nothing in the checker mentions it."""
    source = (AGENT.parent / "backend/app/checker_download.py").read_text()
    assert "signed_update" not in source
    for path in [AGENT / "check.py", *(AGENT / "checker").glob("*.py")]:
        assert "signed_update" not in path.read_text(), path


@pytest.mark.parametrize("key", ["", "ssh-ed25519", "ssh-ed25519 AAAA\nrelease ssh-ed25519 BBBB", 'x" ssh-ed25519 AAAA'])
def test_a_damaged_list_of_keys(key):
    with pytest.raises(su.Refused, match="damaged"):
        su.check_signature(b"", b"", [key])
