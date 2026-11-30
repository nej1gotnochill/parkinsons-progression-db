"""Query, view and CRUD tests."""

from __future__ import annotations

import pytest

from src.database import crud
from src.database.connection import get_connection
from src.database.queries import load_queries, run_queries
from tests.conftest import scalar


def test_query_library_has_all_25_queries():
    queries = load_queries()
    assert len(queries) == 25
    assert [q.number for q in queries] == list(range(1, 26))


def test_every_research_query_executes():
    results = run_queries()
    failures = [r for r in results if not r["ok"]]
    assert failures == [], f"failing queries: {failures}"


def test_patient_visit_history_view(db):
    assert scalar(db, "SELECT count(*) FROM patient_visit_history") > 4800


def test_progression_view_uses_elapsed_months(db):
    assert scalar(
        db,
        """
        SELECT count(*) FROM updrs_progression_view
        WHERE months_elapsed IS NOT NULL AND months_elapsed <= 0
        """,
    ) == 0
    assert scalar(
        db, "SELECT count(*) FROM updrs_progression_view WHERE visit_rank > 1"
    ) > 3000


def test_biomarker_views_join_clinical_scores(db):
    assert scalar(
        db,
        """
        SELECT count(*) FROM protein_measurement_view
        WHERE updrs_total_1_3 IS NOT NULL
        """,
    ) > 200000
    assert scalar(
        db,
        """
        SELECT count(*) FROM peptide_measurement_view
        WHERE peptide_sequence IS NOT NULL
        """,
    ) > 900000


def test_cohort_summary_view(db):
    rows = db.execute(
        "SELECT cohort, patients FROM cohort_summary_view ORDER BY cohort"
    ).fetchall()
    cohorts = {row[0]: row[1] for row in rows}
    assert cohorts == {"supplemental_clinical": 771, "train_clinical": 248}


def test_clinical_biomarker_view_counts(db):
    assert scalar(
        db,
        """
        SELECT count(*) FROM clinical_biomarker_view
        WHERE n_proteins = 0 AND n_peptides = 0
        """,
    ) > 0


def test_crud_roundtrip(test_database):
    """Create, read, update and delete through the parameterized CRUD API."""
    patient_id = 99101
    visit_id = f"{patient_id}_0"
    dbname = test_database
    try:
        assert crud.create_patient(patient_id, "train_clinical", dbname).ok
        assert crud.create_visit(visit_id, patient_id, 0, dbname).ok
        assert crud.create_measurement(visit_id, 5, 4, 18, None, True, dbname).ok

        read = crud.read_patient(patient_id, dbname)
        assert read.ok and read.data["cohort"] == "train_clinical"

        history = crud.read_visit_history(patient_id, dbname)
        assert history.ok and len(history.data) == 1
        assert history.data[0]["updrs_total_1_3"] == 27

        assert crud.update_patient_cohort(
            patient_id, "supplemental_clinical", dbname
        ).ok
        assert crud.read_patient(patient_id, dbname).data["cohort"] == "supplemental_clinical"

        updated = crud.update_visit_month(visit_id, 3, dbname)
        assert updated.ok
        new_visit_id = f"{patient_id}_3"
        assert updated.data["visit_id"] == new_visit_id
        assert crud.read_visit_history(patient_id, dbname).data[0]["visit_id"] == new_visit_id
        assert crud.read_visit_history(patient_id, dbname).data[0]["visit_month"] == 3

        assert crud.delete_visit(new_visit_id, dbname).ok
        assert crud.read_visit_history(patient_id, dbname).data == []
    finally:
        crud.delete_patient(patient_id, dbname)


def test_visit_month_update_keeps_encoded_visit_id(test_database):
    """Regression: moving a visit must not leave visit_id stale."""
    patient_id = 99102
    visit_id = f"{patient_id}_0"
    dbname = test_database
    try:
        assert crud.create_patient(patient_id, "train_clinical", dbname).ok
        assert crud.create_visit(visit_id, patient_id, 0, dbname).ok
        assert crud.create_measurement(visit_id, 5, 4, 18, None, True, dbname).ok

        result = crud.update_visit_month(visit_id, 3, dbname)
        assert result.ok
        assert result.data["visit_id"] == f"{patient_id}_3"
        with get_connection(dbname) as conn:
            row = conn.execute(
                "SELECT visit_id, visit_month FROM visit WHERE patient_id = %s",
                (patient_id,),
            ).fetchone()
            child = conn.execute(
                "SELECT visit_id FROM clinical_measurement WHERE visit_id = %s",
                (f"{patient_id}_3",),
            ).fetchone()
        assert row == (f"{patient_id}_3", 3)
        assert child == (f"{patient_id}_3",)
    finally:
        crud.delete_patient(patient_id, dbname)


def test_duplicate_patient_is_rejected(test_database):
    """Inserting an existing primary key must fail cleanly, not overwrite."""
    patient_id = 99103
    dbname = test_database
    try:
        assert crud.create_patient(patient_id, "train_clinical", dbname).ok
        result = crud.create_patient(patient_id, "train_clinical", dbname)
        assert result.ok is False
        assert "not inserted" in result.message
    finally:
        crud.delete_patient(patient_id, dbname)


def test_foreign_key_violation_is_refused(db):
    with pytest.raises(Exception):
        db.execute(
            "INSERT INTO visit (visit_id, patient_id, visit_month) "
            "VALUES ('424242_0', 424242, 0)"
        )


def test_duplicate_visit_month_is_refused(db):
    patient_id = scalar(db, "SELECT min(patient_id) FROM patient")
    with pytest.raises(Exception):
        db.execute(
            "INSERT INTO visit (visit_id, patient_id, visit_month) "
            "VALUES (%s, %s, 0)",
            (f"{patient_id}_999", patient_id),
        )


def test_read_biomarkers_for_a_known_visit(db):
    visit_id = scalar(
        db, "SELECT min(visit_id) FROM protein_measurement"
    )
    result = crud.read_biomarkers(visit_id)
    assert result.ok
    assert len(result.data["proteins"]) > 0


def _sql(number: int) -> str:
    return next(q.sql for q in load_queries() if q.number == number)


def test_query_8_is_training_cohort_only(db):
    rows = db.execute(_sql(8)).fetchall()
    assert len(rows) == 4
    assert {row[0] for row in rows} == {"updrs_1", "updrs_2", "updrs_3", "updrs_4"}
    assert all(row[1] <= 2615 for row in rows)


def test_query_11_has_no_trivial_having():
    assert "HAVING" not in _sql(11).upper()


def test_query_18_is_patient_level_and_training_only(db):
    rows = db.execute(_sql(18)).fetchall()
    assert rows
    assert all(row[1] == "train_clinical" for row in rows)
    benchmark = scalar(
        db,
        """
        SELECT AVG(patient_mean) FROM (
            SELECT AVG(cm.updrs_3) AS patient_mean
            FROM clinical_measurement cm
            JOIN visit v USING (visit_id)
            JOIN patient p USING (patient_id)
            WHERE p.cohort = 'train_clinical' AND cm.updrs_3 IS NOT NULL
            GROUP BY p.patient_id
        ) s
        """,
    )
    assert all(float(row[2]) >= float(benchmark) for row in rows)


def test_queries_21_and_22_use_training_cohort(db):
    train_ids = {
        row[0] for row in db.execute(
            "SELECT patient_id FROM patient WHERE cohort = 'train_clinical'"
        ).fetchall()
    }
    for number in (21, 22):
        rows = db.execute(_sql(number)).fetchall()
        assert rows
        assert {row[0] for row in rows} <= train_ids
    assert "cohort = 'train_clinical'" in _sql(22)


def test_query_23_uses_one_tertile_per_visit(db):
    rows = db.execute(_sql(23)).fetchall()
    assert rows
    assert len(rows[0]) == 7
    assert all(sum(row[1:4]) > 0 for row in rows)
    multiple = scalar(
        db,
        """
        WITH visit_severity AS (
            SELECT visit_id, updrs_3,
                   NTILE(3) OVER (ORDER BY updrs_3) AS severity_tertile
            FROM (
                SELECT DISTINCT visit_id, updrs_3
                FROM clinical_measurement
                WHERE updrs_3 IS NOT NULL
            ) unique_visits
        )
        SELECT count(*) FROM (
            SELECT visit_id FROM visit_severity
            GROUP BY visit_id HAVING count(DISTINCT severity_tertile) > 1
        ) s
        """,
    )
    assert multiple == 0


def test_query_24_uses_visit_level_tertiles(db):
    rows = db.execute(_sql(24)).fetchall()
    assert rows
    assert all(sum(row[2:4]) > 0 for row in rows)
    assert "visit_severity" in _sql(24)


def test_query_25_returns_missing_biomarker_visits(db):
    rows = db.execute(_sql(25)).fetchall()
    assert rows
    assert all(row[3] > 0 for row in rows)
    assert max(row[3] for row in rows) > 0
    assert sum(row[3] for row in rows) <= 4883
