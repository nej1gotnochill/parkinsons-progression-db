# Automated dataset profiling summary

## File level

| file | rows | columns | duplicate rows | null cells | null % |
|---|---|---|---|---|---|
| train_clinical_data.csv | 2,615 | 8 | 0 | 2,393 | 11.439% |
| supplemental_clinical_data.csv | 2,223 | 8 | 0 | 2,461 | 13.838% |
| train_proteins.csv | 232,741 | 5 | 0 | 0 | 0.0% |
| train_peptides.csv | 981,834 | 6 | 0 | 0 | 0.0% |
| test.csv | 16 | 6 | 0 | 0 | 0.0% |
| test_proteins.csv | 453 | 6 | 0 | 0 | 0.0% |
| test_peptides.csv | 2,057 | 7 | 0 | 0 | 0.0% |

## Key / duplicate checks

| check | columns | duplicate rows | unique combos | total rows |
|---|---|---|---|---|
| train_clinical: visit_id | visit_id | 0 | 2615 | 2615 |
| train_clinical: patient_id+visit_month | patient_id,visit_month | 0 | 2615 | 2615 |
| supplemental_clinical: visit_id | visit_id | 0 | 2223 | 2223 |
| train_proteins: visit_id+UniProt | visit_id,UniProt | 0 | 232741 | 232741 |
| train_peptides: visit_id+UniProt+Peptide | visit_id,UniProt,Peptide | 0 | 981834 | 981834 |
| train_peptides: visit_id+Peptide | visit_id,Peptide | 0 | 981834 | 981834 |
| train_proteins: UniProt (expected dup) | UniProt | 232741 | 227 | 232741 |
| test_clinical: row_id | row_id | 0 | 16 | 16 |
| test_proteins: visit_id+UniProt | visit_id,UniProt | 0 | 453 | 453 |
| test_peptides: visit_id+UniProt+Peptide | visit_id,UniProt,Peptide | 0 | 2057 | 2057 |

## Cross-file relationships

| check | value | note |
|---|---|---|
| train clinical: unique visit_id | 2615 | 2615 of 2615 rows |
| train clinical: unique patient_id | 248 |  |
| train clinical: unique (patient_id, visit_month) | 2615 |  |
| supplemental clinical: unique patient_id | 771 |  |
| patients present in both clinical files | 0 | supplemental data adds patients not in train_clinical when 0 |
| visit_ids present in both clinical files | 0 |  |
| protein patients with clinical record | 248 |  |
| protein patients without clinical record | 0 |  |
| peptide patients without clinical record | 0 |  |
| patients in proteins but not peptides | 0 |  |
| patients in peptides but not proteins | 0 |  |
| visit_ids in protein file | 1113 |  |
| visit_ids in peptide file | 1113 |  |
| clinical visits with protein measurements | 1068 |  |
| clinical visits without protein measurements | 1547 |  |
| protein visits without clinical record | 45 |  |
| protein visits without peptide measurements | 0 |  |
| peptide visits without protein measurements | 0 |  |
| distinct UniProt proteins (protein file) | 227 |  |
| distinct UniProt proteins (peptide file) | 227 | peptide-only proteins are treated as proteins observed via peptides |
| proteins in peptide file but not protein file | 0 |  |
| peptides per protein (median) | 2.0 |  |
| train_clinical_data.csv: visit_id prefix != patient_id | 0 |  |
| train_clinical_data.csv: visit_id suffix != visit_month | 0 |  |
| train_proteins.csv: visit_id prefix != patient_id | 0 |  |
| train_proteins.csv: visit_id suffix != visit_month | 0 |  |
| train_peptides.csv: visit_id prefix != patient_id | 0 |  |
| train_peptides.csv: visit_id suffix != visit_month | 0 |  |
| protein rows whose visit_month disagrees with clinical | 0 |  |
| duplicate (visit_id, UniProt) in protein file | 0 |  |
| duplicate (visit_id, UniProt, Peptide) in peptide file | 0 |  |
| test clinical: rows | 16 |  |
| test clinical: unique visit_id | 4 |  |
| test clinical: unique patient_id | 2 |  |
| test patients overlapping train clinical | 0 |  |
| test patients overlapping supplemental clinical | 0 |  |
| test protein rows | 453 |  |
| test peptide rows | 2057 |  |
| test protein patients | 2 |  |
| test peptide patients | 2 |  |
| test visits with protein measurements | 2 |  |
| test visits with peptide measurements | 2 |  |
| test rows per target (updrs_test) | {"updrs_1": 4, "updrs_2": 4, "updrs_3": 4, "updrs_4": 4} |  |
| test group_key values | [0, 6] |  |

## Missing values by file

- **train_clinical_data.csv**: {'updrs_1': 1, 'updrs_2': 2, 'updrs_3': 25, 'updrs_4': 1038, 'upd23b_clinical_state_on_medication': 1327}
- **supplemental_clinical_data.csv**: {'updrs_1': 213, 'updrs_2': 214, 'updrs_3': 5, 'updrs_4': 928, 'upd23b_clinical_state_on_medication': 1101}
- **train_proteins.csv**: no missing cells
- **train_peptides.csv**: no missing cells
- **test.csv**: no missing cells
- **test_proteins.csv**: no missing cells
- **test_peptides.csv**: no missing cells