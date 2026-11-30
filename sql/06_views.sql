-- =====================================================================
-- 06_views.sql
-- Reusable views that hide the joins and the "missing is NULL" rule.
--
-- Design note: a total UPDRS score is computed by plain addition, so it is
-- NULL whenever any component part is missing.  Missing scores are never
-- coerced to 0.  Because updrs_4 is missing in ~40% of visits, the
-- part I-III total (updrs_total_1_3) is also exposed and is the primary
-- longitudinal outcome used in the research component.
-- =====================================================================

-- ---------------------------------------------------------------------
-- 1. patient_visit_history : one row per visit with its clinical scores
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW patient_visit_history AS
SELECT
    p.patient_id,
    p.cohort,
    v.visit_id,
    v.visit_month,
    cm.updrs_1,
    cm.updrs_2,
    cm.updrs_3,
    cm.updrs_4,
    (cm.updrs_1 + cm.updrs_2 + cm.updrs_3 + cm.updrs_4) AS updrs_total,
    (cm.updrs_1 + cm.updrs_2 + cm.updrs_3)               AS updrs_total_1_3,
    cm.on_medication
FROM patient p
JOIN visit v            ON v.patient_id = p.patient_id
LEFT JOIN clinical_measurement cm ON cm.visit_id = v.visit_id;

COMMENT ON VIEW patient_visit_history IS
    'Longitudinal history: every visit for every patient, with UPDRS parts '
    'and totals (NULL when a component is missing).';

-- ---------------------------------------------------------------------
-- 2. updrs_progression_view : visit-to-visit change measured in months
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW updrs_progression_view AS
WITH scored AS (
    SELECT
        patient_id,
        cohort,
        visit_id,
        visit_month,
        updrs_3,
        updrs_total_1_3,
        updrs_total
    FROM patient_visit_history
    WHERE updrs_total_1_3 IS NOT NULL
),
sequenced AS (
    SELECT
        s.*,
        LAG(visit_month) OVER w        AS previous_visit_month,
        LAG(updrs_total_1_3) OVER w    AS previous_updrs_total_1_3,
        ROW_NUMBER() OVER w            AS visit_rank,
        COUNT(*) OVER (PARTITION BY patient_id) AS visit_count
    FROM scored s
    WINDOW w AS (PARTITION BY patient_id ORDER BY visit_month)
)
SELECT
    patient_id,
    cohort,
    visit_id,
    visit_month,
    visit_rank,
    visit_count,
    updrs_3,
    updrs_total_1_3,
    previous_visit_month,
    previous_updrs_total_1_3,
    (visit_month - previous_visit_month)                       AS months_elapsed,
    (updrs_total_1_3 - previous_updrs_total_1_3)               AS updrs_change,
    CASE
        WHEN visit_month > previous_visit_month
        THEN (updrs_total_1_3 - previous_updrs_total_1_3)
             / (visit_month - previous_visit_month)::numeric
    END                                                        AS updrs_change_per_month
FROM sequenced;

COMMENT ON VIEW updrs_progression_view IS
    'Visit-to-visit UPDRS I-III change using real elapsed months (never '
    'visit order). Only visits with a computable I-III total are included.';

-- ---------------------------------------------------------------------
-- 3. protein_measurement_view
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW protein_measurement_view AS
SELECT
    pm.visit_id,
    v.patient_id,
    p.cohort,
    v.visit_month,
    pm.uniprot_id,
    pm.npx,
    cm.updrs_3,
    cm.on_medication,
    (cm.updrs_1 + cm.updrs_2 + cm.updrs_3) AS updrs_total_1_3
FROM protein_measurement pm
JOIN visit v ON v.visit_id = pm.visit_id
JOIN patient p ON p.patient_id = v.patient_id
LEFT JOIN clinical_measurement cm ON cm.visit_id = pm.visit_id;

COMMENT ON VIEW protein_measurement_view IS
    'Protein NPX at a visit together with the patient''s clinical scores at '
    'the same visit (NULL when that visit has no clinical record).';

-- ---------------------------------------------------------------------
-- 4. peptide_measurement_view
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW peptide_measurement_view AS
SELECT
    pem.visit_id,
    v.patient_id,
    p.cohort,
    v.visit_month,
    pep.uniprot_id,
    pep.peptide_sequence,
    pem.peptide_abundance,
    cm.updrs_3,
    cm.on_medication,
    (cm.updrs_1 + cm.updrs_2 + cm.updrs_3) AS updrs_total_1_3
FROM peptide_measurement pem
JOIN peptide pep ON pep.peptide_id = pem.peptide_id
JOIN visit v     ON v.visit_id = pem.visit_id
JOIN patient p   ON p.patient_id = v.patient_id
LEFT JOIN clinical_measurement cm ON cm.visit_id = pem.visit_id;

COMMENT ON VIEW peptide_measurement_view IS
    'Peptide abundance at a visit with protein accession and clinical scores.';

-- ---------------------------------------------------------------------
-- 5. clinical_biomarker_view : one row per visit, summarising both
--    biomarker layers so that query 17 and the research modules do not
--    have to repeat the same aggregation.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW clinical_biomarker_view AS
WITH protein_summary AS (
    SELECT
        visit_id,
        COUNT(*)                AS n_proteins,
        AVG(npx)                AS mean_npx,
        MAX(npx)                AS max_npx
    FROM protein_measurement
    GROUP BY visit_id
),
peptide_summary AS (
    SELECT
        visit_id,
        COUNT(*)                    AS n_peptides,
        AVG(peptide_abundance)      AS mean_peptide_abundance
    FROM peptide_measurement
    GROUP BY visit_id
)
SELECT
    p.patient_id,
    p.cohort,
    v.visit_id,
    v.visit_month,
    cm.updrs_1,
    cm.updrs_2,
    cm.updrs_3,
    cm.updrs_4,
    (cm.updrs_1 + cm.updrs_2 + cm.updrs_3)  AS updrs_total_1_3,
    cm.on_medication,
    COALESCE(ps.n_proteins, 0)             AS n_proteins,
    COALESCE(pes.n_peptides, 0)            AS n_peptides,
    ps.mean_npx,
    pes.mean_peptide_abundance
FROM patient p
JOIN visit v ON v.patient_id = p.patient_id
LEFT JOIN clinical_measurement cm ON cm.visit_id = v.visit_id
LEFT JOIN protein_summary ps      ON ps.visit_id = v.visit_id
LEFT JOIN peptide_summary pes     ON pes.visit_id = v.visit_id;

COMMENT ON VIEW clinical_biomarker_view IS
    'Visit-level join of clinical scores and biomarker availability. '
    'n_proteins/n_peptides are 0 only when the visit truly has no such '
    'measurement; clinical scores remain NULL when not recorded.';

-- ---------------------------------------------------------------------
-- 6. cohort_summary_view : quick cohort-level description used by the
--    README/report and by the tests.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW cohort_summary_view AS
WITH cohort_patients AS (
    SELECT cohort, COUNT(*) AS patients
    FROM patient
    GROUP BY cohort
),
cohort_visits AS (
    SELECT p.cohort, COUNT(*) AS visits
    FROM visit v
    JOIN patient p ON p.patient_id = v.patient_id
    GROUP BY p.cohort
),
clinical AS (
    SELECT p.cohort,
           COUNT(*) AS visits_with_clinical,
           ROUND(AVG(cm.updrs_3)::numeric, 3) AS mean_updrs_3
    FROM clinical_measurement cm
    JOIN visit v   ON v.visit_id = cm.visit_id
    JOIN patient p ON p.patient_id = v.patient_id
    GROUP BY p.cohort
),
proteins AS (
    SELECT p.cohort, COUNT(DISTINCT pm.visit_id) AS visits_with_proteins
    FROM protein_measurement pm
    JOIN visit v   ON v.visit_id = pm.visit_id
    JOIN patient p ON p.patient_id = v.patient_id
    GROUP BY p.cohort
),
peptides AS (
    SELECT p.cohort, COUNT(DISTINCT pem.visit_id) AS visits_with_peptides
    FROM peptide_measurement pem
    JOIN visit v   ON v.visit_id = pem.visit_id
    JOIN patient p ON p.patient_id = v.patient_id
    GROUP BY p.cohort
)
SELECT
    cp.cohort,
    cp.patients,
    COALESCE(cv.visits, 0)              AS visits,
    COALESCE(c.visits_with_clinical, 0) AS visits_with_clinical,
    c.mean_updrs_3,
    COALESCE(pr.visits_with_proteins, 0) AS visits_with_proteins,
    COALESCE(pe.visits_with_peptides, 0) AS visits_with_peptides
FROM cohort_patients cp
LEFT JOIN cohort_visits cv ON cv.cohort = cp.cohort
LEFT JOIN clinical c       ON c.cohort = cp.cohort
LEFT JOIN proteins pr      ON pr.cohort = cp.cohort
LEFT JOIN peptides pe      ON pe.cohort = cp.cohort;

COMMENT ON VIEW cohort_summary_view IS
    'Cohort level counts and mean UPDRS III, one row per source cohort.';
