"""Loader integration tests.

These tests intentionally reload the dataset.  They run after the read-only
integrity tests and are slower than the rest of the suite; the loader keeps
the full-refresh design because that is the documented reproducibility model.
"""

from __future__ import annotations

import json

import pytest

import src.database.loader as loader
from src.config import DATA_PROCESSED
from src.database.connection import get_connection

DATA_COUNTS_SQL = """
SELECT 'patient' t, count(*) n FROM patient
UNION ALL SELECT 'visit', count(*) FROM visit
UNION ALL SELECT 'clinical', count(*) FROM clinical_measurement
UNION ALL SELECT 'protein', count(*) FROM protein
UNION ALL SELECT 'protein_measurement', count(*) FROM protein_measurement
UNION ALL SELECT 'peptide', count(*) FROM peptide
UNION ALL SELECT 'peptide_measurement', count(*) FROM peptide_measurement
UNION ALL SELECT 'test_patient', count(*) FROM test_patient
UNION ALL SELECT 'test_visit', count(*) FROM test_visit
UNION ALL SELECT 'test_protein', count(*) FROM test_protein_measurement
UNION ALL SELECT 'test_peptide', count(*) FROM test_peptide_measurement
UNION ALL SELECT 'test_target', count(*) FROM test_target
"""


def _data_counts(dbname: str) -> dict[str, int]:
    with get_connection(dbname) as conn:
        return dict(conn.execute(DATA_COUNTS_SQL).fetchall())


def _latest_run(dbname: str) -> tuple:
    with get_connection(dbname) as conn:
        return conn.execute(
            "SELECT load_run_id, status, detail FROM load_run "
            "ORDER BY load_run_id DESC LIMIT 1"
        ).fetchone()


def test_failed_load_is_recorded_and_previous_snapshot_survives(
    loader_database, monkeypatch
):
    before = _data_counts(loader_database)
    latest = _latest_run(loader_database)
    runs_before = latest[0] if latest else 0

    def fail_copy(*args, **kwargs):
        raise RuntimeError("injected copy failure")

    monkeypatch.setattr(loader, "_copy", fail_copy)
    with pytest.raises(RuntimeError, match="injected copy failure"):
        loader.load_all(dbname=loader_database)

    after = _data_counts(loader_database)
    run_id, status, detail = _latest_run(loader_database)
    assert run_id > runs_before
    assert status == "failed"
    assert "injected copy failure" in detail
    assert before == after


def test_full_refresh_is_idempotent_and_preserves_history(loader_database):
    latest = _latest_run(loader_database)
    before_runs = latest[0] if latest else 0
    first = loader.load_all(dbname=loader_database)
    second = loader.load_all(dbname=loader_database)

    assert first["total_rows_loaded"] == second["total_rows_loaded"] == 1_229_041
    assert first["total_rows_rejected"] == second["total_rows_rejected"] == 0
    assert first["total_rows_skipped"] == second["total_rows_skipped"] == 1
    assert _data_counts(loader_database) == {
        "patient": 1019,
        "visit": 4883,
        "clinical": 4837,
        "protein": 227,
        "protein_measurement": 232741,
        "peptide": 968,
        "peptide_measurement": 981834,
        "test_patient": 2,
        "test_visit": 4,
        "test_protein": 453,
        "test_peptide": 2057,
        "test_target": 16,
    }

    run_id, status, _ = _latest_run(loader_database)
    assert run_id >= before_runs + 2
    assert status == "success"
    with get_connection(loader_database) as conn:
        history = conn.execute("SELECT count(*) FROM load_run").fetchone()[0]
        audit_rows = conn.execute(
            "SELECT count(*) FROM load_audit WHERE load_run_id = %s", (run_id,)
        ).fetchone()[0]
    assert history >= 3
    assert audit_rows == 13


def test_zero_rejection_run_does_not_leave_stale_csv():
    path = DATA_PROCESSED / "rejected_rows.csv"
    assert path.exists()
    header = path.read_text(encoding="utf-8").splitlines()[0]
    assert header == "source_file,row_number,reason,raw_row"
    assert len(path.read_text(encoding="utf-8").splitlines()) == 1
    summary = json.loads((DATA_PROCESSED / "load_summary.json").read_text())
    assert summary["total_rows_rejected"] == 0
