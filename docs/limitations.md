# Limitations

## 1. Dataset limitations

1. **The dataset is a competition extract, not a clinical registry.** It
   contains a subset of AMP-PD participants, and the split between training,
   supplemental and test cohorts was made by the competition organisers. Any
   prevalence or incidence statement would describe this extract, not
   Parkinson's disease in general.
2. **No demographic or clinical covariates.** Age, sex, disease duration,
   levodopa-equivalent dose, cognitive status and comorbidity are absent, so
   no analysis can adjust for them. Every association reported here is
   unadjusted and may be confounded.
3. **The supplemental cohort has no biomarker data.** Protein and peptide
   analyses therefore cover 248 patients, not the 1,019 in the database.
4. **Proteins are identified by UniProt accession only.** The extract carries
   no gene symbol or protein name, so results are reported as accessions and
   no biological interpretation is invented.
5. **NPX and peptide abundance are relative intensities.** They are
   comparable across visits for the same feature, not across features, and
   not convertible to absolute concentrations.
6. **Medication state is missing for half of the training visits** (1,327 of
   2,615). UPDRS III is sensitive to medication state; part of the
   visit-to-visit variation is therefore unmeasured.
7. **Part IV is missing in ~41 % of visits** (1,083 of 2,660 training visits;
   39.69 % of the 2,615 training clinical rows), which is why the I–III total
   is used. That choice excludes dyskinesia and motor fluctuations from the
   outcome entirely.
8. **Medication state is missing non-randomly.** Among scored training
   visits, mean UPDRS I–III is 43.69 for `On` (767 visits), 49.67 for `Off`
   (513) and **20.73 for missing** (1,308). Missingness is therefore
   associated with a much milder observed score and can confound progression
   and biomarker estimates. The medication-restricted sensitivity analysis
   (450 biomarker visits, 147 patients) reduces but does not eliminate this
   selection.

## 2. Design and analysis limitations

1. **Observational and cross-sectional.** Correlations between a protein and
   the UPDRS score at the same visit cannot distinguish cause from
   consequence, reverse causation or confounding by disease stage.
2. **Repeated measures are treated as independent in the primary analysis.**
   The correlation tests use visit-level pairs; a patient contributes up to
   17 visits, so the effective sample size is smaller than `n_pairs` and
   p-values are anti-conservative. The FDR correction does not fix this
   dependence. The project therefore also reports patient-level aggregation
   (60/227 proteins and 157/968 peptides remain at q < 0.05) and a
   patient-clustered bootstrap for the 10 strongest proteins; all 10
   bootstrap intervals exclude zero, but they are wider than the naive
   p-value suggests. These are sensitivity analyses, not replacements.
3. **Linear progression is an approximation.** A least-squares slope over all
   visits cannot capture non-linear trajectories, plateaus or sudden drops.
   The slope is also sensitive to the visit schedule: patients with three
   visits have wide confidence intervals (reported as `stderr`). The
   cross-sectional monthly mean is not a longitudinal trajectory: month 0
   has a different visit composition, and paired within-patient change from
   month 0 to month 6 has median +4 points (n = 191), much larger than the
   whole-follow-up median slope of 0.077 points/month. Do not read the slope
   as a six-month or universal biological rate.
4. **Median split of progression rates is descriptive.** "Faster" and
   "slower" are defined relative to this cohort's median, not by a clinical
   threshold. The Mann-Whitney comparison of baseline severity between the
   two groups is mathematically coupled: baseline is part of the fitted
   slope, and regression to the mean can produce the same pattern. It is not
   evidence that a high baseline causes faster progression.
5. **Tertiles are computed on visit-level scores, not on patients.** A
   patient with many visits contributes more rows to a tertile than a patient
   with few, so group sizes reflect visit frequency as well as severity.
6. **FDR controls the expected proportion of false discoveries, not the
   probability of any error.** With 429 peptides significant at q < 0.05,
   roughly 21 false positives (0.05 × 429) are expected among them; 48 is
   5 % of all 968 tests, not of the discoveries.
7. **Many features are biologically correlated.** Proteins and their peptides
   measure overlapping biology, so the 556 "candidates" are not 556
   independent discoveries.
8. **Bootstrap intervals assume exchangeable observations.** The percentile
   bootstrap of the median difference resamples visits, ignoring within-patient
   clustering, so the intervals are optimistic.
9. **No model, therefore no predictive performance.** Nothing in this project
   estimates how well a biomarker or a baseline score predicts a future
   UPDRS value. That was explicitly out of scope.

## 3. Database and engineering limitations

1. **`visit_month` is redundant with `visit_id`.** It is kept because it is
   the time axis of every query; consistency is enforced by validation, a
   format CHECK and a test, not by a database constraint that would compare
   string content to an integer.
2. **The integrity of the `visit_id` encoding is a data property, not a
   schema property.** A future loader could insert `visit_id = '9_9'` for
   patient 8 and month 9; `ck_visit_id_format` accepts it. The Python
   validator rejects it, and the pure-SQL path relies on the source data
   being correct.
3. **The loader is a full refresh.** It is idempotent and transactional, but
   it is not incremental: adding 10 new visits requires reloading 1.2 million
   rows. This was a deliberate trade-off for reproducibility.
4. **No partitioning or materialised views.** At 1.2 million fact rows the
   database performs well, but a production-scale AMP-PD database (hundreds
   of thousands of visits) would want monthly partitioning of the measurement
   tables.
5. **`ANALYZE` runs once at the end of a load.** Statistics are fine for the
   loaded snapshot; a long-running session that inserts many rows would need
   to re-run it.
6. **Audit tables grow with every run.** `load_run`, `load_audit` and
   `rejected_row` are append-only and never pruned; an operational
   deployment would add a retention policy. A reset (`initialize_database
   --reset`) drops the tables and therefore the history, which is why audit
   preservation applies to normal loads, not schema rebuilds. A failed data
   refresh is recorded as `status = 'failed'` with its error, while the
   previous data snapshot is preserved by the transaction rollback.
7. **The project is single-writer.** There is no locking strategy beyond the
   transaction the loader holds; concurrent writers are not supported.

## 4. What the project does not claim

* It does not claim that any protein or peptide is a clinically validated
  biomarker of Parkinson's disease progression.
* It does not claim that the observed associations are causal.
* It does not claim that the reported p-values account for the repeated-measures
  structure of the data.
* It does not claim that the test split has been used or evaluated; no
  prediction was made.
* It does not claim that the loaded data are free of source errors. The
  loader checks internal consistency, ranges and keys, not the biological
  plausibility of every measurement.
