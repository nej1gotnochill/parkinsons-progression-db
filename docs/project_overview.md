# Project Overview

**Parkinson's Disease Progression Analysis and Prediction**
*Database and Research components*

## 1. What the project is

A normalised PostgreSQL database and a reproducible statistical study of the
AMP-PD / Parkinson's Disease Progression Prediction dataset. The project
loads seven raw CSV files into a relational schema, validates every row,
keeps the test split physically separate, answers a library of 25 research
SQL queries, and performs longitudinal, protein, peptide and progression-rate
analyses in Python.

Two components are deliberately **out of scope**: a Streamlit interface and
a machine-learning prediction model. The schema and the research modules are
structured so both can be added later without redesign:

* every raw field the competition targets (`updrs_1` … `updrs_4`) is stored
  with its real type;
* the test split lives in its own tables with the same shape as the training
  data, and `test_target` lists the visit × UPDRS-part combinations that a
  model would have to predict;
* the research modules return tidy `pandas` DataFrames, which are exactly the
  inputs a feature-engineering step would consume.

## 2. Objectives

1. Design a normalised relational schema from the actual CSV structure
   (not from a guessed structure), with documented functional dependencies.
2. Implement the schema in PostgreSQL with primary keys, foreign keys,
   uniqueness, CHECK constraints, referential actions and indexes.
3. Build a reliable, idempotent, transactional CSV loading pipeline that
   rejects nothing silently.
4. Answer 25 research questions in SQL covering filtering, aggregation,
   joins, subqueries, CTEs and window functions.
5. Perform an honest statistical analysis of progression and biomarker
   associations, with multiple-testing correction, and report effect sizes
   and sample sizes next to every p-value.
6. Document decisions, limitations and reproduction steps so that another
   student can rebuild the project from scratch.

## 3. Headline numbers (computed from the dataset)

| Quantity | Value |
|---|---|
| Training patients | 248 |
| Supplemental patients (no overlap with training) | 771 |
| Distinct patients in the database | 1,019 |
| Distinct visits | 4,883 |
| Clinical measurement rows | 4,837 |
| Protein measurements | 232,741 |
| Peptide measurements | 981,834 |
| Distinct proteins (UniProt accessions) | 227 |
| Distinct peptides | 968 |
| Test patients / visits / rows | 2 / 4 / 16 |
| Total rows loaded | 1,229,041 |
| Rows rejected by validation | 0 |
| Rows deliberately skipped (no UPDRS score) | 1 |

## 4. Architecture

```text
data/raw/*.csv
      │
      ▼
scripts/profile_dataset.py ──► reports/tables/profiling_*.csv|json|md
      │
      ▼
src/database/validation.py  (row-level rules, rejected rows recorded)
      │
      ▼
src/database/loader.py      (persistent audit run; data transaction:
                             TRUNCATE → COPY → audit rows)
      │
      ▼
PostgreSQL 16  ─── sql/01…08 (schema, constraints, indexes, views, queries)
      │
      ├── scripts/run_sql_queries.py  (25/25 queries validated)
      │
      └── src/research/*.py ──► scripts/run_analysis.py
                                   ├── reports/figures/*.png
                                   └── reports/tables/*.csv
```

## 5. Component map

| Path | Responsibility |
|---|---|
| `sql/01_create_database.sql` | Database creation (documented, optional) |
| `sql/02_create_tables.sql` | 15 tables with types chosen from measured ranges |
| `sql/03_constraints.sql` | 13 foreign keys, 5 unique constraints, 19 CHECKs |
| `sql/04_indexes.sql` | Indexes justified by real access patterns |
| `sql/05_load_data.sql` | Pure-psql `\copy` load path (alternative to Python) |
| `sql/06_views.sql` | 6 reusable views |
| `sql/07_crud_operations.sql` | CRUD examples inside BEGIN/ROLLBACK |
| `sql/08_research_queries.sql` | 25 numbered research queries |
| `src/database/connection.py` | psycopg 3 + SQLAlchemy connection helpers |
| `src/database/validation.py` | Per-row validation and missingness reports |
| `src/database/loader.py` | Transactional full-refresh loader |
| `src/database/queries.py` | Parser/runner for the numbered query library |
| `src/database/crud.py` | Parameterized CRUD API used by the tests |
| `src/research/*.py` | Five domain analyses + sensitivity module + shared statistics helpers |
| `scripts/*.py` | Profiling, initialisation, loading, queries, analysis |
| `tests/*.py` | 73 validation, schema, audit, loader, integrity, query and CRUD tests |
| `notebooks/*.ipynb` | Guided exploration of each analysis layer |
| `reports/research_report.md` | Full written research report |
| `docs/performance.md` | Measured query timings and index evidence |

## 6. Design principles

* **No fabricated numbers.** Every figure and table in `docs/` and
  `reports/` comes from a script that was executed against the loaded
  database; the run log is `reports/tables/analysis_summary.json`.
* **Missing is NULL.** No UPDRS score, NPX value or medication state is
  imputed. Totals propagate NULL rather than silently dropping a component.
* **No leakage.** Training and test tables never share a foreign key, so a
  training query cannot accidentally join to a test row. All research uses
  `cohort = 'train_clinical'` only.
* **Nothing silently dropped.** Validation rejects rows with a reason; the
  loader writes them to `rejected_row` and to
  `data/processed/rejected_rows.csv`. One visit with no UPDRS score is
  *skipped*, not rejected, and its visit row is preserved.
* **Reproducible.** The loader is a full refresh inside one transaction plus
  a committed audit run, so re-running it returns the data to the same state
  and keeps the audit history.

## 7. How to run (short version)

```bash
cp .env.example .env          # set DB_PORT/DB_PASSWORD for your machine
docker compose -f docker/docker-compose.yml up -d
python -m scripts.initialize_database
python -m scripts.load_dataset
python -m scripts.run_sql_queries
python -m scripts.run_analysis
python -m pytest -q
```

The long version, including prerequisites and troubleshooting, is in the
repository `README.md`. The statistical results are in
`reports/research_report.md`.
