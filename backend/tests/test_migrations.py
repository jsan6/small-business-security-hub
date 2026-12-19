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


def test_risk_updated_at_backfills_from_the_audit_log(tmp_path):
    """Risks from before the column get their latest audit time, else created_at."""
    from sqlalchemy import create_engine, text

    file_engine = create_engine(f"sqlite:///{tmp_path / 'backfill.db'}")

    def upgrade(revision):
        with file_engine.begin() as connection:
            config = alembic_config()
            config.attributes["connection"] = connection
            command.upgrade(config, revision)

    try:
        upgrade("05cb5a666182")
        with file_engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO risks (id, title, description, likelihood, impact, status, created_at) VALUES "
                "(1, 'Audited', 'd', 'low', 'low', 'open', '2026-01-01 00:00:00.000000'),"
                "(2, 'Quiet', 'd', 'low', 'low', 'open', '2026-02-01 00:00:00.000000')"
            ))
            connection.execute(text(
                "INSERT INTO audit_events (occurred_at, action, entity_type, entity_id, summary) VALUES "
                "('2026-03-01 00:00:00.000000', 'risk.update', 'risk', '1', 'x'),"
                "('2026-01-01 00:00:00.000000', 'risk.create', 'risk', '1', 'x'),"
                "('2026-04-01 00:00:00.000000', 'risk.update', 'risk', '12', 'x')"
            ))

        upgrade("head")

        with file_engine.connect() as connection:
            rows = dict(connection.execute(text("SELECT id, updated_at FROM risks")).all())
    finally:
        file_engine.dispose()

    assert rows[1].startswith("2026-03-01")  # latest audit entry for risk 1
    assert rows[2].startswith("2026-02-01")  # no audit entries: created_at
