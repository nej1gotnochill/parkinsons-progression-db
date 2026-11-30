"""Protein (NPX) abundance and protein-UPDRS association analysis.

Only same-visit pairs are used: a protein measurement is compared with the
clinical score recorded at the *same* visit.  No future score is ever used
as a predictor, and the test split is never touched.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
from scipy import stats

from src.database.connection import read_sql
from src.research import (
    PALETTE,
    TRAIN_COHORT,
    describe,
    save_figure,
    save_table,
    severity_groups,
    spearman_by_group,
    style_axes,
)

MIN_PAIRS = 100


def load_pairs() -> pd.DataFrame:
    """Protein NPX with the UPDRS score of the same visit."""
    return read_sql(
        """
        SELECT patient_id, visit_id, visit_month, uniprot_id, npx,
               updrs_3, updrs_total_1_3, on_medication
        FROM protein_measurement_view
        WHERE cohort = :cohort AND updrs_total_1_3 IS NOT NULL
        """,
        {"cohort": TRAIN_COHORT},
    )


def _variability(pairs: pd.DataFrame) -> pd.DataFrame:
    table = (
        pairs.groupby("uniprot_id")["npx"]
        .agg(n_measurements="count", mean_npx="mean", sd_npx="std",
             median_npx="median", min_npx="min", max_npx="max")
        .reset_index()
    )
    table["cv_pct"] = (100 * table["sd_npx"] / table["mean_npx"]).round(2)
    table = table.round(
        {"mean_npx": 4, "sd_npx": 4, "median_npx": 4,
         "min_npx": 4, "max_npx": 4}
    )
    return table.sort_values("cv_pct", ascending=False).reset_index(drop=True)


def run() -> dict:
    pairs = load_pairs()
    variability = _variability(pairs)
    save_table(variability, "protein_variability.csv")

    associations = spearman_by_group(
        pairs, "uniprot_id", "npx", "updrs_total_1_3", min_n=MIN_PAIRS
    )
    save_table(associations, "protein_updrs_associations.csv")

    visits = severity_groups(pairs)
    merged = pairs.merge(visits[["visit_id", "severity_group"]],
                         on="visit_id", how="inner")

    rows = []
    for uniprot in associations.head(20)["uniprot_id"]:
        sub = merged[merged["uniprot_id"] == uniprot]
        groups = {
            label: sub.loc[sub["severity_group"] == label, "npx"].dropna()
            for label in ("Low", "Mid", "High")
        }
        if any(len(values) < 10 for values in groups.values()):
            continue
        h_stat, h_p = stats.kruskal(*groups.values())
        n_total = sum(len(values) for values in groups.values())
        rows.append(
            {
                "uniprot_id": uniprot,
                "spearman_rho": round(
                    float(associations.loc[associations["uniprot_id"] == uniprot,
                                           "spearman_rho"].iloc[0]), 4),
                "n_low": int(len(groups["Low"])),
                "n_mid": int(len(groups["Mid"])),
                "n_high": int(len(groups["High"])),
                "median_npx_low": round(float(groups["Low"].median()), 4),
                "median_npx_mid": round(float(groups["Mid"].median()), 4),
                "median_npx_high": round(float(groups["High"].median()), 4),
                "kruskal_h": round(float(h_stat), 3),
                "kruskal_p": float(f"{h_p:.6g}"),
                "epsilon_squared": round(float(h_stat) / (n_total - 1), 4),
            }
        )
    severity_table = pd.DataFrame(rows)
    save_table(severity_table, "protein_severity_groups.csv")

    summary = {
        "protein_rows_with_same_visit_score": int(len(pairs)),
        "visits": int(pairs["visit_id"].nunique()),
        "patients": int(pairs["patient_id"].nunique()),
        "distinct_proteins": int(pairs["uniprot_id"].nunique()),
        "npx": describe(pairs["npx"]),
        "proteins_tested": int(len(associations)),
        "significant_proteins_q05": int(
            (associations["q_value_bh"] < 0.05).sum()
        ),
        "significant_proteins_q01": int(
            (associations["q_value_bh"] < 0.01).sum()
        ),
        "min_pairs_for_test": MIN_PAIRS,
        "strongest_positive": _top(associations, +1),
        "strongest_negative": _top(associations, -1),
        "variability_median_cv_pct": round(
            float(variability["cv_pct"].median()), 2
        ),
        "top_variable_proteins": _top_cv(variability),
    }

    _plot_npx(pairs, variability)
    _plot_volcano(associations)
    _plot_top_scatter(pairs, associations)

    return {"summary": summary, "associations": associations, "pairs": pairs,
            "severity_table": severity_table, "severity_visits": visits}


def _top(associations: pd.DataFrame, sign: int) -> list[dict]:
    """The three strongest positive (sign=+1) or negative (sign=-1) rho."""
    if associations.empty:
        return []
    top = associations.sort_values(
        "spearman_rho", ascending=(sign < 0)
    ).head(3)
    return [
        {
            "uniprot_id": row.uniprot_id,
            "spearman_rho": round(float(row.spearman_rho), 4),
            "q_value_bh": float(f"{row.q_value_bh:.3g}"),
            "n_pairs": int(row.n_pairs),
        }
        for row in top.itertuples()
    ]


def _top_cv(variability: pd.DataFrame, n: int = 5) -> list[dict]:
    top = variability.sort_values("cv_pct", ascending=False).head(n)
    return [
        {
            "uniprot_id": row.uniprot_id,
            "cv_pct": float(row.cv_pct),
            "mean_npx": float(row.mean_npx),
        }
        for row in top.itertuples()
    ]


def _plot_npx(pairs: pd.DataFrame, variability: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    log_values = np.log10(pairs["npx"].clip(lower=1e-9))
    axes[0].hist(log_values, bins=50, color=PALETTE["blue"], alpha=0.85)
    style_axes(
        axes[0],
        "log10(NPX)",
        "Measurements",
        f"NPX distribution (n = {len(pairs):,} same-visit measurements)",
    )
    axes[1].hist(variability["cv_pct"].dropna(), bins=30,
                 color=PALETTE["orange"], alpha=0.85)
    style_axes(
        axes[1],
        "Coefficient of variation (%)",
        "Proteins",
        f"Between-visit variability per protein (n = {len(variability)} proteins)",
    )
    fig.tight_layout()
    save_figure(fig, "protein_npx_distribution.png")


def _plot_volcano(associations: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(8, 5))
    if associations.empty:
        fig.tight_layout()
        save_figure(fig, "protein_association_volcano.png")
        return
    q = associations["q_value_bh"].clip(lower=1e-300)
    y = -np.log10(q)
    significant = associations["q_value_bh"] < 0.05
    ax.scatter(associations.loc[~significant, "spearman_rho"],
               y[~significant], s=22, color=PALETTE["grey"], alpha=0.6,
               label="not significant (q >= 0.05)")
    ax.scatter(associations.loc[significant, "spearman_rho"],
               y[significant], s=28, color=PALETTE["red"], alpha=0.85,
               label="q < 0.05")
    ax.axhline(-np.log10(0.05), color="black", linestyle="--", linewidth=0.9)
    for index, row in enumerate(associations.head(3).itertuples()):
        ax.annotate(
            row.uniprot_id,
            (row.spearman_rho, -np.log10(row.q_value_bh)),
            fontsize=8,
            xytext=(6, -11 * index),
            textcoords="offset points",
        )
    style_axes(
        ax,
        "Spearman rho (NPX vs UPDRS I-III)",
        "-log10(BH q)",
        f"Protein-UPDRS association ({len(associations)} proteins tested)",
    )
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    save_figure(fig, "protein_association_volcano.png")


def _plot_top_scatter(pairs: pd.DataFrame, associations: pd.DataFrame) -> None:
    top = associations.head(6)
    if top.empty:
        return
    fig, axes = plt.subplots(2, 3, figsize=(13, 7))
    for ax, row in zip(axes.ravel(), top.itertuples()):
        sub = pairs[pairs["uniprot_id"] == row.uniprot_id]
        ax.scatter(sub["npx"], sub["updrs_total_1_3"], s=6,
                   color=PALETTE["blue"], alpha=0.25)
        if sub["npx"].nunique() > 2:
            slope, intercept, _, _, _ = stats.linregress(
                sub["npx"].astype(float), sub["updrs_total_1_3"].astype(float)
            )
            xs = np.linspace(sub["npx"].min(), sub["npx"].max(), 50)
            ax.plot(xs, intercept + slope * xs, color=PALETTE["red"],
                    linewidth=1.5)
        ax.xaxis.set_major_formatter(
            mticker.FuncFormatter(
                lambda value, _: (
                    f"{value / 1e6:.2g}M" if abs(value) >= 1e6
                    else f"{value / 1e3:.0f}k" if abs(value) >= 1e3
                    else f"{value:.0f}"
                )
            )
        )
        style_axes(
            ax,
            "NPX",
            "UPDRS I-III",
            f"{row.uniprot_id}  rho={row.spearman_rho:.3f}  q={row.q_value_bh:.2g}",
        )
    fig.suptitle(
        "Six strongest protein-UPDRS associations (same-visit pairs)",
        fontsize=11,
    )
    fig.tight_layout()
    save_figure(fig, "protein_updrs_associations.png")
