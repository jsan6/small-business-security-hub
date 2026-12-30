"""Legacy one-off migration for databases created before Alembic.

Adds the newer asset columns to an old security_hub.db. New schema changes
belong in alembic/versions/. See "Upgrading a database created before
Alembic" in the README for when to run this.
"""
from sqlalchemy import inspect, text

from .database import engine


def migrate_assets():
    inspector = inspect(engine)

    if "assets" not in inspector.get_table_names():
        raise RuntimeError(
            "Assets table does not exist. Check your database location."
        )

    if "alembic_version" in inspector.get_table_names():
        raise RuntimeError(
            "This is only for databases from before migrations, and yours has them. Nothing was changed. "
            "To update it, run: python -m app.manage apply-migrations"
        )

    existing_columns = {
        column["name"]
        for column in inspector.get_columns("assets")
    }

    migrations = {
        "manufacturer": "VARCHAR(120)",
        "model": "VARCHAR(120)",
        "operating_system": "VARCHAR(120)",
        "os_version": "VARCHAR(80)",
        "criticality": "VARCHAR(20) NOT NULL DEFAULT 'medium'",
        "status": "VARCHAR(30) NOT NULL DEFAULT 'active'",
        "updated_at": "DATETIME",
    }

    with engine.begin() as connection:
        for column_name, definition in migrations.items():

            if column_name not in existing_columns:

                connection.execute(
                    text(
                        f"ALTER TABLE assets ADD COLUMN "
                        f"{column_name} {definition}"
                    )
                )

                print(f"Added column: {column_name}")

        connection.execute(
            text(
                "UPDATE assets SET updated_at = created_at "
                "WHERE updated_at IS NULL"
            )
        )

    print("Asset migration completed successfully.")


if __name__ == "__main__":
    migrate_assets()
