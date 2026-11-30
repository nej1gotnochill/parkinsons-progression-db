-- =====================================================================
-- 03_constraints.sql
-- Foreign keys, uniqueness, CHECK constraints and delete behaviour.
-- Run after 02_create_tables.sql.
-- =====================================================================

-- ---------------------------------------------------------------------
-- Referential integrity
--   Visits are deleted with their patient: ON DELETE CASCADE on
--   visit.patient_id removes dependent visits, and every measurement
--   cascades from visit.  A patient can therefore be deleted even while
--   visits exist; the cascade removes them in the same transaction.
--   Protein/peptide reference rows use RESTRICT: they are shared
--   dictionary data and must not disappear silently.
-- ---------------------------------------------------------------------

ALTER TABLE visit
    ADD CONSTRAINT fk_visit_patient
    FOREIGN KEY (patient_id) REFERENCES patient (patient_id)
    ON UPDATE CASCADE ON DELETE CASCADE;

ALTER TABLE clinical_measurement
    ADD CONSTRAINT fk_clinical_measurement_visit
    FOREIGN KEY (visit_id) REFERENCES visit (visit_id)
    ON UPDATE CASCADE ON DELETE CASCADE;

ALTER TABLE protein_measurement
    ADD CONSTRAINT fk_protein_measurement_visit
    FOREIGN KEY (visit_id) REFERENCES visit (visit_id)
    ON UPDATE CASCADE ON DELETE CASCADE;

ALTER TABLE protein_measurement
    ADD CONSTRAINT fk_protein_measurement_protein
    FOREIGN KEY (uniprot_id) REFERENCES protein (uniprot_id)
    ON UPDATE CASCADE ON DELETE RESTRICT;

ALTER TABLE peptide
    ADD CONSTRAINT fk_peptide_protein
    FOREIGN KEY (uniprot_id) REFERENCES protein (uniprot_id)
    ON UPDATE CASCADE ON DELETE RESTRICT;

ALTER TABLE peptide_measurement
    ADD CONSTRAINT fk_peptide_measurement_visit
    FOREIGN KEY (visit_id) REFERENCES visit (visit_id)
    ON UPDATE CASCADE ON DELETE CASCADE;

ALTER TABLE peptide_measurement
    ADD CONSTRAINT fk_peptide_measurement_peptide
    FOREIGN KEY (peptide_id) REFERENCES peptide (peptide_id)
    ON UPDATE CASCADE ON DELETE CASCADE;

-- Test split
ALTER TABLE test_visit
    ADD CONSTRAINT fk_test_visit_patient
    FOREIGN KEY (patient_id) REFERENCES test_patient (patient_id)
    ON UPDATE CASCADE ON DELETE CASCADE;

ALTER TABLE test_protein_measurement
    ADD CONSTRAINT fk_test_protein_measurement_visit
    FOREIGN KEY (visit_id) REFERENCES test_visit (visit_id)
    ON UPDATE CASCADE ON DELETE CASCADE;

ALTER TABLE test_peptide_measurement
    ADD CONSTRAINT fk_test_peptide_measurement_visit
    FOREIGN KEY (visit_id) REFERENCES test_visit (visit_id)
    ON UPDATE CASCADE ON DELETE CASCADE;

ALTER TABLE test_target
    ADD CONSTRAINT fk_test_target_visit
    FOREIGN KEY (visit_id) REFERENCES test_visit (visit_id)
    ON UPDATE CASCADE ON DELETE CASCADE;

-- ---------------------------------------------------------------------
-- Uniqueness / candidate keys
--   visit_id is a primary key, but (patient_id, visit_month) is the
--   natural candidate key: one visit per patient per month. Enforcing it
--   prevents a duplicate longitudinal observation.  The test split mirrors
--   the training constraints so a malformed test file cannot create two
--   visits for the same patient/month or two targets for the same part.
-- ---------------------------------------------------------------------
ALTER TABLE visit
    ADD CONSTRAINT uq_visit_patient_month UNIQUE (patient_id, visit_month);

ALTER TABLE test_visit
    ADD CONSTRAINT uq_test_visit_patient_month UNIQUE (patient_id, visit_month);

ALTER TABLE test_target
    ADD CONSTRAINT uq_test_target_visit_part UNIQUE (visit_id, updrs_test);

-- A peptide sequence is uniquely identified by (protein, sequence).
ALTER TABLE peptide
    ADD CONSTRAINT uq_peptide_protein_sequence UNIQUE (uniprot_id, peptide_sequence);

-- ---------------------------------------------------------------------
-- Domain / CHECK constraints (bounds follow the published MDS-UPDRS
-- sub-scale ranges: I 0-52, II 0-52, III 0-132, IV 0-24)
-- ---------------------------------------------------------------------
ALTER TABLE patient
    ADD CONSTRAINT ck_patient_id_positive CHECK (patient_id > 0),
    ADD CONSTRAINT ck_patient_cohort
        CHECK (cohort IN ('train_clinical', 'supplemental_clinical'));

ALTER TABLE visit
    ADD CONSTRAINT ck_visit_id_format CHECK (visit_id ~ '^[0-9]+_[0-9]+$'),
    ADD CONSTRAINT ck_visit_month_non_negative CHECK (visit_month >= 0);

ALTER TABLE clinical_measurement
    ADD CONSTRAINT ck_updrs_1_range CHECK (updrs_1 IS NULL OR updrs_1 BETWEEN 0 AND 52),
    ADD CONSTRAINT ck_updrs_2_range CHECK (updrs_2 IS NULL OR updrs_2 BETWEEN 0 AND 52),
    ADD CONSTRAINT ck_updrs_3_range CHECK (updrs_3 IS NULL OR updrs_3 BETWEEN 0 AND 132),
    ADD CONSTRAINT ck_updrs_4_range CHECK (updrs_4 IS NULL OR updrs_4 BETWEEN 0 AND 24),
    ADD CONSTRAINT ck_clinical_not_empty CHECK (
        updrs_1 IS NOT NULL OR updrs_2 IS NOT NULL OR
        updrs_3 IS NOT NULL OR updrs_4 IS NOT NULL
    );

ALTER TABLE protein
    ADD CONSTRAINT ck_protein_uniprot_format
        CHECK (uniprot_id ~ '^[A-Z0-9]{6}$');

ALTER TABLE protein_measurement
    ADD CONSTRAINT ck_protein_measurement_positive CHECK (npx > 0);

ALTER TABLE peptide
    ADD CONSTRAINT ck_peptide_sequence_not_empty CHECK (length(btrim(peptide_sequence)) > 0);

ALTER TABLE peptide_measurement
    ADD CONSTRAINT ck_peptide_measurement_positive CHECK (peptide_abundance > 0);

ALTER TABLE test_visit
    ADD CONSTRAINT ck_test_visit_month CHECK (visit_month >= 0),
    ADD CONSTRAINT ck_test_group_key CHECK (group_key IS NULL OR group_key >= 0);

ALTER TABLE test_protein_measurement
    ADD CONSTRAINT ck_test_protein_positive CHECK (npx > 0);

ALTER TABLE test_peptide_measurement
    ADD CONSTRAINT ck_test_peptide_positive CHECK (peptide_abundance > 0);

ALTER TABLE test_target
    ADD CONSTRAINT ck_test_target_updrs_part
        CHECK (updrs_test IN ('updrs_1', 'updrs_2', 'updrs_3', 'updrs_4'));

ALTER TABLE load_run
    ADD CONSTRAINT ck_load_run_status
        CHECK (status IN ('running', 'success', 'failed'));

ALTER TABLE load_audit
    ADD CONSTRAINT fk_load_audit_run
    FOREIGN KEY (load_run_id) REFERENCES load_run (load_run_id)
    ON DELETE CASCADE,
    ADD CONSTRAINT uq_load_audit_run_table_source
        UNIQUE (load_run_id, table_name, source_file);

ALTER TABLE rejected_row
    ADD CONSTRAINT fk_rejected_row_run
    FOREIGN KEY (load_run_id) REFERENCES load_run (load_run_id)
    ON DELETE CASCADE;
