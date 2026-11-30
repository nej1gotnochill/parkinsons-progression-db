# Parkinson's Disease Progression Analysis and Prediction
## Research Report — Database and Research Components

*All numbers below were produced by the scripts in this repository against
the loaded PostgreSQL database. The machine-readable digest of the last run
is `reports/tables/analysis_summary.json`; every table cited here exists in
`reports/tables/` and every figure in `reports/figures/`.*

---

## 1. Abstract

We built a normalised PostgreSQL database (15 tables, 6 views) for the
AMP-PD Parkinson's Disease Progression Prediction dataset and used it to study
longitudinal MDS-UPDRS progression and its association with 227 plasma
proteins and 968 peptides. The training cohort contains 248 patients,
2,615 clinical visits, 232,741 protein measurements and 981,834 peptide
measurements; the supplemental cohort adds 771 patients with clinical data
only. After validation, 1,229,041 rows were loaded, none were rejected and one
visit with no UPDRS score was skipped.

The UPDRS I–III total has a median of 32 points (IQR 13–48) across 2,588
scored training visits, and 74.6 % of patients show a positive
least-squares progression rate, with a median of 0.077 points per month
(0.93 points per year). Using same-visit pairs and Benjamini–Hochberg FDR
control, 127 of 227 proteins and 429 of 968 peptides are associated with the
UPDRS I–III total at q < 0.05. The strongest associations are inverse
(higher UPDRS ↔ lower abundance), with |rho| ≈ 0.20–0.23. These are
statistical associations in an observational, unadjusted sample; they are not
validated biomarkers and no causal claim is made.

## 2. Introduction

Parkinson's disease (PD) is a progressive neurodegenerative disorder whose
motor and non-motor burden is measured with the MDS-UPDRS. Predicting how
fast an individual will progress, and finding molecular correlates of that
progression, are active research questions. The Kaggle AMP-PD competition
provides longitudinal clinical scores together with Olink plasma protein
(NPX) and mass-spectrometry peptide abundances for a subset of participants.

This project delivers the database and research components of the assignment.
It does not build a Streamlit application and does not train a prediction
model, but the schema and code are structured so both can be added later.

## 3. Research objectives

1. Describe the longitudinal distribution of UPDRS scores and quantify
   missingness without imputing.
2. Estimate patient-level progression rates in UPDRS points per elapsed
   month.
3. Characterise protein and peptide abundance variability.
4. Test protein–UPDRS and peptide–UPDRS associations with appropriate
   non-parametric methods and multiple-testing correction.
5. Consolidate the statistically significant features into a candidate list
   with effect sizes, sample sizes and confidence intervals.
6. Report every result with the sample size it was computed from, and
   separate association from causation.

## 4. Dataset description

| File | Rows | Columns | Role |
|---|---:|---:|---|
| `train_clinical_data.csv` | 2,615 | 8 | Training clinical scores (248 patients) |
| `supplemental_clinical_data.csv` | 2,223 | 8 | Additional clinical scores (771 patients, no overlap) |
| `train_proteins.csv` | 232,741 | 5 | NPX per visit × protein (227 proteins) |
| `train_peptides.csv` | 981,834 | 6 | Abundance per visit × peptide (968 peptides) |
| `test.csv` | 16 | 6 | Declares the targets to predict (no values) |
| `test_proteins.csv` | 453 | 6 | Test protein measurements |
| `test_peptides.csv` | 2,057 | 7 | Test peptide measurements |

Key facts established by profiling (`docs/data_profiling.md`):

* `visit_id` is exactly `"<patient_id>_<visit_month>"` in all 1,217,190
  **training** clinical/protein/peptide rows (all seven files total
  1,221,939 rows); 0 mismatches.
* The two clinical files share no patient and no visit identifiers.
* 1,113 visits have protein and peptide measurements; 1,068 of them also have
  a clinical record. The other 45 are real measurement visits without a
  UPDRS assessment.
* Test patients do not overlap training patients.
* Training missingness: `updrs_4` 39.7 %, medication state 50.8 %,
  `updrs_1`/`updrs_2`/`updrs_3` below 1 %.

## 5. Data preprocessing

1. **Column and type validation.** Identifiers are checked against the
   `^[0-9]+_[0-9]+$` pattern, the patient and month are re-derived from
   `visit_id` and compared with the recorded columns, and UniProt accessions
   must be six upper-case alphanumerics.
2. **Range validation.** UPDRS parts must lie in their published ranges
   (I 0–52, II 0–52, III 0–132, IV 0–24) and be integral; NPX and peptide
   abundance must be strictly positive.
3. **Duplicate detection.** Duplicate `visit_id`, `(patient_id, visit_month)`,
   `(visit_id, UniProt)` and `(visit_id, UniProt, Peptide)` keys are rejected
   with a reason. None occurred in this dataset.
4. **Missing values.** Every missing score is stored as SQL `NULL`. No zero
   filling, no imputation and no interpolation. A total is `NULL` whenever a
   component is missing.
5. **One all-NULL clinical row.** Supplemental visit `36229_0` has no UPDRS
   part at all. Its patient and visit are kept; no `clinical_measurement`
   row is written. It is recorded as `rows_skipped = 1`, not as a rejection.
6. **Biomarker-only visits.** The 45 visits that exist only in the biomarker
   files are loaded as `visit` rows without a clinical record, preserving
   referential integrity for their measurements.
7. **Leakage guard.** The `test_*` tables have no foreign key to any training
   table, and every research module filters `cohort = 'train_clinical'`.
8. **Audit.** `load_run`, `load_audit` and `rejected_row` are append-only
   across normal loads and record the run and every refused row (none on this
   data). A failed refresh keeps its `failed` run row while the previous data
   snapshot survives the transaction rollback.

**Load result:** 1,019 patients, 4,883 visits, 4,837 clinical measurement
rows, 227 proteins, 968 peptides, 232,741 protein measurements, 981,834
peptide measurements, 2 test patients / 4 test visits / 453 test protein /
2,057 test peptide / 16 test targets. Total 1,229,041 rows, 0 rejected,
1 skipped.

## 6. Methodology

* **Outcome.** `updrs_total_1_3 = updrs_1 + updrs_2 + updrs_3` at the same
  visit. Part IV is excluded because it is missing in ~41 % of visits.
* **Correlation.** Spearman's rho, because NPX and peptide abundance are
  heavily right-skewed. Features with fewer than 100 complete same-visit
  pairs are not tested.
* **Multiple testing.** Benjamini–Hochberg FDR applied within each layer
  (proteins and peptides separately); q-values are reported next to p-values.
* **Effect sizes.** Rank-biserial correlation for two-group comparisons;
  epsilon-squared for Kruskal–Wallis; percentile bootstrap 95 % CI (2,000
  resamples, seed 42) for median differences.
* **Progression.** Per-patient OLS slope of the UPDRS I–III total on
  `visit_month`, requiring ≥ 3 scored visits and ≥ 2 distinct months. Units:
  UPDRS points per month (and per year).
* **Severity groups.** Visit-level tertiles (Low / Mid / High) of the I–III
  total.
* **Software.** Python 3.12.10, PostgreSQL 16, pandas 2.2.2, SciPy 1.17.1,
  statsmodels 0.14.6, matplotlib 3.9.0. All analyses use the training cohort
  only.

## 7. Longitudinal UPDRS analysis

### 7.1 Distribution

| Statistic | UPDRS I–III total | UPDRS III (motor) |
|---|---:|---:|
| Scored visits | 2,588 | 2,588 |
| Mean | 33.27 | 19.43 |
| Median | 32.00 | 19.00 |
| SD | 23.54 | 15.00 |
| Q1 / Q3 | 13.00 / 48.00 | 6.00 / 29.00 |
| Min / Max | 0 / 156 | 0 / 86 |

![UPDRS distribution](figures/updrs_distribution.png)

### 7.2 Missingness

| Component | Missing visits (of 2,660) | % |
|---|---:|---:|
| `updrs_1` | 46 | 1.73 |
| `updrs_2` | 47 | 1.77 |
| `updrs_3` | 70 | 2.63 |
| `updrs_4` | 1,083 | 40.71 |
| All four | 45 | 1.69 |

![UPDRS missingness](figures/updrs_missingness.png)

Only 2,588 of 2,660 visits have a computable I–III total (97.3 %). The 72
remaining visits are either the 45 biomarker-only visits or visits where one
of parts I–III is missing.

### 7.3 Scores over elapsed time

| Visit month | Visits | Mean I–III | 95 % CI |
|---:|---:|---:|---|
| 0 | 248 | 23.77 | 21.41 – 26.12 |
| 6 | 191 | 34.40 | 31.41 – 37.40 |
| 12 | 241 | 27.73 | 24.96 – 30.50 |
| 24 | 239 | 28.83 | 25.88 – 31.78 |
| 36 | 224 | 31.95 | 28.68 – 35.22 |
| 48 | 193 | 34.14 | 30.37 – 37.90 |
| 60 | 166 | 33.57 | 29.33 – 37.81 |
| 84 | 95 | 38.55 | 32.61 – 44.48 |

The full table (`reports/tables/updrs_by_visit_month.csv`) lists all 17
recorded months from 0 to 108. The cross-sectional mean is stable in the low
30s from month 6 onwards; month 0 is lower (23.77), which is consistent with
cohort entry at an earlier disease stage. Means after month 60 rest on 12–95
visits and have wide intervals.

![UPDRS over time](figures/updrs_over_time.png)

## 8. Protein abundance analysis

### 8.1 Data

221,135 protein measurements can be paired with a same-visit UPDRS I–III
total, covering 1,058 visits and all 248 training patients.

| NPX statistic | Value |
|---|---:|
| Mean | 2,712,238.95 |
| Median | 113,512.00 |
| Q1 / Q3 | 29,412.20 / 564,010.00 |
| Min / Max | 84.61 / 613,851,000 |

The distribution is extremely right-skewed, which is why log10 plots and rank
statistics are used throughout.

### 8.2 Variability

Median within-protein coefficient of variation across visits is **35.92 %**.
The most variable proteins are P16152 (CV 118.91 %), P00738 (78.69 %), P01861
(75.32 %), P01877 (75.18 %) and P98160 (68.77 %). High variability is not by
itself evidence of disease relevance; it also reflects technical and
biological variation.

![NPX distribution](figures/protein_npx_distribution.png)

### 8.3 Protein–UPDRS associations

All 227 proteins had at least 100 complete pairs and were tested. **127
proteins are significant at q < 0.05, and 100 at q < 0.01.** The expected
number of false positives at q < 0.05 is 0.05 × 227 = 11.4.

Strongest associations:

| UniProt | n pairs | Spearman rho | p | BH q |
|---|---:|---:|---:|---:|
| O15240 | 1,058 | −0.234 | 1.30 × 10⁻¹⁴ | 2.94 × 10⁻¹² |
| P13521 | 1,051 | −0.229 | 5.71 × 10⁻¹⁴ | 5.04 × 10⁻¹² |
| O00533 | 1,057 | −0.228 | 6.66 × 10⁻¹⁴ | 5.04 × 10⁻¹² |
| Q06481 | 1,036 | −0.220 | 7.64 × 10⁻¹³ | 3.47 × 10⁻¹¹ |
| P10645 | 1,057 | −0.219 | 6.60 × 10⁻¹³ | 3.47 × 10⁻¹¹ |
| P05060 | 1,057 | −0.216 | 1.42 × 10⁻¹² | 5.38 × 10⁻¹¹ |

The strongest *positive* associations are much weaker: P00738 (rho 0.127,
q 1.36 × 10⁻⁴), P01594 (0.120, q 3.52 × 10⁻³) and P01876 (0.117,
q 4.73 × 10⁻⁴). In other words, the dominant signal is that higher UPDRS
severity goes with *lower* abundance of a group of proteins, not higher.

![Protein association volcano](figures/protein_association_volcano.png)

![Top protein associations](figures/protein_updrs_associations.png)

### 8.4 Severity tertiles

For the 20 strongest proteins, Kruskal–Wallis tests across Low / Mid / High
tertiles are all significant. Example effect sizes (epsilon-squared):
O15240 0.0604, O00533 0.0518, P13521 0.0505, P10645 0.0495, Q06481 0.0462.
These are small-to-moderate effects, consistent with |rho| ≈ 0.2.

For O15240 the median NPX is 136,841.5 in the low tertile and 91,385.5 in the
high tertile (n = 356 vs 330).

## 9. Peptide abundance analysis

### 9.1 Data

932,624 peptide measurements pair with a same-visit UPDRS I–III total
(1,058 visits, 968 distinct peptides). Abundance median 74,332.95
(IQR 28,171.28–221,414.25), mean 643,100.50, min 11.00, max 178,752,000.

Median within-peptide CV across visits is **34.53 %**, similar to the protein
layer.

![Peptide abundance distribution](figures/peptide_abundance_distribution.png)

### 9.2 Peptide–UPDRS associations

All 968 peptides met the 100-pair threshold. **429 are significant at
q < 0.05 and 312 at q < 0.01**, against an expected 48.4 false positives at
q < 0.05. Strongest associations:

| Peptide | n pairs | rho | q |
|---|---:|---:|---:|
| P13521 \| ALEYIENLR | 1,051 | −0.229 | 5.52 × 10⁻¹¹ |
| O15240 \| AYQGVAAPFPK | 1,058 | −0.223 | 9.90 × 10⁻¹¹ |
| P05060 \| GYPGVQAPEDLEWER | 880 | −0.217 | 9.89 × 10⁻⁹ |
| Q14515 \| DQGNQEQDPNISNGEEEEEKEPGEVGTHNDNQER | 888 | −0.213 | 1.43 × 10⁻⁸ |
| O00533 \| IEIPSSVQQVPTIIK | 994 | −0.211 | 4.24 × 10⁻⁹ |

Peptides of the same proteins that dominate the protein layer appear at the
top, which is expected: a peptide and its parent protein measure overlapping
biology and are not independent evidence.

![Peptide association volcano](figures/peptide_association_volcano.png)

## 10. Biomarker identification

A feature is called a **candidate** if its BH q < 0.05. This yields **556
candidates**: 127 proteins and 429 peptides. Of these, 495 are inverse
(higher UPDRS ↔ lower abundance) and 61 are positive.

Top candidates by |rho|:

| Layer | Feature | n pairs | rho | q |
|---|---|---|---:|---:|---:|
| protein | O15240 | 1,058 | −0.234 | 2.94 × 10⁻¹² |
| peptide | P13521 \| ALEYIENLR | 1,051 | −0.229 | 5.52 × 10⁻¹¹ |
| protein | P13521 | 1,051 | −0.229 | 5.04 × 10⁻¹² |
| protein | O00533 | 1,057 | −0.228 | 5.04 × 10⁻¹² |
| peptide | O15240 \| AYQGVAAPFPK | 1,058 | −0.223 | 9.90 × 10⁻¹¹ |
| protein | Q06481 | 1,036 | −0.220 | 3.47 × 10⁻¹¹ |
| protein | P10645 | 1,057 | −0.219 | 3.47 × 10⁻¹¹ |

### 10.1 High vs low severity tertile

The ten strongest candidate proteins were compared between the high and low
tertiles with Mann–Whitney U, a rank-biserial effect size and a bootstrap
95 % CI of the median difference. All ten are significant at q < 0.05.

| UniProt | n high | n low | Median high | Median low | Median difference (95 % CI) | Rank-biserial | q |
|---|---:|---:|---:|---:|---|---:|---:|
| O15240 | 330 | 356 | 91,385.5 | 136,841.5 | −45,456.1 (−54,060.6 to −29,612.6) | −0.349 | 2.79 × 10⁻¹⁴ |
| O00533 | 330 | 356 | 420,438.5 | 564,699.0 | −144,260.5 (−180,668.4 to −93,504.6) | −0.327 | 6.96 × 10⁻¹³ |
| P13521 | 326 | 355 | 41,561.5 | 54,081.5 | −12,520.0 (−16,769.8 to −8,977.6) | −0.322 | 1.32 × 10⁻¹² |
| P10645 | 330 | 356 | 306,086.5 | 435,580.5 | −129,494.0 (−167,749.8 to −93,626.0) | −0.315 | 2.37 × 10⁻¹² |
| P17174 | 304 | 349 | 19,141.0 | 25,471.2 | −6,330.3 (−8,151.3 to −3,903.7) | −0.312 | 1.12 × 10⁻¹¹ |
| Q06481 | 323 | 350 | 19,477.1 | 25,778.4 | −6,301.3 (−9,393.4 to −4,151.8) | −0.304 | 1.57 × 10⁻¹¹ |
| P14618 | 325 | 355 | 52,331.2 | 64,758.2 | −12,427.0 (−15,993.0 to −7,897.0) | −0.293 | 5.91 × 10⁻¹¹ |
| Q92823 | 330 | 356 | 131,187.5 | 162,917.5 | −31,730.0 (−42,526.9 to −20,654.7) | −0.284 | 1.62 × 10⁻¹⁰ |
| P05060 | 330 | 356 | 208,636.0 | 259,576.0 | −50,940.0 (−69,055.9 to −33,439.7) | −0.280 | 2.73 × 10⁻¹⁰ |
| P04180 | 330 | 356 | 59,409.6 | 70,381.5 | −10,972.0 (−14,249.0 to −7,169.3) | −0.278 | 3.07 × 10⁻¹⁰ |

A rank-biserial of −0.35 corresponds to a probability of superiority of
(1 + |r|)/2 = 0.675: a randomly chosen high-severity visit has a lower NPX
than a randomly chosen low-severity visit about 67.5 % of the time.

![Candidate biomarkers](figures/candidate_biomarkers.png)

![Severity effects](figures/biomarker_severity_effects.png)

**Interpretation guard.** These are unadjusted, cross-sectional associations
in a single observational cohort. A protein that is lower in more severely
affected patients may be a consequence of disease burden, of medication, of
age or of reverse causation. Nothing here establishes that measuring it
predicts future progression.

### 10.2 Medication and repeated-measures sensitivity

Medication state is not missing at random. Among scored training visits,
mean UPDRS I–III is **43.69 for `On`** (767 visits, 149 patients), **49.67 for
`Off`** (513, 120) and **20.73 when missing** (1,308, 215). The missing-state
visits are therefore a systematically milder population.

Restricting the biomarker screen to the 450 visits with a recorded state and
a complete same-visit score (147 patients) retains **71/227 proteins** and
**285/968 peptides** at q < 0.05. Patient-level aggregation across 248
patients retains **60/227 proteins** and **157/968 peptides**. For the 10
strongest proteins, a 500-replicate patient-clustered bootstrap gives 95 %
intervals that exclude zero for all 10; for O15240 the interval is
**−0.3412 to −0.1318** around rho −0.2339. These are consistency checks under
different dependence assumptions, not replication in an independent cohort
and not causal evidence.

## 11. Progression-rate analysis

### 11.1 Cohort-level rates

All 248 training patients have at least three scored visits, so all receive a
slope. The median interval between consecutive scored visits is **6 months**
(2,340 intervals).

| Statistic | Points per month | Points per year |
|---|---:|---:|
| Patients | 248 | 248 |
| Mean | 0.161 | 1.937 |
| Median | 0.077 | 0.929 |
| SD | 0.292 | 3.499 |
| Q1 | −0.002 | −0.018 |
| Q3 | 0.293 | 3.514 |
| Min / Max | −0.917 / 1.267 | −11.0 / 15.2 |

63 patients (25.4 %) have a negative slope, and 74.6 % a positive one. A
negative slope is not an error: UPDRS scores fluctuate with medication state
and symptomatic treatment, and measurement noise on three visits can produce
a downward fit.

The monthly cross-sectional means are **not** a longitudinal trajectory: 23.77
at month 0, 34.40 at month 6, 27.73 at month 12, 33.15 at month 18, 28.83 at
month 24. Visit composition changes at every month. For the same patients
measured at both month 0 and month 6, the mean paired change is **+5.56
points** and the median **+4** (n = 191); at months 0 and 12 the median is +2
(n = 241). These paired changes are much larger than the whole-follow-up
median slope of 0.077/month implies. The slope is a summary of a linear fit
over the entire follow-up, not a six-month progression rate.

![Progression rate distribution](figures/progression_rate_distribution.png)

### 11.2 Faster vs slower progressors

Splitting at the median slope gives 123 "faster" and 125 "slower" patients.
Baseline UPDRS I–III is higher in the faster group: median **27 vs 10**
(Mann–Whitney p = 2.12 × 10⁻⁷, rank-biserial 0.381). Patients who enter the
study with a higher score tend to accumulate points faster in absolute terms,
which is worth noting because an absolute-point rate is bounded below by 0,
so patients near the ceiling cannot show the same rate. This comparison is
descriptive and confounded by baseline severity, visit spacing and follow-up
length.

### 11.3 Individual trajectories

![Progression examples](figures/progression_examples.png)

The four patients with the most visits illustrate the heterogeneity the
median hides: individual fitted rates in the figure range from near zero to
more than one point per month over follow-up periods of several years.

## 12. Results and visualisations

| Figure | File |
|---|---|
| UPDRS distribution | `figures/updrs_distribution.png` |
| UPDRS missingness | `figures/updrs_missingness.png` |
| UPDRS over time | `figures/updrs_over_time.png` |
| Progression-rate distribution | `figures/progression_rate_distribution.png` |
| Individual progression examples | `figures/progression_examples.png` |
| Protein NPX distribution and variability | `figures/protein_npx_distribution.png` |
| Protein-UPDRS volcano | `figures/protein_association_volcano.png` |
| Six strongest protein associations | `figures/protein_updrs_associations.png` |
| Peptide abundance distribution | `figures/peptide_abundance_distribution.png` |
| Peptide-UPDRS volcano | `figures/peptide_association_volcano.png` |
| Candidate biomarker effects | `figures/candidate_biomarkers.png` |
| Candidate proteins: low vs high tertile | `figures/biomarker_severity_effects.png` |

| Result table | Content |
|---|---|
| `tables/clinical_summary.csv` | 12 headline clinical metrics as key/value |
| `tables/updrs_missingness.csv` | Missing components per visit |
| `tables/medication_missingness.csv` | UPDRS by On / Off / Missing medication state |
| `tables/paired_month_changes.csv` | Within-patient changes for months 0→6, 0→12, 0→24 |
| `tables/updrs_by_visit_month.csv` | Mean/median/CI per visit month |
| `tables/patient_updrs_slopes.csv` | 248 patient slopes, R², p, stderr |
| `tables/progression_rates.csv` | Slopes with baseline score and rate group |
| `tables/progression_summary.csv` | Progression metrics as key/value |
| `tables/protein_variability.csv` | Per-protein n, mean, SD, CV |
| `tables/protein_updrs_associations.csv` | 227 rho/p/q rows |
| `tables/protein_severity_groups.csv` | Kruskal–Wallis per top-20 protein |
| `tables/peptide_variability.csv` | Per-peptide n, mean, SD, CV |
| `tables/peptide_updrs_associations.csv` | 968 rho/p/q rows |
| `tables/candidate_biomarkers.csv` | 556 candidates with direction |
| `tables/biomarker_severity_effects.csv` | High vs low tertile effects |
| `tables/protein_medication_sensitivity.csv` | Protein screen restricted to known medication state |
| `tables/peptide_medication_sensitivity.csv` | Peptide screen restricted to known medication state |
| `tables/protein_patient_level.csv` | Patient-level protein associations |
| `tables/peptide_patient_level.csv` | Patient-level peptide associations |
| `tables/protein_cluster_bootstrap.csv` | Patient-clustered bootstrap for top 10 proteins |
| `tables/biomarker_sensitivity_comparison.csv` | Original vs medication-known effect estimates |
| `tables/analysis_summary.json` | Digest of every headline number |

(21 analysis CSV tables plus the JSON digest; the six profiling outputs in
the same folder are produced by `scripts/profile_dataset.py`.)

## 13. Discussion

**Progression is real but heterogeneous.** The median patient gains about
0.08 UPDRS I–III points per month, i.e. roughly one point per year; the
interquartile range (−0.002 to 0.293 per month) spans "no measurable change"
to "three and a half points per year". Reporting a single cohort mean would
hide this.

**Associations are modest and mostly inverse.** The strongest protein
correlations are around |rho| = 0.23, explaining roughly 5 % of the rank
variance. There are 1,000+ visit-level pairs per feature, but only 248
patients, so the effective sample size is much closer to 248 and the naive
p-values are anti-conservative. The patient-level and clustered-bootstrap
sensitivity analyses preserve the sign and approximate magnitude of the top
associations, which is reassuring but not independent replication. The
consistency of the inverse direction across many proteins (495 of 556
candidates) suggests a shared component — possibly overall health, age, or a
systematic relationship between the Olink panel and disease severity —
rather than 556 independent biological signals.

**Protein and peptide layers agree.** Top peptides belong to the same
proteins that dominate the protein layer (O15240, P13521, O00533, P05060),
which is a consistency check rather than independent replication: the two
layers are not statistically independent measurements.

**Missingness matters, and it is not random.** Part IV is unusable as a
component of the total in 40.71 % of training visits. Medication state is
missing for 1,308 of 2,588 scored visits, and those visits have mean UPDRS
I–III 20.73 versus 43.69 (On) and 49.67 (Off). Missingness is therefore
associated with a much milder observed score. Any model that used part IV or
medication as a feature would either drop half the cohort or require
imputation that this project deliberately avoids; the medication-restricted
sensitivity analysis is smaller (450 visits, 147 patients) and still
observational.

**What this supports.** The database supports longitudinal description,
patient-level rate estimation, cross-sectional biomarker screening with
proper multiple-testing control, and a clean separation of test data for a
future model. It does not support causal or clinical claims.

## 14. Limitations

A complete list is in `docs/limitations.md`. The most important points:

1. Observational, unadjusted, cross-sectional association analysis; no
   demographic or medication covariates.
2. Visit-level pairs are the primary analysis and treat repeated visits as
   independent, so p-values are anti-conservative. Patient-level aggregation
   and a patient-clustered bootstrap are reported as sensitivity analyses,
   not replacements.
3. Linear slopes are an approximation; three-visit patients have imprecise
   rates, and paired 0→6-month change (median +4) differs sharply from the
   whole-follow-up slope. The monthly mean is not a longitudinal trajectory.
4. Tertiles are visit-level, so frequently measured patients weigh more.
5. Proteins and peptides overlap biologically; 556 candidates are not 556
   independent discoveries.
6. Medication-state missingness is strongly associated with severity, and
   the medication-known subset is much smaller (450 visits, 147 patients).
7. The faster-vs-slower baseline comparison is mathematically coupled to the
   slope and is not causal.
8. The test split was not used and no prediction was made.
9. No feature is a validated biomarker.

## 15. Conclusion

A normalised PostgreSQL database was built for the AMP-PD progression dataset
and loaded with 1,229,041 validated rows in a single transactional refresh.
The research component shows that UPDRS I–III progression is positive for
about three quarters of patients (median 0.077 points/month over the whole
follow-up), that 127 proteins and 429 peptides are associated with severity
at q < 0.05 in the primary visit-level screen, and that the dominant
direction is inverse with small effect sizes. Sensitivity analyses retain
71/227 proteins and 285/968 peptides in the medication-known subset, 60/227
and 157/968 at patient level, and all 10 strongest protein-cluster bootstrap
intervals exclude zero. These are consistency checks, not validated
biomarkers. The pipeline is reproducible end to end: profiling, schema
creation, loading, 25 SQL queries, statistical analysis, figures, tests and
documentation are all scripted and were executed against the real data.

## 16. References and dataset attribution

1. Kaggle. *Parkinson's Disease Progression Prediction* (AMP-PD). Competition
   dataset. <https://www.kaggle.com/competitions/amp-pd-parkinsons-disease-progression-prediction>
2. Accelerating Medicines Partnership – Parkinson's Disease (AMP-PD).
   <https://amp-pd.org/>
3. Goetz CG, Tilley BC, Shaftman SR, et al. Movement Disorder Society
   Task Force on Rating Scales for Parkinson's Disease. *Movement Disorder
   Society-sponsored revision of the Unified Parkinson's Disease Rating
   Scale (MDS-UPDRS): scale presentation and clinimetric testing results.*
   Mov Disord. 2008;23(15):2129–2170.
4. Benjamini Y, Hochberg Y. *Controlling the false discovery rate: a
   practical and powerful approach to multiple testing.* J R Stat Soc B.
   1995;57(1):289–300.
5. Olink Proteomics. *NPX data and normalisation.*
   <https://www.olink.com/>
6. PostgreSQL Global Development Group. *PostgreSQL 16 Documentation.*
   <https://www.postgresql.org/docs/16/>

*The dataset is used under the competition's terms and is not redistributed
by this repository.*
