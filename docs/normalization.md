# Normalization

This document demonstrates the normal form of each table rather than
asserting it. Definitions used:

* **1NF** — every attribute holds a single atomic value; no repeating groups
  and no multivalued cells.
* **2NF** — 1NF, and every non-prime attribute is fully functionally
  dependent on every candidate key (no partial dependency).
* **3NF** — 2NF, and for every non-trivial FD `X → A`, either `X` is a
  superkey or `A` is prime (the formal condition, which is weaker than
  "no transitive dependency").
* **BCNF** — for every non-trivial FD `X → A`, `X` is a superkey.

## 1. Starting point: the flat CSV

One row of `train_clinical_data.csv` looks like:

```text
visit_id, patient_id, visit_month, updrs_1, updrs_2, updrs_3, updrs_4, medication
1001_0,   1001,       0,           3,        8,        22,       NULL,       On
```

and one row of `train_proteins.csv`:

```text
visit_id, visit_month, patient_id, UniProt, NPX
1001_0,   0,           1001,       O15240,  136841.5
```

A single wide table holding all 227 proteins and 968 peptides per visit would
have ~1,200 columns, almost all of them NULL for any given row. That is a
repeating group, so it is not even in 1NF. The schema splits it.

## 2. 1NF

| Table | Argument |
|---|---|
| `patient` | One value per attribute (`cohort` is a single label, not a list) |
| `visit` | One patient, one month per row |
| `clinical_measurement` | Four separate columns instead of a `scores` array; each is a single number |
| `protein`, `peptide` | One accession / one sequence per row; the sequence string is a scalar, not a set |
| `protein_measurement`, `peptide_measurement` | One value (`npx`, `peptide_abundance`) per (visit, feature) |
| `test_*` | Same structure as their training counterparts |
| audit tables | `raw_row` is a single `JSONB` document; `reason` is one string |

The only value that could be mistaken for a multivalue cell is
`rejected_row.raw_row`. It is a single document describing one rejected row,
not a repeating group of measurements, and it is not queried as a relation.

The peptide sequence contains annotations such as `C(UniMod_4)`. That is one
atomic string describing one modified residue, not a list of values.

**Result: every table is in 1NF.**

## 3. 2NF

2NF only becomes interesting when a candidate key is composite. The composite
keys here are:

| Table | Candidate key | Non-prime attributes | Partial dependency? |
|---|---|---|---|
| `protein_measurement` | `(visit_id, uniprot_id)` | `npx` | No — `npx` changes if either the visit or the protein changes, so it depends on the whole key |
| `peptide_measurement` | `(visit_id, peptide_id)` | `peptide_abundance` | No — same argument |
| `test_protein_measurement` | `(visit_id, uniprot_id)` | `npx` | No |
| `test_peptide_measurement` | `(visit_id, uniprot_id, peptide_sequence)` | `peptide_abundance` | No |
| `visit` | `(patient_id, visit_month)` (also `visit_id`) | — (all attributes are prime or the key itself) | No |
| all other tables | single-column key | — | 2NF is implied by 1NF for single-attribute keys |

Could `patient_id` be stored in `protein_measurement`? The CSV does contain
it, and `visit_id → patient_id` holds. Storing it would create a partial
dependency `visit_id → patient_id` on part of the key `(visit_id,
uniprot_id)`, violating 2NF **and** duplicating data already reachable
through `visit`. The loader therefore drops `patient_id` and `visit_month`
from both measurement files and keeps only `(visit_id, feature, value)`.

**Result: every table is in 2NF.**

## 4. 3NF

Check every non-trivial FD whose determinant is not a superkey:

| Table | FD under scrutiny | Determinant a superkey? | Right side prime? | 3NF? |
|---|---|---|---|---|
| `visit` | `visit_id → patient_id, visit_month` | yes (`visit_id` is a key) | — | yes |
| `visit` | `(patient_id, visit_month) → visit_id` | yes (unique) | — | yes |
| `peptide` | `peptide_id → uniprot_id, peptide_sequence` | yes | — | yes |
| `peptide` | `(uniprot_id, peptide_sequence) → peptide_id` | yes (unique) | — | yes |
| `clinical_measurement` | `visit_id → on_medication` | yes | — | yes |
| measurement tables | `(visit, feature) → value` | yes | — | yes |
| `patient` | `patient_id → cohort` | yes | — | yes |

Two tempting "transitive" candidates are worth discussing explicitly:

1. **`visit_id → patient_id`** looks transitive because `visit_id` also
   determines `visit_month`, which with `patient_id` forms the natural key.
   Formally, `visit_id` is a candidate key, so the FD satisfies BCNF. In
   substance `patient_id` is the visit's owner, i.e. an entity attribute of
   `visit`, not a duplicated description of the patient. The patient's
   descriptive attribute (`cohort`) is stored only in `patient`. Removing
   `patient_id` from `visit` would make the relationship unrepresentable.
2. **`visit_id → visit_month`** holds because the identifier encodes the
   month. `visit_month` is nevertheless the attribute every longitudinal
   query filters and sorts on, and a `SMALLINT` is far cheaper to index than
   a substring of a `VARCHAR`. Because `visit_id` is a key, this is still
   3NF/BCNF; the encoding is protected by a format CHECK, validator checks
   and a test (`test_visit_id_encodes_patient_and_month`).

What the schema does **not** do is store redundant descriptors: the protein
table holds no name or gene, because the dataset has none; the clinical table
holds no patient id; the measurement tables hold no month.

**Result: every table is in 3NF.**

## 5. BCNF

Every non-trivial FD in section 2 has a candidate key on its left side:

* `patient`: `{patient_id}`.
* `visit`: both `{visit_id}` and `{patient_id, visit_month}` are keys, and
  the two FDs between them are the only ones.
* `clinical_measurement`: `{visit_id}`.
* `protein`: no non-trivial FD.
* `protein_measurement`: `{visit_id, uniprot_id}`.
* `peptide`: both `{peptide_id}` and `{uniprot_id, peptide_sequence}`.
* `peptide_measurement`: `{visit_id, peptide_id}`.
* `test_*`: analogous keys.
* audit tables: surrogate key plus "the run owns the row"; `load_run_id` is
  not a key of `load_audit`, but no non-key attribute depends on it either —
  `table_name`, counts and `source_file` depend on the audit row itself. The
  new `UNIQUE (load_run_id, table_name, source_file)` is a candidate key, not
  a violation: it determines the audit row and no non-prime attribute.

There is no FD whose determinant is a proper subset of a key that is not also
a key. BCNF therefore holds for every table.

**Result: the schema is in BCNF.**

## 6. Deliberate, documented trade-offs

| Decision | Normal-form cost | Benefit | Mitigation |
|---|---|---|---|
| `visit_month` stored although derivable from `visit_id` | none formally (determinant is a key) | typed, indexable, sortable time axis | format CHECK + validator + test |
| `cohort` stored on `patient` rather than in a `cohort` lookup table | none (determinant is a key); a lookup table would be more "textbook" | one small VARCHAR instead of a join for every cohort filter | CHECK restricts values; `cohort_summary_view` groups on it |
| Surrogate `peptide_id` alongside the natural key | extra column and index | measurement table stores a 4-byte integer instead of a 128-byte string 981,834 times | natural key enforced `UNIQUE` |
| `on_medication` boolean instead of the raw `On`/`Off` string | none | direct filtering, smaller storage | loaded from the raw value, not inferred |
| Totals (`updrs_total`, `updrs_total_1_3`) exposed in a view rather than stored | none | no stale derived column; NULL semantics stay correct | computed in `sql/06_views.sql` |

## 7. Why not an EAV table for measurements?

A single `measurement(visit_id, feature_type, feature_id, value)` table would
be "fully normalised" but would collapse the distinct types of `npx`
(protein) and `peptide_abundance` (peptide), force every query through a
type discriminator, and prevent the foreign keys to `protein` and `peptide`.
Two typed fact tables keep referential integrity and let the planner use the
composite primary keys. This is a standard star-like design: small dimension
tables plus typed fact tables.
