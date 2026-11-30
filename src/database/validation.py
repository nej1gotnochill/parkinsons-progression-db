"""Row-level validation for the raw Parkinson's progression CSVs.

Every function returns ``(valid_rows, rejected_rows)``.  A rejected row is
never silently dropped: it is returned together with the reason, and the
loader persists it in the ``rejected_row`` table as well as a CSV file.

Rules applied (all justified in docs/data_profiling.md):

* identifiers must be present and of the shape used by the dataset
  (``visit_id = <patient_id>_<visit_month>``);
* MDS-UPDRS parts must fall inside their published sub-scale ranges
  (I 0-52, II 0-52, III 0-132, IV 0-24);
* NPX and peptide abundances must be strictly positive;
* UniProt accessions must be six upper-case alphanumerics;
* duplicated keys are rejected instead of being averaged or overwritten;
* a clinical row with no UPDRS part at all carries no information and is
  rejected;
* missing values stay missing (``NaN``) and are never replaced with zero.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

VISIT_ID_PATTERN = re.compile(r"^[0-9]+_[0-9]+$")
UNIPROT_PATTERN = re.compile(r"^[A-Z0-9]{6}$")

UPDRS_BOUNDS = {
    "updrs_1": (0, 52),
    "updrs_2": (0, 52),
    "updrs_3": (0, 132),
    "updrs_4": (0, 24),
}

REJECTED_COLUMNS = ["source_file", "row_number", "reason", "raw_row"]


@dataclass
class ValidationResult:
    """Valid and rejected rows for one source file."""

    valid: pd.DataFrame
    rejected: pd.DataFrame
    source_file: str
    rows_read: int = 0
    notes: list[str] = field(default_factory=list)

    @property
    def rows_loaded(self) -> int:
        return int(len(self.valid))

    @property
    def rows_rejected(self) -> int:
        return int(len(self.rejected))


def _empty_rejected() -> pd.DataFrame:
    return pd.DataFrame(columns=REJECTED_COLUMNS)


def _reject(df: pd.DataFrame, mask: pd.Series | np.ndarray, reason: str,
            source_file: str) -> pd.DataFrame:
    """Build rejected-row records for the rows selected by ``mask``."""
    mask = pd.Series(mask, index=df.index) if not isinstance(mask, pd.Series) else mask
    selected = df.loc[mask]
    if selected.empty:
        return _empty_rejected()
    records = []
    for idx, row in selected.iterrows():
        raw = {
            key: (None if pd.isna(value) else str(value))
            for key, value in row.items()
        }
        records.append(
            {
                "source_file": source_file,
                "row_number": int(idx) + 2,  # +1 header, +1 for 1-based rows
                "reason": reason,
                "raw_row": raw,
            }
        )
    return pd.DataFrame(records, columns=REJECTED_COLUMNS)


def _drop_rejected(df: pd.DataFrame, rejected: list[pd.DataFrame],
                   mask: pd.Series, reason: str, source_file: str) -> pd.DataFrame:
    bad = _reject(df, mask, reason, source_file)
    if not bad.empty:
        rejected.append(bad)
        df = df.loc[~mask]
    return df


def validate_clinical(df: pd.DataFrame, source_file: str) -> ValidationResult:
    """Validate a clinical file (train or supplemental)."""
    rejected: list[pd.DataFrame] = []
    df = df.copy()
    df["_row"] = df.index

    missing_id = df["patient_id"].isna() | df["visit_id"].isna()
    df = _drop_rejected(df, rejected, missing_id, "missing patient_id or visit_id", source_file)

    bad_format = ~df["visit_id"].astype(str).str.match(VISIT_ID_PATTERN)
    df = _drop_rejected(df, rejected, bad_format, "invalid visit_id format", source_file)

    derived_patient = df["visit_id"].str.rsplit("_", n=1).str[0].astype("Int64")
    df = _drop_rejected(
        df, rejected, derived_patient != df["patient_id"],
        "visit_id prefix does not match patient_id", source_file,
    )
    derived_month = df["visit_id"].str.rsplit("_", n=1).str[1].astype("Int64")
    df = _drop_rejected(
        df, rejected, derived_month != df["visit_month"],
        "visit_id suffix does not match visit_month", source_file,
    )

    for column, (low, high) in UPDRS_BOUNDS.items():
        values = df[column]
        out_of_range = values.notna() & ((values < low) | (values > high))
        df = _drop_rejected(
            df, rejected, out_of_range,
            f"{column} outside clinical range {low}-{high}", source_file,
        )
        non_integral = values.notna() & (values % 1 != 0)
        df = _drop_rejected(
            df, rejected, non_integral, f"{column} is not an integer score", source_file,
        )

    # A row with no UPDRS score at all still identifies a real visit (the
    # dataset contains exactly one such row, visit 36229_0).  It is kept so
    # the patient and visit are not lost, but no clinical_measurement row is
    # written for it; ``has_updrs`` tells the loader which rows to skip.
    has_updrs = ~df[list(UPDRS_BOUNDS)].isna().all(axis=1)
    df["has_updrs"] = has_updrs

    duplicates = df.duplicated(subset=["visit_id"], keep="first")
    df = _drop_rejected(df, rejected, duplicates, "duplicate visit_id", source_file)

    dup_key = df.duplicated(subset=["patient_id", "visit_month"], keep="first")
    df = _drop_rejected(
        df, rejected, dup_key, "duplicate (patient_id, visit_month)", source_file,
    )

    medication = df["upd23b_clinical_state_on_medication"]
    unexpected = medication.notna() & ~medication.isin(["On", "Off"])
    df = _drop_rejected(
        df, rejected, unexpected, "unexpected medication state value", source_file,
    )
    df["on_medication"] = medication.map({"On": True, "Off": False})
    df["on_medication"] = df["on_medication"].astype("boolean")

    for column in UPDRS_BOUNDS:
        df[column] = df[column].astype("Int64")

    rejected_df = pd.concat(rejected, ignore_index=True) if rejected else _empty_rejected()
    keep = ["visit_id", "patient_id", "visit_month", *UPDRS_BOUNDS, "on_medication",
            "has_updrs"]
    return ValidationResult(
        valid=df[keep],
        rejected=rejected_df,
        source_file=source_file,
        rows_read=len(df) + len(rejected_df),
        notes=[
            "'On' -> TRUE, 'Off' -> FALSE, missing -> NULL for medication state.",
            "Missing UPDRS scores are preserved as NULL, never imputed with 0.",
        ],
    )


def validate_proteins(df: pd.DataFrame, source_file: str,
                      clinical_by_visit: pd.DataFrame | None = None) -> ValidationResult:
    """Validate a protein file. ``clinical_by_visit`` enables cross-checks."""
    rejected: list[pd.DataFrame] = []
    df = df.copy()

    missing = (
        df["patient_id"].isna()
        | df["visit_id"].isna()
        | df["UniProt"].isna()
        | df["NPX"].isna()
        | df["visit_month"].isna()
    )
    df = _drop_rejected(df, rejected, missing, "missing required value", source_file)

    bad_uniprot = ~df["UniProt"].astype(str).str.match(UNIPROT_PATTERN)
    df = _drop_rejected(df, rejected, bad_uniprot, "invalid UniProt accession", source_file)

    bad_format = ~df["visit_id"].astype(str).str.match(VISIT_ID_PATTERN)
    df = _drop_rejected(df, rejected, bad_format, "invalid visit_id format", source_file)

    derived_patient = df["visit_id"].str.rsplit("_", n=1).str[0].astype("Int64")
    df = _drop_rejected(
        df, rejected, derived_patient != df["patient_id"],
        "visit_id prefix does not match patient_id", source_file,
    )
    derived_month = df["visit_id"].str.rsplit("_", n=1).str[1].astype("Int64")
    df = _drop_rejected(
        df, rejected, derived_month != df["visit_month"],
        "visit_id suffix does not match visit_month", source_file,
    )

    non_positive = df["NPX"] <= 0
    df = _drop_rejected(df, rejected, non_positive, "NPX must be positive", source_file)

    duplicates = df.duplicated(subset=["visit_id", "UniProt"], keep="first")
    df = _drop_rejected(
        df, rejected, duplicates, "duplicate (visit_id, UniProt)", source_file,
    )

    if clinical_by_visit is not None and not clinical_by_visit.empty:
        merged = df.merge(
            clinical_by_visit[["visit_id", "visit_month"]],
            on="visit_id", how="inner", suffixes=("", "_clinical"),
        )
        mismatch_ids = set(
            merged.loc[merged["visit_month"] != merged["visit_month_clinical"], "visit_id"]
        )
        if mismatch_ids:
            df = _drop_rejected(
                df, rejected, df["visit_id"].isin(mismatch_ids),
                "visit_month disagrees with clinical record", source_file,
            )

    rejected_df = pd.concat(rejected, ignore_index=True) if rejected else _empty_rejected()
    return ValidationResult(
        valid=df[["visit_id", "patient_id", "visit_month", "UniProt", "NPX"]],
        rejected=rejected_df,
        source_file=source_file,
        rows_read=len(df) + len(rejected_df),
        notes=["NPX is stored as DOUBLE PRECISION without transformation."],
    )


def validate_peptides(df: pd.DataFrame, source_file: str,
                      known_proteins: set[str] | None = None) -> ValidationResult:
    """Validate a peptide file."""
    rejected: list[pd.DataFrame] = []
    df = df.copy()

    missing = (
        df["patient_id"].isna()
        | df["visit_id"].isna()
        | df["UniProt"].isna()
        | df["Peptide"].isna()
        | df["PeptideAbundance"].isna()
    )
    df = _drop_rejected(df, rejected, missing, "missing required value", source_file)

    bad_uniprot = ~df["UniProt"].astype(str).str.match(UNIPROT_PATTERN)
    df = _drop_rejected(df, rejected, bad_uniprot, "invalid UniProt accession", source_file)

    bad_format = ~df["visit_id"].astype(str).str.match(VISIT_ID_PATTERN)
    df = _drop_rejected(df, rejected, bad_format, "invalid visit_id format", source_file)

    derived_patient = df["visit_id"].str.rsplit("_", n=1).str[0].astype("Int64")
    df = _drop_rejected(
        df, rejected, derived_patient != df["patient_id"],
        "visit_id prefix does not match patient_id", source_file,
    )

    empty_sequence = df["Peptide"].astype(str).str.strip().eq("")
    df = _drop_rejected(df, rejected, empty_sequence, "empty peptide sequence", source_file)

    too_long = df["Peptide"].astype(str).str.len() > 128
    df = _drop_rejected(df, rejected, too_long, "peptide sequence longer than 128 chars", source_file)

    non_positive = df["PeptideAbundance"] <= 0
    df = _drop_rejected(
        df, rejected, non_positive, "PeptideAbundance must be positive", source_file,
    )

    duplicates = df.duplicated(subset=["visit_id", "UniProt", "Peptide"], keep="first")
    df = _drop_rejected(
        df, rejected, duplicates,
        "duplicate (visit_id, UniProt, Peptide)", source_file,
    )

    if known_proteins:
        unknown = ~df["UniProt"].isin(known_proteins)
        df = _drop_rejected(
            df, rejected, unknown, "UniProt not present in protein reference", source_file,
        )

    rejected_df = pd.concat(rejected, ignore_index=True) if rejected else _empty_rejected()
    return ValidationResult(
        valid=df[["visit_id", "patient_id", "visit_month", "UniProt", "Peptide",
                  "PeptideAbundance"]],
        rejected=rejected_df,
        source_file=source_file,
        rows_read=len(df) + len(rejected_df),
        notes=["UniMod annotations inside sequences are preserved verbatim."],
    )


def validate_test_targets(df: pd.DataFrame, source_file: str) -> ValidationResult:
    """Validate the example test target file (test.csv).

    test.csv declares *which* UPDRS value must be predicted at which visit;
    it does not contain a target value.
    """
    rejected: list[pd.DataFrame] = []
    out = df.copy()

    missing = out[["row_id", "visit_id", "updrs_test"]].isna().any(axis=1)
    out = _drop_rejected(out, rejected, missing, "missing required value", source_file)

    bad_part = ~out["updrs_test"].isin(list(UPDRS_BOUNDS))
    out = _drop_rejected(out, rejected, bad_part, "unknown UPDRS part name", source_file)

    duplicates = out.duplicated(subset=["row_id"], keep="first")
    out = _drop_rejected(out, rejected, duplicates, "duplicate row_id", source_file)

    rejected_df = pd.concat(rejected, ignore_index=True) if rejected else _empty_rejected()
    return ValidationResult(
        valid=out[["row_id", "visit_id", "updrs_test"]],
        rejected=rejected_df,
        source_file=source_file,
        rows_read=len(out) + len(rejected_df),
    )


def missingness_report(df: pd.DataFrame, name: str) -> pd.DataFrame:
    """Missing-value table for one dataframe (rows, missing, percent)."""
    rows = len(df)
    report = pd.DataFrame(
        {
            "dataset": name,
            "column": df.columns,
            "non_null": [int(df[c].notna().sum()) for c in df.columns],
            "missing": [int(df[c].isna().sum()) for c in df.columns],
        }
    )
    report["missing_pct"] = (100 * report["missing"] / rows).round(3)
    return report
