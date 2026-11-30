# Data Dictionary

Every table lives in the `public` schema of the `parkinsons_progression`
database. `NULL` always means "not recorded in the source data"; no default
value is substituted.

## 1. Training tables

### `patient`

| Column | Type | Null | Key | Description |
|---|---|---|---|---|
| `patient_id` | `INTEGER` | no | PK | Participant identifier as supplied by the dataset |
| `cohort` | `VARCHAR(24)` | no | CHECK | `train_clinical` or `supplemental_clinical` |
| `created_at` | `TIMESTAMPTZ` | no | | Row creation timestamp (default `now()`) |

### `visit`

| Column | Type | Null | Key | Description |
|---|---|---|---|---|
| `visit_id` | `VARCHAR(16)` | no | PK, CHECK format | `"<patient_id>_<visit_month>"` |
| `patient_id` | `INTEGER` | no | FK → `patient`, UNIQUE with month | Owner of the visit |
| `visit_month` | `SMALLINT` | no | UNIQUE with patient, CHECK ≥ 0 | Elapsed months since baseline |

`UNIQUE (patient_id, visit_month)` is the natural candidate key: one visit
per patient per month. The same rule is enforced on `test_visit` so a
malformed test file cannot duplicate a longitudinal observation.

### `clinical_measurement`

| Column | Type | Null | Key | Description |
|---|---|---|---|---|
| `visit_id` | `VARCHAR(16)` | no | PK, FK → `visit` | One clinical record per visit |
| `updrs_1` | `SMALLINT` | yes | CHECK 0–52 | MDS-UPDRS part I (non-motor experiences) |
| `updrs_2` | `SMALLINT` | yes | CHECK 0–52 | MDS-UPDRS part II (motor experiences of daily living) |
| `updrs_3` | `SMALLINT` | yes | CHECK 0–132 | MDS-UPDRS part III (motor examination) |
| `updrs_4` | `SMALLINT` | yes | CHECK 0–24 | MDS-UPDRS part IV (motor complications) |
| `on_medication` | `BOOLEAN` | yes | | `On` → TRUE, `Off` → FALSE, missing → NULL |

`CHECK ck_clinical_not_empty` requires at least one part to be non-NULL, so
an empty clinical record can never be created.

### `protein`

| Column | Type | Null | Key | Description |
|---|---|---|---|---|
| `uniprot_id` | `CHAR(6)` | no | PK, CHECK regex | UniProt accession, six upper-case alphanumerics |

The dataset provides accessions only (no gene or protein names), so none are
invented.

### `protein_measurement`

| Column | Type | Null | Key | Description |
|---|---|---|---|---|
| `visit_id` | `VARCHAR(16)` | no | PK part, FK → `visit` | Measurement visit |
| `uniprot_id` | `CHAR(6)` | no | PK part, FK → `protein` | Measured protein |
| `npx` | `DOUBLE PRECISION` | no | CHECK > 0 | Olink NPX intensity |

### `peptide`

| Column | Type | Null | Key | Description |
|---|---|---|---|---|
| `peptide_id` | `INTEGER` | no | PK, generated identity | Surrogate key |
| `uniprot_id` | `CHAR(6)` | no | FK → `protein`, UNIQUE with sequence | Parent protein |
| `peptide_sequence` | `VARCHAR(128)` | no | UNIQUE with protein, CHECK not empty | Sequence, UniMod annotations preserved |

The surrogate key exists because a sequence can occur in more than one
protein; `(uniprot_id, peptide_sequence)` is the natural candidate key and is
enforced as a unique constraint.

### `peptide_measurement`

| Column | Type | Null | Key | Description |
|---|---|---|---|---|
| `visit_id` | `VARCHAR(16)` | no | PK part, FK → `visit` | Measurement visit |
| `peptide_id` | `INTEGER` | no | PK part, FK → `peptide` | Measured peptide |
| `peptide_abundance` | `DOUBLE PRECISION` | no | CHECK > 0 | Mass-spec peptide abundance |

## 2. Test-split tables (leakage guard)

These tables have **no foreign keys to the training tables**.

### `test_patient`

| Column | Type | Null | Key | Description |
|---|---|---|---|---|
| `patient_id` | `INTEGER` | no | PK | Test participant (verified disjoint from training) |

### `test_visit`

| Column | Type | Null | Key | Description |
|---|---|---|---|---|
| `visit_id` | `VARCHAR(16)` | no | PK | Test visit identifier |
| `patient_id` | `INTEGER` | no | FK → `test_patient`, UNIQUE with month | Test participant |
| `visit_month` | `SMALLINT` | no | UNIQUE with patient, CHECK ≥ 0 | Elapsed months |
| `group_key` | `SMALLINT` | yes | CHECK ≥ 0 | Competition grouping key (0 or 6) |

### `test_protein_measurement`

| Column | Type | Null | Key | Description |
|---|---|---|---|---|
| `visit_id` | `VARCHAR(16)` | no | PK part, FK → `test_visit` | Test visit |
| `uniprot_id` | `CHAR(6)` | no | PK part | Protein accession |
| `npx` | `DOUBLE PRECISION` | no | CHECK > 0 | NPX intensity |

### `test_peptide_measurement`

| Column | Type | Null | Key | Description |
|---|---|---|---|---|
| `visit_id` | `VARCHAR(16)` | no | PK part, FK → `test_visit` | Test visit |
| `uniprot_id` | `CHAR(6)` | no | PK part | Protein accession |
| `peptide_sequence` | `VARCHAR(128)` | no | PK part | Peptide sequence |
| `peptide_abundance` | `DOUBLE PRECISION` | no | CHECK > 0 | Peptide abundance |

The sequence is stored directly rather than as a `peptide_id` because the
test split must not depend on a reference table built from training data.

### `test_target`

| Column | Type | Null | Key | Description |
|---|---|---|---|---|
| `row_id` | `VARCHAR(64)` | no | PK | Submission row identifier |
| `visit_id` | `VARCHAR(16)` | no | FK → `test_visit`, UNIQUE with part | Visit to predict |
| `updrs_test` | `VARCHAR(8)` | no | UNIQUE with visit, CHECK in (`updrs_1`…`updrs_4`) | Which part must be predicted |

There is **no value column**: `test.csv` declares targets, it does not
contain them.

## 3. Audit tables

### `load_run`

| Column | Type | Null | Description |
|---|---|---|---|
| `load_run_id` | `SERIAL` PK | no | One row per loader execution |
| `started_at` | `TIMESTAMPTZ` | no | Start time |
| `finished_at` | `TIMESTAMPTZ` | yes | Set on success |
| `source` | `VARCHAR(32)` | no | `csv_full_refresh` |
| `status` | `VARCHAR(16)` | no | CHECK: `running` → `success` or `failed` |
| `detail` | `TEXT` | yes | Human-readable summary |

### `load_audit`

| Column | Type | Null | Description |
|---|---|---|---|
| `load_audit_id` | `BIGSERIAL` PK | no | Audit row |
| `load_run_id` | `INTEGER` | no | FK → `load_run` (cascade) |
| `table_name` | `VARCHAR(64)` | no | Target table |
| `source_file` | `VARCHAR(64)` | no | Source CSV (or a description for unions) |
| `rows_read` | `INTEGER` | no | Rows read from the source |
| `rows_loaded` | `INTEGER` | no | Rows inserted |
| `rows_rejected` | `INTEGER` | no | Rows refused by validation |
| `rows_skipped` | `INTEGER` | no | Valid rows with nothing to store (default 0) |

### `rejected_row`

| Column | Type | Null | Description |
|---|---|---|---|
| `rejected_row_id` | `BIGSERIAL` PK | no | Rejected row |
| `load_run_id` | `INTEGER` | no | FK → `load_run` (cascade) |
| `source_file` | `VARCHAR(64)` | no | Source CSV |
| `row_number` | `INTEGER` | yes | Line number in the CSV (1-based, header = 1) |

Audit history is append-only across normal loads. `load_audit` has a
UNIQUE `(load_run_id, table_name, source_file)` key, so one run cannot
silently duplicate a table's audit row. A failed data refresh is recorded in
`load_run` with `status = 'failed'` even though its data transaction rolls
back.
| `reason` | `TEXT` | no | Validation rule that failed |
| `raw_row` | `JSONB` | no | The full original row, so nothing is lost |

## 4. Views

| View | Grain | Purpose |
|---|---|---|
| `patient_visit_history` | one row per visit | Patient, visit month, all four UPDRS parts, `updrs_total`, `updrs_total_1_3`, medication state |
| `updrs_progression_view` | one row per scored visit | Adds `cohort`; previous visit month/score, `months_elapsed`, `updrs_change`, `updrs_change_per_month`, `visit_rank`, `visit_count` |
| `protein_measurement_view` | one row per protein measurement | Adds patient, cohort, visit month, same-visit UPDRS III / I–III total and `on_medication` |
| `peptide_measurement_view` | one row per peptide measurement | Same, with `uniprot_id`, `peptide_sequence` and `on_medication` |
| `clinical_biomarker_view` | one row per visit | Clinical scores plus `n_proteins`, `n_peptides`, `mean_npx`, `mean_peptide_abundance` |
| `cohort_summary_view` | one row per cohort | Patients, visits, visits with clinical/protein/peptide data, mean UPDRS III |

## 5. Units and conventions

* `visit_month` and `months_elapsed` are **months**, not visit indices.
* `updrs_total_1_3` and `updrs_change_per_month` are **UPDRS points** and
  **UPDRS points per month** respectively.
* `npx` and `peptide_abundance` are **relative intensities** from the Olink
  and mass-spectrometry platforms. They are comparable within a feature
  across visits, not across features.
* `cohort` values are exactly `train_clinical` and `supplemental_clinical`.
