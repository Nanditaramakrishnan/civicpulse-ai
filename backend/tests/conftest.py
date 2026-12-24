"""Test setup.

- Tests run against a separate database, <DB_NAME>_test, never the dev database.
- It is reset once per test run with `alembic downgrade base` + `upgrade head`,
  so every migration's upgrade AND downgrade path is exercised.
- The app's DB role deliberately has no CREATEDB privilege, so the test database
  is created once by an admin (see README / error message below).
- Each test runs inside a transaction that is rolled back afterwards, so tests
  are isolated and leave no data behind.
"""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

# Point the app at the test database BEFORE anything imports `database`
# (which builds its engine from settings at import time).
from config import Settings, get_settings

_base_db = Settings().db_name
TEST_DB_NAME = os.environ.get("TEST_DB_NAME", f"{_base_db}_test")
if not TEST_DB_NAME.endswith("_test"):
    raise RuntimeError(f"Refusing to run tests against non-test database {TEST_DB_NAME!r}")
os.environ["DB_NAME"] = TEST_DB_NAME
# Tests never call a real LLM (no network, no cost), whatever backend/.env says.
os.environ["LLM_PROVIDER"] = "fake"
os.environ["APP_ENV"] = "test"
# The daily demo reset would run on its own connection, outside each test's
# rolled-back transaction; tests call services/demo_cleanup.py directly instead.
os.environ["DEMO_DAILY_RESET"] = "false"
get_settings.cache_clear()

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.exc import OperationalError  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from database import engine, get_db  # noqa: E402
from main import app  # noqa: E402

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _check_test_database_exists() -> None:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except OperationalError as exc:
        if f'database "{TEST_DB_NAME}" does not exist' in str(exc):
            pytest.exit(
                f"Test database {TEST_DB_NAME!r} does not exist. Create it once as an admin:\n"
                f'  createdb -U postgres -O {get_settings().db_user} {TEST_DB_NAME}',
                returncode=2,
            )
        raise


@pytest.fixture(scope="session", autouse=True)
def test_database() -> Iterator[None]:
    _check_test_database_exists()
    alembic_cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    command.downgrade(alembic_cfg, "base")
    command.upgrade(alembic_cfg, "head")
    yield
    engine.dispose()


@pytest.fixture
def db() -> Iterator[Session]:
    """A session whose work is rolled back after each test.

    The app's own commits become SAVEPOINT releases inside the outer
    transaction, so even code that calls commit() leaves nothing behind.
    """
    connection = engine.connect()
    outer = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        outer.rollback()
        connection.close()


@pytest.fixture
def client(db: Session) -> Iterator[TestClient]:
    """HTTP client whose requests share the test's rolled-back session."""
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
