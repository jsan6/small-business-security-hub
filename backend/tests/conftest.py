import os
import tempfile

# Point the app at a throwaway SQLite file before app.database is imported,
# so tests never write to the development database (security_hub.db).
_test_db_dir = tempfile.mkdtemp(prefix="security_hub_tests_")
os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_test_db_dir, 'test.db')}"
