-- =====================================================================
-- 04_indexes.sql
-- Indexes are chosen from the access patterns actually used by the
-- research queries and views; each one is listed with the query shape it
-- supports. PostgreSQL already indexes every PRIMARY KEY and UNIQUE
-- constraint, so those columns are not repeated here.
-- =====================================================================

-- "all visits for a patient", "UPDRS trajectory per patient"
-- (the UNIQUE (patient_id, visit_month) index already covers this, so no
-- additional index is created - documented here to show it was checked).

-- "all measurements at one visit, ordered by protein" is covered by the
-- primary key (visit_id, uniprot_id). The reverse direction - "one protein
-- across all visits" - is the common biomarker query and needs its own
-- index.
CREATE INDEX IF NOT EXISTS idx_protein_measurement_uniprot
    ON protein_measurement (uniprot_id);

-- Peptide look-ups by protein (used when aggregating peptide abundance to
-- protein level and when listing peptides of a candidate biomarker).
CREATE INDEX IF NOT EXISTS idx_peptide_uniprot
    ON peptide (uniprot_id);

-- "all peptides measured at one visit" is covered by the primary key
-- (visit_id, peptide_id); "one peptide across visits" is a biomarker query.
CREATE INDEX IF NOT EXISTS idx_peptide_measurement_peptide
    ON peptide_measurement (peptide_id);

-- Test split mirrors the training access pattern.
CREATE INDEX IF NOT EXISTS idx_test_protein_measurement_uniprot
    ON test_protein_measurement (uniprot_id);

CREATE INDEX IF NOT EXISTS idx_test_peptide_measurement_sequence
    ON test_peptide_measurement (peptide_sequence);

-- Audit look-ups when investigating a failed load.
CREATE INDEX IF NOT EXISTS idx_load_audit_run
    ON load_audit (load_run_id);

CREATE INDEX IF NOT EXISTS idx_rejected_row_run
    ON rejected_row (load_run_id);

-- Supporting statistics for the planner (run after the first load).
-- ANALYZE is executed by scripts/load_dataset.py at the end of a load.
