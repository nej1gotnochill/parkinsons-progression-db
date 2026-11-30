-- =====================================================================
-- 02_create_tables.sql
-- Core (training) tables, test-split tables and load-audit tables.
-- Types and widths below were chosen from the measured raw data:
--   * patient_id  max 65530                -> INTEGER
--   * visit_month max 108                  -> SMALLINT
--   * UPDRS parts measured max 86          -> SMALLINT
--   * UniProt accessions are exactly 6 ch. -> CHAR(6)
--   * peptide sequences max 87 chars       -> VARCHAR(128)
--   * NPX / PeptideAbundance are continuous float intensities
--   * visit_id is text of the form "<patient_id>_<visit_month>"
-- =====================================================================

-- ---------------------------------------------------------------------
-- Patient
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS patient (
    patient_id      INTEGER     NOT NULL,
    cohort          VARCHAR(24) NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT pk_patient PRIMARY KEY (patient_id)
);

COMMENT ON TABLE  patient IS
    'One row per study participant. Training and supplemental cohorts are '
    'kept in the same table but distinguished by cohort, because the two '
    'source clinical files share no patient identifiers (verified).';
COMMENT ON COLUMN patient.cohort IS
    'train_clinical_data.csv or supplemental_clinical_data.csv';

-- ---------------------------------------------------------------------
-- Visit : the longitudinal "event" of the schema
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS visit (
    visit_id        VARCHAR(16) NOT NULL,
    patient_id      INTEGER     NOT NULL,
    visit_month     SMALLINT    NOT NULL,
    CONSTRAINT pk_visit PRIMARY KEY (visit_id)
);

COMMENT ON TABLE visit IS
    'One row per (patient, visit month). A visit row also exists for the 45 '
    'biomarker-only visits that have no clinical record, so biomarker '
    'measurements keep referential integrity.';

-- ---------------------------------------------------------------------
-- Clinical measurement : 1:0..1 with visit
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS clinical_measurement (
    visit_id                            VARCHAR(16) NOT NULL,
    updrs_1                             SMALLINT,
    updrs_2                             SMALLINT,
    updrs_3                             SMALLINT,
    updrs_4                             SMALLINT,
    on_medication                       BOOLEAN,
    CONSTRAINT pk_clinical_measurement PRIMARY KEY (visit_id)
);

COMMENT ON TABLE clinical_measurement IS
    'MDS-UPDRS part scores for one visit. NULL means "not recorded" and is '
    'never replaced by 0.';
COMMENT ON COLUMN clinical_measurement.on_medication IS
    'Derived from upd23b_clinical_state_on_medication: On -> TRUE, '
    'Off -> FALSE, missing -> NULL.';

-- ---------------------------------------------------------------------
-- Protein : reference table (UniProt accession only; the dataset carries
-- no protein names)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS protein (
    uniprot_id      CHAR(6) NOT NULL,
    CONSTRAINT pk_protein PRIMARY KEY (uniprot_id)
);

COMMENT ON TABLE protein IS
    'Distinct UniProt accessions observed in the Olink protein panel.';

-- ---------------------------------------------------------------------
-- Protein measurement : binary fact (visit x protein)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS protein_measurement (
    visit_id        VARCHAR(16)      NOT NULL,
    uniprot_id      CHAR(6)          NOT NULL,
    npx             DOUBLE PRECISION NOT NULL,
    CONSTRAINT pk_protein_measurement PRIMARY KEY (visit_id, uniprot_id)
);

COMMENT ON TABLE protein_measurement IS
    'Normalised Protein eXpression (NPX) per visit and protein.';
COMMENT ON COLUMN protein_measurement.npx IS
    'Olink NPX intensity value; strictly positive.';

-- ---------------------------------------------------------------------
-- Peptide : reference table (sequence identified within a protein)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS peptide (
    peptide_id      INTEGER GENERATED ALWAYS AS IDENTITY,
    uniprot_id      CHAR(6)     NOT NULL,
    peptide_sequence VARCHAR(128) NOT NULL,
    CONSTRAINT pk_peptide PRIMARY KEY (peptide_id)
);

COMMENT ON TABLE peptide IS
    'Distinct peptide sequences; UniMod annotations such as '
    'C(UniMod_4) are preserved verbatim from the source file.';

-- ---------------------------------------------------------------------
-- Peptide measurement : binary fact (visit x peptide)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS peptide_measurement (
    visit_id            VARCHAR(16)      NOT NULL,
    peptide_id          INTEGER          NOT NULL,
    peptide_abundance   DOUBLE PRECISION NOT NULL,
    CONSTRAINT pk_peptide_measurement PRIMARY KEY (visit_id, peptide_id)
);

COMMENT ON TABLE peptide_measurement IS
    'Peptide abundance per visit and peptide.';

-- ---------------------------------------------------------------------
-- Test split : deliberately independent of the training tables so that no
-- training key can be joined to test data by accident (leakage guard).
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS test_patient (
    patient_id      INTEGER NOT NULL,
    CONSTRAINT pk_test_patient PRIMARY KEY (patient_id)
);

CREATE TABLE IF NOT EXISTS test_visit (
    visit_id        VARCHAR(16) NOT NULL,
    patient_id      INTEGER     NOT NULL,
    visit_month     SMALLINT    NOT NULL,
    group_key       SMALLINT,
    CONSTRAINT pk_test_visit PRIMARY KEY (visit_id)
);

CREATE TABLE IF NOT EXISTS test_protein_measurement (
    visit_id        VARCHAR(16)      NOT NULL,
    uniprot_id      CHAR(6)          NOT NULL,
    npx             DOUBLE PRECISION NOT NULL,
    CONSTRAINT pk_test_protein_measurement PRIMARY KEY (visit_id, uniprot_id)
);

CREATE TABLE IF NOT EXISTS test_peptide_measurement (
    visit_id            VARCHAR(16)      NOT NULL,
    uniprot_id          CHAR(6)          NOT NULL,
    peptide_sequence    VARCHAR(128)     NOT NULL,
    peptide_abundance   DOUBLE PRECISION NOT NULL,
    CONSTRAINT pk_test_peptide_measurement
        PRIMARY KEY (visit_id, uniprot_id, peptide_sequence)
);

CREATE TABLE IF NOT EXISTS test_target (
    row_id          VARCHAR(64)      NOT NULL,
    visit_id        VARCHAR(16)      NOT NULL,
    updrs_test      VARCHAR(8)       NOT NULL,
    CONSTRAINT pk_test_target PRIMARY KEY (row_id)
);

COMMENT ON TABLE test_target IS
    'Prediction targets from test.csv (one row per visit x UPDRS part). '
    'test.csv defines WHICH value must be predicted; it carries no target '
    'value, so no value column exists here.';

-- ---------------------------------------------------------------------
-- Load audit : every run of the loader is recorded, and every rejected
-- row is stored with the reason it was rejected.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS load_run (
    load_run_id     SERIAL PRIMARY KEY,
    started_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at     TIMESTAMPTZ,
    source          VARCHAR(32) NOT NULL,
    status          VARCHAR(16) NOT NULL DEFAULT 'running',
    detail          TEXT
);

CREATE TABLE IF NOT EXISTS load_audit (
    load_audit_id   BIGSERIAL PRIMARY KEY,
    load_run_id     INTEGER     NOT NULL,
    table_name      VARCHAR(64) NOT NULL,
    source_file     VARCHAR(64) NOT NULL,
    rows_read       INTEGER     NOT NULL,
    rows_loaded     INTEGER     NOT NULL,
    rows_rejected   INTEGER     NOT NULL,
    rows_skipped    INTEGER     NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS rejected_row (
    rejected_row_id BIGSERIAL PRIMARY KEY,
    load_run_id     INTEGER     NOT NULL,
    source_file     VARCHAR(64) NOT NULL,
    row_number      INTEGER,
    reason          TEXT        NOT NULL,
    raw_row         JSONB       NOT NULL
);
