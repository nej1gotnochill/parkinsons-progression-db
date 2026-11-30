"""PostgreSQL connection management.

Provides thin helpers over psycopg (v3) and SQLAlchemy so that every
script, notebook and test opens the database the same way, using
credentials from the environment only.
"""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import psycopg
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from src.config import DbConfig, get_db_config

MAINTENANCE_DB = "postgres"


def get_connection(dbname: str | None = None) -> psycopg.Connection:
    """Open a psycopg connection to the project database."""
    config = get_db_config()
    return psycopg.connect(config.dsn(dbname), connect_timeout=10)


@contextmanager
def transaction(dbname: str | None = None) -> Iterator[psycopg.Connection]:
    """Yield a connection inside a transaction, committing on success."""
    conn = get_connection(dbname)
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def get_engine(dbname: str | None = None) -> Engine:
    """SQLAlchemy engine (psycopg driver) for pandas / SQL tooling."""
    config = get_db_config()
    return create_engine(config.sqlalchemy_url(dbname), future=True)


def connect_admin() -> psycopg.Connection:
    """Connect to the maintenance database (needed to CREATE DATABASE)."""
    config = get_db_config()
    return psycopg.connect(
        config.dsn(MAINTENANCE_DB), autocommit=True, connect_timeout=10
    )


def database_exists(dbname: str | None = None) -> bool:
    name = dbname or get_db_config().dbname
    with psycopg.connect(
        get_db_config().dsn(MAINTENANCE_DB), autocommit=True, connect_timeout=10
    ) as conn:
        row = conn.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (name,)
        ).fetchone()
    return row is not None


def create_database(dbname: str | None = None) -> bool:
    """Create the database if it does not exist. Returns True if created."""
    from psycopg import sql

    name = dbname or get_db_config().dbname
    if database_exists(name):
        return False
    with connect_admin() as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    return True


def drop_database(dbname: str) -> None:
    """Drop a database, terminating open sessions first (tests only)."""
    from psycopg import sql

    with connect_admin() as conn:
        conn.execute(
            sql.SQL(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = {} AND pid <> pg_backend_pid()"
            ).format(sql.Literal(dbname))
        )
        conn.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(dbname)))


def run_sql_file(path: str | Path, dbname: str | None = None) -> None:
    """Execute a .sql file as a single script (DDL, views, queries)."""
    script = Path(path).read_text(encoding="utf-8")
    with psycopg.connect(get_db_config().dsn(dbname), autocommit=True) as conn:
        conn.execute(script)


def fetch_records(query: str, params: tuple | dict | None = None) -> list[tuple]:
    """Run a read-only query and return all rows."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(query, params)
        return cur.fetchall()


def database_version() -> str:
    with get_connection() as conn:
        row = conn.execute("SELECT version()").fetchone()
    return row[0] if row else "unknown"


def scalar(query: str, params: tuple | dict | None = None):
    """Return a single scalar value, or None when the query returns nothing."""
    with get_connection() as conn:
        row = conn.execute(query, params).fetchone()
    return row[0] if row else None


def read_sql(query: str, params: dict | None = None):
    """Read a query into a pandas DataFrame."""
    import pandas as pd

    engine = get_engine()
    with engine.connect() as conn:
        return pd.read_sql(text(query), conn, params=params or {})


def healthcheck() -> dict:
    """Small connectivity summary used by scripts and notebooks."""
    config: DbConfig = get_db_config()
    try:
        return {
            "connected": True,
            "host": config.host,
            "port": config.port,
            "database": config.dbname,
            "server_version": database_version(),
        }
    except Exception as exc:  # pragma: no cover - depends on environment
        return {
            "connected": False,
            "host": config.host,
            "port": config.port,
            "database": config.dbname,
            "error": str(exc),
        }
