-- =====================================================================
-- 05_load_data.sql
-- Pure-SQL loading path for a psql user (the Python loader in
-- src/database/loader.py is the primary, audited path; this script
-- produces the same database contents).
--
-- Run from the PROJECT ROOT so the relative paths resolve:
--   psql -h localhost -p 5432 -U pd_user -d parkinsons_progression \
--        -f sql/05_load_data.sql
--
-- Notes
--  * CSV mode treats an empty field as NULL, which preserves missing
--    UPDRS values instead of turning them into 0.
--  * Rows are loaded into staging tables first, then transformed, so the
--    mapping (On/Off -> boolean, visit_id -> visit) is explicit.
--  * The script truncates the data tables first: it is safe to rerun.
-- =====================================================================

\set ON_ERROR_STOP on

BEGIN;

TRUNCATE TABLE peptide_measurement, peptide, protein_measurement, protein,
    clinical_measurement, visit, patient,
    test_peptide_measurement, test_protein_measurement, test_visit,
    test_patient, test_target
    RESTART IDENTITY CASCADE;

-- ---------------------------------------------------------------------
-- Staging tables that mirror the CSV headers exactly
-- ---------------------------------------------------------------------
CREATE TEMP TABLE stage_clinical (
    visit_id        TEXT,
    patient_id      INTEGER,
    visit_month     INTEGER,
    -- NUMERIC, because supplemental_clinical_data.csv stores whole scores
    -- with a decimal point ("5.0"); they are cast to SMALLINT on insert.
    updrs_1         NUMERIC,
    updrs_2         NUMERIC,
    updrs_3         NUMERIC,
    updrs_4         NUMERIC,
    medication      TEXT
) ON COMMIT DROP;

CREATE TEMP TABLE stage_proteins (
    visit_id        TEXT,
    visit_month     INTEGER,
    patient_id      INTEGER,
    uniprot         TEXT,
    npx             DOUBLE PRECISION
) ON COMMIT DROP;

CREATE TEMP TABLE stage_peptides (
    visit_id            TEXT,
    visit_month         INTEGER,
    patient_id          INTEGER,
    uniprot             TEXT,
    peptide             TEXT,
    peptide_abundance   DOUBLE PRECISION
) ON COMMIT DROP;

CREATE TEMP TABLE stage_test_targets (
    visit_id        TEXT,
    visit_month     INTEGER,
    patient_id      INTEGER,
    updrs_test      TEXT,
    row_id          TEXT,
    group_key       INTEGER
) ON COMMIT DROP;

CREATE TEMP TABLE stage_test_proteins (
    visit_id        TEXT,
    visit_month     INTEGER,
    patient_id      INTEGER,
    uniprot         TEXT,
    npx             DOUBLE PRECISION,
    group_key       INTEGER
) ON COMMIT DROP;

CREATE TEMP TABLE stage_test_peptides (
    visit_id            TEXT,
    visit_month         INTEGER,
    patient_id          INTEGER,
    uniprot             TEXT,
    peptide             TEXT,
    peptide_abundance   DOUBLE PRECISION,
    group_key           INTEGER
) ON COMMIT DROP;

\copy stage_clinical FROM 'data/raw/train_clinical_data.csv' CSV HEADER
\copy stage_proteins FROM 'data/raw/train_proteins.csv' CSV HEADER
\copy stage_peptides FROM 'data/raw/train_peptides.csv' CSV HEADER
\copy stage_test_targets FROM 'data/raw/test.csv' CSV HEADER
\copy stage_test_proteins FROM 'data/raw/test_proteins.csv' CSV HEADER
\copy stage_test_peptides FROM 'data/raw/test_peptides.csv' CSV HEADER

-- The supplemental clinical file adds patients that do not exist in
-- train_clinical; load it into its own staging table with its cohort tag.
CREATE TEMP TABLE stage_supplemental (
    visit_id        TEXT,
    patient_id      INTEGER,
    visit_month     INTEGER,
    updrs_1         NUMERIC,
    updrs_2         NUMERIC,
    updrs_3         NUMERIC,
    updrs_4         NUMERIC,
    medication      TEXT
) ON COMMIT DROP;

\copy stage_supplemental FROM 'data/raw/supplemental_clinical_data.csv' CSV HEADER

-- ---------------------------------------------------------------------
-- 1. patient
-- ---------------------------------------------------------------------
INSERT INTO patient (patient_id, cohort)
SELECT DISTINCT patient_id, 'train_clinical'
FROM stage_clinical
UNION
SELECT DISTINCT patient_id, 'supplemental_clinical'
FROM stage_supplemental;

-- ---------------------------------------------------------------------
-- 2. visit : clinical visits plus biomarker-only visits
-- ---------------------------------------------------------------------
INSERT INTO visit (visit_id, patient_id, visit_month)
SELECT visit_id, patient_id, visit_month FROM stage_clinical
UNION
SELECT visit_id, patient_id, visit_month FROM stage_supplemental
UNION
SELECT visit_id, patient_id, visit_month FROM stage_proteins
UNION
SELECT visit_id, patient_id, visit_month FROM stage_peptides;

-- ---------------------------------------------------------------------
-- 3. clinical_measurement (On/Off -> boolean, missing stays NULL)
-- ---------------------------------------------------------------------
INSERT INTO clinical_measurement
    (visit_id, updrs_1, updrs_2, updrs_3, updrs_4, on_medication)
SELECT
    visit_id,
    updrs_1::smallint, updrs_2::smallint, updrs_3::smallint, updrs_4::smallint,
    CASE medication WHEN 'On' THEN TRUE WHEN 'Off' THEN FALSE END
FROM stage_clinical
WHERE COALESCE(updrs_1, updrs_2, updrs_3, updrs_4) IS NOT NULL;

INSERT INTO clinical_measurement
    (visit_id, updrs_1, updrs_2, updrs_3, updrs_4, on_medication)
SELECT
    visit_id,
    updrs_1::smallint, updrs_2::smallint, updrs_3::smallint, updrs_4::smallint,
    CASE medication WHEN 'On' THEN TRUE WHEN 'Off' THEN FALSE END
FROM stage_supplemental
WHERE COALESCE(updrs_1, updrs_2, updrs_3, updrs_4) IS NOT NULL;

-- ---------------------------------------------------------------------
-- 4. protein reference and protein measurements
-- ---------------------------------------------------------------------
INSERT INTO protein (uniprot_id)
SELECT DISTINCT uniprot FROM stage_proteins
UNION
SELECT DISTINCT uniprot FROM stage_peptides;

INSERT INTO protein_measurement (visit_id, uniprot_id, npx)
SELECT visit_id, uniprot, npx FROM stage_proteins;

-- ---------------------------------------------------------------------
-- 5. peptide reference and peptide measurements
-- ---------------------------------------------------------------------
INSERT INTO peptide (uniprot_id, peptide_sequence)
SELECT DISTINCT uniprot, peptide FROM stage_peptides;

INSERT INTO peptide_measurement (visit_id, peptide_id, peptide_abundance)
SELECT sp.visit_id, pep.peptide_id, sp.peptide_abundance
FROM stage_peptides sp
JOIN peptide pep
  ON pep.uniprot_id = sp.uniprot
 AND pep.peptide_sequence = sp.peptide;

-- ---------------------------------------------------------------------
-- 6. test split (kept in separate tables)
-- ---------------------------------------------------------------------
INSERT INTO test_patient (patient_id)
SELECT DISTINCT patient_id FROM stage_test_targets
UNION
SELECT DISTINCT patient_id FROM stage_test_proteins
UNION
SELECT DISTINCT patient_id FROM stage_test_peptides;

INSERT INTO test_visit (visit_id, patient_id, visit_month, group_key)
SELECT visit_id, patient_id, visit_month, group_key FROM stage_test_targets
UNION
SELECT visit_id, patient_id, visit_month, group_key FROM stage_test_proteins
UNION
SELECT visit_id, patient_id, visit_month, group_key FROM stage_test_peptides;

INSERT INTO test_protein_measurement (visit_id, uniprot_id, npx)
SELECT visit_id, uniprot, npx FROM stage_test_proteins;

INSERT INTO test_peptide_measurement
    (visit_id, uniprot_id, peptide_sequence, peptide_abundance)
SELECT visit_id, uniprot, peptide, peptide_abundance FROM stage_test_peptides;

INSERT INTO test_target (row_id, visit_id, updrs_test)
SELECT row_id, visit_id, updrs_test FROM stage_test_targets;

COMMIT;

ANALYZE;

-- Verification block (all counts are produced by the database itself).
SELECT 'patient' AS table_name, COUNT(*) AS rows FROM patient
UNION ALL SELECT 'visit', COUNT(*) FROM visit
UNION ALL SELECT 'clinical_measurement', COUNT(*) FROM clinical_measurement
UNION ALL SELECT 'protein', COUNT(*) FROM protein
UNION ALL SELECT 'protein_measurement', COUNT(*) FROM protein_measurement
UNION ALL SELECT 'peptide', COUNT(*) FROM peptide
UNION ALL SELECT 'peptide_measurement', COUNT(*) FROM peptide_measurement
UNION ALL SELECT 'test_patient', COUNT(*) FROM test_patient
UNION ALL SELECT 'test_visit', COUNT(*) FROM test_visit
UNION ALL SELECT 'test_protein_measurement', COUNT(*) FROM test_protein_measurement
UNION ALL SELECT 'test_peptide_measurement', COUNT(*) FROM test_peptide_measurement
UNION ALL SELECT 'test_target', COUNT(*) FROM test_target
ORDER BY table_name;
