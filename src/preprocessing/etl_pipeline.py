"""Reusable end-to-end ETL Pipeline for PharmaIntel (Phase 2).

Workflow:
1. Check SHA-256 import manifest to prevent accidental duplicate dataset imports.
2. Extract raw CSV/Excel files without modifying data/raw/.
3. Validate, standardize (INR, ISO dates, medicine names), detect duplicates,
   flag IQR outliers (without deleting), and check referential integrity.
4. Quarantine invalid rows to data/rejected/<run_id>/<table>_rejected.csv with
   explicit rejection reasons.
5. Reconstruct batch-level inventory & expiry write-offs chronologically.
6. Persist cleaned tables to data/processed/*.parquet (fast columnar storage)
   and generate data/processed/data_quality_report.json.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from src.preprocessing.data_profiler import compute_sha256
from src.preprocessing.inventory_replay import reconcile_inventory
from src.preprocessing.io_utils import ImportManifest, load_tabular_file
from src.preprocessing.schemas import LOAD_ORDER, TABLE_SCHEMAS
from src.preprocessing.validators import ValidationResult, validate_and_clean_table
from src.utils.config import get_settings
from src.utils.logging_config import get_logger


def _find_table_file(raw_dir: Path, stem: str) -> Path:
    """Locate a table file in CSV or Excel format."""
    for ext in (".csv", ".xlsx", ".xls"):
        candidate = raw_dir / f"{stem}{ext}"
        if candidate.exists():
            return candidate
    raise FileNotFoundError(
        f"Expected file for table '{stem}' (.csv, .xlsx, or .xls) not found in {raw_dir}"
    )


def run_etl(
    raw_dir: Path | None = None,
    processed_dir: Path | None = None,
    rejected_dir: Path | None = None,
    force: bool = False,
    data_source_label: str = "SujalTiwari1/medstock v1.0 (Synthetic)",
    is_synthetic: bool = True,
    as_of_date: str | None = None,
) -> dict[str, Any]:
    """Execute the full PharmaIntel ETL pipeline and return the data quality report."""
    settings = get_settings()
    raw_dir = raw_dir or settings.medstock_raw_dir
    processed_dir = processed_dir or settings.processed_data_dir
    rejected_dir = rejected_dir or settings.rejected_data_dir
    log_file = settings.project_root / "logs" / "etl.log"
    logger = get_logger("pharmaintel.etl", level=settings.log_level, log_file=log_file)

    processed_dir.mkdir(parents=True, exist_ok=True)
    rejected_dir.mkdir(parents=True, exist_ok=True)

    run_started = datetime.now(timezone.utc)
    run_id = run_started.strftime("%Y%m%dT%H%M%SZ")
    logger.info("Starting PharmaIntel ETL run %s from %s", run_id, raw_dir)

    # Locate source files in dependency order
    source_files: dict[str, Path] = {
        name: _find_table_file(raw_dir, name) for name in LOAD_ORDER
    }

    # Duplicate import protection using SHA-256 checksums
    manifest_path = processed_dir / "import_manifest.json"
    manifest = ImportManifest(manifest_path)
    if not force:
        already = manifest.check_batch_duplicates(list(source_files.values()))
        if already and len(already) == len(source_files):
            msg = (
                f"All {len(already)} source files were already imported (SHA-256 match in "
                f"{manifest_path.name}). Pass force=True (--force) to re-run."
            )
            logger.warning(msg)
            raise RuntimeError(msg)

    # Extract, validate, clean, and quarantine each table in FK dependency order
    clean_tables: dict[str, pd.DataFrame] = {}
    results: dict[str, ValidationResult] = {}
    table_reports: dict[str, Any] = {}
    run_rejected_dir = rejected_dir / run_id
    source_checksums: dict[str, str] = {}

    for table_name in LOAD_ORDER:
        schema = TABLE_SCHEMAS[table_name]
        file_path = source_files[table_name]
        source_checksums[table_name] = compute_sha256(file_path)

        logger.info("Extracting %s (%s)...", table_name, file_path.name)
        raw_df = load_tabular_file(file_path)

        res = validate_and_clean_table(
            raw_df=raw_df,
            schema=schema,
            reference_tables=clean_tables,
        )
        results[table_name] = res
        clean_tables[table_name] = res.valid_df
        table_reports[table_name] = res.to_summary_dict(total_cols=len(raw_df.columns))
        table_reports[table_name]["source_file"] = file_path.name
        table_reports[table_name]["sha256"] = source_checksums[table_name]

        # Write cleaned table as Parquet for fast analytics & dashboard loading
        out_parquet = processed_dir / f"{table_name}.parquet"
        res.valid_df.to_parquet(out_parquet, index=False)

        # Save quarantined invalid rows (never silently dropped)
        if res.rejected_count > 0:
            run_rejected_dir.mkdir(parents=True, exist_ok=True)
            rej_path = run_rejected_dir / f"{table_name}_rejected.csv"
            res.rejected_df.to_csv(rej_path, index=False)
            logger.warning(
                "Quarantined %d invalid rows for %s -> %s",
                res.rejected_count,
                table_name,
                rej_path,
            )

        logger.info(
            "Validated %s: total=%d, valid=%d, rejected=%d, dupes_pk=%d, outliers=%d",
            table_name,
            res.total_input_rows,
            res.valid_count,
            res.rejected_count,
            res.duplicate_pk_count,
            res.total_outliers_flagged,
        )

    # Batch-level inventory & expiry reconciliation
    logger.info("Reconciling batch-level inventory and expiry write-offs...")
    recon = reconcile_inventory(
        batches_df=clean_tables["batches"],
        purchases_df=clean_tables["purchases"],
        sales_df=clean_tables["sales"],
        as_of_date=as_of_date or settings.analysis_date or None,
    )
    recon.batch_inventory_df.to_parquet(processed_dir / "batch_inventory.parquet", index=False)
    recon.expired_write_offs_df.to_parquet(processed_dir / "expired_write_offs.parquet", index=False)

    # Build monthly aggregated sales summary artifact for quick checks
    sales_df = clean_tables["sales"]
    if len(sales_df) > 0:
        monthly_sales = (
            sales_df.assign(year_month=sales_df["transaction_date"].dt.to_period("M").astype(str))
            .groupby("year_month", as_index=False)
            .agg(
                transactions=("transaction_id", "nunique"),
                sales_lines=("quantity", "size"),
                units_sold=("quantity", "sum"),
                gross_revenue_inr=("gross_amount", "sum"),
                total_discount_inr=("discount", "sum"),
                net_revenue_inr=("total_amount", "sum"),
            )
            .sort_values("year_month")
        )
        for col in ("gross_revenue_inr", "total_discount_inr", "net_revenue_inr"):
            monthly_sales[col] = monthly_sales[col].round(2)
        monthly_sales.to_parquet(processed_dir / "monthly_sales_summary.parquet", index=False)

    # Compute overall data quality metrics
    total_records = sum(r.total_input_rows for r in results.values())
    valid_records = sum(r.valid_count for r in results.values())
    invalid_records = sum(r.rejected_count for r in results.values())
    duplicate_records = sum(r.duplicate_pk_count for r in results.values())
    missing_values = sum(r.total_missing_cells for r in results.values())
    outliers_flagged = sum(r.total_outliers_flagged for r in results.values())
    weighted_completeness = (
        round(
            sum(
                table_reports[t]["completeness_pct"] * table_reports[t]["total_records"]
                for t in LOAD_ORDER
            )
            / total_records,
            2,
        )
        if total_records > 0
        else 100.0
    )

    finished_utc = datetime.now(timezone.utc)
    quality_report: dict[str, Any] = {
        "run_id": run_id,
        "started_at_utc": run_started.isoformat(),
        "last_successful_import_utc": finished_utc.isoformat(),
        "duration_seconds": round((finished_utc - run_started).total_seconds(), 2),
        "data_source": data_source_label,
        "is_synthetic_data": is_synthetic,
        "currency": "INR",
        "overall": {
            "total_records": total_records,
            "valid_records": valid_records,
            "invalid_records": invalid_records,
            "duplicate_records": duplicate_records,
            "missing_values": missing_values,
            "outliers_flagged": outliers_flagged,
            "data_completeness_pct": weighted_completeness,
            "data_validity_pct": (
                round((valid_records / total_records) * 100.0, 2) if total_records > 0 else 100.0
            ),
        },
        "inventory_reconciliation": recon.summary,
        "tables": table_reports,
        "quarantine_directory": str(run_rejected_dir) if invalid_records > 0 else None,
        "output_directory": str(processed_dir),
    }

    report_path = processed_dir / "data_quality_report.json"
    report_path.write_text(json.dumps(quality_report, indent=2), encoding="utf-8")

    # Record SHA-256 hashes in manifest only after successful completion
    manifest.record_import(list(source_files.values()), run_id=run_id)
    logger.info(
        "ETL run %s completed in %.2fs | valid=%d/%d | completeness=%.2f%% | recon_passed=%s",
        run_id,
        quality_report["duration_seconds"],
        valid_records,
        total_records,
        weighted_completeness,
        recon.summary["reconciliation_passed"],
    )
    return quality_report


def main() -> None:
    parser = argparse.ArgumentParser(description="Run PharmaIntel Phase 2 ETL Pipeline")
    parser.add_argument("--raw-dir", type=Path, default=None, help="Directory with raw CSV/Excel files")
    parser.add_argument("--processed-dir", type=Path, default=None, help="Output directory for Parquet & reports")
    parser.add_argument("--rejected-dir", type=Path, default=None, help="Quarantine directory for invalid rows")
    parser.add_argument("--as-of-date", type=str, default=None, help="Optional YYYY-MM-DD analysis date")
    parser.add_argument("--force", action="store_true", help="Re-run even if SHA-256 matches previous import")
    args = parser.parse_args()

    report = run_etl(
        raw_dir=args.raw_dir,
        processed_dir=args.processed_dir,
        rejected_dir=args.rejected_dir,
        force=args.force,
        as_of_date=args.as_of_date,
    )
    ov = report["overall"]
    rc = report["inventory_reconciliation"]
    print("\n=== PharmaIntel ETL Summary ===")
    print(f"Run ID           : {report['run_id']} ({report['duration_seconds']}s)")
    print(f"Source           : {report['data_source']}")
    print(f"Total records    : {ov['total_records']:,}")
    print(f"Valid records    : {ov['valid_records']:,} ({ov['data_validity_pct']}%)")
    print(f"Invalid/Quarant. : {ov['invalid_records']:,}")
    print(f"Duplicates (PK)  : {ov['duplicate_records']:,}")
    print(f"Missing values   : {ov['missing_values']:,}")
    print(f"Outliers flagged : {ov['outliers_flagged']:,} (retained)")
    print(f"Completeness     : {ov['data_completeness_pct']}%")
    print("\n=== Batch-Level Inventory Reconciliation ===")
    print(f"As-of date       : {rc['as_of_date']}")
    print(f"Purchased units  : {rc['total_purchased_units']:,}")
    print(f"Sold units       : {rc['total_sold_units']:,}")
    print(f"Expired units    : {rc['total_expired_write_off_units']:,} (INR {rc['total_expired_write_off_value_inr']:,.2f})")
    print(f"Closing stock    : {rc['total_closing_stock_units']:,} (INR {rc['total_closing_stock_value_inr']:,.2f})")
    print(f"Conservation diff: {rc['conservation_diff']}")
    print(f"Recon passed     : {rc['reconciliation_passed']}")


if __name__ == "__main__":
    main()
