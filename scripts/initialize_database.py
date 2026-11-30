"""Create the PostgreSQL database and apply the schema scripts.

Usage
-----
    python -m scripts.initialize_database            # create if missing
    python -m scripts.initialize_database --reset    # drop tables and rebuild

The script is idempotent: it creates the database only when it is missing
and refuses to re-apply the schema on top of existing tables unless
``--reset`` is given (which drops the project tables, not the database).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from src.config import SQL_DIR, get_db_config
from src.database.connection import (
    create_database,
    database_exists,
    get_connection,
    run_sql_file,
)

SCHEMA_SCRIPTS = [
    "02_create_tables.sql",
    "03_constraints.sql",
    "04_indexes.sql",
]

TABLE_ORDER = [
    "rejected_row",
    "load_audit",
    "load_run",
    "test_target",
    "test_peptide_measurement",
    "test_protein_measurement",
    "test_visit",
    "test_patient",
    "peptide_measurement",
    "peptide",
    "protein_measurement",
    "protein",
    "clinical_measurement",
    "visit",
    "patient",
]


def tables_exist() -> bool:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT to_regclass('public.patient') IS NOT NULL"
        ).fetchone()
    return bool(row and row[0])


def reset_schema() -> None:
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            f"DROP TABLE IF EXISTS {', '.join(TABLE_ORDER)} CASCADE"
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Initialise the project database")
    parser.add_argument("--reset", action="store_true",
                        help="drop the project tables and recreate them")
    args = parser.parse_args(argv)

    config = get_db_config()
    created = create_database(config.dbname)
    print(
        f"Database '{config.dbname}': "
        f"{'created' if created else 'already exists'} "
        f"({config.host}:{config.port})"
    )

    if tables_exist():
        if not args.reset:
            print(
                "Schema already present. Use --reset to drop and recreate the "
                "project tables."
            )
            return 0
        reset_schema()
        print("Dropped existing project tables")

    for script in SCHEMA_SCRIPTS:
        path: Path = SQL_DIR / script
        run_sql_file(path)
        print(f"Applied {script}")

    with get_connection() as conn:
        tables = conn.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public' "
            "ORDER BY tablename"
        ).fetchall()
    print(f"Schema ready with {len(tables)} tables:")
    print(", ".join(name for (name,) in tables))
    return 0


if __name__ == "__main__":
    sys.exit(main())
