"""Phase 1 Raw Dataset Profiler for PharmaIntel.

Inspects raw CSV files without modifying them and produces a structured
schema profile (columns, inferred dtypes, row counts, null counts, duplicates,
cardinality, min/max ranges, sample values, and SHA-256 checksums for
provenance and duplicate-import protection).
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd


def compute_sha256(file_path: Path, chunk_size: int = 1024 * 1024) -> str:
    """Compute SHA-256 checksum of a file for provenance tracking."""
    hasher = hashlib.sha256()
    with file_path.open("rb") as fh:
        while True:
            chunk = fh.read(chunk_size)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest()


def profile_csv(file_path: Path, sample_rows: int = 3) -> dict[str, Any]:
    """Return a structured profiling report for a single CSV file."""
    df = pd.read_csv(file_path, low_memory=False)
    total_rows = int(len(df))
    total_cols = int(len(df.columns))
    exact_duplicates = int(df.duplicated().sum())
    total_cells = total_rows * total_cols if total_rows and total_cols else 0
    total_nulls = int(df.isna().sum().sum())
    completeness_pct = (
        round(((total_cells - total_nulls) / total_cells) * 100.0, 2)
        if total_cells > 0
        else 100.0
    )

    columns_profile: list[dict[str, Any]] = []
    for col in df.columns:
        series = df[col]
        null_count = int(series.isna().sum())
        null_pct = round((null_count / total_rows) * 100.0, 2) if total_rows else 0.0
        unique_count = int(series.nunique(dropna=True))
        non_null = series.dropna()
        sample_values = [str(v) for v in non_null.head(sample_rows).tolist()]

        col_info: dict[str, Any] = {
            "name": str(col),
            "dtype": str(series.dtype),
            "null_count": null_count,
            "null_pct": null_pct,
            "unique_count": unique_count,
            "is_unique_non_null": bool(unique_count == len(non_null) and len(non_null) > 0),
            "sample_values": sample_values,
        }

        if pd.api.types.is_numeric_dtype(series) and len(non_null) > 0:
            col_info["min"] = float(non_null.min())
            col_info["max"] = float(non_null.max())
            col_info["mean"] = round(float(non_null.mean()), 4)
            col_info["negative_count"] = int((non_null < 0).sum())
            col_info["zero_count"] = int((non_null == 0).sum())
        elif len(non_null) > 0 and (
            "date" in col.lower() or "time" in col.lower() or col.lower().endswith("_at")
        ):
            parsed = pd.to_datetime(non_null, errors="coerce")
            valid_dates = parsed.dropna()
            if len(valid_dates) > 0:
                col_info["date_min"] = valid_dates.min().isoformat()
                col_info["date_max"] = valid_dates.max().isoformat()
                col_info["invalid_date_count"] = int(parsed.isna().sum())

        columns_profile.append(col_info)

    return {
        "file_name": file_path.name,
        "file_size_bytes": int(file_path.stat().st_size),
        "sha256": compute_sha256(file_path),
        "row_count": total_rows,
        "column_count": total_cols,
        "exact_duplicate_rows": exact_duplicates,
        "total_null_cells": total_nulls,
        "completeness_pct": completeness_pct,
        "columns": columns_profile,
    }


def profile_directory(raw_dir: Path, output_json: Path | None = None) -> dict[str, Any]:
    """Profile all CSV files in a directory and optionally save JSON report."""
    csv_files = sorted(raw_dir.glob("*.csv"))
    tables: dict[str, Any] = {}
    for csv_path in csv_files:
        tables[csv_path.stem] = profile_csv(csv_path)

    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_directory": str(raw_dir),
        "file_count": len(csv_files),
        "total_rows_across_files": sum(t["row_count"] for t in tables.values()),
        "tables": tables,
    }

    if output_json is not None:
        output_json.parent.mkdir(parents=True, exist_ok=True)
        output_json.write_text(json.dumps(report, indent=2), encoding="utf-8")

    return report


def main() -> None:
    """CLI entry point to profile the downloaded medstock raw CSV files."""
    from src.utils.config import get_settings

    settings = get_settings()
    raw_dir = settings.medstock_raw_dir
    output_json = settings.project_root / "docs" / "phase1_raw_profile.json"
    if not raw_dir.exists():
        raise FileNotFoundError(f"Raw dataset directory not found: {raw_dir}")

    report = profile_directory(raw_dir, output_json=output_json)
    print(f"Profiled {report['file_count']} CSV files "
          f"({report['total_rows_across_files']:,} total rows) -> {output_json}")
    for name, info in report["tables"].items():
        print(
            f"  - {name:12s} | rows={info['row_count']:>9,} | cols={info['column_count']:>2} "
            f"| nulls={info['total_null_cells']:>6,} | dupes={info['exact_duplicate_rows']:>5,} "
            f"| completeness={info['completeness_pct']:>6.2f}%"
        )


if __name__ == "__main__":
    main()
