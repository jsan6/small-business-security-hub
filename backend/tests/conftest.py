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
