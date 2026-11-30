-- =====================================================================
-- 08_research_queries.sql
-- The query library used by the research component, the documentation and
-- the test suite.  Each query is preceded by a "-- QUERY n:" marker so the
-- test runner can execute them individually.
--
-- Every query returns a result against the loaded dataset; counts quoted
-- in docs/sql_documentation.md come from actually running them.
-- =====================================================================

-- QUERY 1: All patients
SELECT patient_id, cohort
FROM patient
ORDER BY patient_id;

-- QUERY 2: Patient details for one patient_id
-- (applications pass this as a bound parameter, e.g. WHERE patient_id = %s)
SELECT p.patient_id,
       p.cohort,
       COUNT(v.visit_id)          AS n_visits,
       MIN(v.visit_month)         AS first_visit_month,
       MAX(v.visit_month)         AS last_visit_month
FROM patient p
LEFT JOIN visit v ON v.patient_id = p.patient_id
WHERE p.patient_id = 55
GROUP BY p.patient_id, p.cohort;

-- QUERY 3: All visits for one patient
SELECT visit_id, visit_month
FROM visit
WHERE patient_id = 55
ORDER BY visit_month;

-- QUERY 4: All clinical measurements
-- (Large result; add LIMIT when browsing.)
SELECT visit_id, updrs_1, updrs_2, updrs_3, updrs_4, on_medication
FROM clinical_measurement
ORDER BY visit_id;

-- QUERY 5: Protein measurements (NPX) for the first visits of patient 55
SELECT pm.visit_id, v.visit_month, pm.uniprot_id, pm.npx
FROM protein_measurement pm
JOIN visit v ON v.visit_id = pm.visit_id
WHERE v.patient_id = 55
ORDER BY v.visit_month, pm.uniprot_id;

-- QUERY 6: Peptide measurements for the first visit of patient 55
SELECT pem.visit_id, pep.uniprot_id, pep.peptide_sequence, pem.peptide_abundance
FROM peptide_measurement pem
JOIN peptide pep ON pep.peptide_id = pem.peptide_id
JOIN visit v      ON v.visit_id = pem.visit_id
WHERE v.patient_id = 55 AND v.visit_month = 0
ORDER BY pep.uniprot_id, pep.peptide_sequence;

-- QUERY 7: Filtering + ORDER BY - patients with the highest UPDRS III scores
SELECT p.patient_id,
       p.cohort,
       MAX(cm.updrs_3) AS max_updrs_3,
       AVG(cm.updrs_3)::numeric(6,2) AS mean_updrs_3
FROM patient p
JOIN visit v ON v.patient_id = p.patient_id
JOIN clinical_measurement cm ON cm.visit_id = v.visit_id
WHERE p.cohort = 'train_clinical' AND cm.updrs_3 IS NOT NULL
GROUP BY p.patient_id, p.cohort
ORDER BY max_updrs_3 DESC, p.patient_id
LIMIT 10;

-- QUERY 8: Average UPDRS scores (per part) with sample sizes
-- Training cohort only, so the result is comparable with the research
-- analysis.  COUNT(column) counts non-NULL scores; AVG ignores NULLs.
WITH train_clinical AS (
    SELECT cm.*
    FROM clinical_measurement cm
    JOIN visit v     ON v.visit_id = cm.visit_id
    JOIN patient p   ON p.patient_id = v.patient_id
    WHERE p.cohort = 'train_clinical'
)
SELECT 'updrs_1' AS part, COUNT(updrs_1) AS n, ROUND(AVG(updrs_1)::numeric, 3) AS mean,
       MIN(updrs_1) AS min, MAX(updrs_1) AS max
FROM train_clinical
UNION ALL
SELECT 'updrs_2', COUNT(updrs_2), ROUND(AVG(updrs_2)::numeric, 3), MIN(updrs_2), MAX(updrs_2)
FROM train_clinical
UNION ALL
SELECT 'updrs_3', COUNT(updrs_3), ROUND(AVG(updrs_3)::numeric, 3), MIN(updrs_3), MAX(updrs_3)
FROM train_clinical
UNION ALL
SELECT 'updrs_4', COUNT(updrs_4), ROUND(AVG(updrs_4)::numeric, 3), MIN(updrs_4), MAX(updrs_4)
FROM train_clinical;

-- QUERY 9: Average UPDRS III by visit month (training cohort only)
SELECT v.visit_month,
       COUNT(cm.updrs_3)                        AS n,
       ROUND(AVG(cm.updrs_3)::numeric, 2)       AS mean_updrs_3,
       ROUND(STDDEV_SAMP(cm.updrs_3)::numeric, 2) AS sd_updrs_3
FROM visit v
JOIN patient p ON p.patient_id = v.patient_id
JOIN clinical_measurement cm ON cm.visit_id = v.visit_id
WHERE p.cohort = 'train_clinical' AND cm.updrs_3 IS NOT NULL
GROUP BY v.visit_month
ORDER BY v.visit_month;

-- QUERY 10: Number of visits per patient (distribution + HAVING filter)
SELECT p.patient_id, p.cohort, COUNT(*) AS n_visits
FROM patient p
JOIN visit v ON v.patient_id = p.patient_id
GROUP BY p.patient_id, p.cohort
HAVING COUNT(*) >= 5
ORDER BY n_visits DESC, p.patient_id
LIMIT 20;

-- QUERY 11: Number of available protein measurements per protein
SELECT uniprot_id, COUNT(*) AS measurements, COUNT(DISTINCT visit_id) AS visits
FROM protein_measurement
GROUP BY uniprot_id
ORDER BY measurements DESC, uniprot_id
LIMIT 20;

-- QUERY 12: Number of available peptide measurements per protein
SELECT pep.uniprot_id,
       COUNT(DISTINCT pep.peptide_id)     AS distinct_peptides,
       COUNT(*)                           AS measurements,
       COUNT(DISTINCT pem.visit_id)       AS visits
FROM peptide_measurement pem
JOIN peptide pep ON pep.peptide_id = pem.peptide_id
GROUP BY pep.uniprot_id
ORDER BY measurements DESC, pep.uniprot_id;

-- QUERY 13: Patients and their visits (INNER JOIN)
SELECT p.patient_id, p.cohort, v.visit_id, v.visit_month
FROM patient p
JOIN visit v ON v.patient_id = p.patient_id
ORDER BY p.patient_id, v.visit_month
LIMIT 50;

-- QUERY 14: Visits with their clinical measurements (LEFT JOIN keeps
-- biomarker-only visits visible with NULL scores)
SELECT v.visit_id, v.patient_id, v.visit_month,
       cm.updrs_1, cm.updrs_2, cm.updrs_3, cm.updrs_4
FROM visit v
LEFT JOIN clinical_measurement cm ON cm.visit_id = v.visit_id
ORDER BY v.patient_id, v.visit_month
LIMIT 50;

-- QUERY 15: Clinical scores joined to protein abundance (visit level)
WITH protein_visit AS (
    SELECT visit_id, COUNT(*) AS n_proteins, AVG(npx) AS mean_npx
    FROM protein_measurement
    GROUP BY visit_id
)
SELECT v.visit_id, v.patient_id, cm.updrs_3, pv.n_proteins,
       ROUND(pv.mean_npx::numeric, 2) AS mean_npx
FROM visit v
JOIN clinical_measurement cm ON cm.visit_id = v.visit_id
JOIN protein_visit pv         ON pv.visit_id = v.visit_id
WHERE cm.updrs_3 IS NOT NULL
ORDER BY cm.updrs_3 DESC, v.visit_id
LIMIT 50;

-- QUERY 16: Clinical scores joined to peptide abundance (visit level)
WITH peptide_visit AS (
    SELECT visit_id, COUNT(*) AS n_peptides, AVG(peptide_abundance) AS mean_abundance
    FROM peptide_measurement
    GROUP BY visit_id
)
SELECT v.visit_id, v.patient_id, cm.updrs_3, pv.n_peptides,
       ROUND(pv.mean_abundance::numeric, 2) AS mean_abundance
FROM visit v
JOIN clinical_measurement cm ON cm.visit_id = v.visit_id
JOIN peptide_visit pv         ON pv.visit_id = v.visit_id
WHERE cm.updrs_3 IS NOT NULL
ORDER BY cm.updrs_3 DESC, v.visit_id
LIMIT 50;

-- QUERY 17: Combined patient + clinical + biomarker information
SELECT patient_id, cohort, visit_id, visit_month,
       updrs_3, updrs_total_1_3, n_proteins, n_peptides
FROM clinical_biomarker_view
WHERE updrs_total_1_3 IS NOT NULL
ORDER BY n_proteins DESC, patient_id, visit_month
LIMIT 50;

-- QUERY 18: Patients whose mean UPDRS III exceeds the patient-level benchmark
-- (training cohort).  The subquery averages one mean per patient, so
-- patients with many visits do not dominate the reference value.
SELECT p.patient_id, p.cohort,
       ROUND(AVG(cm.updrs_3)::numeric, 2) AS mean_updrs_3
FROM patient p
JOIN visit v ON v.patient_id = p.patient_id
JOIN clinical_measurement cm ON cm.visit_id = v.visit_id
WHERE p.cohort = 'train_clinical' AND cm.updrs_3 IS NOT NULL
GROUP BY p.patient_id, p.cohort
HAVING AVG(cm.updrs_3) > (
    SELECT AVG(patient_mean)
    FROM (
        SELECT AVG(cm2.updrs_3) AS patient_mean
        FROM clinical_measurement cm2
        JOIN visit v2   ON v2.visit_id = cm2.visit_id
        JOIN patient p2 ON p2.patient_id = v2.patient_id
        WHERE p2.cohort = 'train_clinical' AND cm2.updrs_3 IS NOT NULL
        GROUP BY p2.patient_id
    ) patient_means
)
ORDER BY mean_updrs_3 DESC
LIMIT 20;

-- QUERY 19: Proteins with mean abundance above the average protein mean
WITH protein_means AS (
    SELECT uniprot_id, AVG(npx) AS mean_npx, COUNT(*) AS n
    FROM protein_measurement
    GROUP BY uniprot_id
)
SELECT uniprot_id, ROUND(mean_npx::numeric, 2) AS mean_npx, n
FROM protein_means
WHERE mean_npx > (SELECT AVG(mean_npx) FROM protein_means)
ORDER BY mean_npx DESC;

-- QUERY 20: Peptides with mean abundance above the average peptide mean
WITH peptide_means AS (
    SELECT pep.uniprot_id,
           pep.peptide_sequence,
           AVG(pem.peptide_abundance) AS mean_abundance,
           COUNT(*) AS n
    FROM peptide_measurement pem
    JOIN peptide pep ON pep.peptide_id = pem.peptide_id
    GROUP BY pep.uniprot_id, pep.peptide_sequence
)
SELECT uniprot_id, peptide_sequence,
       ROUND(mean_abundance::numeric, 2) AS mean_abundance, n
FROM peptide_means
WHERE mean_abundance > (SELECT AVG(mean_abundance) FROM peptide_means)
ORDER BY mean_abundance DESC
LIMIT 50;

-- QUERY 21: Patient-wise UPDRS progression (first vs last observed visit)
WITH first_last AS (
    SELECT patient_id,
           visit_month,
           updrs_total_1_3,
           ROW_NUMBER() OVER (PARTITION BY patient_id ORDER BY visit_month) AS rn,
           COUNT(*) OVER (PARTITION BY patient_id) AS n_visits,
           FIRST_VALUE(updrs_total_1_3) OVER w AS first_score,
           FIRST_VALUE(visit_month) OVER w     AS first_month,
           LAST_VALUE(updrs_total_1_3) OVER w  AS last_score,
           LAST_VALUE(visit_month) OVER w      AS last_month
    FROM updrs_progression_view
    WHERE cohort = 'train_clinical'
    WINDOW w AS (PARTITION BY patient_id ORDER BY visit_month
                 ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING)
)
SELECT patient_id, n_visits, first_month, last_month,
       first_score, last_score,
       (last_score - first_score)               AS total_change,
       (last_month - first_month)               AS months_observed
FROM first_last
WHERE rn = 1 AND n_visits >= 2
ORDER BY total_change DESC, patient_id
LIMIT 25;

-- QUERY 22: Progression-rate calculation (points per month and per year)
WITH first_last AS (
    SELECT patient_id,
           visit_month,
           updrs_total_1_3,
           ROW_NUMBER() OVER (PARTITION BY patient_id ORDER BY visit_month) AS rn,
           COUNT(*) OVER (PARTITION BY patient_id) AS n_visits,
           FIRST_VALUE(updrs_total_1_3) OVER w AS first_score,
           FIRST_VALUE(visit_month) OVER w     AS first_month,
           LAST_VALUE(updrs_total_1_3) OVER w  AS last_score,
           LAST_VALUE(visit_month) OVER w      AS last_month
    FROM updrs_progression_view
    WHERE cohort = 'train_clinical'
    WINDOW w AS (PARTITION BY patient_id ORDER BY visit_month
                 ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING)
)
SELECT patient_id,
       n_visits,
       (last_month - first_month)                 AS months_observed,
       (last_score - first_score)                 AS total_change,
       ROUND(((last_score - first_score)::numeric
              / NULLIF(last_month - first_month, 0)), 3) AS points_per_month,
       ROUND(((last_score - first_score)::numeric
              / NULLIF(last_month - first_month, 0)) * 12, 2) AS points_per_year
FROM first_last
WHERE rn = 1 AND n_visits >= 3 AND (last_month - first_month) > 0
ORDER BY points_per_year DESC, patient_id
LIMIT 25;

-- QUERY 23: Protein abundance by UPDRS III severity tertile
-- Tertiles are assigned once per unique visit, then joined to the
-- measurements, so a visit cannot fall into two severity groups.
WITH visit_severity AS (
    SELECT visit_id, updrs_3,
           NTILE(3) OVER (ORDER BY updrs_3) AS severity_tertile
    FROM (
        SELECT DISTINCT visit_id, updrs_3
        FROM clinical_measurement
        WHERE updrs_3 IS NOT NULL
    ) unique_visits
),
scored AS (
    SELECT pm.uniprot_id, pm.npx, vs.severity_tertile
    FROM protein_measurement pm
    JOIN visit_severity vs ON vs.visit_id = pm.visit_id
)
SELECT uniprot_id,
       COUNT(*) FILTER (WHERE severity_tertile = 1) AS n_mild,
       COUNT(*) FILTER (WHERE severity_tertile = 2) AS n_moderate,
       COUNT(*) FILTER (WHERE severity_tertile = 3) AS n_severe,
       ROUND(AVG(npx) FILTER (WHERE severity_tertile = 1)::numeric, 2) AS mean_mild,
       ROUND(AVG(npx) FILTER (WHERE severity_tertile = 2)::numeric, 2) AS mean_moderate,
       ROUND(AVG(npx) FILTER (WHERE severity_tertile = 3)::numeric, 2) AS mean_severe
FROM scored
GROUP BY uniprot_id
ORDER BY uniprot_id
LIMIT 30;

-- QUERY 24: Peptide abundance by UPDRS III severity tertile
-- Visit-level tertiles are computed once and then joined to peptides.
WITH visit_severity AS (
    SELECT visit_id, updrs_3,
           NTILE(3) OVER (ORDER BY updrs_3) AS severity_tertile
    FROM (
        SELECT DISTINCT visit_id, updrs_3
        FROM clinical_measurement
        WHERE updrs_3 IS NOT NULL
    ) unique_visits
),
scored AS (
    SELECT pep.uniprot_id, pep.peptide_sequence, pem.peptide_abundance,
           vs.severity_tertile
    FROM peptide_measurement pem
    JOIN peptide pep ON pep.peptide_id = pem.peptide_id
    JOIN visit_severity vs ON vs.visit_id = pem.visit_id
)
SELECT uniprot_id, peptide_sequence,
       COUNT(*) FILTER (WHERE severity_tertile = 1) AS n_mild,
       COUNT(*) FILTER (WHERE severity_tertile = 3) AS n_severe,
       ROUND(AVG(peptide_abundance) FILTER (WHERE severity_tertile = 1)::numeric, 2)
           AS mean_mild,
       ROUND(AVG(peptide_abundance) FILTER (WHERE severity_tertile = 3)::numeric, 2)
           AS mean_severe
FROM scored
GROUP BY uniprot_id, peptide_sequence
ORDER BY uniprot_id, peptide_sequence
LIMIT 30;

-- QUERY 25: Patients with missing biomarker observations (EXISTS / NOT EXISTS)
SELECT p.patient_id,
       p.cohort,
       COUNT(*) AS n_visits,
       COUNT(*) FILTER (
           WHERE NOT EXISTS (
               SELECT 1 FROM protein_measurement pm WHERE pm.visit_id = v.visit_id
           )
       ) AS visits_without_proteins
FROM patient p
JOIN visit v ON v.patient_id = p.patient_id
GROUP BY p.patient_id, p.cohort
HAVING COUNT(*) FILTER (
           WHERE NOT EXISTS (
               SELECT 1 FROM protein_measurement pm WHERE pm.visit_id = v.visit_id
           )
       ) > 0
ORDER BY visits_without_proteins DESC, p.patient_id
LIMIT 25;
