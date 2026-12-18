import os
import tempfile
from pathlib import Path

import pytest

# Point the app at a throwaway SQLite file before app.database is imported,
# so tests never write to the development database (security_hub.db).
_test_db_dir = tempfile.mkdtemp(prefix="security_hub_tests_")
os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_test_db_dir, 'test.db')}"

BACKEND_DIR = Path(__file__).resolve().parent.parent


def alembic_config():
    from alembic.config import Config

    return Config(str(BACKEND_DIR / "alembic.ini"))


@pytest.fixture(scope="session", autouse=True)
def migrated_database():
    """Build the test database by running every migration, as in production."""
    from alembic import command

    command.upgrade(alembic_config(), "head")
    yield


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


@pytest.fixture(scope="module")
def client(migrated_database):
    """A client signed in as the owner, fresh for each test module."""
    with make_client() as test_client:
        yield sign_in_owner(test_client)
