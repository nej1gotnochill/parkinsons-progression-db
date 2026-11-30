"""Central configuration for paths and database credentials.

All secrets are read from the environment (``.env`` via python-dotenv);
nothing sensitive is hard-coded here.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent

load_dotenv(PROJECT_ROOT / ".env", override=False)

DATA_RAW = PROJECT_ROOT / os.getenv("DATA_RAW_DIR", "data/raw")
DATA_PROCESSED = PROJECT_ROOT / os.getenv("DATA_PROCESSED_DIR", "data/processed")
SQL_DIR = PROJECT_ROOT / "sql"
DOCS_DIR = PROJECT_ROOT / "docs"
REPORTS_DIR = PROJECT_ROOT / "reports"
FIGURES_DIR = REPORTS_DIR / "figures"
TABLES_DIR = REPORTS_DIR / "tables"

for _directory in (DATA_RAW, DATA_PROCESSED, FIGURES_DIR, TABLES_DIR):
    _directory.mkdir(parents=True, exist_ok=True)

# Raw dataset file names produced by the Kaggle "AMP-PD" competition download.
RAW_FILES = {
    "train_clinical": "train_clinical_data.csv",
    "supplemental_clinical": "supplemental_clinical_data.csv",
    "train_proteins": "train_proteins.csv",
    "train_peptides": "train_peptides.csv",
    "test_clinical": "test.csv",
    "test_proteins": "test_proteins.csv",
    "test_peptides": "test_peptides.csv",
}


@dataclass(frozen=True)
class DbConfig:
    """Connection settings for one PostgreSQL database."""

    host: str
    port: int
    dbname: str
    user: str
    password: str

    def dsn(self, dbname: str | None = None) -> str:
        return (
            f"host={self.host} port={self.port} "
            f"dbname={dbname or self.dbname} user={self.user} "
            f"password={self.password}"
        )

    def sqlalchemy_url(self, dbname: str | None = None) -> str:
        from urllib.parse import quote_plus

        return (
            f"postgresql+psycopg://{quote_plus(self.user)}:{quote_plus(self.password)}"
            f"@{self.host}:{self.port}/{dbname or self.dbname}"
        )


def get_db_config() -> DbConfig:
    """Read the project database settings from the environment."""
    return DbConfig(
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", "5432")),
        dbname=os.getenv("DB_NAME", "parkinsons_progression"),
        user=os.getenv("DB_USER", "pd_user"),
        password=os.getenv("DB_PASSWORD", "change_me"),
    )


def get_test_db_config() -> DbConfig:
    """Settings for the throw-away database used by the test suite."""
    base = get_db_config()
    return DbConfig(
        host=base.host,
        port=base.port,
        dbname=os.getenv("DB_TEST_NAME", "parkinsons_progression_test"),
        user=base.user,
        password=base.password,
    )


def raw_path(key: str) -> Path:
    """Absolute path of a raw dataset file (raises if it is missing)."""
    path = DATA_RAW / RAW_FILES[key]
    if not path.exists():
        raise FileNotFoundError(
            f"Dataset file not found: {path}. "
            "See data/README.md for download/extraction instructions."
        )
    return path
