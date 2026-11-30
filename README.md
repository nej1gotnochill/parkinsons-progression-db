# Parkinson's Disease Progression Analysis and Prediction

**Database and Research components** — a normalised PostgreSQL database plus a
reproducible statistical study of MDS-UPDRS progression and its association
with plasma proteins and peptides.

> This repository implements the DBMS and Research parts of the project. A
> Streamlit interface and a machine-learning prediction model are **not**
> included; the schema and modules are structured so both can be added later
> (see [Future scope](#13-future-scope)).

---

## Table of contents

1. [Project overview](#1-project-overview)
2. [Objectives](#2-objectives)
3. [Features](#3-features)
4. [Technology stack](#4-technology-stack)
5. [Architecture](#5-architecture)
6. [ER diagram](#6-er-diagram)
7. [Database schema overview](#7-database-schema-overview)
8. [Dataset](#8-dataset)
9. [Installation](#9-installation)
10. [PostgreSQL setup](#10-postgresql-setup)
11. [Environment configuration](#11-environment-configuration)
12. [Running the project](#12-running-the-project)
13. [Results](#13-results)
14. [Testing](#14-testing)
15. [Limitations](#15-limitations)
16. [Future scope](#16-future-scope)
17. [Attribution](#17-attribution)

---

## 1. Project overview

The project loads seven CSV files from the Kaggle *AMP-PD Parkinson's Disease
Progression Prediction* competition into a normalised PostgreSQL schema,
validates every row, keeps the test split physically separate, and runs a
statistical study of disease progression.

Measured on the supplied dataset:

| Quantity | Value |
|---|---:|
| Patients (training / supplemental) | 248 / 771 |
| Visits | 4,883 |
| Clinical measurement rows | 4,837 |
| Protein measurements | 232,741 |
| Peptide measurements | 981,834 |
| Distinct proteins / peptides | 227 / 968 |
| Rows loaded | 1,229,041 |
| Rows rejected / skipped | 0 / 1 |
| SQL research queries | 25 (25/25 execute) |
| Automated tests | 73 (all pass) |

## 2. Objectives

1. Design a normalised schema from the actual CSV structure.
2. Implement it in PostgreSQL with keys, foreign keys, uniqueness, CHECK
   constraints, referential actions and justified indexes.
3. Build a validated, transactional, idempotent loading pipeline.
4. Answer 25 research questions in SQL (filtering, aggregation, joins,
   subqueries, CTEs, window functions).
5. Perform honest statistical analysis: Spearman correlations, FDR control,
   effect sizes, confidence intervals, progression rates.
6. Document every decision so another student can reproduce the project.

## 3. Features

* **15 tables, 6 views, 13 foreign keys, 5 unique constraints, 19 CHECK
  constraints.**
* **Row-level validation** with rejected rows written to `rejected_row` and
  `data/processed/rejected_rows.csv` — nothing is dropped silently.
* **Missing values preserved as NULL.** No imputation, no zero filling.
* **Leakage guard:** the `test_*` tables have no foreign key to any training
  table, and every research module filters `cohort = 'train_clinical'`.
* **Transactional full-refresh loader** using `COPY` (1.2 M rows in seconds),
  safe to re-run. A failed refresh rolls back the data snapshot but still
  records the failed run.
* **Persistent audit trail:** `load_run`, `load_audit` (with `rows_skipped`)
  and `rejected_row` are append-only across runs, so successes and failures
  remain inspectable.
* **25 documented SQL queries**, all executed successfully; research queries
  use the training cohort explicitly and severity tertiles are visit-level.
* **5 research modules + sensitivity module + orchestrator** producing 12
  figures and 22 result files (21 CSV tables + 1 JSON digest).
* **73 pytest tests** covering validation, schema, constraints, integrity,
  persistent audit, loader idempotency, SQL semantics, views and CRUD.
* **Patient-aware sensitivity analyses:** medication-restricted associations,
  patient-level aggregation and a patient-clustered bootstrap.
* **Pure-psql alternative load path** (`sql/05_load_data.sql`), verified in a
  scratch database.

## 4. Technology stack

| Layer | Tools |
|---|---|
| Database | PostgreSQL 16 (Docker image `postgres:16-alpine`) |
| Language | Python 3.12 |
| Data handling | pandas 2.2.2, numpy 2.5.2 |
| Database access | psycopg 3.3.4, SQLAlchemy 2.0.50, python-dotenv 1.0.1 |
| Statistics | SciPy 1.17.1, statsmodels 0.14.6 |
| Visualisation | matplotlib 3.9.0, seaborn 0.13.2 |
| Notebooks | JupyterLab, nbformat 5.10.4 |
| Testing | pytest 9.1.1 |

`requirements.txt` pins these versions.

## 5. Architecture

```text
data/raw/*.csv
   │
   ├─ scripts/profile_dataset.py ──► reports/tables/profiling_*
   │
   └─ src/database/validation.py ──► rejected rows (recorded, never dropped)
            │
            ▼
      src/database/loader.py  (audit run row committed first;
                               data transaction: TRUNCATE → COPY →
                               audit rows → success)
            │
            ▼
      PostgreSQL 16 ─── sql/02…04 schema, sql/06 views
            │
            ├─ scripts/run_sql_queries.py ──► 25/25 queries OK
            │
            └─ src/research/*.py ──► scripts/run_analysis.py
                                       ├─ reports/figures/*.png
                                       └─ reports/tables/*.csv
```

## 6. ER diagram

```mermaid
erDiagram
    PATIENT ||--o{ VISIT : has
    VISIT ||--o| CLINICAL_MEASUREMENT : records
    PROTEIN ||--o{ PROTEIN_MEASUREMENT : measured_in
    VISIT ||--o{ PROTEIN_MEASUREMENT : measured_at
    PROTEIN ||--o{ PEPTIDE : contains
    PEPTIDE ||--o{ PEPTIDE_MEASUREMENT : measured_in
    VISIT ||--o{ PEPTIDE_MEASUREMENT : measured_at

    PATIENT {
        integer patient_id PK
        varchar cohort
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
```

A separate, disconnected `test_patient` / `test_visit` /
`test_protein_measurement` / `test_peptide_measurement` / `test_target`
cluster holds the test split. The full diagram, including audit tables and all
attributes, is in [`docs/er_diagram.md`](docs/er_diagram.md).

## 7. Database schema overview

| Table | Rows | Purpose |
|---|---:|---|
| `patient` | 1,019 | Participant + cohort |
| `visit` | 4,883 | One row per patient-month |
| `clinical_measurement` | 4,837 | UPDRS parts I–IV and medication state |
| `protein` | 227 | UniProt accessions |
| `protein_measurement` | 232,741 | NPX per visit × protein |
| `peptide` | 968 | Peptide sequences per protein |
| `peptide_measurement` | 981,834 | Abundance per visit × peptide |
| `test_patient` | 2 | Test participants |
| `test_visit` | 4 | Test visits (`group_key` preserved) |
| `test_protein_measurement` | 453 | Test NPX |
| `test_peptide_measurement` | 2,057 | Test peptide abundance |
| `test_target` | 16 | Which UPDRS part to predict (no values) |
| `load_run` | 1 (fresh rebuild; grows with each run) | Loader execution history |
| `load_audit` | 13 per run | Per-table load counts, retained per run |
| `rejected_row` | 0 | Refused rows with reason and raw values |

Views: `patient_visit_history`, `updrs_progression_view`,
`protein_measurement_view`, `peptide_measurement_view`,
`clinical_biomarker_view`, `cohort_summary_view`.

Details: [`docs/relational_schema.md`](docs/relational_schema.md),
[`docs/data_dictionary.md`](docs/data_dictionary.md),
[`docs/normalization.md`](docs/normalization.md); measured timings are in
[`docs/performance.md`](docs/performance.md).

## 8. Dataset

Download the competition data from Kaggle (see
[`data/README.md`](data/README.md)) and place these files in `data/raw/`:

```text
train_clinical_data.csv
supplemental_clinical_data.csv
train_proteins.csv
train_peptides.csv
test.csv
test_proteins.csv
test_peptides.csv
```

The CSVs are **not** committed (size and competition terms). The profiling
outputs that describe them **are** committed.

## 9. Installation

```bash
git clone https://github.com/nej1gotnochill/parkinsons-progression-db.git
cd parkinsons-progression-db

python -m venv .venv
source .venv/bin/activate          # Windows Git Bash: source .venv/Scripts/activate
pip install -r requirements.txt
```

Requirements: Python ≥ 3.10, Docker (recommended) or a local PostgreSQL 14+,
and ~500 MB of free disk for the data and database.

## 10. PostgreSQL setup

### Option A — Docker (recommended)

```bash
docker compose -f docker/docker-compose.yml up -d
docker exec ppdb-postgres pg_isready -U pd_user -d parkinsons_progression
```

The compose file exposes PostgreSQL on host port **5433** and stores data in
`./pgdata` (ignored by git).

### Option B — local PostgreSQL

Create a role and database (adjust names to taste):

```sql
CREATE ROLE pd_user LOGIN PASSWORD 'change_me';
CREATE DATABASE parkinsons_progression OWNER pd_user;
```

Then set `DB_PORT=5432` in `.env`.

### Create the schema

```bash
python -m scripts.initialize_database
```

`--reset` drops the project tables and rebuilds them. **A reset drops the
views and the persistent audit history too** (because of `CASCADE`); re-apply
`sql/06_views.sql` and reload afterwards. Normal `load_dataset` runs do not
drop audit history.

## 11. Environment configuration

```bash
cp .env.example .env
```

`.env` (never committed):

```dotenv
DB_HOST=localhost
DB_PORT=5433
DB_NAME=parkinsons_progression
DB_USER=pd_user
DB_PASSWORD=change_me
DB_TEST_NAME=parkinsons_progression_test
DATA_RAW_DIR=data/raw
DATA_PROCESSED_DIR=data/processed
```

`src/config.py` reads these values with `python-dotenv`; no credential is
hard-coded anywhere.

## 12. Running the project

Run every command from the repository root.

### 12.1 Profile the raw data

```bash
python -m scripts.profile_dataset
```

Writes `reports/tables/profiling_files.csv`, `profiling_columns.csv`,
`profiling_keys.csv`, `profiling_relationships.csv`,
`profiling_summary.{json,md}`.

### 12.2 Create and load the database

```bash
python -m scripts.initialize_database
python -c "from src.database.connection import run_sql_file; run_sql_file('sql/06_views.sql')"
python -m scripts.load_dataset
```

Expected load summary:

```text
patient                          1,019     1,019     0     0
visit                            4,883     4,883     0     0
clinical_measurement             2,615     2,615     0     0
clinical_measurement             2,223     2,222     0     1
protein                            227       227     0     0
protein_measurement            232,741   232,741     0     0
peptide                            968       968     0     0
peptide_measurement            981,834   981,834     0     0
...
TOTAL                                  1,229,041     0     1
```

One supplemental visit (`36229_0`) has no UPDRS score: the patient and visit
are kept, no clinical measurement is written, and it is counted as
**skipped**, not rejected.

### 12.3 Execute the SQL scripts

```bash
python -m scripts.run_sql_queries          # all 25 queries
```

or with psql directly:

```bash
docker exec -i ppdb-postgres psql -U pd_user -d parkinsons_progression \
  < sql/07_crud_operations.sql        # safe: BEGIN … ROLLBACK
```

### 12.4 Run the research analysis

```bash
python -m scripts.run_analysis
```

Takes about 40 seconds and writes 12 figures to `reports/figures/`, 21 CSV
tables to `reports/tables/` and the digest
`reports/tables/analysis_summary.json`.

### 12.5 Explore the notebooks

```bash
jupyter lab
```

`notebooks/01_data_exploration.ipynb` … `05_biomarker_analysis.ipynb` follow
the same order as the modules and assume the database is loaded.

## 13. Results

Detailed results are in [`reports/research_report.md`](reports/research_report.md).
Headline findings:

* **Clinical:** 2,588 scored training visits; UPDRS I–III median 32
  (IQR 13–48), mean 33.27. Part IV is missing in 40.7 % of visits.
* **Progression:** all 248 patients have ≥ 3 visits; median slope
  **0.077 UPDRS points/month (0.93/year)**; 74.6 % positive; median interval
  between scored visits 6 months.
* **Proteins:** 127 of 227 associated with UPDRS I–III at q < 0.05 (100 at
  q < 0.01); strongest O15240, rho −0.234, q 2.94 × 10⁻¹².
* **Peptides:** 429 of 968 associated at q < 0.05; strongest
  P13521 | ALEYIENLR, rho −0.229, q 5.52 × 10⁻¹¹.
* **Candidates:** 556 features (127 proteins, 429 peptides); 495 inverse,
  61 positive. The top 10 candidate proteins differ between high and low
  severity tertiles at q < 0.05 (e.g. O15240 median NPX 91,385 vs 136,842).
* **Medication-state sensitivity:** the 1,308 scored visits with missing
  medication state have mean UPDRS I–III 20.73, versus 43.69 (On) and 49.67
  (Off). Restricting to the 450 known-state biomarker visits leaves 147
  patients and still yields 71/227 proteins and 285/968 peptides at q < 0.05.
* **Patient-aware sensitivity:** patient-level aggregation retains 60/227
  protein and 157/968 peptide associations at q < 0.05. A 500-replicate
  patient-clustered bootstrap for the 10 strongest proteins has 95% intervals
  that exclude zero for all 10 (e.g. O15240 rho −0.234, CI −0.341 to −0.132).
* **Progression interpretation:** paired 0→6-month change is median +4
  UPDRS points (n = 191), much larger than the whole-follow-up median slope
  of 0.077/month. The slope is a summary of the full linear fit, not a
  six-month biological rate.

Example figure:

![UPDRS over time](reports/figures/updrs_over_time.png)

## 14. Testing

```bash
python -m pytest -q
```

73 tests across seven test modules:

| File | Covers |
|---|---|
| `tests/test_validation.py` | Invalid visit ids, patient/month mismatches, UPDRS ranges, non-integral scores, NPX/abundance positivity, duplicate measurements, unknown proteins, empty peptides, medication values, test targets |
| `tests/test_schema.py` | Exact tables, views, PKs, 13 FKs, 5 UNIQUEs, 19 CHECKs, NOT NULLs, indexes and CHECK enforcement |
| `tests/test_data_integrity.py` | Row counts, orphans, duplicate keys, non-empty clinical rows, NULL preservation, visit-id encoding, test-split separation, NULL totals |
| `tests/test_audit.py` | Latest run success, 13 audit rows, counts reconcile, rejected-row linkage, history retained |
| `tests/test_loader.py` | Failed load recorded, previous snapshot survives, two full refreshes idempotent, audit history grows, fresh rejected CSV; runs in its own schema-only loader database |
| `tests/test_integrity_constraints.py` | Patient/visit/measurement cascade, protein RESTRICT, test-cluster cascade and uniqueness |
| `tests/test_queries.py` | All 25 execute plus semantic tests for queries 8, 11, 18, 21–25; CRUD round trip and visit-id update regression; isolated test database |

If PostgreSQL is unavailable or the database is not loaded, the suite skips
with a clear message instead of failing.

## 15. Known Limitations and Statistical Interpretation

Summarised here, expanded in [`docs/limitations.md`](docs/limitations.md):

* Observational, unadjusted, cross-sectional association analysis.
* Visit-level pairs are the primary analysis; they treat repeated visits as
  independent. Patient-level aggregation and a patient-clustered bootstrap
  are reported as sensitivity analyses, not as replacements.
* Medication state is missing non-randomly: the 1,308 scored visits with no
  recorded state have mean UPDRS I–III 20.73 vs 43.69 (On) and 49.67 (Off).
  The medication-restricted sensitivity analysis covers only 147 patients
  with 450 biomarker visits.
* Linear progression is an approximation. The cross-sectional monthly mean
  is not a longitudinal trajectory: visit composition changes, month 0 is
  compositionally different, and paired 0→6-month change (median +4 points)
  is much larger than the whole-follow-up median slope suggests. The slope is
  not a universal biological progression rate.
* The faster-vs-slower baseline comparison is mathematically coupled: baseline
  is part of the fitted slope. It is descriptive, not causal.
* No demographic covariates in the dataset and no causal adjustment.
* No prediction model and no use of the test split.
* No protein or peptide is a validated biomarker.

## 16. Future scope

* Streamlit dashboard over `patient_visit_history` and
  `clinical_biomarker_view`.
* A leakage-safe prediction model predicting future UPDRS from baseline
  clinical scores and protein features, evaluated only on the `test_*` tables.
* Store model outputs in a `test_prediction` table without touching training
  data.
* Incremental (rather than full-refresh) loading for very large cohorts.
* Partitioning of the measurement tables by visit month at production scale.
* Mixed-effects models for progression, which would correctly account for
  within-patient correlation.

## 17. Attribution

Dataset: Kaggle *Parkinson's Disease Progression Prediction* (AMP-PD), used
under the competition terms and not redistributed here. See
`reports/research_report.md` §16 for full references.

## Repository layout

```text
.
├── data/                  raw (git-ignored), processed, README
├── docker/                docker-compose.yml for PostgreSQL 16
├── docs/                  11 design and methodology documents
├── notebooks/             5 guided notebooks
├── reports/
│   ├── figures/           12 generated PNG figures
│   ├── tables/            21 analysis CSVs + JSON digest + profiling outputs
│   └── research_report.md
├── scripts/               profiling, init, load, queries, analysis
├── sql/                   01…08 SQL scripts
├── src/
│   ├── config.py
│   ├── database/          connection, validation, loader, queries, crud
│   └── research/          5 analysis modules + sensitivity + shared helpers
├── tests/                 73 pytest tests
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```
