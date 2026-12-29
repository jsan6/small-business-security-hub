"""Makes sure a run that's meant to use PostgreSQL really does."""

import os

from sqlalchemy import text

from app.database import engine
from tests import databases


def version(engine) -> str:
    with engine.connect() as connection:
        if connection.dialect.name == "sqlite":
            return "sqlite"
        return connection.execute(text("SHOW server_version")).scalar()


def test_the_tests_use_the_database_they_say():
    """CI sets EXPECT_POSTGRESQL, so its job can't quietly fall back to SQLite."""
    own = databases.new_database()
    in_use = {version(engine), version(own)}
    own.dispose()

    expected = os.environ.get("EXPECT_POSTGRESQL")
    if expected:
        assert {v.split(".")[0] for v in in_use} == {expected}
    elif not databases.ON_POSTGRESQL:
        assert in_use == {"sqlite"}
    else:
        assert "sqlite" not in in_use
