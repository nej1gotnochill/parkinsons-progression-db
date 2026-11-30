"""Parameterized CRUD operations.

Every function uses a parameterized statement (never string formatting) and
an explicit transaction, so callers get all-or-nothing behaviour and the
code is not exposed to SQL injection.  The functions return plain Python
values so they can be used from scripts, notebooks and tests.

The optional ``dbname`` argument lets the test suite run write operations
against the dedicated test database (``DB_TEST_NAME``) instead of the loaded
project database.  It defaults to the configured ``DB_NAME``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.database.connection import get_connection


@dataclass
class CrudResult:
    ok: bool
    message: str
    data: Any = None


# ---------------------------------------------------------------------
# CREATE
# ---------------------------------------------------------------------
def create_patient(patient_id: int, cohort: str = "train_clinical",
                   dbname: str | None = None) -> CrudResult:
    """Insert one patient. Fails cleanly on duplicate primary key."""
    with get_connection(dbname) as conn:
        try:
            with conn.transaction():
                conn.execute(
                    "INSERT INTO patient (patient_id, cohort) VALUES (%s, %s)",
                    (patient_id, cohort),
                )
        except Exception as exc:
            return CrudResult(False, f"patient {patient_id} not inserted: {exc}")
    return CrudResult(True, f"patient {patient_id} inserted", {"patient_id": patient_id})


def create_visit(visit_id: str, patient_id: int, visit_month: int,
                 dbname: str | None = None) -> CrudResult:
    """Insert one visit; the patient must already exist (FK enforced)."""
    with get_connection(dbname) as conn:
        try:
            with conn.transaction():
                conn.execute(
                    "INSERT INTO visit (visit_id, patient_id, visit_month) "
                    "VALUES (%s, %s, %s)",
                    (visit_id, patient_id, visit_month),
                )
        except Exception as exc:
            return CrudResult(False, f"visit {visit_id} not inserted: {exc}")
    return CrudResult(True, f"visit {visit_id} inserted", {"visit_id": visit_id})


def create_measurement(visit_id: str, updrs_1: int | None, updrs_2: int | None,
                       updrs_3: int | None, updrs_4: int | None,
                       on_medication: bool | None,
                       dbname: str | None = None) -> CrudResult:
    """Insert (or replace) the clinical measurement of one visit."""
    with get_connection(dbname) as conn:
        try:
            with conn.transaction():
                conn.execute(
                    """
                    INSERT INTO clinical_measurement
                        (visit_id, updrs_1, updrs_2, updrs_3, updrs_4, on_medication)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (visit_id) DO UPDATE SET
                        updrs_1 = EXCLUDED.updrs_1,
                        updrs_2 = EXCLUDED.updrs_2,
                        updrs_3 = EXCLUDED.updrs_3,
                        updrs_4 = EXCLUDED.updrs_4,
                        on_medication = EXCLUDED.on_medication
                    """,
                    (visit_id, updrs_1, updrs_2, updrs_3, updrs_4, on_medication),
                )
        except Exception as exc:
            return CrudResult(False, f"measurement for {visit_id} not saved: {exc}")
    return CrudResult(True, f"measurement for {visit_id} saved", {"visit_id": visit_id})


# ---------------------------------------------------------------------
# READ
# ---------------------------------------------------------------------
def read_patient(patient_id: int, dbname: str | None = None) -> CrudResult:
    with get_connection(dbname) as conn:
        row = conn.execute(
            "SELECT patient_id, cohort FROM patient WHERE patient_id = %s",
            (patient_id,),
        ).fetchone()
    if row is None:
        return CrudResult(False, f"patient {patient_id} not found")
    return CrudResult(True, "patient found", {"patient_id": row[0], "cohort": row[1]})


def read_visit_history(patient_id: int, dbname: str | None = None) -> CrudResult:
    with get_connection(dbname) as conn:
        rows = conn.execute(
            """
            SELECT visit_id, visit_month, updrs_1, updrs_2, updrs_3, updrs_4,
                   updrs_total_1_3, on_medication
            FROM patient_visit_history
            WHERE patient_id = %s
            ORDER BY visit_month
            """,
            (patient_id,),
        ).fetchall()
    columns = ["visit_id", "visit_month", "updrs_1", "updrs_2", "updrs_3",
               "updrs_4", "updrs_total_1_3", "on_medication"]
    return CrudResult(True, f"{len(rows)} visits", [dict(zip(columns, r)) for r in rows])


def read_biomarkers(visit_id: str, dbname: str | None = None) -> CrudResult:
    with get_connection(dbname) as conn:
        proteins = conn.execute(
            "SELECT uniprot_id, npx FROM protein_measurement "
            "WHERE visit_id = %s ORDER BY uniprot_id LIMIT 50",
            (visit_id,),
        ).fetchall()
        peptides = conn.execute(
            """
            SELECT p.uniprot_id, p.peptide_sequence, m.peptide_abundance
            FROM peptide_measurement m
            JOIN peptide p ON p.peptide_id = m.peptide_id
            WHERE m.visit_id = %s
            ORDER BY p.uniprot_id, p.peptide_sequence
            LIMIT 50
            """,
            (visit_id,),
        ).fetchall()
    return CrudResult(
        True,
        f"{len(proteins)} protein rows, {len(peptides)} peptide rows (first 50 each)",
        {"proteins": proteins, "peptides": peptides},
    )


# ---------------------------------------------------------------------
# UPDATE
# ---------------------------------------------------------------------
def update_patient_cohort(patient_id: int, cohort: str,
                          dbname: str | None = None) -> CrudResult:
    with get_connection(dbname) as conn:
        try:
            with conn.transaction():
                cur = conn.execute(
                    "UPDATE patient SET cohort = %s WHERE patient_id = %s",
                    (cohort, patient_id),
                )
                affected = cur.rowcount
        except Exception as exc:
            return CrudResult(False, f"update failed: {exc}")
    if affected == 0:
        return CrudResult(False, f"patient {patient_id} not found")
    return CrudResult(True, f"patient {patient_id} cohort updated")


def update_visit_month(visit_id: str, visit_month: int,
                       dbname: str | None = None) -> CrudResult:
    """Move a visit to another month while keeping the encoded invariant.

    ``visit_id`` is documented as ``<patient_id>_<visit_month>``.  Updating
    only ``visit_month`` would silently break that invariant, so both the
    primary key and the month are updated atomically.  Dependent clinical,
    protein and peptide measurements follow through ``ON UPDATE CASCADE``.
    """
    new_visit_id: str | None = None
    with get_connection(dbname) as conn:
        try:
            with conn.transaction():
                parent = conn.execute(
                    "SELECT patient_id FROM visit WHERE visit_id = %s FOR UPDATE",
                    (visit_id,),
                ).fetchone()
                if parent is None:
                    return CrudResult(False, f"visit {visit_id} not found")
                patient_id = parent[0]
                new_visit_id = f"{patient_id}_{visit_month}"
                conn.execute(
                    "UPDATE visit SET visit_id = %s, visit_month = %s "
                    "WHERE visit_id = %s",
                    (new_visit_id, visit_month, visit_id),
                )
        except Exception as exc:
            return CrudResult(False, f"update failed: {exc}")
    return CrudResult(
        True,
        f"visit {visit_id} moved to month {visit_month} as {new_visit_id}",
        {"old_visit_id": visit_id, "visit_id": new_visit_id,
         "visit_month": visit_month},
    )


# ---------------------------------------------------------------------
# DELETE
# ---------------------------------------------------------------------
def delete_visit(visit_id: str, dbname: str | None = None) -> CrudResult:
    """Delete a visit; its measurements disappear through ON DELETE CASCADE."""
    with get_connection(dbname) as conn:
        try:
            with conn.transaction():
                cur = conn.execute("DELETE FROM visit WHERE visit_id = %s", (visit_id,))
                affected = cur.rowcount
        except Exception as exc:
            return CrudResult(False, f"delete failed: {exc}")
    if affected == 0:
        return CrudResult(False, f"visit {visit_id} not found")
    return CrudResult(True, f"visit {visit_id} and dependent measurements deleted")


def delete_patient(patient_id: int, dbname: str | None = None) -> CrudResult:
    """Delete a patient and (by cascade) every visit and measurement."""
    with get_connection(dbname) as conn:
        try:
            with conn.transaction():
                cur = conn.execute(
                    "DELETE FROM patient WHERE patient_id = %s", (patient_id,)
                )
                affected = cur.rowcount
        except Exception as exc:
            return CrudResult(False, f"delete failed: {exc}")
    if affected == 0:
        return CrudResult(False, f"patient {patient_id} not found")
    return CrudResult(True, f"patient {patient_id} and dependent rows deleted")
