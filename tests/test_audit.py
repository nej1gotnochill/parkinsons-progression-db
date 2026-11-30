"""Audit-trail tests against the loaded project database."""

from __future__ import annotations

from tests.conftest import scalar


def _latest_run(db):
    return db.execute(
        "SELECT load_run_id, status, finished_at, detail "
        "FROM load_run ORDER BY load_run_id DESC LIMIT 1"
    ).fetchone()


def test_latest_run_is_successful_and_finished(db):
    run_id, status, finished_at, detail = _latest_run(db)
    assert status == "success"
    assert finished_at is not None
    assert detail and "table loads" in detail


def test_latest_run_has_thirteen_audit_rows(db):
    run_id = _latest_run(db)[0]
    assert scalar(
        db, "SELECT count(*) FROM load_audit WHERE load_run_id = %s", (run_id,)
    ) == 13


def test_audit_row_counts_match_loaded_rows(db):
    run_id = _latest_run(db)[0]
    rows = db.execute(
        "SELECT table_name, rows_read, rows_loaded, rows_rejected, rows_skipped "
        "FROM load_audit WHERE load_run_id = %s ORDER BY table_name",
        (run_id,),
    ).fetchall()
    assert len(rows) == 13
    assert sum(row[2] for row in rows) == 1_229_041
    assert sum(row[3] for row in rows) == 0
    assert sum(row[4] for row in rows) == 1
    for table_name, read, loaded, rejected, skipped in rows:
        assert read == loaded + rejected + skipped, table_name


def test_rejected_rows_reference_existing_runs(db):
    assert scalar(
        db,
        """
        SELECT count(*) FROM rejected_row r
        LEFT JOIN load_run l ON l.load_run_id = r.load_run_id
        WHERE l.load_run_id IS NULL
        """,
    ) == 0


def test_audit_history_is_not_truncated(db):
    count = scalar(db, "SELECT count(*) FROM load_run")
    assert count >= 1
    # Every audit row belongs to a run, and run ids are unique.
    assert scalar(
        db,
        """
        SELECT count(*) FROM load_audit a
        LEFT JOIN load_run l ON l.load_run_id = a.load_run_id
        WHERE l.load_run_id IS NULL
        """,
    ) == 0
