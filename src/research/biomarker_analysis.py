"""Candidate biomarker identification.

This module does not discover anything new: it consolidates the protein and
peptide association tables produced by the previous modules, applies one
FDR threshold, and then quantifies the difference between the low and high
severity tertiles for the strongest candidate proteins.

A "candidate" here means a feature that is statistically associated with
the UPDRS I-III total at q < 0.05.  It is not a validated clinical
biomarker: the analysis is cross-sectional, observational and unadjusted
for age, sex, medication or comorbidity.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from scipy import stats

from pathlib import Path

from src.config import TABLES_DIR
from src.research import (
    PALETTE,
    benjamini_hochberg,
    bootstrap_median_difference,
    rank_biserial,
    save_figure,
    save_table,
    style_axes,
)

ALPHA = 0.05


def _load_table(name: str) -> pd.DataFrame:
    path: Path = TABLES_DIR / name
    if not path.exists():
        raise FileNotFoundError(
            f"{name} missing - run scripts/run_analysis.py first"
        )
    return pd.read_csv(path)


def run(protein_result: dict | None = None,
        peptide_result: dict | None = None) -> dict:
    if protein_result is not None:
        protein_assoc = protein_result["associations"]
        protein_pairs = protein_result["pairs"]
        severity_visits = protein_result["severity_visits"]
    else:
        protein_assoc = _load_table("protein_updrs_associations.csv")
        protein_pairs = None
        severity_visits = None

    if peptide_result is not None:
        peptide_assoc = peptide_result["associations"]
    else:
        peptide_assoc = _load_table("peptide_updrs_associations.csv")

    protein_sig = protein_assoc[protein_assoc["q_value_bh"] < ALPHA].copy()
    protein_sig["layer"] = "protein"
    protein_sig["feature"] = protein_sig["uniprot_id"]
    protein_sig["peptide_sequence"] = None

    peptide_sig = peptide_assoc[peptide_assoc["q_value_bh"] < ALPHA].copy()
    peptide_sig["layer"] = "peptide"
    peptide_sig["feature"] = (
        peptide_sig["uniprot_id"] + " | " + peptide_sig["peptide_sequence"]
    )
    peptide_sig["peptide_sequence"] = peptide_sig["peptide_sequence"]

    columns = ["layer", "feature", "uniprot_id", "peptide_sequence", "n_pairs",
               "spearman_rho", "p_value", "q_value_bh"]
    candidates = pd.concat(
        [protein_sig[columns], peptide_sig[columns]], ignore_index=True
    )
    if not candidates.empty:
        candidates["direction"] = np.where(
            candidates["spearman_rho"] > 0, "higher with worse severity",
            "lower with worse severity",
        )
        candidates = candidates.reindex(
            candidates["spearman_rho"].abs().sort_values(ascending=False).index
        ).reset_index(drop=True)
    save_table(candidates, "candidate_biomarkers.csv")

    effect_rows: list[dict] = []
    if protein_pairs is not None and severity_visits is not None and not candidates.empty:
        merged = protein_pairs.merge(
            severity_visits[["visit_id", "severity_group"]],
            on="visit_id", how="inner",
        )
        top_proteins = (
            protein_sig.reindex(
                protein_sig["spearman_rho"].abs()
                .sort_values(ascending=False).index
            )["uniprot_id"].head(10).tolist()
        )
        for uniprot in top_proteins:
            sub = merged[merged["uniprot_id"] == uniprot]
            high = sub.loc[sub["severity_group"] == "High", "npx"].dropna()
            low = sub.loc[sub["severity_group"] == "Low", "npx"].dropna()
            if len(high) < 10 or len(low) < 10:
                continue
            u_stat, u_p = stats.mannwhitneyu(high, low, alternative="two-sided")
            interval = bootstrap_median_difference(high, low)
            effect_rows.append(
                {
                    "uniprot_id": uniprot,
                    "n_high": int(len(high)),
                    "n_low": int(len(low)),
                    "median_npx_high": round(float(high.median()), 4),
                    "median_npx_low": round(float(low.median()), 4),
                    "median_difference": round(
                        interval["median_difference"], 4
                    ),
                    "diff_ci95_low": round(interval["ci_low"], 4),
                    "diff_ci95_high": round(interval["ci_high"], 4),
                    "mann_whitney_u": float(u_stat),
                    "p_value": float(u_p),
                    "rank_biserial": round(rank_biserial(high, low), 4),
                }
            )
        effects = pd.DataFrame(effect_rows)
        if not effects.empty:
            effects["q_value_bh"] = benjamini_hochberg(effects["p_value"])
            effects["p_value"] = effects["p_value"].map(
                lambda v: float(f"{v:.6g}")
            )
            effects["q_value_bh"] = effects["q_value_bh"].map(
                lambda v: float(f"{v:.4g}")
            )
            effects = effects.sort_values(
                "rank_biserial", key=lambda s: s.abs(), ascending=False
            )
        save_table(effects, "biomarker_severity_effects.csv")
    else:
        effects = _load_table("biomarker_severity_effects.csv")

    summary = {
        "fdr_threshold": ALPHA,
        "proteins_tested": int(len(protein_assoc)),
        "proteins_significant": int(len(protein_sig)),
        "proteins_expected_false_positives": round(ALPHA * len(protein_assoc), 1),
        "peptides_tested": int(len(peptide_assoc)),
        "peptides_significant": int(len(peptide_sig)),
        "peptides_expected_false_positives": round(
            ALPHA * len(peptide_assoc), 1
        ),
        "total_candidates": int(len(candidates)),
        "candidates_positive_direction": int(
            (candidates["direction"] == "higher with worse severity").sum()
        ) if not candidates.empty else 0,
        "candidates_negative_direction": int(
            (candidates["direction"] == "lower with worse severity").sum()
        ) if not candidates.empty else 0,
        "top_candidates": [
            {
                "layer": row.layer,
                "feature": row.feature,
                "spearman_rho": round(float(row.spearman_rho), 4),
                "q_value_bh": float(f"{row.q_value_bh:.3g}"),
                "n_pairs": int(row.n_pairs),
            }
            for row in candidates.head(10).itertuples()
        ],
        "severity_effect_rows": int(len(effects)),
        "severity_effect_significant_q05": int(
            (effects["q_value_bh"] < ALPHA).sum()
        ) if not effects.empty else 0,
    }

    _plot_candidates(candidates)
    if protein_pairs is not None and severity_visits is not None and not effects.empty:
        _plot_effects(protein_pairs, severity_visits, effects, protein_sig)

    return {"summary": summary, "candidates": candidates, "effects": effects}


def _plot_candidates(candidates: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(9, 5))
    if candidates.empty:
        style_axes(ax, "", "", "No candidate biomarker passed q < 0.05")
        fig.tight_layout()
        save_figure(fig, "candidate_biomarkers.png")
        return
    top = candidates.head(15).iloc[::-1]
    colors = [
        PALETTE["blue"] if layer == "protein" else PALETTE["orange"]
        for layer in top["layer"]
    ]
    ax.barh(top["feature"].str.slice(0, 38), top["spearman_rho"], color=colors,
            alpha=0.88)
    ax.axvline(0, color="black", linewidth=0.9)
    style_axes(
        ax,
        "Spearman rho with UPDRS I-III",
        "",
        f"Top {len(top)} candidate biomarkers (all q < {ALPHA})",
    )
    handles = [
        plt.Line2D([0], [0], color=PALETTE["blue"], lw=6, label="protein"),
        plt.Line2D([0], [0], color=PALETTE["orange"], lw=6, label="peptide"),
    ]
    ax.legend(handles=handles, frameon=False, loc="lower right", fontsize=8)
    fig.tight_layout()
    save_figure(fig, "candidate_biomarkers.png")


def _plot_effects(pairs: pd.DataFrame, severity_visits: pd.DataFrame,
                  effects: pd.DataFrame, protein_sig: pd.DataFrame) -> None:
    order = (
        protein_sig.reindex(
            protein_sig["spearman_rho"].abs().sort_values(ascending=False).index
        )["uniprot_id"].head(4).tolist()
    )
    merged = pairs.merge(severity_visits[["visit_id", "severity_group"]],
                         on="visit_id", how="inner")

    fig, ax = plt.subplots(figsize=(9, 4.6))
    data, labels = [], []
    for uniprot in order:
        sub = merged[merged["uniprot_id"] == uniprot]
        high = sub.loc[sub["severity_group"] == "High", "npx"].dropna()
        low = sub.loc[sub["severity_group"] == "Low", "npx"].dropna()
        if len(high) and len(low):
            data.extend([low.to_numpy(), high.to_numpy()])
            labels.extend([f"{uniprot}\nlow", f"{uniprot}\nhigh"])
    if data:
        box = ax.boxplot(data, labels=labels, patch_artist=True,
                         showfliers=False, medianprops={"color": "black"})
        for index, patch in enumerate(box["boxes"]):
            patch.set_facecolor(
                PALETTE["grey"] if index % 2 == 0 else PALETTE["red"]
            )
            patch.set_alpha(0.75)
    style_axes(
        ax,
        "Severity tertile",
        "NPX",
        "Candidate proteins: low vs high UPDRS I-III tertile",
    )
    fig.tight_layout()
    save_figure(fig, "biomarker_severity_effects.png")
