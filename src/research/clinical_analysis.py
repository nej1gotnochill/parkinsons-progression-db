"""Longitudinal analysis of the MDS-UPDRS scores (training cohort only).

The primary outcome is ``updrs_total_1_3`` (parts I-III), because part IV is
missing in roughly 40 % of visits and a total that includes it would be
NULL far more often.  A total is only formed when every component is
present; missing scores are never replaced by zero.

Outputs
-------
reports/tables/clinical_summary.csv
reports/tables/updrs_missingness.csv
reports/tables/updrs_by_visit_month.csv
reports/tables/patient_updrs_slopes.csv
reports/figures/updrs_distribution.png
reports/figures/updrs_missingness.png
reports/figures/updrs_over_time.png
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from scipy import stats

from src.database.connection import read_sql
from src.research import (
    PALETTE,
    TRAIN_COHORT,
    describe,
    ols_slopes,
    save_figure,
    save_table,
    style_axes,
)

PARTS = ["updrs_1", "updrs_2", "updrs_3", "updrs_4"]
PRIMARY = "updrs_total_1_3"


def load_visit_history() -> pd.DataFrame:
    """Every visit of the training cohort, with clinical scores."""
    return read_sql(
        """
        SELECT patient_id, visit_id, visit_month, updrs_1, updrs_2, updrs_3,
               updrs_4, updrs_total, updrs_total_1_3, on_medication
        FROM patient_visit_history
        WHERE cohort = :cohort
        ORDER BY patient_id, visit_month
        """,
        {"cohort": TRAIN_COHORT},
    )


def _missingness(history: pd.DataFrame) -> pd.DataFrame:
    rows = []
    total = len(history)
    for column in PARTS:
        missing = int(history[column].isna().sum())
        rows.append(
            {
                "column": column,
                "visits": total,
                "missing": missing,
                "missing_pct": round(100 * missing / total, 2),
            }
        )
    missing_all = int(history[PARTS].isna().all(axis=1).sum())
    rows.append(
        {
            "column": "all four parts",
            "visits": total,
            "missing": missing_all,
            "missing_pct": round(100 * missing_all / total, 2),
        }
    )
    return pd.DataFrame(rows)


def _medication_summary(scored: pd.DataFrame) -> pd.DataFrame:
    """UPDRS severity by recorded medication state (including missing).

    Missing medication state is not a neutral category.  On this dataset the
    visits with an unrecorded state are systematically milder, so treating
    the missing values as random would confound every unadjusted analysis.
    """
    labels = {True: "On", False: "Off", None: "Missing"}
    work = scored.copy()
    work["medication_state"] = work["on_medication"].map(
        lambda value: "Missing" if pd.isna(value) else labels[bool(value)]
    )
    rows = []
    for state in ("On", "Off", "Missing"):
        sub = work[work["medication_state"] == state]
        values = sub[PRIMARY].dropna().astype(float)
        rows.append(
            {
                "medication_state": state,
                "visits": int(len(sub)),
                "patients": int(sub["patient_id"].nunique()),
                "mean_updrs_1_3": round(float(values.mean()), 3) if len(values) else None,
                "median_updrs_1_3": round(float(values.median()), 3) if len(values) else None,
                "mean_updrs_3": round(float(sub["updrs_3"].dropna().mean()), 3)
                if sub["updrs_3"].notna().any() else None,
            }
        )
    return pd.DataFrame(rows)


def _paired_changes(scored: pd.DataFrame,
                    pairs=((0, 6), (0, 12), (0, 24))) -> pd.DataFrame:
    """Within-patient change between two fixed visit months.

    These paired numbers answer a different question from the OLS slope and
    from the cross-sectional monthly means: they follow the *same* patients
    between two scheduled visits.
    """
    rows = []
    for start, end in pairs:
        left = (
            scored.loc[scored["visit_month"] == start, ["patient_id", PRIMARY]]
            .rename(columns={PRIMARY: "start_score"})
            .dropna()
            .drop_duplicates("patient_id")
        )
        right = (
            scored.loc[scored["visit_month"] == end, ["patient_id", PRIMARY]]
            .rename(columns={PRIMARY: "end_score"})
            .dropna()
            .drop_duplicates("patient_id")
        )
        paired = left.merge(right, on="patient_id", how="inner")
        if paired.empty:
            continue
        delta = paired["end_score"] - paired["start_score"]
        rows.append(
            {
                "start_month": start,
                "end_month": end,
                "patients": int(len(paired)),
                "mean_start": round(float(paired["start_score"].mean()), 3),
                "mean_end": round(float(paired["end_score"].mean()), 3),
                "mean_change": round(float(delta.mean()), 3),
                "median_change": round(float(delta.median()), 3),
                "q1_change": round(float(delta.quantile(0.25)), 3),
                "q3_change": round(float(delta.quantile(0.75)), 3),
            }
        )
    return pd.DataFrame(rows)


def _by_month(scored: pd.DataFrame) -> pd.DataFrame:
    """Mean / median / 95 % CI of the I-III total per visit month."""
    rows = []
    for month, sub in scored.groupby("visit_month"):
        values = sub[PRIMARY].dropna().astype(float)
        n = len(values)
        if n == 0:
            continue
        mean = float(values.mean())
        sd = float(values.std(ddof=1)) if n > 1 else float("nan")
        if n > 1:
            half = float(stats.t.ppf(0.975, n - 1) * sd / np.sqrt(n))
            ci_low, ci_high = mean - half, mean + half
        else:
            ci_low = ci_high = float("nan")
        rows.append(
            {
                "visit_month": int(month),
                "n_visits": n,
                "mean_updrs_1_3": round(mean, 3),
                "median_updrs_1_3": round(float(values.median()), 3),
                "sd": round(sd, 3) if n > 1 else None,
                "ci95_low": round(ci_low, 3) if n > 1 else None,
                "ci95_high": round(ci_high, 3) if n > 1 else None,
            }
        )
    return pd.DataFrame(rows).sort_values("visit_month").reset_index(drop=True)


def run() -> dict:
    history = load_visit_history()
    scored = history[history[PRIMARY].notna()].copy()

    missingness = _missingness(history)
    save_table(missingness, "updrs_missingness.csv")

    medication = _medication_summary(scored)
    save_table(medication, "medication_missingness.csv")

    paired = _paired_changes(scored)
    save_table(paired, "paired_month_changes.csv")

    by_month = _by_month(scored)
    save_table(by_month, "updrs_by_visit_month.csv")

    slopes = ols_slopes(
        scored, "patient_id", "visit_month", PRIMARY, min_n=3
    )
    if not slopes.empty:
        slopes["slope_per_year"] = slopes["slope_per_month"] * 12.0

    summary = {
        "patients_in_cohort": int(history["patient_id"].nunique()),
        "visits_in_cohort": int(len(history)),
        "visits_with_scores": int(len(scored)),
        "patients_with_scores": int(scored["patient_id"].nunique()),
        "visits_without_updrs_1_3_total": int(len(history) - len(scored)),
        "visit_month_range": [
            int(scored["visit_month"].min()),
            int(scored["visit_month"].max()),
        ],
        "updrs_total_1_3": describe(scored[PRIMARY]),
        "updrs_3": describe(scored["updrs_3"]),
        "missingness": missingness.to_dict(orient="records"),
        "medication_missingness": medication.to_dict(orient="records"),
        "paired_month_changes": paired.to_dict(orient="records"),
        "scored_visit_share_pct": round(100 * len(scored) / len(history), 2),
        "patients_with_3plus_visits": int(len(slopes)),
        "patient_slope_per_month": describe(
            slopes["slope_per_month"] if not slopes.empty else []
        ),
        "share_of_patients_with_positive_slope_pct": round(
            100 * float((slopes["slope_per_month"] > 0).mean()), 2
        ) if not slopes.empty else None,
    }

    summary_rows = [
        {"metric": "patients_in_cohort", "value": summary["patients_in_cohort"]},
        {"metric": "visits_in_cohort", "value": summary["visits_in_cohort"]},
        {"metric": "visits_with_scores", "value": summary["visits_with_scores"]},
        {"metric": "visits_without_updrs_1_3_total",
         "value": summary["visits_without_updrs_1_3_total"]},
        {"metric": "median_updrs_1_3",
         "value": summary["updrs_total_1_3"]["median"]},
        {"metric": "mean_updrs_1_3",
         "value": summary["updrs_total_1_3"]["mean"]},
        {"metric": "sd_updrs_1_3", "value": summary["updrs_total_1_3"]["sd"]},
        {"metric": "median_updrs_3", "value": summary["updrs_3"]["median"]},
        {"metric": "mean_updrs_3", "value": summary["updrs_3"]["mean"]},
        {"metric": "patients_with_3plus_visits",
         "value": summary["patients_with_3plus_visits"]},
        {"metric": "median_slope_per_month",
         "value": summary["patient_slope_per_month"]["median"]},
        {"metric": "share_positive_slope_pct",
         "value": summary["share_of_patients_with_positive_slope_pct"]},
    ]
    summary_frame = pd.DataFrame(summary_rows)
    summary_frame["value"] = summary_frame["value"].map(
        lambda v: f"{int(v)}" if float(v).is_integer() else f"{float(v):.3f}"
    )
    save_table(summary_frame, "clinical_summary.csv")

    save_table(
        slopes.rename(columns={"patient_id": "patient_id"}).assign(
            slope_per_month=lambda d: d["slope_per_month"].round(4),
            slope_per_year=lambda d: d["slope_per_year"].round(4),
            r_squared=lambda d: d["r_squared"].round(4),
            p_value=lambda d: d["p_value"].round(6),
        )
        if not slopes.empty
        else slopes,
        "patient_updrs_slopes.csv",
    )

    _plot_distribution(scored, summary)
    _plot_missingness(missingness)
    _plot_over_time(by_month, scored)

    return {"summary": summary, "history": history, "scored": scored,
            "slopes": slopes, "by_month": by_month, "medication": medication,
            "paired": paired}


def _plot_distribution(scored: pd.DataFrame, summary: dict) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))

    values = scored[PRIMARY].dropna().astype(float)
    axes[0].hist(values, bins=30, color=PALETTE["blue"], alpha=0.85,
                 edgecolor="white")
    axes[0].axvline(values.median(), color=PALETTE["red"], linestyle="--",
                    linewidth=1.4, label=f"median {values.median():.1f}")
    axes[0].legend(frameon=False)
    style_axes(
        axes[0],
        "UPDRS I-III total",
        "Visits",
        f"Distribution of UPDRS I-III (n = {len(values):,} visits)",
    )

    data = [scored[part].dropna().astype(float).to_numpy() for part in PARTS]
    box = axes[1].boxplot(data, labels=PARTS, patch_artist=True,
                          medianprops={"color": "black"}, showfliers=False)
    for patch in box["boxes"]:
        patch.set_facecolor(PALETTE["orange"])
        patch.set_alpha(0.7)
    style_axes(
        axes[1],
        "MDS-UPDRS part",
        "Score",
        "Part scores (outliers hidden; different scales)",
    )
    fig.tight_layout()
    save_figure(fig, "updrs_distribution.png")


def _plot_missingness(missingness: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(7.5, 3.8))
    labels = missingness["column"].tolist()
    values = missingness["missing_pct"].tolist()
    bars = ax.bar(labels, values, color=PALETTE["grey"], alpha=0.85)
    for bar, value in zip(bars, values):
        ax.text(bar.get_x() + bar.get_width() / 2, value + 0.6,
                f"{value:.1f}%", ha="center", fontsize=9)
    style_axes(
        ax,
        "",
        "Missing visits (%)",
        "Missing UPDRS components in the training cohort",
    )
    ax.set_ylim(0, max(values) * 1.25 if values else 1)
    fig.tight_layout()
    save_figure(fig, "updrs_missingness.png")


def _plot_over_time(by_month: pd.DataFrame, scored: pd.DataFrame) -> None:
    """Mean I-III total over elapsed months.

    Only months with at least 10 scored visits are drawn: beyond ~48 months
    the cohort shrinks to a handful of patients and a monthly mean would be
    misleading.  The full table keeps every month with its sample size.
    """
    plot_data = by_month[by_month["n_visits"] >= 10]
    fig, ax = plt.subplots(figsize=(9, 4.6))
    if not plot_data.empty:
        ax.errorbar(
            plot_data["visit_month"],
            plot_data["mean_updrs_1_3"],
            yerr=[
                plot_data["mean_updrs_1_3"] - plot_data["ci95_low"],
                plot_data["ci95_high"] - plot_data["mean_updrs_1_3"],
            ],
            fmt="o-",
            color=PALETTE["blue"],
            ecolor=PALETTE["grey"],
            elinewidth=1,
            capsize=3,
            markersize=4,
            label="mean with 95% CI",
        )
        ax.text(
            0.01, 0.96,
            f"months shown: n >= 10 visits\nvisits plotted: "
            f"{int(plot_data['n_visits'].sum()):,}",
            transform=ax.transAxes, va="top", fontsize=8.5,
            color=PALETTE["grey"],
        )
    style_axes(
        ax,
        "Visit month (elapsed months since baseline)",
        "UPDRS I-III total",
        "Mean UPDRS I-III over disease follow-up (training cohort)",
    )
    ax.legend(frameon=False, loc="lower right")
    fig.tight_layout()
    save_figure(fig, "updrs_over_time.png")
