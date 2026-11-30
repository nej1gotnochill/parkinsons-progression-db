"""Run the complete research pipeline.

Usage
-----
    python -m scripts.run_analysis

Requires a loaded database (see ``scripts/load_dataset.py``).  Writes
figures to ``reports/figures/``, result tables to ``reports/tables/`` and a
machine-readable digest to ``reports/tables/analysis_summary.json``.
"""

from __future__ import annotations

import json
import sys
import time

from src.config import TABLES_DIR
from src.research import (
    biomarker_analysis,
    clinical_analysis,
    peptide_analysis,
    progression_analysis,
    protein_analysis,
    sensitivity_analysis,
)


def main() -> int:
    start = time.perf_counter()
    results: dict[str, dict] = {}

    print("[1/6] Longitudinal UPDRS analysis ...")
    clinical = clinical_analysis.run()
    results["clinical"] = clinical["summary"]

    print("[2/6] Progression-rate analysis ...")
    progression = progression_analysis.run()
    results["progression"] = progression["summary"]

    print("[3/6] Protein abundance and association analysis ...")
    protein = protein_analysis.run()
    results["protein"] = protein["summary"]

    print("[4/6] Peptide abundance and association analysis ...")
    peptide = peptide_analysis.run()
    results["peptide"] = peptide["summary"]

    print("[5/6] Candidate biomarker consolidation ...")
    biomarker = biomarker_analysis.run(protein, peptide)
    results["biomarker"] = biomarker["summary"]

    print("[6/6] Repeated-measures and medication sensitivity analyses ...")
    sensitivity = sensitivity_analysis.run(protein, peptide)
    results["sensitivity"] = sensitivity["summary"]

    results["runtime_seconds"] = round(time.perf_counter() - start, 1)
    digest = TABLES_DIR / "analysis_summary.json"
    digest.write_text(json.dumps(results, indent=2, default=str),
                      encoding="utf-8")

    clinical_summary = results["clinical"]
    print()
    print("=" * 72)
    print("ANALYSIS SUMMARY (training cohort only)")
    print("=" * 72)
    print(
        f"Clinical: {clinical_summary['patients_with_scores']} patients, "
        f"{clinical_summary['visits_with_scores']:,} scored visits; "
        f"UPDRS I-III median "
        f"{clinical_summary['updrs_total_1_3']['median']}"
    )
    progression_summary = results["progression"]
    print(
        f"Progression: {progression_summary['slope_per_month']['n']} patients "
        f"with >= 3 visits; median "
        f"{progression_summary['slope_per_month']['median']} pts/month"
    )
    print(
        f"Proteins: {results['protein']['distinct_proteins']} measured, "
        f"{results['protein']['proteins_tested']} tested, "
        f"{results['protein']['significant_proteins_q05']} at q < 0.05"
    )
    print(
        f"Peptides: {results['peptide']['distinct_peptides']:,} measured, "
        f"{results['peptide']['peptides_tested']:,} tested, "
        f"{results['peptide']['significant_peptides_q05']:,} at q < 0.05"
    )
    print(
        f"Candidates: {results['biomarker']['total_candidates']} features "
        f"(protein {results['biomarker']['proteins_significant']}, "
        f"peptide {results['biomarker']['peptides_significant']})"
    )
    print(f"Runtime: {results['runtime_seconds']} s")
    print(f"Digest written to {digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
