"""Schema tests: connection, tables, constraints, indexes, views."""

from __future__ import annotations

import pytest

from tests.conftest import scalar

EXPECTED_TABLES = {
    "patient", "visit", "clinical_measurement", "protein",
    "protein_measurement", "peptide", "peptide_measurement",
    "test_patient", "test_visit", "test_protein_measurement",
    "test_peptide_measurement", "test_target", "load_run", "load_audit",
    "rejected_row",
}

EXPECTED_VIEWS = {
    "patient_visit_history", "updrs_progression_view",
    "protein_measurement_view", "peptide_measurement_view",
    "clinical_biomarker_view", "cohort_summary_view",
}

EXPECTED_FOREIGN_KEYS = {
    "fk_visit_patient",
    "fk_clinical_measurement_visit",
    "fk_protein_measurement_visit",
    "fk_protein_measurement_protein",
    "fk_peptide_protein",
    "fk_peptide_measurement_visit",
    "fk_peptide_measurement_peptide",
    "fk_test_visit_patient",
    "fk_test_protein_measurement_visit",
    "fk_test_peptide_measurement_visit",
    "fk_test_target_visit",
    "fk_load_audit_run",
    "fk_rejected_row_run",
}

EXPECTED_UNIQUE = {
    "uq_visit_patient_month",
    "uq_test_visit_patient_month",
    "uq_test_target_visit_part",
    "uq_peptide_protein_sequence",
    "uq_load_audit_run_table_source",
}

EXPECTED_CHECK = {
    "ck_patient_id_positive",
    "ck_patient_cohort",
    "ck_visit_id_format",
    "ck_visit_month_non_negative",
    "ck_updrs_1_range",
    "ck_updrs_2_range",
    "ck_updrs_3_range",
    "ck_updrs_4_range",
    "ck_clinical_not_empty",
    "ck_protein_uniprot_format",
    "ck_protein_measurement_positive",
    "ck_peptide_sequence_not_empty",
    "ck_peptide_measurement_positive",
    "ck_test_visit_month",
    "ck_test_group_key",
    "ck_test_protein_positive",
    "ck_test_peptide_positive",
    "ck_test_target_updrs_part",
    "ck_load_run_status",
}


def test_connection_reports_server_version(database):
    assert database["connected"] is True
    assert "PostgreSQL" in database["server_version"]


def test_all_tables_exist_exactly(db):
    rows = db.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
    ).fetchall()
    assert {row[0] for row in rows} == EXPECTED_TABLES


def test_all_views_exist_exactly(db):
    rows = db.execute(
        "SELECT viewname FROM pg_views WHERE schemaname = 'public'"
    ).fetchall()
    assert {row[0] for row in rows} == EXPECTED_VIEWS


def test_every_table_has_primary_key(db):
    without_pk = db.execute(
        """
        SELECT c.relname
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind = 'r'
          AND NOT EXISTS (
              SELECT 1 FROM pg_constraint k
              WHERE k.conrelid = c.oid AND k.contype = 'p'
          )
        ORDER BY 1
        """
    ).fetchall()
    assert without_pk == []


def test_primary_key_count_is_15(db):
    assert scalar(
        db,
        """
        SELECT count(*) FROM pg_constraint
        WHERE contype = 'p' AND connamespace = 'public'::regnamespace
        """,
    ) == 15


def test_foreign_keys_are_exact(db):
    names = {
        row[0]
        for row in db.execute(
            """
            SELECT conname FROM pg_constraint
            WHERE contype = 'f' AND connamespace = 'public'::regnamespace
            """
        ).fetchall()
    }
    assert names == EXPECTED_FOREIGN_KEYS


def test_unique_constraints_are_exact(db):
    names = {
        row[0]
        for row in db.execute(
            """
            SELECT conname FROM pg_constraint
            WHERE contype = 'u' AND connamespace = 'public'::regnamespace
            """
        ).fetchall()
    }
    assert names == EXPECTED_UNIQUE


def test_check_constraints_are_exact(db):
    names = {
        row[0]
        for row in db.execute(
            """
            SELECT conname FROM pg_constraint
            WHERE contype = 'c' AND connamespace = 'public'::regnamespace
            """
        ).fetchall()
    }
    assert names == EXPECTED_CHECK


def test_not_null_key_columns(db):
    rows = db.execute(
        """
        SELECT table_name, column_name, is_nullable
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND ((table_name = 'clinical_measurement' AND column_name = 'visit_id')
            OR (table_name = 'visit' AND column_name IN ('visit_id', 'patient_id', 'visit_month')))
        """
    ).fetchall()
    assert len(rows) == 4
    assert all(row[2] == "NO" for row in rows)


def test_research_indexes_exist(db):
    names = {
        row[0]
        for row in db.execute(
            "SELECT indexname FROM pg_indexes WHERE schemaname = 'public'"
        ).fetchall()
    }
    for index in (
        "idx_protein_measurement_uniprot",
        "idx_peptide_measurement_peptide",
        "idx_peptide_uniprot",
        "idx_test_protein_measurement_uniprot",
        "idx_test_peptide_measurement_sequence",
        "idx_load_audit_run",
        "idx_rejected_row_run",
    ):
        assert index in names, f"missing index {index}"


def test_loader_rejects_bad_updrs(db):
    """The CHECK range constraint must refuse an impossible score."""
    with pytest.raises(Exception) as exc:
        db.execute(
            "INSERT INTO clinical_measurement (visit_id, updrs_1) "
            "VALUES ('55_0', 99)"
        )
    assert "ck_updrs_1_range" in str(exc.value)
