"""Centralized configuration management for PharmaIntel.

Loads settings from environment variables (and optional .env file) so that
database credentials and paths are never hardcoded in source code.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

# Resolve project root as two levels above src/utils/config.py
PROJECT_ROOT: Path = Path(__file__).resolve().parents[2]

# Load .env file from project root if present (does not override existing env vars)
load_dotenv(PROJECT_ROOT / ".env", override=False)


@dataclass(frozen=True)
class Settings:
    """Immutable runtime settings for PharmaIntel."""

    project_root: Path = PROJECT_ROOT
    app_env: str = os.getenv("APP_ENV", "development")
    app_timezone: str = os.getenv("APP_TIMEZONE", "Asia/Kolkata")
    default_currency: str = os.getenv("DEFAULT_CURRENCY", "INR")
    log_level: str = os.getenv("LOG_LEVEL", "INFO")

    # Data directories
    raw_data_dir: Path = PROJECT_ROOT / os.getenv("RAW_DATA_DIR", "data/raw")
    processed_data_dir: Path = PROJECT_ROOT / os.getenv("PROCESSED_DATA_DIR", "data/processed")
    rejected_data_dir: Path = PROJECT_ROOT / os.getenv("REJECTED_DATA_DIR", "data/rejected")
    models_dir: Path = PROJECT_ROOT / os.getenv("MODELS_DIR", "models")

    # Database settings
    db_backend: str = os.getenv("DB_BACKEND", "postgresql").lower()
    postgres_host: str = os.getenv("POSTGRES_HOST", "localhost")
    postgres_port: int = int(os.getenv("POSTGRES_PORT", "5432"))
    postgres_db: str = os.getenv("POSTGRES_DB", "pharmaintel")
    postgres_user: str = os.getenv("POSTGRES_USER", "pharmaintel_user")
    postgres_password: str = os.getenv("POSTGRES_PASSWORD", "")
    explicit_database_url: str = os.getenv("DATABASE_URL", "")

    # Optional analysis reference date (ISO YYYY-MM-DD)
    analysis_date: str = os.getenv("ANALYSIS_DATE", "")

    @property
    def medstock_raw_dir(self) -> Path:
        """Directory containing the downloaded raw medstock CSV files."""
        return self.raw_data_dir / "medstock"

    @property
    def medstock_metadata_dir(self) -> Path:
        """Directory containing the original medstock generation metadata JSON files."""
        return self.raw_data_dir / "medstock_metadata"

    @property
    def database_url(self) -> str:
        """Build SQLAlchemy database URL from environment variables."""
        if self.explicit_database_url:
            return self.explicit_database_url
        if self.db_backend == "sqlite":
            sqlite_path = self.project_root / "data" / "pharmaintel.db"
            return f"sqlite:///{sqlite_path.as_posix()}"
        return (
            f"postgresql+psycopg2://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


def get_settings() -> Settings:
    """Return an instance of application Settings."""
    return Settings()
