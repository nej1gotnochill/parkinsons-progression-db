"""Unit tests for row-level validation (no database required)."""

from __future__ import annotations

import pandas as pd
import pytest

from src.database.validation import (
    validate_clinical,
    validate_peptides,
    validate_proteins,
    validate_test_targets,
)


def clinical_frame(**overrides) -> pd.DataFrame:
    row = {
        "visit_id": "55_0",
        "patient_id": 55,
        "visit_month": 0,
        "updrs_1": 5.0,
        "updrs_2": 4.0,
        "updrs_3": 18.0,
        "updrs_4": None,
        "upd23b_clinical_state_on_medication": "On",
    }
    row.update(overrides)
    return pd.DataFrame([row])


def protein_frame(**overrides) -> pd.DataFrame:
    row = {
        "visit_id": "55_0",
        "visit_month": 0,
        "patient_id": 55,
        "UniProt": "O15240",
        "NPX": 1000.0,
    }
    row.update(overrides)
    return pd.DataFrame([row])


def peptide_frame(**overrides) -> pd.DataFrame:
    row = {
        "visit_id": "55_0",
        "visit_month": 0,
        "patient_id": 55,
        "UniProt": "O15240",
        "Peptide": "AYQGVAAPFPK",
        "PeptideAbundance": 1000.0,
    }
    row.update(overrides)
    return pd.DataFrame([row])


def assert_rejected(result, reason_fragment: str,
                    expected_row: int = 2) -> None:
    assert len(result.rejected) == 1
    assert reason_fragment in result.rejected.iloc[0]["reason"]
    assert result.rejected.iloc[0]["source_file"]
    assert result.rejected.iloc[0]["row_number"] == expected_row
    assert isinstance(result.rejected.iloc[0]["raw_row"], dict)


def test_invalid_visit_id_is_rejected():
    result = validate_clinical(clinical_frame(visit_id="55x0"),
                               "clinical.csv")
    assert_rejected(result, "invalid visit_id format")


def test_patient_id_prefix_mismatch_is_rejected():
    result = validate_clinical(clinical_frame(patient_id=56),
                               "clinical.csv")
    assert_rejected(result, "prefix does not match patient_id")


def test_visit_month_suffix_mismatch_is_rejected():
    result = validate_clinical(clinical_frame(visit_month=1),
                               "clinical.csv")
    assert_rejected(result, "suffix does not match visit_month")


@pytest.mark.parametrize(
    "column,value",
    [("updrs_1", 53), ("updrs_2", 53), ("updrs_3", 133), ("updrs_4", 25)],
)
def test_updrs_out_of_range_is_rejected(column, value):
    result = validate_clinical(clinical_frame(**{column: float(value)}),
                               "clinical.csv")
    assert_rejected(result, f"{column} outside clinical range")


def test_non_integral_updrs_is_rejected():
    result = validate_clinical(clinical_frame(updrs_1=5.5),
                               "clinical.csv")
    assert_rejected(result, "not an integer score")


def test_invalid_medication_value_is_rejected():
    result = validate_clinical(
        clinical_frame(upd23b_clinical_state_on_medication="Maybe"),
        "clinical.csv",
    )
    assert_rejected(result, "unexpected medication state")


def test_negative_npx_is_rejected():
    result = validate_proteins(protein_frame(NPX=-1.0), "proteins.csv")
    assert_rejected(result, "NPX must be positive")


def test_zero_npx_is_rejected():
    result = validate_proteins(protein_frame(NPX=0.0), "proteins.csv")
    assert_rejected(result, "NPX must be positive")


def test_invalid_uniprot_is_rejected():
    result = validate_proteins(protein_frame(UniProt="BAD"),
                               "proteins.csv")
    assert_rejected(result, "invalid UniProt accession")


def test_duplicate_protein_measurement_is_rejected():
    frame = pd.concat([protein_frame(), protein_frame()], ignore_index=True)
    result = validate_proteins(frame, "proteins.csv")
    assert len(result.valid) == 1
    assert_rejected(result, "duplicate (visit_id, UniProt)", expected_row=3)


def test_negative_peptide_abundance_is_rejected():
    result = validate_peptides(
        peptide_frame(PeptideAbundance=-2.0), "peptides.csv"
    )
    assert_rejected(result, "PeptideAbundance must be positive")


def test_empty_peptide_sequence_is_rejected():
    result = validate_peptides(peptide_frame(Peptide="   "),
                               "peptides.csv")
    assert_rejected(result, "empty peptide sequence")


def test_unknown_protein_in_peptide_file_is_rejected():
    result = validate_peptides(
        peptide_frame(UniProt="P99999"), "peptides.csv",
        known_proteins={"O15240"},
    )
    assert_rejected(result, "not present in protein reference")


def test_duplicate_peptide_measurement_is_rejected():
    frame = pd.concat([peptide_frame(), peptide_frame()], ignore_index=True)
    result = validate_peptides(frame, "peptides.csv")
    assert len(result.valid) == 1
    assert_rejected(result, "duplicate (visit_id, UniProt, Peptide)", expected_row=3)


def test_invalid_test_target_part_is_rejected():
    frame = pd.DataFrame(
        [{"row_id": "row_1", "visit_id": "999_0", "updrs_test": "updrs_5"}]
    )
    result = validate_test_targets(frame, "test.csv")
    assert_rejected(result, "unknown UPDRS part name")


def test_missing_test_target_value_is_rejected():
    frame = pd.DataFrame(
        [{"row_id": "row_1", "visit_id": None, "updrs_test": "updrs_1"}]
    )
    result = validate_test_targets(frame, "test.csv")
    assert_rejected(result, "missing required value")
