# Performance Assessment

Measurements were taken on the loaded database (PostgreSQL 16 in Docker,
1,229,041 data rows) with `EXPLAIN (ANALYZE, BUFFERS)` and `\timing`. These are
single-run measurements on a local machine, not a benchmark; they are sufficient
to justify the current design and to show which indexes are used.

## 1. Representative query timings

| Query | Rows touched / returned | Measured execution time | Access path |
|---|---|---:|---|
| Cohort summary view (2 rows) | 1.2 M fact rows aggregated once per layer | 12.6 ms warm; 3.59 s first cold call | Sequential scans + hash aggregates, one pass per fact table |
| UPDRS III by visit month (17 rows) | 4,883 visits + 2,590 clinical rows | 7.5 ms | Hash joins, sequential scans |
| Progression view grouped by patient (248 rows) | 4,593 scored visits | 7.3 ms | Hash joins + hash aggregate |
| `clinical_biomarker_view` top 50 | 4,593 visits + 1.2 M fact rows | 185 ms | One aggregate per fact table, then joins |
| Query 23 visit-level tertiles (227 proteins) | 232,741 measurements | 214 ms | Hash join after a 4,808-row visit tertile sort |
| One protein across all visits | 1,113 measurements | **0.3 ms** | `Index Only Scan` on `idx_protein_measurement_uniprot` |

## 2. Index evidence

`EXPLAIN` for `SELECT … FROM protein_measurement WHERE uniprot_id='O15240'`
uses `idx_protein_measurement_uniprot` and performs an **index-only scan**
(0 heap fetches). This is the access pattern used by every protein association
analysis, so the index is justified.

The primary keys cover the other common directions:

- `(visit_id, uniprot_id)` — all proteins at one visit.
- `(visit_id, peptide_id)` — all peptides at one visit.
- `UNIQUE (patient_id, visit_month)` — a patient's visits in month order.

`idx_peptide_uniprot` supports aggregating peptides to a parent protein.
The test-side and audit indexes mirror real lookup patterns and are small.

## 3. Changes made from the earlier version

The original `cohort_summary_view` joined `visit`, `clinical_measurement`,
`protein_measurement` and `peptide_measurement` before aggregating, producing a
very large intermediate (the first cold execution took seconds and dominated the
test suite). It was rewritten with one pre-aggregated CTE per layer. The view
now returns the same two cohort rows in **12.6 ms warm / 3.59 s cold**; the cold
cost is almost entirely the 981,834-row peptide scan.

No materialized view was added. The largest analytical query tested (query 23)
runs in ~214 ms, and the heaviest view in ~185 ms; a materialized view would add
refresh complexity without a demonstrated user-facing need. Partitioning is not
justified at 1.2 M rows.

## 4. What was not measured

- Concurrent-user throughput (the project is single-writer).
- Performance after a much larger incremental load.
- Performance on different hardware or a cold OS page cache.

Those are production concerns outside the scope of this dataset.
