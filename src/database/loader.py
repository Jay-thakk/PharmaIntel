"""Idempotent batch loader from PharmaIntel processed Parquet files into SQL DB.

Loads normalized tables in dependency-safe FK order using chunked inserts so
memory usage stays bounded even for 1M+ sales rows. Works identically against
PostgreSQL (production) and SQLite (local fallback when PostgreSQL is absent).
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
from sqlalchemy import Engine, delete

from src.database.connection import create_db_engine, init_schema
from src.database.models import (
    Branch,
    Category,
    DataQualityReport,
    ImportLog,
    InventoryMovement,
    Medicine,
    MedicineBatch,
    Purchase,
    Sale,
    StockSnapshot,
    Supplier,
)
from src.utils.config import get_settings
from src.utils.logging_config import get_logger


def _to_date_col(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series).dt.date


def _bulk_insert_df(
    engine: Engine,
    df: pd.DataFrame,
    table_name: str,
    chunksize: int = 25_000,
) -> int:
    """Insert a DataFrame in bounded chunks inside a transaction."""
    if len(df) == 0:
        return 0
    df.to_sql(
        name=table_name,
        con=engine,
        if_exists="append",
        index=False,
        chunksize=chunksize,
        method=None if engine.dialect.name == "sqlite" else "multi",
    )
    return int(len(df))


def load_processed_to_db(
    processed_dir: Path | None = None,
    database_url: str | None = None,
    reset_existing: bool = True,
    chunksize: int = 25_000,
) -> dict[str, Any]:
    """Load all validated Parquet tables into the configured SQL database."""
    settings = get_settings()
    processed_dir = processed_dir or settings.processed_data_dir
    logger = get_logger("pharmaintel.db_loader", level=settings.log_level)

    engine = create_db_engine(database_url=database_url)
    init_schema(engine)
    t0 = time.perf_counter()
    logger.info("Connected to DB dialect=%s", engine.dialect.name)

    # Read data quality metadata generated in Phase 2
    dq_path = processed_dir / "data_quality_report.json"
    dq = json.loads(dq_path.read_text(encoding="utf-8"))
    run_id = dq["run_id"]
    snapshot_date = pd.Timestamp(dq["inventory_reconciliation"]["as_of_date"]).date()

    # Clear tables in reverse FK order when performing an idempotent full reload
    if reset_existing:
        logger.info("Resetting existing rows in reverse FK order for idempotent reload...")
        with engine.begin() as conn:
            for model in (
                InventoryMovement,
                StockSnapshot,
                Sale,
                Purchase,
                MedicineBatch,
                Medicine,
                Supplier,
                Branch,
                Category,
                ImportLog,
                DataQualityReport,
            ):
                conn.execute(delete(model))

    counts: dict[str, int] = {}

    now_utc = datetime.now(timezone.utc)

    # 1. Categories
    df_cat = pd.read_parquet(processed_dir / "categories.parquet")
    counts["categories"] = _bulk_insert_df(engine, df_cat, "categories", chunksize)

    # 2. Branches
    df_br = pd.read_parquet(processed_dir / "branches.parquet").copy()
    df_br["created_at"] = now_utc
    counts["branches"] = _bulk_insert_df(engine, df_br, "branches", chunksize)

    # 3. Suppliers
    df_sup = pd.read_parquet(processed_dir / "suppliers.parquet").copy()
    df_sup["created_at"] = now_utc
    counts["suppliers"] = _bulk_insert_df(engine, df_sup, "suppliers", chunksize)

    # 4. Medicines
    df_med = pd.read_parquet(processed_dir / "medicines.parquet")
    counts["medicines"] = _bulk_insert_df(engine, df_med, "medicines", chunksize)

    # 5. Medicine Batches
    df_bat = pd.read_parquet(processed_dir / "batches.parquet")
    df_bat["manufacture_date"] = _to_date_col(df_bat["manufacture_date"])
    df_bat["expiry_date"] = _to_date_col(df_bat["expiry_date"])
    counts["medicine_batches"] = _bulk_insert_df(engine, df_bat, "medicine_batches", chunksize)

    # 6. Purchases
    df_pur = pd.read_parquet(processed_dir / "purchases.parquet")
    df_pur["purchase_date"] = _to_date_col(df_pur["purchase_date"])
    counts["purchases"] = _bulk_insert_df(engine, df_pur, "purchases", chunksize)

    # 7. Sales (1.02M+ rows)
    logger.info("Loading sales fact table in chunks of %d...", chunksize)
    df_sal = pd.read_parquet(processed_dir / "sales.parquet")
    df_sal["transaction_date"] = _to_date_col(df_sal["transaction_date"])
    counts["sales"] = _bulk_insert_df(engine, df_sal, "sales", chunksize)

    # 8. Inventory Movements (derived EXPIRED_WRITEOFF rows; purchases/sales live in fact tables)
    df_wo = pd.read_parquet(processed_dir / "expired_write_offs.parquet")
    if len(df_wo) > 0:
        df_mov = pd.DataFrame(
            {
                "movement_date": _to_date_col(df_wo["write_off_date"]),
                "branch_id": df_wo["branch_id"],
                "medicine_id": df_wo["medicine_id"],
                "batch_id": df_wo["batch_id"],
                "movement_type": "EXPIRED_WRITEOFF",
                "quantity_delta": -df_wo["expired_qty"].astype("int64"),
                "unit_cost_inr": df_wo["unit_purchase_price"],
                "reference_id": df_wo["batch_id"],
                "notes": "Derived chronological batch expiry write-off",
            }
        )
        counts["inventory_movements"] = _bulk_insert_df(engine, df_mov, "inventory_movements", chunksize)
    else:
        counts["inventory_movements"] = 0

    # 9. Stock Snapshots (batch-level closing stock as of snapshot_date)
    df_inv = pd.read_parquet(processed_dir / "batch_inventory.parquet")
    df_snap = pd.DataFrame(
        {
            "snapshot_date": snapshot_date,
            "branch_id": df_inv["branch_id"],
            "medicine_id": df_inv["medicine_id"],
            "batch_id": df_inv["batch_id"],
            "supplier_id": df_inv["supplier_id"],
            "purchased_qty": df_inv["purchased_qty"].astype("int64"),
            "sold_qty": df_inv["sold_qty"].astype("int64"),
            "expired_qty": df_inv["expired_qty"].astype("int64"),
            "closing_stock": df_inv["closing_stock"].astype("int64"),
            "unit_purchase_price": df_inv["unit_purchase_price"],
            "closing_stock_value_inr": df_inv["closing_stock_value_inr"],
            "expired_value_inr": df_inv["expired_value_inr"],
            "expiry_date": _to_date_col(df_inv["expiry_date"]),
            "days_to_expiry": df_inv["days_to_expiry"].astype("int64"),
            "is_expired": df_inv["is_expired"].astype(bool),
        }
    )
    counts["stock_snapshots"] = _bulk_insert_df(engine, df_snap, "stock_snapshots", chunksize)

    # 10. Import Logs
    log_rows = [
        {
            "run_id": run_id,
            "file_name": info["source_file"],
            "sha256_checksum": info["sha256"],
            "data_source": dq["data_source"],
            "is_synthetic_data": bool(dq["is_synthetic_data"]),
            "rows_total": int(info["total_records"]),
            "rows_valid": int(info["valid_records"]),
            "rows_rejected": int(info["invalid_records"]),
            "status": "SUCCESS",
            "error_message": None,
            "imported_at": now_utc,
        }
        for info in dq["tables"].values()
    ]
    counts["import_logs"] = _bulk_insert_df(engine, pd.DataFrame(log_rows), "import_logs", chunksize)

    # 11. Data Quality Reports
    ov = dq["overall"]
    dq_row = pd.DataFrame(
        [
            {
                "run_id": run_id,
                "total_records": int(ov["total_records"]),
                "valid_records": int(ov["valid_records"]),
                "invalid_records": int(ov["invalid_records"]),
                "duplicate_records": int(ov["duplicate_records"]),
                "missing_values": int(ov["missing_values"]),
                "outliers_flagged": int(ov["outliers_flagged"]),
                "data_completeness_pct": float(ov["data_completeness_pct"]),
                "data_validity_pct": float(ov["data_validity_pct"]),
                "reconciliation_passed": bool(dq["inventory_reconciliation"]["reconciliation_passed"]),
                "report_json": json.dumps(dq),
                "generated_at": now_utc,
            }
        ]
    )
    counts["data_quality_reports"] = _bulk_insert_df(engine, dq_row, "data_quality_reports", chunksize)

    elapsed = round(time.perf_counter() - t0, 2)
    logger.info("DB load complete in %.2fs | counts=%s", elapsed, counts)
    return {
        "dialect": engine.dialect.name,
        "run_id": run_id,
        "elapsed_seconds": elapsed,
        "row_counts": counts,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Load PharmaIntel processed Parquet tables into SQL database")
    parser.add_argument("--db-url", type=str, default=None, help="Override SQLAlchemy DATABASE_URL")
    parser.add_argument("--no-reset", action="store_true", help="Append without clearing existing rows")
    args = parser.parse_args()

    result = load_processed_to_db(database_url=args.db_url, reset_existing=not args.no_reset)
    print("\n=== PharmaIntel Database Load Summary ===")
    print(f"Dialect : {result['dialect']}")
    print(f"Run ID  : {result['run_id']}")
    print(f"Elapsed : {result['elapsed_seconds']}s")
    for tbl, cnt in result["row_counts"].items():
        print(f"  - {tbl:22s}: {cnt:>10,}")


if __name__ == "__main__":
    main()
