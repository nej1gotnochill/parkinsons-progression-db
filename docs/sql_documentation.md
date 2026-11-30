# SQL Documentation

## 1. Script order

| Script | Purpose | How to run |
|---|---|---|
| `01_create_database.sql` | Create the database and (optionally) the role. Documented for completeness; the Python initialiser does it automatically. | `psql -f sql/01_create_database.sql` |
| `02_create_tables.sql` | 15 tables | `python -m scripts.initialize_database` |
| `03_constraints.sql` | Foreign keys, unique keys, CHECK constraints | same |
| `04_indexes.sql` | Indexes for the research access patterns | same |
| `05_load_data.sql` | Pure-psql `\copy` load path with staging tables | `psql -f sql/05_load_data.sql` from the project root |
| `06_views.sql` | 6 views | `python -c "from src.database.connection import run_sql_file; run_sql_file('sql/06_views.sql')"` |
| `07_crud_operations.sql` | CRUD examples inside `BEGIN … ROLLBACK` | `psql -f sql/07_crud_operations.sql` |
| `08_research_queries.sql` | 25 numbered research queries | `python -m scripts.run_sql_queries` |

Scripts 02–04 must run in that order. `initialize_database.py --reset` drops
the project tables and replays them.

**Important:** dropping the tables with `CASCADE` also drops the views.
After a `--reset` + reload, re-apply `06_views.sql` before running the
queries (the test `test_all_views_exist` fails loudly if this is forgotten).

## 2. The 25 research queries

Every query was executed against the loaded database; the runner reports
`25/25 queries executed successfully`. The library deliberately covers each
required SQL feature at least once.

**Population definition.** Queries 7–9, 18 and 21–22 are research queries
restricted to `cohort = 'train_clinical'` (248 patients), matching the Python
research modules. Queries 1–6, 10, 13–14 and 17 are database browse/CRUD
demonstrations over all cohorts; they are labelled as such because mixing the
supplemental cohort into a research estimate would be wrong. Queries 11–12,
15–16, 19–20 and 23–24 use the protein/peptide fact tables, which only exist
for the training cohort by construction.

| # | Question | SQL features actually used |
|---|---|---|
| 1 | All patients | `SELECT`, `ORDER BY` |
| 2 | Patient details for one `patient_id` | `WHERE`, `GROUP BY`, `COUNT`, `MIN`/`MAX` (no `LIMIT`) |
| 3 | All visits for one patient | `WHERE`, `ORDER BY` |
| 4 | All clinical measurements | single-table `SELECT`, `ORDER BY` (no join) |
| 5 | Protein NPX for the visits of patient 55 | `INNER JOIN`, `WHERE`, `ORDER BY` (no `LIMIT`) |
| 6 | Peptide measurements for the first visit of patient 55 | three-table `JOIN` |
| 7 | Patients with the highest UPDRS III scores | cohort filter, `GROUP BY`, `ORDER BY … DESC`, `LIMIT` |
| 8 | Average UPDRS per part with sample sizes | CTE, `UNION ALL`, `COUNT`, `AVG`, `MIN`/`MAX` |
| 9 | Average UPDRS III by visit month | cohort filter, `GROUP BY`, `AVG`, `STDDEV_SAMP` |
| 10 | Number of visits per patient | `GROUP BY`, `HAVING`, `ORDER BY`, `LIMIT` |
| 11 | Protein measurements per protein | `GROUP BY`, `COUNT`, `ORDER BY`, `LIMIT` |
| 12 | Peptide measurements per protein | joins, `GROUP BY`, `COUNT(DISTINCT)` |
| 13 | Patients and their visits | `INNER JOIN`, `ORDER BY`, `LIMIT` |
| 14 | Visits with their clinical measurements | `LEFT JOIN` (keeps unscored visits), `LIMIT` |
| 15 | Clinical scores joined to protein abundance | CTE, join, `GROUP BY`, `AVG` |
| 16 | Clinical scores joined to peptide abundance | CTE, three-table join, `AVG` |
| 17 | Combined patient + clinical + biomarker information | view query, `WHERE`, `ORDER BY`, `LIMIT` |
| 18 | Patients whose mean UPDRS III exceeds the patient-level benchmark | cohort filter, `GROUP BY`, `HAVING`, nested scalar subquery |
| 19 | Proteins with mean abundance above the average protein mean | CTE + scalar subquery in `WHERE` |
| 20 | Peptides with mean abundance above the average peptide mean | CTE + join + scalar subquery in `WHERE` |
| 21 | Patient-wise UPDRS progression (first vs last visit) | CTE, `ROW_NUMBER`, `COUNT` window, `FIRST_VALUE`/`LAST_VALUE`, cohort filter |
| 22 | Progression rate in points per month and per year | CTE, window functions, `NULLIF` division, cohort filter |
| 23 | Protein abundance by UPDRS III severity tertile | visit-level `NTILE` CTE, join, `GROUP BY`, `FILTER` aggregates |
| 24 | Peptide abundance by UPDRS III severity tertile | visit-level `NTILE` CTE, join, `GROUP BY`, `FILTER` |
| 25 | Patients with missing biomarker observations | correlated `NOT EXISTS`, `COUNT … FILTER`, `HAVING` |

Every documented feature above is present in the corresponding query. Two
earlier claims were removed because they were not true of the SQL: query 22
does **not** use `LAG` (the `updrs_progression_view` does), and query 23 does
**not** use `PERCENTILE_CONT` (the progression interval query in Python does).

`src/database/queries.py` splits the file on `-- QUERY n: title` markers, so
each query can be executed and reported independently.

Query 22 originally referenced a `months_observed` column that did not exist
in the CTE; it was rewritten to compute
`(last_month - first_month)` explicitly and now returns the same rate in
points per month and per year.

## 3. Views

| View | Example usage |
|---|---|
| `patient_visit_history` | `SELECT * FROM patient_visit_history WHERE patient_id = 55 ORDER BY visit_month;` — one row per visit with totals |
| `updrs_progression_view` | `SELECT cohort, visit_month, months_elapsed, updrs_change_per_month FROM updrs_progression_view WHERE patient_id = 55 ORDER BY visit_month;` — visit-to-visit change using real months; includes `cohort` so research queries can filter the training population |
| `protein_measurement_view` | `SELECT uniprot_id, npx, updrs_total_1_3, on_medication FROM protein_measurement_view WHERE visit_id = '55_0';` — same-visit protein + clinical + medication state |
| `peptide_measurement_view` | `SELECT peptide_sequence, peptide_abundance, on_medication FROM peptide_measurement_view WHERE patient_id = 55 LIMIT 20;` |
| `clinical_biomarker_view` | `SELECT visit_id, updrs_total_1_3, n_proteins, n_peptides FROM clinical_biomarker_view WHERE patient_id = 55;` |
| `cohort_summary_view` | `SELECT * FROM cohort_summary_view;` — returns 2 rows: 248 train patients / 771 supplemental patients |

Design rule shared by all views: a total is `NULL` when any component is
missing. In particular `updrs_total` includes part IV (missing in ~41 % of
visits) and is therefore `NULL` far more often than `updrs_total_1_3`, which
is the primary outcome of the research component.

## 4. CRUD operations

### SQL (`sql/07_crud_operations.sql`)

The file demonstrates, inside one `BEGIN … ROLLBACK`:

1. `INSERT INTO patient` — new participant.
2. `INSERT INTO visit` — a visit for that participant.
3. `INSERT INTO clinical_measurement` — scores, with `NULL` for an
   unrecorded part.
4. `INSERT INTO protein_measurement` — guarded by `EXISTS` so the foreign key
   cannot fail if the protein is absent.
5. `SELECT` from `patient_visit_history` — read path.
6. `UPDATE patient` and `UPDATE visit` — valid modifications.
7. `DELETE FROM patient` — cascades to the visit and its measurements;
   the following `SELECT` shows zero remaining visits.
8. `ROLLBACK` — the database is unchanged.

Comment lines at the end show the two errors the constraints produce on
purpose: deleting a `protein` row that has measurements (`RESTRICT`) and
inserting a duplicate `(patient_id, visit_month)` (`UNIQUE`).

### Python (`src/database/crud.py`)

| Function | Behaviour |
|---|---|
| `create_patient(patient_id, cohort)` | Parameterized insert, returns `CrudResult(ok, message, data)` |
| `create_visit(visit_id, patient_id, visit_month)` | FK-enforced insert |
| `create_measurement(...)` | Upsert on `visit_id` (`ON CONFLICT … DO UPDATE`) |
| `read_patient(patient_id)` | Single-row read |
| `read_visit_history(patient_id)` | Ordered visit history from the view |
| `read_biomarkers(visit_id)` | First 50 protein and peptide rows of a visit |
| `update_patient_cohort`, `update_visit_month` | Updates that report the affected-row count |
| `delete_visit`, `delete_patient` | Deletes that rely on `ON DELETE CASCADE` |

Every function opens its own connection, uses `conn.transaction()` and
parameter placeholders (`%s`). Failures are returned as
`CrudResult(ok=False, message=...)` rather than raised, so a script can react
without a partially applied change. `tests/test_queries.py` exercises the
full create → read → update → delete cycle and asserts that a duplicate
primary key is refused.

## 5. Safe psql loading

`sql/05_load_data.sql` uses `\copy` (client-side) with relative paths, so it
**must** be run from the project root:

```bash
docker cp sql/05_load_data.sql ppdb-postgres:/tmp/05_load_data.sql
docker cp data/raw ppdb-postgres:/tmp/data/raw
docker exec ppdb-postgres psql -U pd_user -d parkinsons_progression -f /tmp/05_load_data.sql
```

On Git Bash, `MSYS2_ARG_CONV_EXCL='*'` must prefix a `docker exec` command
that contains a `/tmp/...` path, otherwise the path is rewritten to a Windows
path. This was the cause of a failed first attempt during development.

The script was verified in a scratch database (`parkinsons_sqlcheck`) and
produced the same counts as the Python loader. The Python path is the
supported one because it validates rows, records rejects and writes the
audit trail.

## 6. Useful ad-hoc queries

```sql
-- visits with clinical scores but no protein measurements
SELECT count(*) FROM visit v
JOIN clinical_measurement c ON c.visit_id = v.visit_id
WHERE NOT EXISTS (SELECT 1 FROM protein_measurement p
                  WHERE p.visit_id = v.visit_id);

-- per-patient visit span in months
SELECT patient_id, max(visit_month) - min(visit_month) AS span_months,
       count(*) AS visits
FROM visit GROUP BY patient_id ORDER BY span_months DESC LIMIT 10;

-- the 46 visits without a clinical record
SELECT v.visit_id, v.visit_month,
       (SELECT count(*) FROM protein_measurement p WHERE p.visit_id = v.visit_id)
           AS n_proteins
FROM visit v
WHERE NOT EXISTS (SELECT 1 FROM clinical_measurement c
                  WHERE c.visit_id = v.visit_id)
ORDER BY v.visit_id;
```
