"""Shared pytest fixtures.

Read-only tests run against the loaded project database.  Write/CRUD tests
use a dedicated database (``DB_TEST_NAME``) that is created from the same SQL
schema and dropped at the end of the session, so they cannot alter the loaded
snapshot.

The schema fixture applies scripts 02-04 and 06; it never loads the Kaggle
dataset into the test database.
"""

from __future__ import annotations

import pytest

from src.config import SQL_DIR, get_db_config, get_test_db_config
from src.database.connection import (
    create_database,
    database_exists,
    drop_database,
    get_connection,
    healthcheck,
    run_sql_file,
)


@pytest.fixture(scope="session")
def database() -> dict:
    """Skip the whole suite when PostgreSQL or the loaded schema is absent."""
    info = healthcheck()
    if not info.get("connected"):
        pytest.skip(f"PostgreSQL not reachable: {info.get('error')}")

    with get_connection() as conn:
        schema = conn.execute(
            "SELECT to_regclass('public.patient') IS NOT NULL"
        ).fetchone()[0]
        if not schema:
            pytest.skip(
                "Schema missing - run python -m scripts.initialize_database"
            )
        patients = conn.execute("SELECT count(*) FROM patient").fetchone()[0]
        if not patients:
            pytest.skip("No data - run python -m scripts.load_dataset")
    return info


@pytest.fixture()
def db(database):
    """A connection whose work is always rolled back at teardown."""
    conn = get_connection()
    try:
        yield conn
    finally:
        conn.rollback()
        conn.close()


@pytest.fixture(scope="session")
def test_database() -> str:
    """Isolated schema-only database for CRUD and cascade tests."""
    cfg = get_test_db_config()
    if cfg.dbname == get_db_config().dbname:
        pytest.skip("DB_TEST_NAME must differ from DB_NAME")
    try:
        if database_exists(cfg.dbname):
            drop_database(cfg.dbname)
        create_database(cfg.dbname)
        for script in (
            "02_create_tables.sql",
            "03_constraints.sql",
            "04_indexes.sql",
            "06_views.sql",
        ):
            run_sql_file(SQL_DIR / script, cfg.dbname)
    except Exception as exc:  # pragma: no cover - depends on privileges
        pytest.skip(f"Could not create test database {cfg.dbname}: {exc}")

    yield cfg.dbname

    try:
        drop_database(cfg.dbname)
    except Exception:  # pragma: no cover - cleanup best effort
        pass


@pytest.fixture(scope="session")
def loader_database(test_database) -> str:
    """Separate schema-only database for loader integration tests.

    The loader tests refresh a full 1.2 M-row snapshot twice. They must not
    touch the loaded project database or its audit history, so they get their
    own database, created and dropped with the same schema scripts.
    """
    cfg = get_test_db_config()
    name = f"{cfg.dbname}_loader"
    try:
        if database_exists(name):
            drop_database(name)
        create_database(name)
        for script in (
            "02_create_tables.sql",
            "03_constraints.sql",
            "04_indexes.sql",
            "06_views.sql",
        ):
            run_sql_file(SQL_DIR / script, name)
    except Exception as exc:  # pragma: no cover - depends on privileges
        pytest.skip(f"Could not create loader test database {name}: {exc}")

    yield name

    try:
        drop_database(name)
    except Exception:  # pragma: no cover - cleanup best effort
        pass


def scalar(conn, sql: str, params: tuple | dict | None = None):
    row = conn.execute(sql, params).fetchone()
    return row[0] if row else None
