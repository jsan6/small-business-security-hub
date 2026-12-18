from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext

from app import models  # noqa: F401
from app.database import Base, engine
from tests.conftest import alembic_config


def test_migrations_match_models():
    """Fails if a model changed without a matching Alembic migration."""
    with engine.connect() as connection:
        context = MigrationContext.configure(
            connection,
            opts={"compare_type": True, "render_as_batch": True},
        )
        diff = compare_metadata(context, Base.metadata)

    assert diff == [], (
        "Models and migrations are out of sync. Run "
        "`alembic revision --autogenerate -m \"...\"` from backend/.\n"
        f"{diff}"
    )


def test_downgrade_and_upgrade_round_trip():
    config = alembic_config()
    command.downgrade(config, "base")
    command.upgrade(config, "head")
