"""Patient-level progression rate, measured in UPDRS points per month.

Method
------
For every patient with at least three scored visits and at least two
distinct ``visit_month`` values, an ordinary least-squares line is fitted
to ``updrs_total_1_3`` against ``visit_month``.  The slope is the
progression rate: UPDRS I-III points gained per elapsed month.  Months come
from the recorded ``visit_month`` column, not from visit order, so a gap of
12 months cannot be mistaken for a one-visit step.

Outputs
-------
reports/tables/progression_rates.csv
reports/tables/progression_summary.csv
reports/figures/progression_rate_distribution.png
reports/figures/progression_examples.png
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from scipy import stats

from src.database.connection import read_sql
from src.research import (
    PALETTE,
    describe,
    ols_slopes,
    rank_biserial,
    save_figure,
    save_table,
    style_axes,
)
from src.research.clinical_analysis import PRIMARY, load_visit_history


def run() -> dict:
    history = load_visit_history()
    scored = history[history[PRIMARY].notna()].copy()

    rates = ols_slopes(scored, "patient_id", "visit_month", PRIMARY, min_n=3)
    if rates.empty:
        raise RuntimeError("No patient has enough visits for a progression rate")

    rates["slope_per_year"] = rates["slope_per_month"] * 12.0

    baseline = (
        scored.sort_values(["patient_id", "visit_month"])
        .groupby("patient_id")
        .first()[["visit_month", PRIMARY]]
        .rename(columns={PRIMARY: "baseline_updrs_1_3",
                         "visit_month": "baseline_month"})
        .reset_index()
    )
    rates = rates.merge(baseline, on="patient_id", how="left")

    median_rate = float(rates["slope_per_month"].median())
    rates["rate_group"] = np.where(
        rates["slope_per_month"] > median_rate, "faster than median",
        "slower than median",
    )
    rates = rates.sort_values("slope_per_month", ascending=False).reset_index(
        drop=True
    )
    save_table(
        rates.assign(
            slope_per_month=lambda d: d["slope_per_month"].round(5),
            slope_per_year=lambda d: d["slope_per_year"].round(4),
            r_squared=lambda d: d["r_squared"].round(4),
            p_value=lambda d: d["p_value"].round(6),
        ),
        "progression_rates.csv",
    )

    faster = rates.loc[rates["rate_group"] == "faster than median",
                       "baseline_updrs_1_3"].dropna()
    slower = rates.loc[rates["rate_group"] == "slower than median",
                       "baseline_updrs_1_3"].dropna()
    mw_p = float(stats.mannwhitneyu(faster, slower).pvalue) if len(faster) and len(slower) else None

    intervals = read_sql(
        """
        SELECT COUNT(*) AS n_intervals,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY months_elapsed)
                   AS median_months_between_visits,
               percentile_cont(0.25) WITHIN GROUP (ORDER BY months_elapsed)
                   AS q1_months_between_visits,
               percentile_cont(0.75) WITHIN GROUP (ORDER BY months_elapsed)
                   AS q3_months_between_visits
        FROM updrs_progression_view
        WHERE cohort = 'train_clinical'
          AND months_elapsed IS NOT NULL AND months_elapsed > 0
        """
    ).iloc[0]

    summary_rows = [
        {"metric": "patients_with_rate", "value": int(len(rates))},
        {"metric": "mean_slope_per_month",
         "value": round(float(rates["slope_per_month"].mean()), 5)},
        {"metric": "median_slope_per_month", "value": round(median_rate, 5)},
        {"metric": "sd_slope_per_month",
         "value": round(float(rates["slope_per_month"].std(ddof=1)), 5)},
        {"metric": "q1_slope_per_month",
         "value": round(float(rates["slope_per_month"].quantile(0.25)), 5)},
        {"metric": "q3_slope_per_month",
         "value": round(float(rates["slope_per_month"].quantile(0.75)), 5)},
        {"metric": "mean_slope_per_year",
         "value": round(float(rates["slope_per_year"].mean()), 4)},
        {"metric": "patients_with_negative_slope",
         "value": int((rates["slope_per_month"] < 0).sum())},
        {"metric": "share_with_negative_slope_pct",
         "value": round(100 * float((rates["slope_per_month"] < 0).mean()), 2)},
        {"metric": "median_months_between_visits",
         "value": round(float(intervals["median_months_between_visits"]), 2)},
        {"metric": "interval_count",
         "value": int(intervals["n_intervals"])},
        {"metric": "baseline_updrs_median_faster_group",
         "value": round(float(faster.median()), 3) if len(faster) else None},
        {"metric": "baseline_updrs_median_slower_group",
         "value": round(float(slower.median()), 3) if len(slower) else None},
        {"metric": "mann_whitney_p_baseline_faster_vs_slower",
         "value": float(f"{mw_p:.3e}") if mw_p is not None else None},
        {"metric": "rank_biserial_baseline_faster_vs_slower",
         "value": round(rank_biserial(faster, slower), 4)
         if len(faster) and len(slower) else None},
    ]
    summary_table = pd.DataFrame(summary_rows)
    save_table(summary_table, "progression_summary.csv")

    _plot_rate_distribution(rates, median_rate)
    _plot_examples(scored, rates)

    summary = {
        "summary_table": summary_rows,
        "slope_per_month": describe(rates["slope_per_month"]),
        "slope_per_year": describe(rates["slope_per_year"]),
        "median_months_between_visits": round(
            float(intervals["median_months_between_visits"]), 2
        ),
        "patients_faster_than_median": int(
            (rates["rate_group"] == "faster than median").sum()
        ),
        "baseline_median_faster": round(float(faster.median()), 3)
        if len(faster) else None,
        "baseline_median_slower": round(float(slower.median()), 3)
        if len(slower) else None,
        "mann_whitney_p": float(f"{mw_p:.3e}") if mw_p is not None else None,
    }
    return {"summary": summary, "rates": rates, "scored": scored}


def _plot_rate_distribution(rates: pd.DataFrame, median_rate: float) -> None:
    fig, ax = plt.subplots(figsize=(8, 4.4))
    ax.hist(rates["slope_per_month"], bins=30, color=PALETTE["green"],
            alpha=0.85, edgecolor="white")
    ax.axvline(0, color="black", linewidth=1)
    ax.axvline(median_rate, color=PALETTE["red"], linestyle="--",
               linewidth=1.4, label=f"median {median_rate:.3f} pts/month")
    ax.legend(frameon=False)
    style_axes(
        ax,
        "UPDRS I-III slope (points per month)",
        "Patients",
        f"Patient-wise progression rate (n = {len(rates)} patients, >= 3 visits)",
    )

    fig.tight_layout()
    save_figure(fig, "progression_rate_distribution.png")


def _plot_examples(scored: pd.DataFrame, rates: pd.DataFrame) -> None:
    """Observed trajectories of four frequently measured patients."""
    counts = scored.groupby("patient_id").size().sort_values(ascending=False)
    available = set(rates["patient_id"])
    chosen = [pid for pid in counts.index if pid in available][:4]

    fig, axes = plt.subplots(2, 2, figsize=(10, 7))
    for ax, patient_id in zip(axes.ravel(), chosen):
        sub = scored[scored["patient_id"] == patient_id].sort_values("visit_month")
        fit = rates.loc[rates["patient_id"] == patient_id].iloc[0]
        ax.scatter(sub["visit_month"], sub[PRIMARY], color=PALETTE["blue"],
                   s=26, zorder=3, label="observed")
        months = np.array([sub["visit_month"].min(), sub["visit_month"].max()])
        ax.plot(months, fit["intercept"] + fit["slope_per_month"] * months,
                color=PALETTE["orange"], linewidth=1.8, label="OLS fit")
        style_axes(
            ax,
            "Visit month",
            "UPDRS I-III",
            f"Patient {patient_id}: {fit['slope_per_month']:.3f} pts/month",
        )
        ax.legend(frameon=False, fontsize=8)
    for ax in axes.ravel()[len(chosen):]:
        ax.axis("off")
    fig.suptitle("Example individual trajectories (patients with the most visits)",
                 fontsize=11)
    fig.tight_layout()
    save_figure(fig, "progression_examples.png")
