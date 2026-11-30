"""CSV -> PostgreSQL loading pipeline.

Design
------
* One data transaction per load.  Either the whole snapshot is loaded or
  nothing is changed.  The audit run row is committed separately so a
  failure is still recorded.
* ``COPY`` is used for the large fact tables (232,741 protein and 981,834
  peptide measurements), which keeps the load in the seconds range.
* The load is a *full refresh*: the data tables are truncated inside the
  transaction first, so running the loader twice produces exactly the same
  database state (idempotent, safe to rerun).
* Every source file is validated row by row.  Rejected rows are written to
  ``rejected_row`` and to ``data/processed/rejected_rows.csv``; nothing is
  silently dropped.
* Audit history is persistent.  ``load_run``, ``load_audit`` and
  ``rejected_row`` are *not* truncated by a refresh, so previous successful
  and failed runs remain inspectable.  A failed data-loading transaction
  rolls back only the data snapshot, not the run record.
* Training and test data never share a table, so the test split cannot be
  joined into a training query by accident.  The test split is never used
  by any research analysis.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Iterable, Sequence

import pandas as pd
import psycopg

from src.config import DATA_PROCESSED, RAW_FILES, raw_path
from src.database.connection import get_connection
from src.database.validation import (
    ValidationResult,
    validate_clinical,
    validate_peptides,
    validate_proteins,
    validate_test_targets,
)

# Data tables refreshed by a load.  The audit tables are deliberately
# excluded: they are append-only history across runs.
DATA_TABLES = [
    "test_target",
    "test_peptide_measurement",
    "test_protein_measurement",
    "test_visit",
    "test_patient",
    "peptide_measurement",
    "peptide",
    "protein_measurement",
    "protein",
    "clinical_measurement",
    "visit",
    "patient",
]

CLINICAL_DTYPES = {
    "patient_id": "Int64",
    "visit_id": "string",
    "visit_month": "Int64",
    "updrs_1": "Float64",
    "updrs_2": "Float64",
    "updrs_3": "Float64",
    "updrs_4": "Float64",
    "upd23b_clinical_state_on_medication": "string",
}
PROTEIN_DTYPES = {
    "visit_id": "string",
    "visit_month": "Int64",
    "patient_id": "Int64",
    "UniProt": "string",
    "NPX": "Float64",
}
PEPTIDE_DTYPES = {
    "visit_id": "string",
    "visit_month": "Int64",
    "patient_id": "Int64",
    "UniProt": "string",
    "Peptide": "string",
    "PeptideAbundance": "Float64",
}
TEST_DTYPES = {
    "visit_id": "string",
    "visit_month": "Int64",
    "patient_id": "Int64",
    "updrs_test": "string",
    "row_id": "string",
    "group_key": "Int64",
}


@dataclass
class LoadSummary:
    """Per-table row counts produced by one load run.

    ``rows_skipped`` records rows that passed validation but deliberately did
    not produce a row in the target table (e.g. a clinical visit where every
    UPDRS part is NULL).  Skipped rows are not errors and are never dropped
    silently: the visit and patient they belong to are still loaded.
    """

    table: str
    source_file: str
    rows_read: int
    rows_loaded: int
    rows_rejected: int
    rows_skipped: int = 0

    def as_dict(self) -> dict:
        return {
            "table": self.table,
            "source_file": self.source_file,
            "rows_read": self.rows_read,
            "rows_loaded": self.rows_loaded,
            "rows_rejected": self.rows_rejected,
            "rows_skipped": self.rows_skipped,
        }


def _read_csv(key: str, dtype: dict) -> pd.DataFrame:
    return pd.read_csv(raw_path(key), dtype=dtype, low_memory=False)


def _py(value):
    """Convert pandas/numpy scalars to plain Python values for psycopg."""
    if value is None:
        return None
    if isinstance(value, float) and pd.isna(value):
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if hasattr(value, "item"):
        return value.item()
    return value


def _copy(cur: psycopg.Cursor, table: str, columns: Sequence[str],
          rows: Iterable[Sequence]) -> int:
    """Stream rows into ``table`` with COPY. Returns the number of rows."""
    count = 0
    column_list = ", ".join(columns)
    with cur.copy(f"COPY {table} ({column_list}) FROM STDIN") as copy:
        for row in rows:
            copy.write_row(tuple(_py(value) for value in row))
            count += 1
    return count


def _reject_frame(results: list[ValidationResult]) -> pd.DataFrame:
    frames = [r.rejected for r in results if not r.rejected.empty]
    if not frames:
        return pd.DataFrame(columns=["source_file", "row_number", "reason", "raw_row"])
    return pd.concat(frames, ignore_index=True)


def build_visits(clinical_valid: pd.DataFrame, biomarker_frames: list[pd.DataFrame],
                 known_patients: set[int]) -> pd.DataFrame:
    """Union of every visit seen in clinical, protein and peptide data.

    Returns a deduplicated visit table. Biomarker-only visits (45 in the
    training split) are kept so their measurements retain referential
    integrity; they simply have no clinical_measurement row.
    """
    parts = [clinical_valid[["visit_id", "patient_id", "visit_month"]]]
    for frame in biomarker_frames:
        if frame.empty:
            continue
        parts.append(frame[["visit_id", "patient_id", "visit_month"]].astype(
            {"patient_id": "Int64", "visit_month": "Int64"}
        ))
    visits = pd.concat(parts, ignore_index=True)

    conflicts = visits.groupby("visit_id").agg(
        n_months=("visit_month", "nunique"),
        n_patients=("patient_id", "nunique"),
    )
    bad = conflicts[(conflicts["n_months"] > 1) | (conflicts["n_patients"] > 1)]
    if not bad.empty:
        raise ValueError(
            "Inconsistent visit_id definitions across files: "
            f"{bad.index.tolist()[:10]}"
        )

    visits = visits.drop_duplicates(subset=["visit_id"], keep="first")
    unknown = set(visits["patient_id"].dropna().astype(int)) - known_patients
    if unknown:
        raise ValueError(
            "Biomarker visits reference patients with no clinical record: "
            f"{sorted(unknown)[:10]}"
        )
    return visits.reset_index(drop=True)


def _start_load_run(dbname: str | None = None) -> int:
    """Insert and commit a 'running' audit row before the data transaction.

    The row is committed on a separate connection so it survives a rollback
    of the data refresh.  ``load_run_id`` is returned to the caller.
    """
    with get_connection(dbname) as conn:
        row = conn.execute(
            "INSERT INTO load_run (source) VALUES (%s) RETURNING load_run_id",
            ("csv_full_refresh",),
        ).fetchone()
    return int(row[0])


def _mark_load_failed(run_id: int, exc: BaseException,
                      dbname: str | None = None) -> None:
    """Record a failed attempt on a fresh connection after rollback."""
    detail = f"{type(exc).__name__}: {exc}"
    with get_connection(dbname) as conn:
        conn.execute(
            "UPDATE load_run SET finished_at = now(), status = 'failed', "
            "detail = %s WHERE load_run_id = %s",
            (detail[:4000], run_id),
        )


def _persist_rejected(run_id: int, rejected: pd.DataFrame,
                      dbname: str | None = None) -> None:
    """Persist rejected rows independently of the data transaction.

    Writing the CSV unconditionally also removes a stale file from an
    earlier run when the current run has zero rejected rows.
    """
    DATA_PROCESSED.mkdir(parents=True, exist_ok=True)
    rejected.to_csv(DATA_PROCESSED / "rejected_rows.csv", index=False)
    if rejected.empty:
        return
    with get_connection(dbname) as conn, conn.cursor() as cur:
        _copy(
            cur,
            "rejected_row",
            ["load_run_id", "source_file", "row_number", "reason", "raw_row"],
            (
                (run_id, row.source_file, int(row.row_number), row.reason,
                 json.dumps(row.raw_row))
                for row in rejected.itertuples()
            ),
        )


def load_all(dbname: str | None = None) -> dict:
    """Run a complete refresh and record success or failure in ``load_run``.

    ``dbname`` exists so the integration tests can refresh an isolated
    schema-only database instead of the loaded project snapshot.
    """
    run_id = _start_load_run(dbname)
    try:
        return _load_all_impl(run_id, dbname)
    except BaseException as exc:
        _mark_load_failed(run_id, exc, dbname)
        raise


def _load_all_impl(run_id: int, dbname: str | None = None) -> dict:
    """Validate, copy and audit one full refresh (run row already exists)."""
    clinical_train = _read_csv("train_clinical", CLINICAL_DTYPES)
    clinical_supp = _read_csv("supplemental_clinical", CLINICAL_DTYPES)
    proteins = _read_csv("train_proteins", PROTEIN_DTYPES)
    peptides = _read_csv("train_peptides", PEPTIDE_DTYPES)
    test_targets = _read_csv("test_clinical", TEST_DTYPES)
    test_proteins = _read_csv("test_proteins", PROTEIN_DTYPES)
    test_peptides = _read_csv("test_peptides", PEPTIDE_DTYPES)

    results: list[ValidationResult] = []
    train_result = validate_clinical(clinical_train, RAW_FILES["train_clinical"])
    supp_result = validate_clinical(clinical_supp, RAW_FILES["supplemental_clinical"])
    results.extend([train_result, supp_result])

    clinical_all = pd.concat([train_result.valid, supp_result.valid], ignore_index=True)
    known_patients = set(clinical_all["patient_id"].astype(int))

    protein_result = validate_proteins(
        proteins, RAW_FILES["train_proteins"],
        clinical_by_visit=clinical_all[["visit_id", "visit_month"]],
    )
    results.append(protein_result)

    protein_result.valid["UniProt"] = protein_result.valid["UniProt"].astype(str)
    known_proteins = set(protein_result.valid["UniProt"])

    peptide_result = validate_peptides(
        peptides, RAW_FILES["train_peptides"], known_proteins=known_proteins
    )
    results.append(peptide_result)

    target_result = validate_test_targets(test_targets, RAW_FILES["test_clinical"])
    results.append(target_result)

    # Test proteins/peptides: kept in their own tables, validated with the
    # same measurement rules but WITHOUT the training protein reference,
    # because the test panel legitimately contains unseen accessions.
    test_protein_result = validate_proteins(test_proteins, RAW_FILES["test_proteins"])
    test_peptide_result = validate_peptides(test_peptides, RAW_FILES["test_peptides"])
    results.extend([test_protein_result, test_peptide_result])

    visits = build_visits(
        clinical_all,
        [protein_result.valid, peptide_result.valid],
        known_patients,
    )

    patients = pd.DataFrame(
        {
            "patient_id": pd.concat(
                [
                    train_result.valid["patient_id"],
                    supp_result.valid["patient_id"],
                ]
            ).astype(int),
            "cohort": ["train_clinical"] * len(train_result.valid)
            + ["supplemental_clinical"] * len(supp_result.valid),
        }
    ).drop_duplicates(subset=["patient_id"])

    summaries: list[LoadSummary] = []
    rejected_all = _reject_frame(results)
    _persist_rejected(run_id, rejected_all, dbname)

    conn = get_connection(dbname)
    try:
        with conn:  # one transaction for the data snapshot
            with conn.cursor() as cur:
                cur.execute(
                    f"TRUNCATE TABLE {', '.join(DATA_TABLES)} RESTART IDENTITY CASCADE"
                )

                # ---- patient -------------------------------------------------
                loaded = _copy(
                    cur, "patient", ["patient_id", "cohort"],
                    patients.itertuples(index=False, name=None),
                )
                summaries.append(LoadSummary(
                    "patient",
                    f"{RAW_FILES['train_clinical']} + {RAW_FILES['supplemental_clinical']}",
                    len(patients), loaded, 0,
                ))

                # ---- visit ---------------------------------------------------
                loaded = _copy(
                    cur, "visit", ["visit_id", "patient_id", "visit_month"],
                    visits.itertuples(index=False, name=None),
                )
                summaries.append(LoadSummary(
                    "visit", "clinical + protein + peptide union",
                    len(visits), loaded, 0,
                ))

                # ---- clinical_measurement -----------------------------------
                for result, cohort_file in (
                    (train_result, RAW_FILES["train_clinical"]),
                    (supp_result, RAW_FILES["supplemental_clinical"]),
                ):
                    frame = result.valid
                    # A visit where every UPDRS part is NULL carries no
                    # clinical measurement, so no clinical_measurement row is
                    # written for it.  The visit itself is loaded from the
                    # visit union above, so the visit is not lost.
                    measurable = frame[frame["has_updrs"]]
                    loaded = _copy(
                        cur,
                        "clinical_measurement",
                        ["visit_id", "updrs_1", "updrs_2", "updrs_3", "updrs_4",
                         "on_medication"],
                        measurable[
                            ["visit_id", "updrs_1", "updrs_2", "updrs_3", "updrs_4",
                             "on_medication"]
                        ].itertuples(index=False, name=None),
                    )
                    summaries.append(LoadSummary(
                        "clinical_measurement", cohort_file,
                        result.rows_read, loaded, result.rows_rejected,
                        rows_skipped=len(frame) - len(measurable),
                    ))

                # ---- protein reference --------------------------------------
                protein_ref = (
                    protein_result.valid[["UniProt"]]
                    .drop_duplicates()
                    .rename(columns={"UniProt": "uniprot_id"})
                )
                loaded = _copy(
                    cur, "protein", ["uniprot_id"],
                    protein_ref.itertuples(index=False, name=None),
                )
                summaries.append(LoadSummary(
                    "protein", RAW_FILES["train_proteins"],
                    len(protein_ref), loaded, 0,
                ))

                # ---- protein_measurement ------------------------------------
                loaded = _copy(
                    cur, "protein_measurement", ["visit_id", "uniprot_id", "npx"],
                    protein_result.valid[
                        ["visit_id", "UniProt", "NPX"]
                    ].itertuples(index=False, name=None),
                )
                summaries.append(LoadSummary(
                    "protein_measurement", RAW_FILES["train_proteins"],
                    protein_result.rows_read, loaded, protein_result.rows_rejected,
                ))

                # ---- peptide reference --------------------------------------
                peptide_ref = (
                    peptide_result.valid[["UniProt", "Peptide"]]
                    .drop_duplicates()
                    .rename(columns={"UniProt": "uniprot_id", "Peptide": "peptide_sequence"})
                )
                loaded = _copy(
                    cur, "peptide", ["uniprot_id", "peptide_sequence"],
                    peptide_ref.itertuples(index=False, name=None),
                )
                summaries.append(LoadSummary(
                    "peptide", RAW_FILES["train_peptides"],
                    len(peptide_ref), loaded, 0,
                ))

                cur.execute(
                    "SELECT peptide_id, uniprot_id, peptide_sequence FROM peptide"
                )
                peptide_map = {
                    (uniprot.strip(), sequence): pid
                    for pid, uniprot, sequence in cur.fetchall()
                }

                # ---- peptide_measurement ------------------------------------
                measurement_rows = (
                    (
                        visit_id,
                        peptide_map[(str(uniprot).strip(), str(sequence))],
                        abundance,
                    )
                    for visit_id, uniprot, sequence, abundance in peptide_result.valid[
                        ["visit_id", "UniProt", "Peptide", "PeptideAbundance"]
                    ].itertuples(index=False, name=None)
                )
                loaded = _copy(
                    cur, "peptide_measurement",
                    ["visit_id", "peptide_id", "peptide_abundance"],
                    measurement_rows,
                )
                summaries.append(LoadSummary(
                    "peptide_measurement", RAW_FILES["train_peptides"],
                    peptide_result.rows_read, loaded, peptide_result.rows_rejected,
                ))

                # ---- test split ---------------------------------------------
                test_visits = _test_visit_frame(
                    test_targets, test_proteins, test_peptides
                )
                loaded = _copy(
                    cur, "test_patient", ["patient_id"],
                    test_visits[["patient_id"]].drop_duplicates().itertuples(
                        index=False, name=None
                    ),
                )
                summaries.append(LoadSummary(
                    "test_patient", RAW_FILES["test_clinical"],
                    test_visits["patient_id"].nunique(), loaded, 0,
                ))

                loaded = _copy(
                    cur, "test_visit",
                    ["visit_id", "patient_id", "visit_month", "group_key"],
                    test_visits.itertuples(index=False, name=None),
                )
                summaries.append(LoadSummary(
                    "test_visit", "test.csv + test_proteins.csv",
                    len(test_visits), loaded, 0,
                ))

                loaded = _copy(
                    cur, "test_protein_measurement",
                    ["visit_id", "uniprot_id", "npx"],
                    test_protein_result.valid[
                        ["visit_id", "UniProt", "NPX"]
                    ].itertuples(index=False, name=None),
                )
                summaries.append(LoadSummary(
                    "test_protein_measurement", RAW_FILES["test_proteins"],
                    test_protein_result.rows_read, loaded,
                    test_protein_result.rows_rejected,
                ))

                loaded = _copy(
                    cur, "test_peptide_measurement",
                    ["visit_id", "uniprot_id", "peptide_sequence", "peptide_abundance"],
                    test_peptide_result.valid[
                        ["visit_id", "UniProt", "Peptide", "PeptideAbundance"]
                    ].itertuples(index=False, name=None),
                )
                summaries.append(LoadSummary(
                    "test_peptide_measurement", RAW_FILES["test_peptides"],
                    test_peptide_result.rows_read, loaded,
                    test_peptide_result.rows_rejected,
                ))

                loaded = _copy(
                    cur, "test_target", ["row_id", "visit_id", "updrs_test"],
                    target_result.valid.itertuples(index=False, name=None),
                )
                summaries.append(LoadSummary(
                    "test_target", RAW_FILES["test_clinical"],
                    target_result.rows_read, loaded, target_result.rows_rejected,
                ))

                # ---- audit ---------------------------------------------------
                _copy(
                    cur, "load_audit",
                    ["load_run_id", "table_name", "source_file", "rows_read",
                     "rows_loaded", "rows_rejected", "rows_skipped"],
                    (
                        (run_id, s.table, s.source_file, s.rows_read, s.rows_loaded,
                         s.rows_rejected, s.rows_skipped)
                        for s in summaries
                    ),
                )

                cur.execute(
                    "UPDATE load_run SET finished_at = now(), status = 'success', "
                    "detail = %s WHERE load_run_id = %s",
                    (f"{len(summaries)} table loads", run_id),
                )
                cur.execute("ANALYZE")
    finally:
        conn.close()

    summary = {
        "load_run_id": run_id,
        "tables": [s.as_dict() for s in summaries],
        "total_rows_loaded": sum(s.rows_loaded for s in summaries),
        "total_rows_rejected": sum(s.rows_rejected for s in summaries),
        "total_rows_skipped": sum(s.rows_skipped for s in summaries),
    }
    _write_summary(summary)
    return summary


def _test_visit_frame(test_targets: pd.DataFrame, test_proteins: pd.DataFrame,
                      test_peptides: pd.DataFrame) -> pd.DataFrame:
    """Visit rows for the test split, from targets and biomarker files."""
    frames = []
    base = test_targets[["visit_id", "visit_month", "patient_id", "group_key"]].copy()
    frames.append(base)
    for frame in (test_proteins, test_peptides):
        part = frame[["visit_id", "visit_month", "patient_id", "group_key"]].copy()
        frames.append(part)
    visits = pd.concat(frames, ignore_index=True)
    conflicts = visits.groupby("visit_id").agg(
        n_month=("visit_month", "nunique"),
        n_patient=("patient_id", "nunique"),
    )
    if ((conflicts > 1).any(axis=1)).any():
        raise ValueError("Inconsistent test visit definitions across test files")
    return (
        visits.drop_duplicates(subset=["visit_id"])
        .astype({"patient_id": int, "visit_month": int})
        .sort_values("visit_id")
        .reset_index(drop=True)[["visit_id", "patient_id", "visit_month", "group_key"]]
    )


def _write_summary(summary: dict) -> None:
    DATA_PROCESSED.mkdir(parents=True, exist_ok=True)
    (DATA_PROCESSED / "load_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    lines = ["table,source_file,rows_read,rows_loaded,rows_rejected,rows_skipped"]
    for row in summary["tables"]:
        lines.append(
            f"{row['table']},{row['source_file']},{row['rows_read']},"
            f"{row['rows_loaded']},{row['rows_rejected']},{row['rows_skipped']}"
        )
    (DATA_PROCESSED / "load_summary.csv").write_text("\n".join(lines) + "\n",
                                                     encoding="utf-8")
