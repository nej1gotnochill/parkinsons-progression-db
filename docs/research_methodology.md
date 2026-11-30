# Research Methodology

## 1. Scope

All analyses use the **training cohort only** (`cohort = 'train_clinical'`,
248 patients). The supplemental cohort has no biomarker measurements and is
described but not mixed into the biomarker analyses. The test split is never
read by any research module.

## 2. Outcome definition

* Primary longitudinal outcome: `updrs_total_1_3` = `updrs_1 + updrs_2 +
  updrs_3`.
* Part IV is excluded from the total because it is missing in 1,083 of 2,660
  training visits (40.7 %); a total including it would be `NULL` for four
  visits in ten and would silently bias every trend toward visits where
  complications were recorded.
* A total is computed only when all three components are present. Missing
  values are never replaced by zero, and no imputation of any kind is used.
* Cross-sectional biomarker comparisons use the I–III total of the **same
  visit**. No future score is ever used as a predictor, and no patient-level
  aggregate of the outcome is joined back onto earlier visits.

## 3. Sample sizes and missingness

Every result table carries the number of observations it was computed from:

* `n_pairs` for correlations (complete pairs of feature and outcome),
* `n_visits` for monthly summaries,
* `n_visits` / `months_span` for patient slopes,
* `n_low`, `n_mid`, `n_high` for tertile comparisons.

Visits without a computable I–III total (72 of 2,660) are excluded from
score-based analyses and counted in `updrs_missingness.csv`. Biomarker
measurements at visits with no clinical score are excluded from correlation
analyses (they cannot be paired) but remain in the database.

Medication state is reported separately in `medication_missingness.csv`.
Among the 2,588 scored training visits, mean UPDRS I–III is 43.69 for `On`
(767 visits, 149 patients), 49.67 for `Off` (513 visits, 120 patients) and
**20.73 when missing** (1,308 visits, 215 patients). Missingness is not
random with respect to severity, so the primary analysis is complemented by
a medication-known sensitivity analysis rather than claiming the missing
values are harmless.

## 4. Descriptive analysis

Means, medians, standard deviations, quartiles and ranges are computed on the
non-missing values. Monthly means are reported with a 95 % confidence
interval using the t distribution (`t(0.975, n-1) × s / √n`). The time-series
figure only draws months with at least 10 scored visits, because beyond
roughly 48 months only a handful of patients remain and a monthly mean would
be dominated by sampling noise; the full table keeps every month.

## 5. Progression rate

For each patient with at least three scored visits and at least two distinct
visit months, an ordinary least-squares line is fitted:

```text
updrs_total_1_3 = a + b · visit_month
```

`b` is the progression rate in **UPDRS I–III points per month**; it is also
reported per year (`b × 12`). `visit_month` is the recorded elapsed month, so
a 12-month gap contributes 12 units, not one visit. `visit order` is never
used as a time axis.

The fit quality is reported as `r_squared` and the slope's own p-value
(`p_value`, from the t test on the slope). The slope distribution is
summarised by median, quartiles, mean and standard deviation. Patients are
split at the median slope into "faster" and "slower" progressors, and their
baseline UPDRS I–III values are compared with a Mann-Whitney U test plus a
rank-biserial effect size.

Limitations of the slope: it assumes a linear trajectory, is sensitive to
visit spacing, and a patient with three visits has a much less precise slope
than one with seventeen. The `stderr` column makes that visible.

Paired within-patient changes are reported separately in
`paired_month_changes.csv`: for the 191 patients measured at both month 0 and
month 6, the mean change is +5.56 points and the median +4 points; for the
241 patients measured at months 0 and 12 the median is +2 points. These are
different estimands from both the OLS slope and the cross-sectional monthly
mean. The monthly mean changes composition from month to month, whereas the
paired change follows the same patients and the slope summarises the whole
follow-up. A non-monotonic monthly mean is therefore not evidence that the
slope is wrong, but it does mean the slope must not be presented as a
six-month or universal progression rate.

## 6. Correlation analysis

Spearman's rank correlation is used because NPX and peptide abundances are
strongly right-skewed and the relationship with UPDRS need not be linear.
For each feature:

* complete `(feature value, updrs_total_1_3)` pairs at the same visit are
  used;
* features with fewer than 100 complete pairs are not tested (a coefficient
  from a handful of points is not informative);
* features with fewer than three distinct values in either variable are
  skipped (a constant cannot correlate);
* both rho and the two-sided p-value are stored.

## 7. Multiple testing

227 proteins and 968 peptides are tested, so raw p-values would produce
dozens of false positives by chance. Benjamini-Hochberg FDR control is
applied **within each layer** (`protein` and `peptide` separately), and
`q_value_bh` is reported next to every p-value. The expected number of false
positives at q < 0.05 (0.05 × number tested) is included in the summary:
11.4 for proteins and 48.4 for peptides.

A feature is called a *candidate* only if q < 0.05. That is a statement about
statistical association in this sample, not about clinical validity.

## 8. Group comparisons

Visits are split into severity tertiles of `updrs_total_1_3` (Low / Mid /
High) using `pandas.qcut` on the unique visit-level scores. For the 20
strongest protein associations:

* Kruskal-Wallis H across the three tertiles (non-parametric, three groups),
* epsilon-squared effect size `H / (n - 1)`,
* median NPX per group and group sizes.

For the 10 strongest candidate proteins, High vs Low are compared with a
Mann-Whitney U test, a rank-biserial correlation, and a percentile bootstrap
95 % confidence interval of the median difference (2,000 resamples, seed 42).

Baseline severity is part of the fitted slope, so the faster-vs-slower
baseline comparison is mathematically coupled. It is reported as a
descriptive contrast, not as causal evidence that baseline severity drives
the rate.

## 9. Sensitivity analyses

Three analyses are reported next to, not instead of, the primary results
(`reports/tables/biomarker_sensitivity_comparison.csv`):

1. **Medication-known subset.** Repeat the Spearman screen using only the 450
   visits (147 patients) with a recorded medication state. This removes the
   missing-state group but is much smaller and still observational.
2. **Patient-level aggregation.** Average each feature and the UPDRS I–III
   total within each patient, then correlate across 248 patients. This
   removes within-patient dependence but discards longitudinal detail.
3. **Patient-clustered bootstrap.** For the 10 strongest proteins, resample
   patients (not visits) with replacement 500 times (seed 42) and report a
   percentile 95 % interval for Spearman rho.

Results: the medication-known subset retains 71/227 proteins and 285/968
peptides at q < 0.05; patient-level aggregation retains 60/227 proteins and
157/968 peptides; all 10 protein-cluster intervals exclude zero (e.g. O15240
rho −0.2339, 95 % CI −0.3412 to −0.1318). These are consistency checks, not
proof that the associations replicate in an independent cohort.

## 10. Software and reproducibility

| Component | Version |
|---|---|
| Python | 3.12.10 |
| PostgreSQL | 16 (Docker, `postgres:16-alpine`) |
| pandas | 2.2.2 |
| numpy | 2.5.2 |
| SciPy | 1.17.1 |
| statsmodels | 0.14.6 |
| matplotlib | 3.9.0 |
| SQLAlchemy | 2.0.50 |
| psycopg | 3.3.4 |
| pytest | 9.1.1 |

All random operations are seeded (`seed=42`). The whole pipeline is:

```bash
python -m scripts.profile_dataset
python -m scripts.initialize_database --reset
python -m scripts.load_dataset
python -c "from src.database.connection import run_sql_file; run_sql_file('sql/06_views.sql')"
python -m scripts.run_sql_queries
python -m scripts.run_analysis
python -m pytest -q
```

`reports/tables/analysis_summary.json` stores every headline number produced
by the last run, so the report can be checked against the code output.

## 11. What is deliberately not done

* No imputation, no interpolation and no zero-filling.
* No causal modelling: there is no adjustment for age, sex, disease duration,
  medication state or comorbidity, because those covariates are either
  absent from the dataset or measured with substantial missingness.
* No machine-learning model and no use of the test split. The project stops
  at association and progression description, which is what the database and
  research components were asked to deliver.
* No claim that any protein or peptide is a validated biomarker.
