"""Sensitivity analyses for repeated measures and medication missingness.

The primary analysis treats same-visit protein/peptide pairs as independent
observations.  That is the conventional exploratory approach, but it ignores
the fact that 248 patients contribute up to 17 visits each.  This module adds
three clearly labelled sensitivity analyses; it deliberately does **not**
replace the original results:

1. **Medication-known subset** — repeat the Spearman screen using only visits
   where ``on_medication`` is recorded.  Missing medication state is strongly
   associated with disease severity in this dataset, so this tests whether
   the headline associations survive a less confounded visit population.
2. **Patient-level aggregation** — average each feature and the UPDRS score
   within each patient, then correlate across patients.  This removes the
   within-patient dependence at the cost of discarding longitudinal detail.
3. **Patient-clustered bootstrap** — resample patients (not visits) with
   replacement for the strongest proteins and report a percentile interval
   for Spearman rho.  This keeps visit-level information but propagates the
   between-patient uncertainty.

None of these analyses adjusts for age, sex, disease duration, medication
dose or comorbidity, because those covariates are absent from the extract.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

from src.research import (
    benjamini_hochberg,
    save_table,
    spearman_by_group,
)

ALPHA = 0.05
TOP_N = 10
N_BOOT = 500
SEED = 42


def _feature_key(frame: pd.DataFrame, layer: str) -> pd.Series:
    if layer == "protein":
        return frame["uniprot_id"].astype(str)
    return (
        frame["uniprot_id"].astype(str)
        + " | "
        + frame["peptide_sequence"].astype(str)
    )


def _patient_counts(pairs: pd.DataFrame, group_cols: list[str],
                    value_col: str) -> pd.DataFrame:
    """Number of unique patients contributing to each feature."""
    pair = pairs[group_cols + ["patient_id", value_col, "updrs_total_1_3"]].dropna()
    out = (
        pair.groupby(group_cols, observed=True)["patient_id"]
        .nunique()
        .reset_index()
        .rename(columns={"patient_id": "n_patients"})
    )
    return out


def _comparison(original: pd.DataFrame, restricted: pd.DataFrame,
                layer: str, group_cols: list[str],
                all_pairs: pd.DataFrame, known_pairs: pd.DataFrame,
                value_col: str) -> pd.DataFrame:
    """Original vs medication-known estimates for the strongest features."""
    orig = original.copy()
    orig["feature"] = _feature_key(orig, layer)
    orig = orig.sort_values("spearman_rho", key=lambda s: s.abs(),
                            ascending=False).head(TOP_N)

    restricted = restricted.copy()
    restricted["feature"] = _feature_key(restricted, layer)

    all_counts = _patient_counts(all_pairs, group_cols, value_col)
    known_counts = _patient_counts(known_pairs, group_cols, value_col)

    merged = orig.merge(
        restricted[["feature", "n_pairs", "spearman_rho", "p_value", "q_value_bh"]],
        on="feature", how="left", suffixes=("_all", "_known"),
    ).merge(all_counts, on=group_cols, how="left")
    merged = merged.merge(
        known_counts.rename(columns={"n_patients": "n_patients_known"}),
        on=group_cols, how="left",
    )
    return pd.DataFrame(
        {
            "layer": layer,
            "feature": merged["feature"],
            "n_pairs_all": merged["n_pairs_all"].astype("Int64"),
            "n_patients_all": merged["n_patients"].astype("Int64"),
            "rho_all": merged["spearman_rho_all"].round(4),
            "q_all": merged["q_value_bh_all"],
            "n_pairs_known": merged["n_pairs_known"].astype("Int64"),
            "n_patients_known": merged["n_patients_known"].astype("Int64"),
            "rho_known": merged["spearman_rho_known"].round(4),
            "q_known": merged["q_value_bh_known"],
        }
    )


def _patient_level(pairs: pd.DataFrame, group_cols: list[str],
                   value_col: str) -> pd.DataFrame:
    """Within-patient means correlated across patients."""
    aggregated = (
        pairs.groupby(group_cols + ["patient_id"], observed=True)
        .agg(
            feature_value=(value_col, "mean"),
            outcome=("updrs_total_1_3", "mean"),
        )
        .reset_index()
    )
    return spearman_by_group(
        aggregated, group_cols, "feature_value", "outcome", min_n=30
    )


def _cluster_bootstrap(pairs: pd.DataFrame, protein_ids: list[str],
                       value_col: str = "npx", n_boot: int = N_BOOT,
                       seed: int = SEED) -> pd.DataFrame:
    """Patient-clustered percentile bootstrap of Spearman rho.

    Resampling is at the patient level: every visit belonging to a selected
    patient is carried with that patient, so the dependence structure is
    retained.  This is a sensitivity interval, not a definitive inferential
    test.
    """
    rng = np.random.default_rng(seed)
    rows = []
    for uniprot in protein_ids:
        sub = pairs.loc[
            pairs["uniprot_id"] == uniprot,
            ["patient_id", value_col, "updrs_total_1_3"],
        ].dropna()
        if sub.empty:
            continue
        patients = sub["patient_id"].unique()
        groups = {
            patient: sub.loc[sub["patient_id"] == patient,
                             [value_col, "updrs_total_1_3"]].to_numpy()
            for patient in patients
        }
        point = stats.spearmanr(sub[value_col], sub["updrs_total_1_3"]).statistic
        values: list[float] = []
        for _ in range(n_boot):
            sampled = rng.choice(patients, size=len(patients), replace=True)
            data = np.vstack([groups[patient] for patient in sampled])
            if np.unique(data[:, 0]).size < 3 or np.unique(data[:, 1]).size < 3:
                continue
            rho = stats.spearmanr(data[:, 0], data[:, 1]).statistic
            if np.isfinite(rho):
                values.append(float(rho))
        if not values:
            continue
        rows.append(
            {
                "uniprot_id": uniprot,
                "n_pairs": int(len(sub)),
                "n_patients": int(len(patients)),
                "spearman_rho": round(float(point), 4),
                "bootstrap_ci95_low": round(float(np.percentile(values, 2.5)), 4),
                "bootstrap_ci95_high": round(float(np.percentile(values, 97.5)), 4),
                "bootstrap_replicates": int(len(values)),
            }
        )
    return pd.DataFrame(rows)


def _screen(pairs: pd.DataFrame, group_cols: list[str], value_col: str,
            layer: str, min_n: int = 100) -> pd.DataFrame:
    result = spearman_by_group(
        pairs, group_cols, value_col, "updrs_total_1_3", min_n=min_n
    )
    if not result.empty:
        result.insert(0, "layer", layer)
        result["feature"] = _feature_key(result, layer)
    return result


def run(protein_result: dict, peptide_result: dict | None = None) -> dict:
    """Run all sensitivity analyses and write their tables."""
    pairs_p = protein_result["pairs"]
    associations_p = protein_result["associations"]

    pairs_pep = peptide_result["pairs"] if peptide_result else None
    associations_pep = peptide_result["associations"] if peptide_result else None

    known_p = pairs_p[pairs_p["on_medication"].notna()].copy()
    protein_med = _screen(known_p, ["uniprot_id"], "npx", "protein")
    save_table(protein_med, "protein_medication_sensitivity.csv")

    protein_patient = _patient_level(pairs_p, ["uniprot_id"], "npx")
    save_table(protein_patient, "protein_patient_level.csv")

    bootstrap_ids = (
        associations_p.sort_values("spearman_rho", key=lambda s: s.abs(),
                                   ascending=False)
        ["uniprot_id"].head(TOP_N).tolist()
    )
    bootstrap = _cluster_bootstrap(pairs_p, bootstrap_ids)
    save_table(bootstrap, "protein_cluster_bootstrap.csv")

    comparisons = [
        _comparison(
            associations_p, protein_med, "protein", ["uniprot_id"],
            pairs_p, known_p, "npx",
        )
    ]

    peptide_med = None
    peptide_patient = None
    if pairs_pep is not None and associations_pep is not None:
        known_pep = pairs_pep[pairs_pep["on_medication"].notna()].copy()
        peptide_med = _screen(
            known_pep, ["uniprot_id", "peptide_sequence"],
            "peptide_abundance", "peptide",
        )
        save_table(peptide_med, "peptide_medication_sensitivity.csv")

        peptide_patient = _patient_level(
            pairs_pep, ["uniprot_id", "peptide_sequence"], "peptide_abundance"
        )
        save_table(peptide_patient, "peptide_patient_level.csv")

        comparisons.append(
            _comparison(
                associations_pep, peptide_med, "peptide",
                ["uniprot_id", "peptide_sequence"],
                pairs_pep, known_pep, "peptide_abundance",
            )
        )

    comparison = pd.concat(comparisons, ignore_index=True)
    save_table(comparison, "biomarker_sensitivity_comparison.csv")

    def _counts(table: pd.DataFrame | None) -> dict:
        if table is None or table.empty:
            return {"tested": 0, "q05": 0}
        return {
            "tested": int(len(table)),
            "q05": int((table["q_value_bh"] < ALPHA).sum()),
        }

    summary = {
        "medication_known": {
            "protein_visits": int(known_p["visit_id"].nunique()),
            "protein_patients": int(known_p["patient_id"].nunique()),
            "protein_tested": _counts(protein_med)["tested"],
            "protein_significant_q05": _counts(protein_med)["q05"],
        },
        "patient_level": {
            "protein_tested": _counts(protein_patient)["tested"],
            "protein_significant_q05": _counts(protein_patient)["q05"],
        },
        "cluster_bootstrap": {
            "proteins": int(len(bootstrap)),
            "replicates": N_BOOT,
            "seed": SEED,
            "ci_excludes_zero": int(
                ((bootstrap["bootstrap_ci95_low"] > 0)
                 | (bootstrap["bootstrap_ci95_high"] < 0)).sum()
            ) if not bootstrap.empty else 0,
        },
        "comparison_rows": int(len(comparison)),
    }
    if peptide_med is not None:
        summary["medication_known"].update(
            {
                "peptide_visits": int(
                    pairs_pep.loc[pairs_pep["on_medication"].notna(), "visit_id"].nunique()
                ),
                "peptide_patients": int(
                    pairs_pep.loc[pairs_pep["on_medication"].notna(), "patient_id"].nunique()
                ),
                "peptide_tested": _counts(peptide_med)["tested"],
                "peptide_significant_q05": _counts(peptide_med)["q05"],
            }
        )
    if peptide_patient is not None:
        summary["patient_level"].update(
            {
                "peptide_tested": _counts(peptide_patient)["tested"],
                "peptide_significant_q05": _counts(peptide_patient)["q05"],
            }
        )

    return {
        "summary": summary,
        "protein_medication": protein_med,
        "peptide_medication": peptide_med,
        "protein_patient": protein_patient,
        "peptide_patient": peptide_patient,
        "bootstrap": bootstrap,
        "comparison": comparison,
    }
