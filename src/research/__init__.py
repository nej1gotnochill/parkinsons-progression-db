"""Shared helpers for the research modules.

Every research module returns plain numbers computed from the database;
nothing in this package hard-codes a result.  The helpers here keep the
statistical conventions identical across modules:

* Spearman rank correlation for monotone association (NPX and peptide
  abundances are strongly skewed, so Pearson would be inappropriate).
* Benjamini-Hochberg FDR control whenever many features are tested.
* OLS slope of UPDRS against ``visit_month`` (real elapsed months, never
  visit order) for patient-level progression.
* Rank-biserial correlation as the effect size for Mann-Whitney U tests.
"""

from __future__ import annotations

import warnings
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.stats.multitest import multipletests

from src.config import FIGURES_DIR, TABLES_DIR

TRAIN_COHORT = "train_clinical"
MONTHS_PER_YEAR = 12.0

plt.rcParams.update(
    {
        "figure.dpi": 110,
        "savefig.dpi": 150,
        "font.size": 10,
        "axes.titlesize": 11,
        "axes.labelsize": 10,
        "axes.grid": True,
        "grid.alpha": 0.28,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "figure.autolayout": False,
    }
)

PALETTE = {
    "blue": "#2f6db3",
    "orange": "#d9792b",
    "green": "#3f8f5a",
    "red": "#b23a3a",
    "grey": "#7a7a7a",
}


def style_axes(ax, xlabel: str = "", ylabel: str = "", title: str = "") -> None:
    """Apply the shared axis styling."""
    if xlabel:
        ax.set_xlabel(xlabel)
    if ylabel:
        ax.set_ylabel(ylabel)
    if title:
        ax.set_title(title)


def save_figure(fig, name: str) -> Path:
    """Write a figure to reports/figures and close it."""
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    path = FIGURES_DIR / name
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def save_table(frame: pd.DataFrame, name: str) -> Path:
    """Write a result table to reports/tables."""
    TABLES_DIR.mkdir(parents=True, exist_ok=True)
    path = TABLES_DIR / name
    frame.to_csv(path, index=False)
    return path


def describe(series) -> dict:
    """Basic descriptive statistics of one numeric series (NaNs dropped)."""
    values = pd.Series(series).dropna().astype(float)
    if values.empty:
        return {"n": 0}
    result = {
        "n": int(len(values)),
        "mean": round(float(values.mean()), 3),
        "median": round(float(values.median()), 3),
        "min": round(float(values.min()), 3),
        "max": round(float(values.max()), 3),
    }
    if len(values) > 1:
        result["sd"] = round(float(values.std(ddof=1)), 3)
        result["q1"] = round(float(values.quantile(0.25)), 3)
        result["q3"] = round(float(values.quantile(0.75)), 3)
    return result


def benjamini_hochberg(p_values) -> np.ndarray:
    """FDR-adjusted q-values; empty input returns an empty array."""
    values = np.asarray(p_values, dtype=float)
    if values.size == 0:
        return values
    return multipletests(values, method="fdr_bh")[1]


def spearman_by_group(frame: pd.DataFrame, group_cols, x: str, y: str,
                      min_n: int = 30) -> pd.DataFrame:
    """Spearman correlation between ``x`` and ``y`` for every group.

    Groups with fewer than ``min_n`` complete pairs, or with a constant
    column, are not tested and simply do not appear in the output.  The
    returned table is sorted by absolute rho and carries BH q-values.
    """
    if isinstance(group_cols, str):
        group_cols = [group_cols]

    records: list[dict] = []
    for key, sub in frame.groupby(group_cols, sort=False, observed=True):
        pair = sub[[x, y]].dropna()
        n = len(pair)
        if n < min_n:
            continue
        if pair[x].nunique() < 3 or pair[y].nunique() < 3:
            continue
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            rho, p_value = stats.spearmanr(pair[x].to_numpy(), pair[y].to_numpy())
        if not np.isfinite(rho) or not np.isfinite(p_value):
            continue
        keys = key if isinstance(key, tuple) else (key,)
        record = dict(zip(group_cols, keys))
        record.update(
            n_pairs=int(n),
            spearman_rho=float(rho),
            p_value=float(p_value),
        )
        records.append(record)

    out = pd.DataFrame(records)
    if out.empty:
        return out
    out["q_value_bh"] = benjamini_hochberg(out["p_value"])
    out["abs_rho"] = out["spearman_rho"].abs()
    out = out.sort_values("abs_rho", ascending=False).reset_index(drop=True)
    return out.drop(columns=["abs_rho"])


def ols_slopes(frame: pd.DataFrame, group_cols, x: str, y: str,
               min_n: int = 3) -> pd.DataFrame:
    """Least-squares slope of ``y`` on ``x`` for every group.

    A group needs at least ``min_n`` complete pairs and at least two
    distinct ``x`` values (a single visit cannot define a rate).  The slope
    unit is "units of y per unit of x" - here, UPDRS points per month.
    """
    if isinstance(group_cols, str):
        group_cols = [group_cols]

    records: list[dict] = []
    for key, sub in frame.groupby(group_cols, sort=False, observed=True):
        pair = sub[[x, y]].dropna()
        n = len(pair)
        if n < min_n:
            continue
        xs = pair[x].astype(float).to_numpy()
        ys = pair[y].astype(float).to_numpy()
        if np.unique(xs).size < 2:
            continue
        fit = stats.linregress(xs, ys)
        keys = key if isinstance(key, tuple) else (key,)
        record = dict(zip(group_cols, keys))
        record.update(
            n_visits=int(n),
            months_span=float(xs.max() - xs.min()),
            slope_per_month=float(fit.slope),
            intercept=float(fit.intercept),
            r_squared=float(fit.rvalue ** 2),
            p_value=float(fit.pvalue),
            stderr=float(fit.stderr),
        )
        records.append(record)

    return pd.DataFrame(records)


def rank_biserial(group_a, group_b) -> float:
    """Rank-biserial effect size of a two-sided Mann-Whitney U test.

    +1 means every value of ``group_a`` exceeds every value of ``group_b``;
    0 means the two distributions are indistinguishable.
    """
    a = np.asarray(pd.Series(group_a).dropna(), dtype=float)
    b = np.asarray(pd.Series(group_b).dropna(), dtype=float)
    if a.size == 0 or b.size == 0:
        return float("nan")
    u_stat, _ = stats.mannwhitneyu(a, b, alternative="two-sided")
    # Conventional rank-biserial correlation for group a versus group b:
    # +1 when every a exceeds every b, -1 in the opposite case.
    return float(2.0 * u_stat / (a.size * b.size) - 1.0)


def bootstrap_median_difference(group_a, group_b, n_boot: int = 2000,
                                 seed: int = 42) -> dict:
    """Median difference (a - b) with a percentile bootstrap 95% CI."""
    a = np.asarray(pd.Series(group_a).dropna(), dtype=float)
    b = np.asarray(pd.Series(group_b).dropna(), dtype=float)
    if a.size == 0 or b.size == 0:
        return {"median_difference": float("nan"), "ci_low": float("nan"),
                "ci_high": float("nan")}
    rng = np.random.default_rng(seed)
    diffs = np.empty(n_boot)
    for i in range(n_boot):
        diffs[i] = np.median(rng.choice(a, a.size, replace=True)) - np.median(
            rng.choice(b, b.size, replace=True)
        )
    return {
        "median_difference": float(np.median(a) - np.median(b)),
        "ci_low": float(np.percentile(diffs, 2.5)),
        "ci_high": float(np.percentile(diffs, 97.5)),
    }


def severity_groups(visits: pd.DataFrame, column: str = "updrs_total_1_3",
                    labels=("Low", "Mid", "High")) -> pd.DataFrame:
    """Tertile labels for one visit-level clinical score."""
    unique = (
        visits.drop_duplicates("visit_id")[["visit_id", column]]
        .dropna()
        .copy()
    )
    unique["severity_group"] = pd.qcut(
        unique[column], 3, labels=list(labels), duplicates="drop"
    )
    return unique
