"""Load the raw CSVs into PostgreSQL.

Usage
-----
    python -m scripts.load_dataset

The loader performs a full refresh inside one transaction: the data tables
are truncated and reloaded from ``data/raw``. Running it twice yields the
same database state.
"""

from __future__ import annotations

import sys

from src.database.loader import load_all


def main() -> int:
    summary = load_all()
    print(f"Load run {summary['load_run_id']} completed")
    print(
        f"{'table':<26}{'rows read':>12}{'loaded':>12}"
        f"{'rejected':>10}{'skipped':>9}"
    )
    print("-" * 69)
    for row in summary["tables"]:
        print(
            f"{row['table']:<26}{row['rows_read']:>12,}"
            f"{row['rows_loaded']:>12,}{row['rows_rejected']:>10,}"
            f"{row['rows_skipped']:>9,}"
        )
    print("-" * 69)
    print(
        f"{'TOTAL':<26}{'':>12}"
        f"{summary['total_rows_loaded']:>12,}"
        f"{summary['total_rows_rejected']:>10,}"
        f"{summary['total_rows_skipped']:>9,}"
    )
    print("\nAudit trail written to data/processed/load_summary.csv")
    return 0


if __name__ == "__main__":
    sys.exit(main())
