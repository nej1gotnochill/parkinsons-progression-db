"""Profile every raw CSV and write machine-readable profiling tables.

Outputs (all computed from the actual files, nothing is hard-coded):

  reports/tables/profiling_files.csv        one row per dataset file
  reports/tables/profiling_columns.csv      one row per column
  reports/tables/profiling_relationships.csv key/relationship checks
  reports/tables/profiling_summary.json     machine readable summary
  reports/tables/profiling_summary.md       human readable summary

Run:  python -m scripts.profile_dataset
"""

from __future__ import annotations

import json
from typing import Any

import numpy as np
import pandas as pd

from src.config import RAW_FILES, TABLES_DIR, raw_path

pd.set_option("display.width", 160)
pd.set_option("display.max_columns", 50)


def _describe_numeric(series: pd.Series) -> dict[str, Any]:
    clean = series.dropna()
    if clean.empty:
        return {}
    return {
        "min": float(clean.min()),
        "q1": round(float(clean.quantile(0.25)), 4),
        "median": round(float(clean.median()), 4),
        "mean": round(float(clean.mean()), 4),
        "q3": round(float(clean.quantile(0.75)), 4),
        "max": float(clean.max()),
        "std": round(float(clean.std(ddof=1)), 4) if len(clean) > 1 else 0.0,
    }


def _column_profile(name: str, file_key: str, series: pd.Series) -> dict[str, Any]:
    rows = len(series)
    missing = int(series.isna().sum())
    profile: dict[str, Any] = {
        "file": RAW_FILES[file_key],
        "column": name,
        "pandas_dtype": str(series.dtype),
        "rows": rows,
        "non_null": rows - missing,
        "missing": missing,
        "missing_pct": round(100 * missing / rows, 3) if rows else 0.0,
        "unique": int(series.nunique(dropna=True)),
    }
    if pd.api.types.is_numeric_dtype(series):
        profile.update({k: v for k, v in _describe_numeric(series).items()})
    else:
        values = series.dropna().astype(str)
        profile["sample_values"] = ", ".join(values.unique()[:5])
        lengths = values.str.len()
        if not lengths.empty:
            profile["min_len"] = int(lengths.min())
            profile["max_len"] = int(lengths.max())
    return profile


def _duplicate_report(df: pd.DataFrame, keys: list[str], label: str) -> dict[str, Any]:
    subset = df[keys]
    duplicated_rows = int(df.duplicated(subset=keys, keep=False).sum())
    return {
        "check": label,
        "columns": ",".join(keys),
        "duplicate_rows": duplicated_rows,
        "distinct_key_combinations": int(subset.drop_duplicates().shape[0]),
        "total_rows": int(df.shape[0]),
        "is_unique": duplicated_rows == 0,
    }


def _file_profile(key: str, df: pd.DataFrame) -> dict[str, Any]:
    return {
        "file": RAW_FILES[key],
        "rows": int(df.shape[0]),
        "columns": int(df.shape[1]),
        "column_names": ",".join(df.columns),
        "fully_duplicated_rows": int(df.duplicated().sum()),
        "memory_mb": round(df.memory_usage(deep=True).sum() / 1e6, 2),
        "null_cells": int(df.isna().sum().sum()),
        "null_cell_pct": round(100 * df.isna().sum().sum() / df.size, 3),
    }


def load_raw() -> dict[str, pd.DataFrame]:
    frames: dict[str, pd.DataFrame] = {}
    for key in RAW_FILES:
        path = raw_path(key)
        dtype = {}
        if key in {"train_clinical", "supplemental_clinical", "test_clinical"}:
            dtype = {"patient_id": "Int64", "visit_id": "string", "visit_month": "Int64"}
        elif key in {"train_proteins", "test_proteins"}:
            dtype = {"patient_id": "Int64", "visit_id": "string", "UniProt": "string"}
        else:
            dtype = {
                "patient_id": "Int64",
                "visit_id": "string",
                "UniProt": "string",
                "Peptide": "string",
            }
        frames[key] = pd.read_csv(path, dtype=dtype, low_memory=False)
    return frames


def _coverage(name: str, value: Any, note: str = "") -> dict[str, Any]:
    return {"check": name, "value": value, "note": note}


def build_relationships(frames: dict[str, pd.DataFrame]) -> list[dict[str, Any]]:
    clinical = frames["train_clinical"]
    supp = frames["supplemental_clinical"]
    proteins = frames["train_proteins"]
    peptides = frames["train_peptides"]

    checks: list[dict[str, Any]] = []

    checks.append(
        _coverage(
            "train clinical: unique visit_id",
            int(clinical["visit_id"].nunique()),
            f"{clinical['visit_id'].nunique()} of {len(clinical)} rows",
        )
    )
    checks.append(
        _coverage(
            "train clinical: unique patient_id",
            int(clinical["patient_id"].nunique()),
        )
    )
    checks.append(
        _coverage(
            "train clinical: unique (patient_id, visit_month)",
            int(clinical.drop_duplicates(["patient_id", "visit_month"]).shape[0]),
        )
    )
    checks.append(
        _coverage(
            "supplemental clinical: unique patient_id",
            int(supp["patient_id"].nunique()),
        )
    )
    overlap_patients = set(clinical["patient_id"]) & set(supp["patient_id"])
    overlap_visits = set(clinical["visit_id"]) & set(supp["visit_id"])
    checks.append(
        _coverage(
            "patients present in both clinical files",
            len(overlap_patients),
            "supplemental data adds patients not in train_clinical when 0",
        )
    )
    checks.append(_coverage("visit_ids present in both clinical files", len(overlap_visits)))

    train_patients = set(clinical["patient_id"])
    prot_patients = set(proteins["patient_id"])
    pep_patients = set(peptides["patient_id"])
    checks.append(
        _coverage("protein patients with clinical record", len(prot_patients & train_patients))
    )
    checks.append(
        _coverage(
            "protein patients without clinical record", len(prot_patients - train_patients)
        )
    )
    checks.append(
        _coverage(
            "peptide patients without clinical record", len(pep_patients - train_patients)
        )
    )
    checks.append(
        _coverage(
            "patients in proteins but not peptides", len(prot_patients - pep_patients)
        )
    )
    checks.append(
        _coverage(
            "patients in peptides but not proteins", len(pep_patients - prot_patients)
        )
    )

    train_visits = set(clinical["visit_id"])
    prot_visits = set(proteins["visit_id"])
    pep_visits = set(peptides["visit_id"])
    checks.append(_coverage("visit_ids in protein file", len(prot_visits)))
    checks.append(_coverage("visit_ids in peptide file", len(pep_visits)))
    checks.append(
        _coverage(
            "clinical visits with protein measurements", len(train_visits & prot_visits)
        )
    )
    checks.append(
        _coverage(
            "clinical visits without protein measurements",
            len(train_visits - prot_visits),
        )
    )
    checks.append(
        _coverage(
            "protein visits without clinical record", len(prot_visits - train_visits)
        )
    )
    checks.append(
        _coverage(
            "protein visits without peptide measurements", len(prot_visits - pep_visits)
        )
    )
    checks.append(
        _coverage(
            "peptide visits without protein measurements", len(pep_visits - prot_visits)
        )
    )

    prot_uniprots = set(proteins["UniProt"].dropna())
    pep_uniprots = set(peptides["UniProt"].dropna())
    checks.append(_coverage("distinct UniProt proteins (protein file)", len(prot_uniprots)))
    checks.append(
        _coverage(
            "distinct UniProt proteins (peptide file)",
            len(pep_uniprots),
            "peptide-only proteins are treated as proteins observed via peptides",
        )
    )
    checks.append(
        _coverage(
            "proteins in peptide file but not protein file", len(pep_uniprots - prot_uniprots)
        )
    )
    checks.append(
        _coverage(
            "peptides per protein (median)",
            round(float(peptides.groupby("UniProt")["Peptide"].nunique().median()), 2),
        )
    )

    # visit_id encodes "<patient>_<visit_month>" — verify that the encoding is
    # consistent instead of trusting the format.
    for key in ("train_clinical", "train_proteins", "train_peptides"):
        df = frames[key]
        derived = df["visit_id"].str.rsplit("_", n=1).str[0].astype("Int64")
        mismatched_patient = int((derived != df["patient_id"]).sum())
        encoding = df["visit_id"].str.rsplit("_", n=1).str[1].astype("Int64")
        mismatched_month = int((encoding != df["visit_month"]).sum())
        checks.append(
            _coverage(
                f"{RAW_FILES[key]}: visit_id prefix != patient_id", mismatched_patient
            )
        )
        checks.append(
            _coverage(
                f"{RAW_FILES[key]}: visit_id suffix != visit_month", mismatched_month
            )
        )

    # Protein measurements must agree with the clinical visit month.
    merged = proteins.merge(
        clinical[["visit_id", "visit_month", "patient_id"]],
        on="visit_id",
        how="inner",
        suffixes=("_prot", "_clin"),
    )
    if not merged.empty:
        checks.append(
            _coverage(
                "protein rows whose visit_month disagrees with clinical",
                int((merged["visit_month_prot"] != merged["visit_month_clin"]).sum()),
            )
        )
    checks.append(
        _coverage(
            "duplicate (visit_id, UniProt) in protein file",
            int(proteins.duplicated(["visit_id", "UniProt"]).sum()),
        )
    )
    checks.append(
        _coverage(
            "duplicate (visit_id, UniProt, Peptide) in peptide file",
            int(peptides.duplicated(["visit_id", "UniProt", "Peptide"]).sum()),
        )
    )

    # Test split
    test = frames["test_clinical"]
    test_prot = frames["test_proteins"]
    test_pep = frames["test_peptides"]
    checks.append(_coverage("test clinical: rows", len(test)))
    checks.append(_coverage("test clinical: unique visit_id", int(test["visit_id"].nunique())))
    checks.append(_coverage("test clinical: unique patient_id", int(test["patient_id"].nunique())))
    checks.append(
        _coverage(
            "test patients overlapping train clinical",
            len(set(test["patient_id"]) & train_patients),
        )
    )
    checks.append(
        _coverage(
            "test patients overlapping supplemental clinical",
            len(set(test["patient_id"]) & set(supp["patient_id"])),
        )
    )
    checks.append(_coverage("test protein rows", len(test_prot)))
    checks.append(_coverage("test peptide rows", len(test_pep)))
    checks.append(_coverage("test protein patients", int(test_prot["patient_id"].nunique())))
    checks.append(_coverage("test peptide patients", int(test_pep["patient_id"].nunique())))
    checks.append(
        _coverage(
            "test visits with protein measurements",
            len(set(test["visit_id"]) & set(test_prot["visit_id"])),
        )
    )
    checks.append(
        _coverage(
            "test visits with peptide measurements",
            len(set(test["visit_id"]) & set(test_pep["visit_id"])),
        )
    )
    checks.append(
        _coverage(
            "test rows per target (updrs_test)",
            json.dumps(test["updrs_test"].value_counts().to_dict()),
        )
    )
    checks.append(
        _coverage(
            "test group_key values",
            json.dumps(sorted(test["group_key"].unique().tolist())),
        )
    )
    return checks


def main() -> None:
    TABLES_DIR.mkdir(parents=True, exist_ok=True)
    frames = load_raw()

    file_rows = []
    column_rows = []
    key_checks = []

    for key, df in frames.items():
        file_rows.append(_file_profile(key, df))
        for column in df.columns:
            column_rows.append(_column_profile(column, key, df[column]))

    key_checks.extend(
        [
            _duplicate_report(
                frames["train_clinical"], ["visit_id"], "train_clinical: visit_id"
            ),
            _duplicate_report(
                frames["train_clinical"],
                ["patient_id", "visit_month"],
                "train_clinical: patient_id+visit_month",
            ),
            _duplicate_report(
                frames["supplemental_clinical"],
                ["visit_id"],
                "supplemental_clinical: visit_id",
            ),
            _duplicate_report(
                frames["train_proteins"],
                ["visit_id", "UniProt"],
                "train_proteins: visit_id+UniProt",
            ),
            _duplicate_report(
                frames["train_peptides"],
                ["visit_id", "UniProt", "Peptide"],
                "train_peptides: visit_id+UniProt+Peptide",
            ),
            _duplicate_report(
                frames["train_peptides"],
                ["visit_id", "Peptide"],
                "train_peptides: visit_id+Peptide",
            ),
            _duplicate_report(
                frames["train_proteins"], ["UniProt"], "train_proteins: UniProt (expected dup)"
            ),
            _duplicate_report(
                frames["test_clinical"], ["row_id"], "test_clinical: row_id"
            ),
            _duplicate_report(
                frames["test_proteins"],
                ["visit_id", "UniProt"],
                "test_proteins: visit_id+UniProt",
            ),
            _duplicate_report(
                frames["test_peptides"],
                ["visit_id", "UniProt", "Peptide"],
                "test_peptides: visit_id+UniProt+Peptide",
            ),
        ]
    )

    relationships = build_relationships(frames)

    files_df = pd.DataFrame(file_rows)
    columns_df = pd.DataFrame(column_rows)
    keys_df = pd.DataFrame(key_checks)
    rel_df = pd.DataFrame(relationships)

    files_df.to_csv(TABLES_DIR / "profiling_files.csv", index=False)
    columns_df.to_csv(TABLES_DIR / "profiling_columns.csv", index=False)
    keys_df.to_csv(TABLES_DIR / "profiling_keys.csv", index=False)
    rel_df.to_csv(TABLES_DIR / "profiling_relationships.csv", index=False)

    summary = {
        "file_profiles": file_rows,
        "key_checks": key_checks,
        "relationships": relationships,
        "missing_by_file": {
            key: {
                column: int(value)
                for column, value in df.isna().sum().items()
                if value > 0
            }
            for key, df in frames.items()
        },
        "clinical_updrs_summary": {
            column: _describe_numeric(frames["train_clinical"][column])
            for column in ("updrs_1", "updrs_2", "updrs_3", "updrs_4")
        },
        "medication_values": frames["train_clinical"][
            "upd23b_clinical_state_on_medication"
        ].value_counts(dropna=False).to_dict(),
    }
    (TABLES_DIR / "profiling_summary.json").write_text(
        json.dumps(summary, indent=2, default=str), encoding="utf-8"
    )

    lines = ["# Automated dataset profiling summary", ""]
    lines.append("## File level")
    lines.append("")
    lines.append("| file | rows | columns | duplicate rows | null cells | null % |")
    lines.append("|---|---|---|---|---|---|")
    for row in file_rows:
        lines.append(
            f"| {row['file']} | {row['rows']:,} | {row['columns']} | "
            f"{row['fully_duplicated_rows']} | {row['null_cells']:,} | "
            f"{row['null_cell_pct']}% |"
        )
    lines.append("")
    lines.append("## Key / duplicate checks")
    lines.append("")
    lines.append("| check | columns | duplicate rows | unique combos | total rows |")
    lines.append("|---|---|---|---|---|")
    for row in key_checks:
        lines.append(
            f"| {row['check']} | {row['columns']} | {row['duplicate_rows']} | "
            f"{row['distinct_key_combinations']} | {row['total_rows']} |"
        )
    lines.append("")
    lines.append("## Cross-file relationships")
    lines.append("")
    lines.append("| check | value | note |")
    lines.append("|---|---|---|")
    for row in relationships:
        lines.append(f"| {row['check']} | {row['value']} | {row['note']} |")
    lines.append("")
    lines.append("## Missing values by file")
    lines.append("")
    for key, df in frames.items():
        missing = {c: int(v) for c, v in df.isna().sum().items() if v > 0}
        lines.append(f"- **{RAW_FILES[key]}**: {missing if missing else 'no missing cells'}")
    (TABLES_DIR / "profiling_summary.md").write_text("\n".join(lines), encoding="utf-8")

    print(files_df.to_string(index=False))
    print()
    print(keys_df.to_string(index=False))
    print()
    print(rel_df.to_string(index=False))
    print(f"\nProfiling artefacts written to {TABLES_DIR}")


if __name__ == "__main__":
    main()
