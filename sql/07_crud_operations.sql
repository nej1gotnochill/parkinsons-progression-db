-- =====================================================================
-- 07_crud_operations.sql
-- CREATE / READ / UPDATE / DELETE examples.
--
-- Every example runs inside BEGIN ... ROLLBACK so the file can be executed
-- against the real database without changing it.  The Python equivalents
-- (parameterized, transaction-safe) live in src/database/crud.py.
-- =====================================================================

-- ---------------------------------------------------------------------
-- CREATE
-- ---------------------------------------------------------------------
BEGIN;

-- 1. Insert a patient
INSERT INTO patient (patient_id, cohort)
VALUES (99999, 'train_clinical');

-- 2. Insert a visit for that patient
INSERT INTO visit (visit_id, patient_id, visit_month)
VALUES ('99999_0', 99999, 0);

-- 3. Insert a clinical measurement for that visit
--    (NULL is used for a score that was not recorded.)
INSERT INTO clinical_measurement
    (visit_id, updrs_1, updrs_2, updrs_3, updrs_4, on_medication)
VALUES ('99999_0', 5, 4, 18, NULL, TRUE);

-- 4. Insert a protein measurement (protein must exist: FK)
INSERT INTO protein_measurement (visit_id, uniprot_id, npx)
SELECT '99999_0', 'O00391', 9000.0
WHERE EXISTS (SELECT 1 FROM protein WHERE uniprot_id = 'O00391');

SELECT 'CREATE' AS operation, COUNT(*) AS rows_visible
FROM patient_visit_history
WHERE patient_id = 99999;

-- ---------------------------------------------------------------------
-- READ
-- ---------------------------------------------------------------------
-- 5. Retrieve patient information
SELECT patient_id, cohort
FROM patient
WHERE patient_id = 99999;

-- 6. Retrieve the visit history (clinical scores included)
SELECT visit_id, visit_month, updrs_1, updrs_2, updrs_3, updrs_4,
       updrs_total_1_3, on_medication
FROM patient_visit_history
WHERE patient_id = 99999
ORDER BY visit_month;

-- 7. Retrieve the associated biomarker measurements
SELECT uniprot_id, npx
FROM protein_measurement
WHERE visit_id = '99999_0';

SELECT pep.uniprot_id, pep.peptide_sequence, m.peptide_abundance
FROM peptide_measurement m
JOIN peptide pep ON pep.peptide_id = m.peptide_id
WHERE m.visit_id = '99999_0';

-- ---------------------------------------------------------------------
-- UPDATE
-- ---------------------------------------------------------------------
-- 8. Update a valid patient attribute
UPDATE patient
SET cohort = 'train_clinical'
WHERE patient_id = 99999;

-- 9. Update a visit: move it to month 3 while keeping the documented
--    invariant visit_id = patient_id || '_' || visit_month.  Updating the
--    primary key cascades to clinical/protein/peptide rows through
--    ON UPDATE CASCADE.
UPDATE visit
SET visit_id = patient_id::text || '_3',
    visit_month = 3
WHERE visit_id = '99999_0';

-- ---------------------------------------------------------------------
-- DELETE
-- ---------------------------------------------------------------------
-- 10. Deleting the patient cascades to visits and their measurements
--     (ON DELETE CASCADE), so no orphan rows remain.  Deleting the parent
--     first is the safe order.
DELETE FROM patient WHERE patient_id = 99999;

SELECT 'DELETE' AS operation, COUNT(*) AS remaining_visits
FROM visit
WHERE patient_id = 99999;

ROLLBACK;

-- ---------------------------------------------------------------------
-- Safety: a DELETE that would violate a foreign key is refused by the
-- database.  Protein rows are shared dictionary data (ON DELETE RESTRICT):
-- ---------------------------------------------------------------------
-- DELETE FROM protein WHERE uniprot_id = 'O00391';
-- ERROR:  update or delete on table "protein" violates foreign key
--         constraint "fk_protein_measurement_protein" ...

-- A duplicate visit month for the same patient is refused by the
-- UNIQUE (patient_id, visit_month) constraint:
-- INSERT INTO visit VALUES ('55_0', 55, 0);
-- ERROR:  duplicate key value violates unique constraint "uq_visit_patient_month"
--
-- Updating only visit_month without the encoded visit_id is the bug the
-- Python CRUD layer now avoids; the example above updates both columns in
-- one statement.
