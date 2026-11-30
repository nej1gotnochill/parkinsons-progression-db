# ER Diagram

## 1. Entity-relationship diagram (Mermaid)

```mermaid
erDiagram
    PATIENT ||--o{ VISIT : "has"
    VISIT ||--o| CLINICAL_MEASUREMENT : "records"
    PROTEIN ||--o{ PROTEIN_MEASUREMENT : "measured in"
    VISIT ||--o{ PROTEIN_MEASUREMENT : "measured at"
    PROTEIN ||--o{ PEPTIDE : "contains"
    PEPTIDE ||--o{ PEPTIDE_MEASUREMENT : "measured in"
    VISIT ||--o{ PEPTIDE_MEASUREMENT : "measured at"

    PATIENT {
        integer patient_id PK
        varchar cohort
        timestamptz created_at
    }
    VISIT {
        varchar visit_id PK
        integer patient_id FK
        smallint visit_month
    }
    CLINICAL_MEASUREMENT {
        varchar visit_id PK
        smallint updrs_1
        smallint updrs_2
        smallint updrs_3
        smallint updrs_4
        boolean on_medication
    }
    PROTEIN {
        char uniprot_id PK
    }
    PROTEIN_MEASUREMENT {
        varchar visit_id PK
        char uniprot_id PK
        double npx
    }
    PEPTIDE {
        integer peptide_id PK
        char uniprot_id FK
        varchar peptide_sequence
    }
    PEPTIDE_MEASUREMENT {
        varchar visit_id PK
        integer peptide_id PK
        double peptide_abundance
    }

    TEST_PATIENT ||--o{ TEST_VISIT : "has"
    TEST_VISIT ||--o{ TEST_PROTEIN_MEASUREMENT : "contains"
    TEST_VISIT ||--o{ TEST_PEPTIDE_MEASUREMENT : "contains"
    TEST_VISIT ||--o{ TEST_TARGET : "declares"

    TEST_PATIENT {
        integer patient_id PK
    }
    TEST_VISIT {
        varchar visit_id PK
        integer patient_id FK
        smallint visit_month
        smallint group_key
    }
    TEST_PROTEIN_MEASUREMENT {
        varchar visit_id PK
        char uniprot_id PK
        double npx
    }
    TEST_PEPTIDE_MEASUREMENT {
        varchar visit_id PK
        char uniprot_id PK
        varchar peptide_sequence PK
        double peptide_abundance
    }
    TEST_TARGET {
        varchar row_id PK
        varchar visit_id FK
        varchar updrs_test
    }

    LOAD_RUN ||--o{ LOAD_AUDIT : "audits"
    LOAD_RUN ||--o{ REJECTED_ROW : "explains"
    LOAD_RUN {
        serial load_run_id PK
        timestamptz started_at
        timestamptz finished_at
        varchar source
        varchar status
        text detail
    }
    LOAD_AUDIT {
        bigserial load_audit_id PK
        integer load_run_id FK
        varchar table_name
        varchar source_file
        integer rows_read
        integer rows_loaded
        integer rows_rejected
        integer rows_skipped
    }
    REJECTED_ROW {
        bigserial rejected_row_id PK
        integer load_run_id FK
        varchar source_file
        integer row_number
        text reason
        jsonb raw_row
    }
```

The two clusters (training tables and `test_*` tables) are intentionally
disconnected: there is no foreign key from any `test_*` table to a training
table, which is what prevents target leakage by construction.

## 2. Cardinalities in words

| Relationship | Cardinality | Meaning |
|---|---|---|
| `patient` → `visit` | 1 : 0..N | A patient may have zero or more visits; every visit belongs to exactly one patient |
| `visit` → `clinical_measurement` | 1 : 0..1 | A visit has at most one clinical record; 46 visits have none (45 biomarker-only visits plus `36229_0`) |
| `visit` → `protein_measurement` | 1 : 0..N | A visit has between 0 and 227 protein measurements (1,068 of 4,883 visits have any) |
| `protein` → `protein_measurement` | 1 : 0..N | Each of the 227 proteins is measured at many visits |
| `protein` → `peptide` | 1 : 0..N | A protein contains many peptides (1 to 49 per protein; median 2, mean 4.3) |
| `peptide` → `peptide_measurement` | 1 : 0..N | Each peptide is measured at many visits |
| `visit` → `peptide_measurement` | 1 : 0..N | A visit has 0..968 peptide measurements |
| `test_patient` → `test_visit` | 1 : 0..N | 2 test patients, 4 test visits |
| `test_visit` → `test_target` | 1 : 0..N | Each of the 4 test visits declares 4 targets (one per UPDRS part) |
| `load_run` → `load_audit` | 1 : 0..N | One audit row per loaded table per run |
| `load_run` → `rejected_row` | 1 : 0..N | Rejected rows of that run (currently none) |

## 3. Why the "event" table is `visit`

The dataset is longitudinal: the same patient is measured at several months
and each month produces one clinical record, one NPX vector and one peptide
vector. `visit` is therefore the hub of the model. Both measurement tables
are *binary facts* keyed by `(visit, feature)`; they avoid the repeating
groups that a flat CSV has (227 protein columns per row).

## 4. Identifier choices

* `patient_id` comes from the dataset and is stable; it is used directly as
  the primary key.
* `visit_id` comes from the dataset as a string. It is kept as the primary
  key because it is referenced by every source file, and
  `UNIQUE (patient_id, visit_month)` records the natural key it encodes.
* `uniprot_id` is the natural key of `protein`.
* `peptide_id` is a surrogate key because `peptide_sequence` alone is not
  unique across proteins; `(uniprot_id, peptide_sequence)` is enforced
  unique.
* `load_run_id`, `load_audit_id` and `rejected_row_id` are surrogates for
  audit rows, where no natural key exists.
