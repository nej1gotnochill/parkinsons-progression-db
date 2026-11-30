# Data Folder

```text
data/
├── raw/            the seven CSVs as distributed (NOT committed)
├── processed/      loader summaries and rejected rows (NOT committed)
└── README.md
```

## 1. Source

The files come from the Kaggle competition **AMP-PD / Parkinson's Disease
Progression Prediction**. They are derived from the Accelerating Medicines
Partnership – Parkinson's Disease (AMP-PD) initiative and the MJFF/PPMI
cohorts. They are not redistributed by this repository.

## 2. Required files

Place exactly these files in `data/raw/`:

| File | Rows | Columns |
|---|---:|---:|
| `train_clinical_data.csv` | 2,615 | 8 |
| `supplemental_clinical_data.csv` | 2,223 | 8 |
| `train_proteins.csv` | 232,741 | 5 |
| `train_peptides.csv` | 981,834 | 6 |
| `test.csv` | 16 | 6 |
| `test_proteins.csv` | 453 | 6 |
| `test_peptides.csv` | 2,057 | 7 |

Column names must match the originals, because the loader selects columns by
name. A missing file raises a clear `FileNotFoundError` that points to this
document.

## 3. How to obtain the data

1. Create a Kaggle account and accept the competition rules.
2. Download the competition ZIP.
3. Extract the seven CSV files directly into `data/raw/`.
4. Verify the row counts above with:

```bash
python -m scripts.profile_dataset
```

The profiling script prints the file-level table and writes
`reports/tables/profiling_files.csv`.

## 4. Why the data are not committed

`.gitignore` excludes `data/raw/*.csv`, `data/raw/*.zip`, and the processed
CSVs/parquet files. Reasons:

* the peptide file alone is ~200 MB;
* the competition terms do not allow redistribution;
* the repository must stay cloneable on a student laptop.

The repository *does* commit the profiling outputs
(`reports/tables/profiling_*.csv|json|md`), so the structure and quality
findings are reviewable without the raw data.

## 5. `data/processed/`

| File | Content |
|---|---|
| `load_summary.json` | Per-table `rows_read`, `rows_loaded`, `rows_rejected`, `rows_skipped`, totals and the load run id |
| `load_summary.csv` | The same table in CSV form |
| `rejected_rows.csv` | Rewritten on every load: source file, CSV line, reason and the raw row. A zero-rejection run leaves a header-only file rather than a stale one |

On the supplied dataset the loader writes no rejected rows (0 rejected) and
records one skipped row (supplemental visit `36229_0`, which has no UPDRS
score). Audit history lives in `load_run`, `load_audit` and `rejected_row`,
not in the processed CSV; normal loads preserve previous runs.

## 6. Rebuilding processed artefacts

```bash
python -m scripts.initialize_database --reset
python -m scripts.load_dataset
python -c "from src.database.connection import run_sql_file; run_sql_file('sql/06_views.sql')"
python -m scripts.run_analysis
```

`initialize_database --reset` drops the tables with `CASCADE`, which also
drops the views; that is why the view script is re-applied before the
queries and the analysis.
