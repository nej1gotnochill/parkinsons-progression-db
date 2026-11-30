"""Referential-action tests on the schema-only test database."""

from __future__ import annotations

import pytest

from src.database.connection import get_connection


def _patient_with_visit(conn, patient_id: int = 99201) -> str:
    visit_id = f"{patient_id}_0"
    conn.execute(
        "INSERT INTO patient (patient_id, cohort) VALUES (%s, 'train_clinical')",
        (patient_id,),
    )
    conn.execute(
        "INSERT INTO visit (visit_id, patient_id, visit_month) VALUES (%s, %s, 0)",
        (visit_id, patient_id),
    )
    return visit_id


def test_patient_visit_measurement_cascade(test_database):
    with get_connection(test_database) as conn:
        visit_id = _patient_with_visit(conn)
        conn.execute(
            "INSERT INTO clinical_measurement (visit_id, updrs_1) VALUES (%s, 5)",
            (visit_id,),
        )
        conn.execute("INSERT INTO protein (uniprot_id) VALUES ('P12345')")
        conn.execute(
            "INSERT INTO protein_measurement (visit_id, uniprot_id, npx) "
            "VALUES (%s, 'P12345', 100)",
            (visit_id,),
        )
        conn.execute(
            "INSERT INTO peptide (uniprot_id, peptide_sequence) "
            "VALUES ('P12345', 'PEPTIDE')"
        )
        peptide_id = conn.execute(
            "SELECT peptide_id FROM peptide WHERE uniprot_id = 'P12345'"
        ).fetchone()[0]
        conn.execute(
            "INSERT INTO peptide_measurement (visit_id, peptide_id, peptide_abundance) "
            "VALUES (%s, %s, 200)",
            (visit_id, peptide_id),
        )

    with get_connection(test_database) as conn:
        conn.execute("DELETE FROM patient WHERE patient_id = 99201")
        for table in ("visit", "clinical_measurement", "protein_measurement",
                      "peptide_measurement"):
            assert conn.execute(
                f"SELECT count(*) FROM {table}"
            ).fetchone()[0] == 0
        # Reference rows are not owned by the patient and remain.
        assert conn.execute("SELECT count(*) FROM protein").fetchone()[0] == 1
        assert conn.execute("SELECT count(*) FROM peptide").fetchone()[0] == 1
        conn.execute("DELETE FROM peptide WHERE uniprot_id = 'P12345'")
        conn.execute("DELETE FROM protein WHERE uniprot_id = 'P12345'")


def test_protein_delete_is_restricted(test_database):
    with get_connection(test_database) as conn:
        visit_id = _patient_with_visit(conn, 99202)
        conn.execute("INSERT INTO protein (uniprot_id) VALUES ('P12346')")
        conn.execute(
            "INSERT INTO protein_measurement (visit_id, uniprot_id, npx) "
            "VALUES (%s, 'P12346', 100)",
            (visit_id,),
        )

    with get_connection(test_database) as conn:
        with pytest.raises(Exception) as exc:
            conn.execute("DELETE FROM protein WHERE uniprot_id = 'P12346'")
        assert "fk_protein_measurement_protein" in str(exc.value)
        conn.rollback()
        conn.execute("DELETE FROM patient WHERE patient_id = 99202")
        conn.execute("DELETE FROM protein WHERE uniprot_id = 'P12346'")


def test_test_cluster_is_self_contained_and_cascades(test_database):
    with get_connection(test_database) as conn:
        conn.execute("INSERT INTO test_patient (patient_id) VALUES (99301)")
        conn.execute(
            "INSERT INTO test_visit (visit_id, patient_id, visit_month, group_key) "
            "VALUES ('99301_0', 99301, 0, 0)"
        )
        conn.execute(
            "INSERT INTO test_target (row_id, visit_id, updrs_test) "
            "VALUES ('row_99301', '99301_0', 'updrs_1')"
        )
        conn.execute(
            "INSERT INTO test_protein_measurement (visit_id, uniprot_id, npx) "
            "VALUES ('99301_0', 'P12345', 100)"
        )
        conn.execute(
            "INSERT INTO test_peptide_measurement "
            "(visit_id, uniprot_id, peptide_sequence, peptide_abundance) "
            "VALUES ('99301_0', 'P12345', 'PEPTIDE', 100)"
        )

    with get_connection(test_database) as conn:
        with pytest.raises(Exception):
            conn.execute(
                "INSERT INTO test_target (row_id, visit_id, updrs_test) "
                "VALUES ('row_99302', '99301_0', 'updrs_1')"
            )
        conn.rollback()

    with get_connection(test_database) as conn:
        conn.execute("DELETE FROM test_patient WHERE patient_id = 99301")
        for table in ("test_visit", "test_target", "test_protein_measurement",
                      "test_peptide_measurement"):
            assert conn.execute(
                f"SELECT count(*) FROM {table}"
            ).fetchone()[0] == 0
