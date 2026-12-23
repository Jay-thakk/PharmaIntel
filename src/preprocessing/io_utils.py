"""Input/output helpers and standardization utilities for PharmaIntel ETL.

Supports CSV and Excel imports, currency standardization to INR, multi-format
date standardization, product-name normalization, and SHA-256 import tracking
to prevent duplicate dataset imports.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from src.preprocessing.data_profiler import compute_sha256

SUPPORTED_EXTENSIONS: frozenset[str] = frozenset({".csv", ".xlsx", ".xls"})
_CURRENCY_PATTERN = re.compile(r"(?:INR|Rs\.?|₹|,|\s)+", flags=re.IGNORECASE)
_MULTISPACE_PATTERN = re.compile(r"\s+")
# Common dosage units that should stay lowercase for pharmacy readability
_UNIT_REPLACEMENTS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(\d+(?:\.\d+)?)\s*(MG)\b", re.IGNORECASE), r"\1mg"),
    (re.compile(r"\b(\d+(?:\.\d+)?)\s*(MCG)\b", re.IGNORECASE), r"\1mcg"),
    (re.compile(r"\b(\d+(?:\.\d+)?)\s*(ML)\b", re.IGNORECASE), r"\1ml"),
    (re.compile(r"\b(\d+(?:\.\d+)?)\s*(GM|G)\b", re.IGNORECASE), r"\1g"),
    (re.compile(r"\b(\d+(?:\.\d+)?)\s*(IU)\b", re.IGNORECASE), r"\1IU"),
]


def load_tabular_file(file_path: Path, sheet_name: str | int = 0) -> pd.DataFrame:
    """Load a CSV or Excel file into a Pandas DataFrame with clean column headers."""
    suffix = file_path.suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Unsupported file format '{suffix}' for {file_path.name}. "
            f"Supported formats: {sorted(SUPPORTED_EXTENSIONS)}"
        )

    if suffix == ".csv":
        df = pd.read_csv(file_path, low_memory=False)
    else:
        df = pd.read_excel(file_path, sheet_name=sheet_name)

    # Normalize column headers (strip whitespace, lowercase, spaces -> underscores)
    df.columns = [
        _MULTISPACE_PATTERN.sub("_", str(col).strip().lower())
        for col in df.columns
    ]
    return df


def parse_inr_currency(series: pd.Series) -> pd.Series:
    """Convert currency-like strings (e.g., '₹1,250.50', 'INR 99.00', 'Rs. 40') to float64.

    Unparseable values become NaN (never silently replaced with 0).
    """
    if pd.api.types.is_numeric_dtype(series):
        return pd.to_numeric(series, errors="coerce").astype("float64")

    cleaned = (
        series.astype("string")
        .str.strip()
        .str.replace(_CURRENCY_PATTERN, "", regex=True)
    )
    # Replace empty strings with NA before numeric coercion
    cleaned = cleaned.replace({"": pd.NA, "-": pd.NA})
    return pd.to_numeric(cleaned, errors="coerce").astype("float64")


def standardize_dates(series: pd.Series) -> pd.Series:
    """Parse common date formats cleanly into timezone-naive datetime64[ns] (normalized to midnight).

    Handles ISO YYYY-MM-DD as fast path and falls back to day-first parsing for
    values like DD/MM/YYYY or DD-MM-YYYY (common in Indian pharmacy exports).
    Invalid dates remain NaT so validators can quarantine them explicitly.
    """
    if pd.api.types.is_datetime64_any_dtype(series):
        return series.dt.normalize()

    str_series = series.astype("string").str.strip()
    # Fast path: ISO YYYY-MM-DD format
    parsed = pd.to_datetime(str_series, format="%Y-%m-%d", errors="coerce")

    # Fallback for any remaining non-null values that didn't match strict ISO
    unresolved_mask = parsed.isna() & str_series.notna() & (str_series != "")
    if unresolved_mask.any():
        fallback_vals = str_series.loc[unresolved_mask]
        iso_dt = pd.to_datetime(fallback_vals, errors="coerce", format="mixed", dayfirst=True)
        parsed.loc[unresolved_mask] = iso_dt

    return parsed.dt.normalize()


def standardize_product_name(name: Any) -> str:
    """Normalize whitespace and dosage-unit casing for a medicine name."""
    if pd.isna(name):
        return ""
    text = _MULTISPACE_PATTERN.sub(" ", str(name).strip())
    for pattern, repl in _UNIT_REPLACEMENTS:
        text = pattern.sub(repl, text)
    return text


def standardize_product_name_series(series: pd.Series) -> pd.Series:
    """Vectorized-friendly wrapper for standardizing medicine names."""
    # Only process unique values for speed on large datasets
    uniques = series.dropna().unique()
    mapping = {u: standardize_product_name(u) for u in uniques}
    return series.map(mapping)


def build_product_match_key(series: pd.Series) -> pd.Series:
    """Create lowercase alphanumeric matching key for near-duplicate medicine detection."""
    return (
        series.astype("string")
        .str.lower()
        .str.replace(r"[^a-z0-9]+", " ", regex=True)
        .str.strip()
    )


class ImportManifest:
    """Tracks SHA-256 hashes of successfully processed source files."""

    def __init__(self, manifest_path: Path) -> None:
        self.manifest_path = manifest_path
        self._records: dict[str, dict[str, Any]] = {}
        self._load()

    def _load(self) -> None:
        if self.manifest_path.exists():
            try:
                data = json.loads(self.manifest_path.read_text(encoding="utf-8"))
                self._records = data.get("files", {})
            except (json.JSONDecodeError, OSError):
                self._records = {}

    def is_already_imported(self, file_path: Path) -> bool:
        """Return True if a file with identical SHA-256 hash was already imported."""
        digest = compute_sha256(file_path)
        return digest in self._records

    def check_batch_duplicates(self, file_paths: list[Path]) -> list[str]:
        """Return names of files whose SHA-256 hashes already exist in the manifest."""
        duplicates: list[str] = []
        for path in file_paths:
            if self.is_already_imported(path):
                duplicates.append(path.name)
        return duplicates

    def record_import(self, file_paths: list[Path], run_id: str) -> None:
        """Persist SHA-256 hashes for a completed ETL run."""
        now_utc = datetime.now(timezone.utc).isoformat()
        for path in file_paths:
            digest = compute_sha256(path)
            self._records[digest] = {
                "file_name": path.name,
                "file_size_bytes": int(path.stat().st_size),
                "run_id": run_id,
                "imported_at_utc": now_utc,
            }
        self.manifest_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "last_updated_utc": now_utc,
            "total_tracked_files": len(self._records),
            "files": self._records,
        }
        self.manifest_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
