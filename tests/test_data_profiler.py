"""Unit tests for Phase 1 raw dataset profiler."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.preprocessing.data_profiler import compute_sha256, profile_csv, profile_directory


def test_profile_csv_detects_nulls_duplicates_and_negatives(tmp_path: Path) -> None:
    csv_file = tmp_path / "sample.csv"
    df = pd.DataFrame(
        {
            "id": [1, 2, 2, 3],
            "sale_date": ["2025-01-01", "2025-01-02", "2025-01-02", "bad-date"],
            "quantity": [10, -5, -5, 0],
            "notes": ["ok", None, None, "check"],
        }
    )
    df.to_csv(csv_file, index=False)

    profile = profile_csv(csv_file)

    assert profile["row_count"] == 4
    assert profile["column_count"] == 4
    assert profile["exact_duplicate_rows"] == 1
    assert profile["total_null_cells"] == 2
    assert profile["completeness_pct"] == 87.5
    assert len(profile["sha256"]) == 64

    cols = {c["name"]: c for c in profile["columns"]}
    assert cols["quantity"]["negative_count"] == 2
    assert cols["quantity"]["zero_count"] == 1
    assert cols["sale_date"]["invalid_date_count"] == 1


def test_profile_csv_handles_empty_table(tmp_path: Path) -> None:
    csv_file = tmp_path / "empty.csv"
    pd.DataFrame(columns=["id", "name", "price"]).to_csv(csv_file, index=False)

    profile = profile_csv(csv_file)

    assert profile["row_count"] == 0
    assert profile["column_count"] == 3
    assert profile["exact_duplicate_rows"] == 0
    assert profile["total_null_cells"] == 0
    assert profile["completeness_pct"] == 100.0


def test_profile_directory_aggregates_files_and_writes_json(tmp_path: Path) -> None:
    (tmp_path / "a.csv").write_text("id,val\n1,10\n2,20\n", encoding="utf-8")
    (tmp_path / "b.csv").write_text("id,val\n3,30\n", encoding="utf-8")
    out_json = tmp_path / "out" / "profile.json"

    report = profile_directory(tmp_path, output_json=out_json)

    assert report["file_count"] == 2
    assert report["total_rows_across_files"] == 3
    assert set(report["tables"].keys()) == {"a", "b"}
    assert out_json.exists()
    assert compute_sha256(tmp_path / "a.csv") == report["tables"]["a"]["sha256"]
