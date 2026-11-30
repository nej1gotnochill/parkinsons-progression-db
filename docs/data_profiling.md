# Data Profiling

All values in this document were produced by `python -m scripts.profile_dataset`
and written to `reports/tables/profiling_{files,columns,keys,relationships}.csv`
and `reports/tables/profiling_summary.{json,md}`. Nothing here was estimated.

## 1. Files

| File | Rows | Columns | Duplicate rows | Null cells | Null % |
|---|---:|---:|---:|---:|---:|
| `train_clinical_data.csv` | 2,615 | 8 | 0 | 2,393 | 11.44 |
| `supplemental_clinical_data.csv` | 2,223 | 8 | 0 | 2,461 | 13.84 |
| `train_proteins.csv` | 232,741 | 5 | 0 | 0 | 0.00 |
| `train_peptides.csv` | 981,834 | 6 | 0 | 0 | 0.00 |
| `test.csv` | 16 | 6 | 0 | 0 | 0.00 |
| `test_proteins.csv` | 453 | 6 | 0 | 0 | 0.00 |
| `test_peptides.csv` | 2,057 | 7 | 0 | 0 | 0.00 |

`test.csv`, `test_proteins.csv` and `test_peptides.csv` carry an extra
`group_key` column that the training files do not have; it takes the values
`0` and `6` and is preserved in `test_visit.group_key`.

## 2. Columns and types as read

### Clinical files (`train_clinical_data.csv`, `supplemental_clinical_data.csv`)

| Column | pandas dtype | Role |
|---|---|---|
| `visit_id` | string | Identifier, `"<patient_id>_<visit_month>"` |
| `patient_id` | Int64 | Participant identifier |
| `visit_month` | Int64 | Months since baseline |
| `updrs_1` | float64 | MDS-UPDRS part I score |
| `updrs_2` | float64 | MDS-UPDRS part II score |
| `updrs_3` | float64 | MDS-UPDRS part III (motor) score |
| `updrs_4` | float64 | MDS-UPDRS part IV (complications) score |
| `upd23b_clinical_state_on_medication` | object | `On`, `Off` or missing |

The UPDRS columns are read as float because they contain missing values; the
loader casts them to `SMALLINT` after checking every value is integral. The
supplemental file stores some scores as `"5.0"`, so the pure-SQL staging
columns in `sql/05_load_data.sql` are `NUMERIC`, not integers.

### Protein file

`visit_id`, `visit_month`, `patient_id`, `UniProt`, `NPX`.
`NPX` is a continuous Olink intensity, minimum 84.6 and maximum 613,851,000
in the training file (median 113,512).

### Peptide file

`visit_id`, `visit_month`, `patient_id`, `UniProt`, `Peptide`,
`PeptideAbundance`. Sequences contain UniMod annotations such as
`C(UniMod_4)` and are at most 87 characters long; they are preserved verbatim.

### Test files

`test.csv`: `visit_id`, `visit_month`, `patient_id`, `updrs_test`, `row_id`,
`group_key`. **`test.csv` contains no target value** — it lists which
`(visit, UPDRS part)` combinations must be predicted. The database therefore
stores it as `test_target(row_id, visit_id, updrs_test)`.

## 3. Keys and candidate keys

| Check | Duplicate rows | Distinct combinations | Rows | Verdict |
|---|---:|---:|---:|---|
| `train_clinical.visit_id` | 0 | 2,615 | 2,615 | Primary key |
| `train_clinical.(patient_id, visit_month)` | 0 | 2,615 | 2,615 | Candidate key |
| `supplemental_clinical.visit_id` | 0 | 2,223 | 2,223 | Primary key |
| `train_proteins.(visit_id, UniProt)` | 0 | 232,741 | 232,741 | Composite key |
| `train_peptides.(visit_id, UniProt, Peptide)` | 0 | 981,834 | 981,834 | Composite key |
| `train_peptides.(visit_id, Peptide)` | 0 | 981,834 | 981,834 | Also unique |
| `test.csv.row_id` | 0 | 16 | 16 | Primary key |
| `test_proteins.(visit_id, UniProt)` | 0 | 453 | 453 | Composite key |
| `test_peptides.(visit_id, UniProt, Peptide)` | 0 | 2,057 | 2,057 | Composite key |

`UniProt` repeats 232,741 times across 227 distinct accessions in
`train_proteins.csv` — it is a foreign key to a protein dictionary, not a
key of the measurement file.

## 4. Relationships between files

| Check | Value |
|---|---:|
| Patients in `train_clinical` | 248 |
| Patients in `supplemental_clinical` | 771 |
| Patients present in both clinical files | 0 |
| Visit ids present in both clinical files | 0 |
| Protein patients with a clinical record | 248 |
| Protein patients without a clinical record | 0 |
| Distinct UniProt accessions (protein file) | 227 |
| Distinct UniProt accessions (peptide file) | 227 |
| Peptides per protein (median) | 2 |
| Visit ids in protein file | 1,113 |
| Visit ids in peptide file | 1,113 |
| Clinical visits with protein measurements | 1,068 |
| Clinical visits without protein measurements | 1,547 |
| Protein visits without a clinical record | 45 |
| `visit_id` prefix ≠ `patient_id` (all three files) | 0 |
| `visit_id` suffix ≠ `visit_month` (all three files) | 0 |
| Protein rows whose `visit_month` disagrees with the clinical file | 0 |
| Test patients overlapping training patients | 0 |
| Test patients overlapping supplemental patients | 0 |
| Test visits / rows | 4 / 16 |

The 45 protein/peptide-only visits are real measurement events for patients
who do have clinical records; they simply occur at months with no UPDRS
assessment. They are loaded as `visit` rows without a
`clinical_measurement` row (1:0..1), so their 232,741 protein measurements
keep referential integrity.

## 5. Missing values (training clinical file)

| Column | Missing | % of 2,615 rows |
|---|---:|---:|
| `updrs_1` | 1 | 0.04 |
| `updrs_2` | 2 | 0.08 |
| `updrs_3` | 25 | 0.96 |
| `updrs_4` | 1,038 | 39.69 |
| `upd23b_clinical_state_on_medication` | 1,327 | 50.75 |

The 39.69 % above is over the **2,615 clinical measurement rows** in the
training file. The research cohort is the **2,660 training visits** (including
45 biomarker-only visits), giving 1,083/2,660 = **40.71 %** missing for part
IV. Both denominators are correct; always state which one a percentage uses.

Supplemental file: `updrs_1` 213, `updrs_2` 214, `updrs_3` 5, `updrs_4` 928,
medication 1,101 missing. Protein and peptide files have no missing cells.

One supplemental visit (`36229_0`) has **all four** UPDRS parts missing. It
carries no measurable clinical value, so no `clinical_measurement` row is
written; the `visit` row is still created so the patient is not lost. It is
reported as `rows_skipped = 1` in `load_audit`, not as a rejection.

## 6. Data-quality findings and decisions

| Finding | Decision |
|---|---|
| `visit_id` is exactly `patient_id + "_" + visit_month` in every row of every file (1,221,939 rows across all seven files; 1,217,190 in the three training clinical/biomarker files) | Validator *derives* the patient and month from `visit_id` and rejects mismatches; the loader additionally raises if the same `visit_id` has two different months across files |
| Clinical files share no patient ids | One `patient` table with a `cohort` attribute; no artificial union of identities |
| 45 visits exist only in biomarker files | Keep them as `visit` rows with no clinical measurement |
| `updrs_4` missing in ~40 % of visits | Never impute; expose `updrs_total_1_3` as the primary longitudinal outcome |
| Medication state is `On`/`Off` with 50 % missing | Boolean `on_medication` with NULL for missing; never assumed |
| UniProt is always 6 upper-case alphanumerics | `CHAR(6)` plus a regex CHECK |
| NPX and peptide abundance are strictly positive | CHECK `> 0`; validated before load |
| Duplicate keys: none in any file | Validator rejects duplicates defensively; unique constraints enforce it afterwards |
| `test.csv` has no target value | Store targets as a *declaration* table, not a value table |
| Visit months range 0–108 (train) and 0–36 (supplemental) | `SMALLINT`; progression always uses elapsed months, never visit order |

## 7. Coverage of the measurement grid

Each training visit has at most one measurement per protein (227) and one per
peptide (968), but not every visit measures every feature:

| Layer | Rows | Visits | Possible cells (visits × features) | Density |
|---|---:|---:|---:|---:|
| Protein | 232,741 | 1,113 | 252,651 | 92.1 % |
| Peptide | 981,834 | 1,113 | 1,077,384 | 91.1 % |

On average a visit carries 209.1 protein measurements and 882.2 peptide
measurements, not the full panel, because not every feature is reported for
every visit. No value was imputed to fill the missing cells; analyses drop
missing (feature, visit) pairs and report the sample size they actually used.
