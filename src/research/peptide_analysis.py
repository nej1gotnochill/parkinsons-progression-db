"""Peptide abundance and peptide-UPDRS association analysis.

Peptides are identified by (UniProt accession, peptide sequence), because
the same short sequence can occur in more than one protein.  As with the
protein layer, only same-visit clinical scores are used.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

from src.database.connection import read_sql
from src.research import (
    PALETTE,
    TRAIN_COHORT,
    describe,
    save_figure,
    save_table,
    spearman_by_group,
    style_axes,
)

MIN_PAIRS = 100
GROUP_COLS = ["uniprot_id", "peptide_sequence"]


def load_pairs() -> pd.DataFrame:
    return read_sql(
        """
        SELECT patient_id, visit_id, visit_month, uniprot_id, peptide_sequence,
               peptide_abundance, updrs_3, updrs_total_1_3, on_medication
        FROM peptide_measurement_view
        WHERE cohort = :cohort AND updrs_total_1_3 IS NOT NULL
        """,
        {"cohort": TRAIN_COHORT},
    )


def _variability(pairs: pd.DataFrame) -> pd.DataFrame:
    table = (
        pairs.groupby(GROUP_COLS)["peptide_abundance"]
        .agg(n_measurements="count", mean_abundance="mean",
             sd_abundance="std", median_abundance="median")
        .reset_index()
    )
    table["cv_pct"] = (
        100 * table["sd_abundance"] / table["mean_abundance"]
    ).round(2)
    return table.round(
        {"mean_abundance": 4, "sd_abundance": 4, "median_abundance": 4}
    ).sort_values("cv_pct", ascending=False).reset_index(drop=True)


def run() -> dict:
    pairs = load_pairs()
    variability = _variability(pairs)
    save_table(variability, "peptide_variability.csv")

    associations = spearman_by_group(
        pairs, GROUP_COLS, "peptide_abundance", "updrs_total_1_3",
        min_n=MIN_PAIRS,
    )
    associations["peptide_label"] = (
        associations["uniprot_id"] + " | "
        + associations["peptide_sequence"].str.slice(0, 14)
    )
    save_table(associations, "peptide_updrs_associations.csv")

    summary = {
        "peptide_rows_with_same_visit_score": int(len(pairs)),
        "visits": int(pairs["visit_id"].nunique()),
        "patients": int(pairs["patient_id"].nunique()),
        "distinct_peptides": int(len(variability)),
        "abundance": describe(pairs["peptide_abundance"]),
        "peptides_tested": int(len(associations)),
        "significant_peptides_q05": int(
            (associations["q_value_bh"] < 0.05).sum()
        ),
        "significant_peptides_q01": int(
            (associations["q_value_bh"] < 0.01).sum()
        ),
        "min_pairs_for_test": MIN_PAIRS,
        "strongest_associations": [
            {
                "peptide": row.peptide_label,
                "spearman_rho": round(float(row.spearman_rho), 4),
                "q_value_bh": float(f"{row.q_value_bh:.3g}"),
                "n_pairs": int(row.n_pairs),
            }
            for row in associations.head(5).itertuples()
        ],
        "median_cv_pct": round(float(variability["cv_pct"].median()), 2),
    }

    _plot_abundance(pairs, variability)
    _plot_volcano(associations)

    return {"summary": summary, "associations": associations, "pairs": pairs}


def _plot_abundance(pairs: pd.DataFrame, variability: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    log_values = np.log10(pairs["peptide_abundance"].clip(lower=1e-9))
    axes[0].hist(log_values, bins=60, color=PALETTE["green"], alpha=0.85)
    style_axes(
        axes[0],
        "log10(peptide abundance)",
        "Measurements",
        f"Peptide abundance distribution (n = {len(pairs):,} measurements)",
    )
    axes[1].hist(variability["cv_pct"].dropna(), bins=40,
                 color=PALETTE["orange"], alpha=0.85)
    style_axes(
        axes[1],
        "Coefficient of variation (%)",
        "Peptides",
        f"Between-visit variability per peptide (n = {len(variability):,})",
    )
    fig.tight_layout()
    save_figure(fig, "peptide_abundance_distribution.png")


def _plot_volcano(associations: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(8, 5))
    if associations.empty:
        fig.tight_layout()
        save_figure(fig, "peptide_association_volcano.png")
        return
    y = -np.log10(associations["q_value_bh"].clip(lower=1e-300))
    significant = associations["q_value_bh"] < 0.05
    ax.scatter(associations.loc[~significant, "spearman_rho"], y[~significant],
               s=10, color=PALETTE["grey"], alpha=0.45,
               label="not significant (q >= 0.05)")
    ax.scatter(associations.loc[significant, "spearman_rho"], y[significant],
               s=16, color=PALETTE["red"], alpha=0.8, label="q < 0.05")
    ax.axhline(-np.log10(0.05), color="black", linestyle="--", linewidth=0.9)
    for index, row in enumerate(associations.head(2).itertuples()):
        ax.annotate(
            row.uniprot_id,
            (row.spearman_rho, -np.log10(row.q_value_bh)),
            fontsize=8,
            xytext=(6, -10 * index),
            textcoords="offset points",
        )
    style_axes(
        ax,
        "Spearman rho (abundance vs UPDRS I-III)",
        "-log10(BH q)",
        f"Peptide-UPDRS association ({len(associations):,} peptides tested)",
    )
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    save_figure(fig, "peptide_association_volcano.png")
