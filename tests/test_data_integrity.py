"""Data integrity tests: counts, keys, orphans, NULL handling, split safety."""

from __future__ import annotations

import json

from src.config import DATA_PROCESSED
from tests.conftest import scalar

# Verified counts produced by scripts/load_dataset.py on the real dataset.
EXPECTED_COUNTS = {
    "patient": 1019,
    "visit": 4883,
    "clinical_measurement": 4837,
    "protein": 227,
    "protein_measurement": 232741,
    "peptide": 968,
    "peptide_measurement": 981834,
    "test_patient": 2,
    "test_visit": 4,
    "test_protein_measurement": 453,
    "test_peptide_measurement": 2057,
    "test_target": 16,
}


def _expected_counts() -> dict:
    """Prefer the loader's own summary when it is present."""
    path = DATA_PROCESSED / "load_summary.json"
    if not path.exists():
        return EXPECTED_COUNTS
    summary = json.loads(path.read_text(encoding="utf-8"))
    counts = dict(EXPECTED_COUNTS)
    # A table can be loaded from more than one source file (e.g. the train
    # and supplemental clinical files both fill clinical_measurement), so
    # the per-file counts are summed per table.
    for row in summary["tables"]:
        counts[row["table"]] = row["rows_loaded"]
    totals: dict[str, int] = {}
    for row in summary["tables"]:
        totals[row["table"]] = totals.get(row["table"], 0) + row["rows_loaded"]
    counts.update(totals)
    return counts


def test_loaded_row_counts(db):
    expected = _expected_counts()
    for table, count in expected.items():
        actual = scalar(db, f"SELECT count(*) FROM {table}")
        assert actual == count, f"{table}: expected {count}, found {actual}"


def test_no_orphan_visits(db):
    assert scalar(
        db,
        """
        SELECT count(*) FROM visit v
        LEFT JOIN patient p ON p.patient_id = v.patient_id
        WHERE p.patient_id IS NULL
        """,
    ) == 0


def test_no_orphan_measurements(db):
    assert scalar(
        db,
        """
        SELECT count(*) FROM clinical_measurement m
        LEFT JOIN visit v ON v.visit_id = m.visit_id
        WHERE v.visit_id IS NULL
        """,
    ) == 0
    assert scalar(
        db,
        """
        SELECT count(*) FROM protein_measurement m
        LEFT JOIN visit v ON v.visit_id = m.visit_id
        LEFT JOIN protein p ON p.uniprot_id = m.uniprot_id
        WHERE v.visit_id IS NULL OR p.uniprot_id IS NULL
        """,
    ) == 0
    assert scalar(
        db,
        """
        SELECT count(*) FROM peptide_measurement m
        LEFT JOIN visit v ON v.visit_id = m.visit_id
        LEFT JOIN peptide p ON p.peptide_id = m.peptide_id
        WHERE v.visit_id IS NULL OR p.peptide_id IS NULL
        """,
    ) == 0


def test_no_duplicate_keys(db):
    assert scalar(
        db,
        """
        SELECT count(*) FROM (
            SELECT visit_id FROM clinical_measurement
            GROUP BY visit_id HAVING count(*) > 1
        ) duplicates
        """,
    ) == 0
    assert scalar(
        db,
        """
        SELECT count(*) FROM (
            SELECT visit_id, uniprot_id FROM protein_measurement
            GROUP BY 1, 2 HAVING count(*) > 1
        ) duplicates
        """,
    ) == 0
    assert scalar(
        db,
        """
        SELECT count(*) FROM (
            SELECT visit_id, peptide_id FROM peptide_measurement
            GROUP BY 1, 2 HAVING count(*) > 1
        ) duplicates
        """,
    ) == 0


def test_clinical_rows_are_never_empty(db):
    assert scalar(
        db,
        """
        SELECT count(*) FROM clinical_measurement
        WHERE updrs_1 IS NULL AND updrs_2 IS NULL
          AND updrs_3 IS NULL AND updrs_4 IS NULL
        """,
    ) == 0


def test_visit_without_clinical_record_is_kept(db):
    """Visit 36229_0 has no UPDRS score but is a real visit and is kept."""
    assert scalar(
        db, "SELECT count(*) FROM visit WHERE visit_id = '36229_0'"
    ) == 1
    assert scalar(
        db,
        "SELECT count(*) FROM clinical_measurement WHERE visit_id = '36229_0'",
    ) == 0


def test_biomarker_measurements_are_positive(db):
    assert scalar(
        db, "SELECT count(*) FROM protein_measurement WHERE npx <= 0"
    ) == 0
    assert scalar(
        db,
        "SELECT count(*) FROM peptide_measurement WHERE peptide_abundance <= 0",
    ) == 0


def test_missing_values_preserved_as_null(db):
    """Missing scores stay NULL; they are never imputed as zero."""
    null_parts = scalar(
        db,
        """
        SELECT count(*) FROM clinical_measurement
        WHERE updrs_1 IS NULL OR updrs_2 IS NULL
           OR updrs_3 IS NULL OR updrs_4 IS NULL
        """,
    )
    assert null_parts > 1000
    # UPDRS IV is the most frequently missing part (about 41 % of visits).
    null_part4 = scalar(
        db, "SELECT count(*) FROM clinical_measurement WHERE updrs_4 IS NULL"
    )
    total = scalar(db, "SELECT count(*) FROM clinical_measurement")
    assert 0.3 < null_part4 / total < 0.5


def test_visit_id_encodes_patient_and_month(db):
    assert scalar(
        db,
        """
        SELECT count(*) FROM visit
        WHERE visit_id <> patient_id::text || '_' || visit_month::text
        """,
    ) == 0


def test_test_split_is_separate(db):
    overlap = scalar(
        db,
        """
        SELECT count(*) FROM test_patient t
        JOIN patient p ON p.patient_id = t.patient_id
        """,
    )
    assert overlap == 0
    assert scalar(
        db,
        """
        SELECT count(*) FROM test_target t
        JOIN clinical_measurement c ON c.visit_id = t.visit_id
        """,
    ) == 0


def test_totals_propagate_nulls(db):
    """A total is NULL whenever one of its components is missing."""
    assert scalar(
        db,
        """
        SELECT count(*) FROM patient_visit_history
        WHERE updrs_total_1_3 IS NOT NULL
          AND (updrs_1 IS NULL OR updrs_2 IS NULL OR updrs_3 IS NULL)
        """,
    ) == 0


def test_biomarker_only_visits_have_no_clinical_row(db):
    # 45 training visits exist only in the biomarker files, plus the single
    # supplemental visit (36229_0) whose UPDRS parts are all missing.
    assert scalar(
        db,
        """
        SELECT count(*) FROM visit v
        WHERE NOT EXISTS (
            SELECT 1 FROM clinical_measurement c WHERE c.visit_id = v.visit_id
        )
        """,
    ) == 46
