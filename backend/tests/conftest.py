import os
import tempfile
from pathlib import Path

import pytest

from tests import databases

# Point the app at a throwaway database before app.database is imported,
# so tests never write to the development database (security_hub.db).
os.environ["DATABASE_URL"] = databases.blank_url()
# Never ask the real leaked-password service from tests. test_pwned_passwords
# turns the check on with a fake service.
os.environ["PASSWORD_BREACH_CHECK"] = "off"
# Never email anyone, or keep a caught email. The tests about email turn it on, with a fake sender or a
# mail server on this machine.
os.environ["EMAIL_MODE"] = "off"
# Nothing is downloaded by the tests either.
os.environ["SECURITY_HUB_WEAKNESS_LIST"] = "off"
# Never read or make this computer's real data key. Each run gets a folder of its own.
os.environ.pop("SECURITY_HUB_DATA_KEY", None)
_key_folder = tempfile.TemporaryDirectory(prefix="security-hub-test-key-")
os.environ["SECURITY_HUB_DATA_KEY_FILE"] = str(Path(_key_folder.name) / "data.key")

# Every database is encrypted (app/sealing.py), with a key that's new for each run.
# It's in the environment, so the tests of a shared server find it too.
from app import data_key  # noqa: E402

_key = data_key.new_key("test")
os.environ[data_key.ALLOW_TEST_KEYS] = "1"
os.environ[data_key.KEY_VARIABLE] = _key.text()

# TEST_ENCRYPTED=1 runs every test again on databases whose key has been changed
# since, to show that nothing else behaves differently. The first key is still
# the one the migrations use; the second is the one that new values are encrypted with.
if databases.KEY_CHANGED:
    databases.NEW_KEY = data_key.new_key("test", version=2)
    os.environ[data_key.OLD_KEYS_VARIABLE] = databases.NEW_KEY.text()

BACKEND_DIR = Path(__file__).resolve().parent.parent


def pytest_configure(config):
    """In parallel (-n), keep each file's tests together: they share a database and build on each other."""
    if config.getoption("dist", "no") not in ("no", "loadfile"):
        raise pytest.UsageError("Run these tests in parallel with: python -m pytest -q -n 4 --dist loadfile")


def alembic_config():
    from argparse import Namespace

    from alembic.config import Config

    # PostgreSQL upgrades need the flag that says there's a snapshot (app/postgresql.py).
    flags = ["i-have-a-snapshot=yes"] if databases.ON_POSTGRESQL else []
    return Config(str(BACKEND_DIR / "alembic.ini"), cmd_opts=Namespace(x=flags))


def _hash_passwords_cheaply():
    """Real hashing is slow on purpose, and the tests hash hundreds of passwords.

    test_auth.py checks that the app itself keeps the full cost.
    """
    from argon2 import PasswordHasher

    from app import security

    security._hasher = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
    security._DUMMY_HASH = security._hasher.hash("nobody's password")


@pytest.fixture(scope="session", autouse=True)
def migrated_database():
    """Build the test database by running every migration, as in production."""
    from alembic import command

    _hash_passwords_cheaply()

    command.upgrade(alembic_config(), "head")
    from app.database import engine

    databases.change_key(engine)
    # Made now, with this run's own key: some tests put another key in its place.
    databases.new_database().dispose()
    yield


@pytest.fixture(autouse=True)
def databases_go_after_each_test():
    """Only the ones this test made: what a whole file or run shares is made before this, and stays."""
    with databases.dropped_afterwards():
        yield


@pytest.fixture(autouse=True)
def nothing_left_from_the_last_test(databases_go_after_each_test, monkeypatch):
    """Keys are read again for each test, and apply-migrations doesn't ask about this computer's battery."""
    from app import sealing, switch_on

    monkeypatch.setattr(switch_on, "on_battery", lambda: False)
    sealing.forget_keys()
    yield
    sealing.forget_keys()


@pytest.fixture(scope="session", autouse=True)
def nothing_on_the_sites_port():
    """Tests of apply-migrations mustn't depend on whether someone's own site is running on port 8000."""
    import random
    import socket

    from app import swap

    # Not one the system hands out by itself (from 32768 on Linux, 49152 on a Mac): a test
    # running beside this one could be given it, and would look like the site.
    for port in random.sample(range(20000, 30000), 50):
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", port)):  # nothing answers
                break
    swap.SITE_PORT = port
    yield


def wipe_database():
    """Empty the shared test database, by undoing every migration and running them all again."""
    from alembic import command

    from app.database import engine

    command.downgrade(alembic_config(), "base")
    command.upgrade(alembic_config(), "head")
    databases.change_key(engine)


CSRF_HEADERS = {"X-Requested-With": "SecurityHub"}

TEST_OWNER = {
    "name": "Test Owner",
    "email": "owner@example.com",
    "password": "correct horse battery staple",
}


def make_client(**kwargs):
    from fastapi.testclient import TestClient

    from app.main import app

    return TestClient(app, headers=CSRF_HEADERS, **kwargs)


def sign_in_owner(client):
    """Create the owner on an empty database, otherwise sign in as them."""
    from app.security import login_limiter

    login_limiter.reset()

    if client.get("/auth/status").json()["setup_required"]:
        response = client.post("/auth/setup", json=TEST_OWNER)
    else:
        response = client.post("/auth/login", json={
            "email": TEST_OWNER["email"],
            "password": TEST_OWNER["password"],
        })

    assert response.status_code in (200, 201), response.text
    return client


def in_new_workspace(session):
    """Give a test's own database session a fresh workspace to work in."""
    from app import models, tenancy

    workspace = models.Workspace()
    session.add(workspace)
    session.flush()
    tenancy.use_workspace(session, workspace.id)
    return workspace


def owner_db():
    """A session in the test owner's workspace, to set up or check data directly."""
    from sqlalchemy import select

    from app import models, tenancy
    from app.database import SessionLocal

    session = SessionLocal()
    with tenancy.unscoped(session):
        workspace_id = session.scalar(
            select(models.User.workspace_id).where(models.User.email == TEST_OWNER["email"])
        )
    tenancy.use_workspace(session, workspace_id)
    return session


@pytest.fixture(scope="module")
def client(migrated_database):
    """A client signed in as the owner, fresh for each test module."""
    with make_client() as test_client:
        yield sign_in_owner(test_client)
