# Database Design Decisions

## 1. From CSV structure to entities

| Source observation | Design consequence |
|---|---|
| `patient_id` repeats across many visits | `patient` dimension, `visit` child |
| `visit_id` is unique in every file and encodes `<patient>_<month>` | `visit` is the hub; its PK is the dataset's own identifier |
| UPDRS parts appear once per visit | `clinical_measurement` 1:0..1 with `visit`, not a column of `visit` (a visit can exist with no scores) |
| 227 protein accessions repeat in `train_proteins.csv` | `protein` dictionary + `protein_measurement` fact table |
| `UniProt + Peptide` identifies a peptide, and a sequence can appear in several proteins | `peptide` with surrogate id and unique natural key |
| 981,834 peptide rows share 968 sequences | `peptide_measurement` fact table |
| Test files carry `group_key` and no target value | Separate `test_*` cluster plus `test_target` declaration table |
| The load can fail halfway | `load_run` / `load_audit` / `rejected_row` audit tables |

## 2. Type choices (measured, not guessed)

| Attribute | Measured range | Type | Rationale |
|---|---|---|---|
| `patient_id` | up to 65,530 | `INTEGER` | 4 bytes is ample; `SMALLINT` (32,767) would overflow |
| `visit_month` | 0–108 | `SMALLINT` | 2 bytes; non-negative CHECK |
| `updrs_1`, `updrs_2` | 0–33 / 0–40 | `SMALLINT` | CHECK 0–52 (MDS-UPDRS maximum) |
| `updrs_3` | 0–86 | `SMALLINT` | CHECK 0–132 |
| `updrs_4` | 0–20 | `SMALLINT` | CHECK 0–24 |
| `uniprot_id` | always 6 characters | `CHAR(6)` | fixed width, regex CHECK |
| `peptide_sequence` | at most 87 characters | `VARCHAR(128)` | headroom for longer modified peptides |
| `npx`, `peptide_abundance` | continuous, positive | `DOUBLE PRECISION` | 15–17 significant digits; no rounding on load |
| `visit_id` | 1–2 digit patient + `_` + 1–3 digit month | `VARCHAR(16)` | textual identifier used by every source file |
| `rejected_row.raw_row` | arbitrary CSV row | `JSONB` | keeps the exact original values without inventing a schema |

`NUMERIC` was rejected for the intensities: the research code computes
correlations and slopes, which run on floating point anyway, and `NUMERIC`
would be slower for 1.2 million values. It *is* used in the pure-SQL staging
tables of `sql/05_load_data.sql`, because the supplemental clinical file
writes scores as `"5.0"` and `NUMERIC` accepts that text before the cast to
`SMALLINT`.

## 3. One `patient` table or two?

The two clinical files share **zero** patient identifiers (verified). Two
options were possible:

1. two tables, `train_patient` and `supplemental_patient`;
2. one table with a `cohort` attribute.

Option 2 was chosen because both cohorts have identical structure, the
research component filters on `cohort = 'train_clinical'`, and the views can
group by cohort without a UNION. The CHECK constraint restricts `cohort` to
the two known values, so a typo cannot create a third cohort.

## 4. Visits without clinical records

45 visits appear in the biomarker files but not in the clinical file. Two
options:

1. drop them — loses 45 visits × 227 proteins of real measurements;
2. keep them as `visit` rows with no `clinical_measurement`.

Option 2 was chosen: biomarker measurements keep referential integrity, and
`clinical_biomarker_view` shows `n_proteins > 0` with NULL scores, which is
honest. `test_biomarker_only_visits_have_no_clinical_row` asserts the count
(46 visits including the all-NULL visit `36229_0`).

## 5. The one all-NULL clinical row

Supplemental visit `36229_0` has all four UPDRS parts missing. It cannot be
stored in `clinical_measurement` because `ck_clinical_not_empty` forbids an
empty record, and loading it would create a row that every analysis must
filter out. Decision: keep the `patient` and `visit` rows, write **no**
clinical measurement, and report it as `rows_skipped = 1` in `load_audit`.
It is *not* a rejection: nothing about the row is invalid.

## 6. Loading strategy

* **Full refresh inside one data transaction.** `TRUNCATE … RESTART
  IDENTITY CASCADE` then `COPY`. If anything fails, the previous snapshot is
  restored by rollback. Re-running the loader is therefore safe and
  idempotent.
* **Audit is separate from the data transaction.** A `load_run` row is
  committed first, the data transaction refreshes the snapshot and writes
  `load_audit`, and a failure updates the run to `failed` on a fresh
  connection. Audit history is never truncated by a normal load.
* **`COPY`, not `INSERT`.** 1.2 million rows load in seconds instead of
  minutes.
* **Validation before load.** Every row passes through
  `src/database/validation.py`; rejected rows go to `rejected_row` and to
  `data/processed/rejected_rows.csv` with the reason and the raw values.
* **Audit per table.** `load_audit` records `rows_read`, `rows_loaded`,
  `rows_rejected` and `rows_skipped` for each target table, so the run can be
  reconciled with the source files. `UNIQUE (load_run_id, table_name,
  source_file)` prevents duplicate audit rows within a run.
* **Cross-file checks.** The loader raises if a `visit_id` maps to two
  months, if a biomarker visit references an unknown patient, or if a protein
  measurement disagrees with the clinical visit month. None of these triggers
  on this dataset, but they protect future reruns.
* **ANALYZE at the end** so the planner has statistics immediately.

`sql/05_load_data.sql` provides a pure-psql alternative using `\copy` and
staging tables. It was verified in a scratch database and produces the same
counts (1,019 patients, 4,883 visits, 4,837 clinical rows, 232,741 protein
and 981,834 peptide measurements).

## 7. Why the test split is a separate cluster

Target leakage in this competition would mean using a test patient's future
or concurrent measurements while predicting that patient's UPDRS value. Two
independent guards are used:

1. **Structural**: no `test_*` table has a foreign key to a training table,
   so a careless join cannot connect them.
2. **Procedural**: every research module filters
   `cohort = 'train_clinical'`, and `test_split_is_separate` asserts that no
   test patient id or test visit id appears in the training tables.

The `test_target` table stores *which* UPDRS part must be predicted for each
test row. It does not store a value, because `test.csv` contains none.

## 8. Indexing policy

Indexes were derived from the query library and the research modules, not
added "just in case":

* `patient` visits by month → covered by `UNIQUE (patient_id, visit_month)`.
* One protein across visits → `idx_protein_measurement_uniprot` (the
  composite PK already serves "all proteins at one visit").
* One peptide across visits → `idx_peptide_measurement_peptide`.
* Peptides of a protein → `idx_peptide_uniprot`.
* Test-side equivalents and audit lookups.

No index was created on `clinical_measurement.updrs_3` or similar columns:
the analysis scans whole tables anyway, and an index on a low-cardinality
score column would not be used.

## 9. Concurrency and transaction behaviour

The project is single-writer: the loader takes the whole database for one
transaction, everything else is read-only or wrapped in an explicit
transaction (`src/database/crud.py`). The CRUD API uses
`conn.transaction()` and parameterized statements, so a failed write leaves
no partial state and cannot be used for SQL injection.

`sql/07_crud_operations.sql` runs its examples inside `BEGIN … ROLLBACK`, so
executing the file against the production database is safe and leaves the
data untouched. The Python equivalents in `src/database/crud.py` are what the
tests exercise.

## 10. Extension points

* `patient` and `visit` already hold everything a Streamlit page needs.
* The `test_*` cluster is the natural home of model predictions: adding
  `test_prediction(row_id, predicted_value, model_version)` would not touch
  the training tables.
* Research modules return DataFrames keyed by `(patient_id, visit_month)`,
  which is the natural grain for a feature table.
