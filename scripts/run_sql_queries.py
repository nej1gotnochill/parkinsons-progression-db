"""Execute the numbered research query library against PostgreSQL.

Usage
-----
    python -m scripts.run_sql_queries

Each query is executed once; the script prints OK/FAILED with the number
of preview rows fetched, so a broken query cannot go unnoticed.
"""

from __future__ import annotations

import sys

from src.database.queries import run_queries


def main() -> int:
    results = run_queries()
    failures = 0
    for result in results:
        if result["ok"]:
            print(
                f"QUERY {result['number']:>2}  OK    "
                f"{result['rows_preview']} rows previewed  {result['title']}"
            )
        else:
            failures += 1
            print(f"QUERY {result['number']:>2}  FAIL  {result['title']}")
            print(f"          {result['error']}")
    print(f"\n{len(results) - failures}/{len(results)} queries executed successfully")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
