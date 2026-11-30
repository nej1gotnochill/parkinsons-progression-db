# Relational Schema

Notation: **bold** = primary key, *italic* = foreign key,
<u>underline</u> = attribute of a unique (candidate) key.

## 1. Schema in relational notation

```text
patient(**patient_id**, cohort, created_at)

visit(**visit_id**, *patient_id*, visit_month)
      UNIQUE (patient_id, visit_month)

clinical_measurement(**visit_id**, updrs_1, updrs_2, updrs_3, updrs_4,
                     on_medication)

protein(**uniprot_id**)

protein_measurement(**visit_id**, **uniprot_id**, npx)

peptide(**peptide_id**, *uniprot_id*, peptide_sequence)
        UNIQUE (uniprot_id, peptide_sequence)

peptide_measurement(**visit_id**, **peptide_id**, peptide_abundance)

test_patient(**patient_id**)

test_visit(**visit_id**, *patient_id*, visit_month, group_key)
           UNIQUE (patient_id, visit_month)

test_protein_measurement(**visit_id**, **uniprot_id**, npx)

test_peptide_measurement(**visit_id**, **uniprot_id**, **peptide_sequence**,
                         peptide_abundance)

test_target(**row_id**, *visit_id*, updrs_test)
            UNIQUE (visit_id, updrs_test)

load_run(**load_run_id**, started_at, finished_at, source, status, detail)

load_audit(**load_audit_id**, *load_run_id*, table_name, source_file,
           rows_read, rows_loaded, rows_rejected, rows_skipped)

rejected_row(**rejected_row_id**, *load_run_id*, source_file, row_number,
             reason, raw_row)
```

## 2. Functional dependencies (training tables)

| Table | Functional dependencies | Candidate keys |
|---|---|---|
| `patient` | `patient_id → cohort, created_at` | `{patient_id}` |
| `visit` | `visit_id → patient_id, visit_month`; `(patient_id, visit_month) → visit_id` | `{visit_id}`, `{patient_id, visit_month}` |
| `clinical_measurement` | `visit_id → updrs_1, updrs_2, updrs_3, updrs_4, on_medication` | `{visit_id}` |
| `protein` | trivial (`uniprot_id` determines nothing else) | `{uniprot_id}` |
| `protein_measurement` | `(visit_id, uniprot_id) → npx` | `{visit_id, uniprot_id}` |
| `peptide` | `peptide_id → uniprot_id, peptide_sequence`; `(uniprot_id, peptide_sequence) → peptide_id` | `{peptide_id}`, `{uniprot_id, peptide_sequence}` |
| `peptide_measurement` | `(visit_id, peptide_id) → peptide_abundance` | `{visit_id, peptide_id}` |

The `test_*` and audit tables have the same shape of dependencies with their
own keys.

A key point about `visit`: `visit_id` is a *code* that embeds both
`patient_id` and `visit_month`. Every row of every source file was checked
and the encoding is consistent (0 mismatches in the 1,217,190 training
clinical/protein/peptide rows; all seven files contain 1,221,939 rows). The
loader raises if one `visit_id` ever maps to two different months. The FD
`visit_id → visit_month` is therefore real, but its determinant `visit_id`
is a candidate key, so it does not violate BCNF.

## 3. Foreign keys and referential actions

| Child column | Parent | On update | On delete | Why |
|---|---|---|---|---|
| `visit.patient_id` | `patient.patient_id` | CASCADE | CASCADE | A visit cannot outlive its patient |
| `clinical_measurement.visit_id` | `visit.visit_id` | CASCADE | CASCADE | Measurement belongs to one visit |
| `protein_measurement.visit_id` | `visit.visit_id` | CASCADE | CASCADE | Same |
| `protein_measurement.uniprot_id` | `protein.uniprot_id` | CASCADE | RESTRICT | Protein dictionary is shared; deleting one silently would orphan measurements |
| `peptide.uniprot_id` | `protein.uniprot_id` | CASCADE | RESTRICT | Same |
| `peptide_measurement.visit_id` | `visit.visit_id` | CASCADE | CASCADE | Same as clinical |
| `peptide_measurement.peptide_id` | `peptide.peptide_id` | CASCADE | CASCADE | Peptide rows are owned by the project |
| `test_visit.patient_id` | `test_patient.patient_id` | CASCADE | CASCADE | Test split is independent |
| `test_protein_measurement.visit_id` | `test_visit.visit_id` | CASCADE | CASCADE | Same |
| `test_peptide_measurement.visit_id` | `test_visit.visit_id` | CASCADE | CASCADE | Same |
| `test_target.visit_id` | `test_visit.visit_id` | CASCADE | CASCADE | Same |
| `load_audit.load_run_id` | `load_run.load_run_id` | — | CASCADE | Audit rows belong to a run |
| `rejected_row.load_run_id` | `load_run.load_run_id` | — | CASCADE | Same |

There is deliberately **no** foreign key between any `test_*` table and any
training table. That is how leakage is prevented structurally rather than by
discipline.

## 4. Constraints beyond keys

| Constraint | Table | Rule |
|---|---|---|
| `ck_patient_id_positive` | `patient` | `patient_id > 0` |
| `ck_patient_cohort` | `patient` | cohort in the two known values |
| `ck_visit_id_format` | `visit` | `visit_id ~ '^[0-9]+_[0-9]+$'` |
| `ck_visit_month_non_negative` | `visit` | `visit_month >= 0` |
| `ck_updrs_{1..4}_range` | `clinical_measurement` | 0–52, 0–52, 0–132, 0–24 |
| `ck_clinical_not_empty` | `clinical_measurement` | at least one part is non-NULL |
| `ck_protein_uniprot_format` | `protein` | `uniprot_id ~ '^[A-Z0-9]{6}$'` |
| `ck_protein_measurement_positive` | `protein_measurement` | `npx > 0` |
| `ck_peptide_sequence_not_empty` | `peptide` | non-blank sequence |
| `ck_peptide_measurement_positive` | `peptide_measurement` | `peptide_abundance > 0` |
| `ck_test_*` | test tables | non-negative month/group key, positive intensities, allowed UPDRS part names |
| `ck_load_run_status` | `load_run` | `status IN ('running', 'success', 'failed')` |
| `uq_test_visit_patient_month` | `test_visit` | one test visit per patient/month |
| `uq_test_target_visit_part` | `test_target` | one target row per visit/UPDRS part |
| `uq_load_audit_run_table_source` | `load_audit` | one audit row per run/table/source |

## 5. Indexes

| Index | Table | Supports |
|---|---|---|
| Primary-key indexes (15) | all tables | key lookups, uniqueness |
| `uq_visit_patient_month` | `visit` | "all visits of a patient, ordered by month" |
| `uq_test_visit_patient_month` | `test_visit` | test-side patient/month uniqueness |
| `uq_test_target_visit_part` | `test_target` | one target per visit and UPDRS part |
| `uq_load_audit_run_table_source` | `load_audit` | one audit row per run/table/source |
| `idx_protein_measurement_uniprot` | `protein_measurement` | "one protein across all visits" (biomarker queries) |
| `idx_peptide_uniprot` | `peptide` | aggregating peptides to their protein |
| `idx_peptide_measurement_peptide` | `peptide_measurement` | "one peptide across all visits" |
| `idx_test_protein_measurement_uniprot` | `test_protein_measurement` | test-side protein lookups |
| `idx_test_peptide_measurement_sequence` | `test_peptide_measurement` | test-side peptide lookups |
| `idx_load_audit_run`, `idx_rejected_row_run` | audit tables | investigating a particular load |

The reverse direction `(visit_id, uniprot_id)` needs no extra index because
the composite primary key already provides it. Indexes that would only
support a query never issued by this project were not created.

## 6. Size and growth

`protein_measurement` (232,741) and `peptide_measurement` (981,834) dominate
the database. Both are append-only facts keyed by `(visit, feature)`; the
reference tables (`patient`, `visit`, `protein`, `peptide`,
`clinical_measurement`) are small. A future extension that adds, say, 10,000
new visits would roughly quadruple the fact tables but leave the reference
tables almost unchanged.
