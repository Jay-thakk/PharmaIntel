"""Cached data-loading layer for PharmaIntel Streamlit dashboards.

Reads validated Parquet artifacts from `data/processed/` (fast columnar IO)
and provides clean filtering utilities shared across all dashboard pages.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from src.utils.config import get_settings


@dataclass
class FilterState:
    """Active global filter selections applied across applicable pages."""

    start_date: pd.Timestamp
    end_date: pd.Timestamp
    branches: list[str]
    categories: list[str]
    suppliers: list[str]
    medicines: list[str]
    inventory_statuses: list[str]
    expiry_risks: list[str]
    analysis_date: pd.Timestamp


REQUIRED_PROCESSED_FILES: tuple[str, ...] = (
    "categories.parquet",
    "branches.parquet",
    "suppliers.parquet",
    "medicines.parquet",
    "batches.parquet",
    "purchases.parquet",
    "sales.parquet",
    "batch_inventory.parquet",
    "expired_write_offs.parquet",
    "data_quality_report.json",
)


def _ensure_processed_artifacts(proc_dir: Path, raw_dir: Path) -> None:
    """Auto-build processed Parquet files from raw CSVs if absent (cloud deploy safety net)."""
    missing = [name for name in REQUIRED_PROCESSED_FILES if not (proc_dir / name).exists()]
    if not missing:
        return

    if raw_dir.exists() and any(raw_dir.glob("*.csv")):
        from src.preprocessing.etl_pipeline import run_etl

        run_etl(raw_dir=raw_dir, processed_dir=proc_dir, force=True)
        still_missing = [name for name in REQUIRED_PROCESSED_FILES if not (proc_dir / name).exists()]
        if not still_missing:
            return
        missing = still_missing

    raise FileNotFoundError(
        f"Missing required processed files in '{proc_dir}': {missing}. "
        "Ensure data/processed/*.parquet and data_quality_report.json are committed "
        "or present alongside data/raw/medstock/*.csv, then run "
        "'python -m src.preprocessing.etl_pipeline --force'."
    )


@st.cache_data(show_spinner="Loading PharmaIntel analytics dataset...")
def load_processed_bundle(processed_dir_str: str | None = None) -> dict[str, Any]:
    """Load all validated PharmaIntel Parquet tables & metadata once into cache."""
    settings = get_settings()
    proc_dir = Path(processed_dir_str) if processed_dir_str else settings.processed_data_dir
    _ensure_processed_artifacts(proc_dir, settings.medstock_raw_dir)

    categories = pd.read_parquet(proc_dir / "categories.parquet")
    branches = pd.read_parquet(proc_dir / "branches.parquet")
    suppliers = pd.read_parquet(proc_dir / "suppliers.parquet")
    medicines = pd.read_parquet(proc_dir / "medicines.parquet")
    batches = pd.read_parquet(proc_dir / "batches.parquet")
    purchases = pd.read_parquet(proc_dir / "purchases.parquet")
    sales = pd.read_parquet(proc_dir / "sales.parquet")
    batch_inventory = pd.read_parquet(proc_dir / "batch_inventory.parquet")
    expired_write_offs = pd.read_parquet(proc_dir / "expired_write_offs.parquet")
    dq_report = json.loads((proc_dir / "data_quality_report.json").read_text(encoding="utf-8"))

    # Enrich sales with batch cost, supplier, medicine, category, branch metadata
    sales_enriched = sales.merge(
        batches[["batch_id", "purchase_price", "supplier_id", "expiry_date"]],
        on="batch_id",
        how="left",
    )
    sales_enriched = sales_enriched.merge(
        medicines[["medicine_id", "medicine_name", "category_id", "dosage_form", "manufacturer"]],
        on="medicine_id",
        how="left",
    )
    sales_enriched = sales_enriched.merge(categories, on="category_id", how="left")
    sales_enriched = sales_enriched.merge(
        branches[["branch_id", "branch_name", "area"]],
        on="branch_id",
        how="left",
    )
    sales_enriched["cogs"] = (sales_enriched["quantity"] * sales_enriched["purchase_price"]).round(2)
    sales_enriched["gross_profit"] = (sales_enriched["total_amount"] - sales_enriched["cogs"]).round(2)
    sales_enriched["transaction_date"] = pd.to_datetime(sales_enriched["transaction_date"]).dt.normalize()

    # Optimize repeated string columns to categoricals for fast filtering & low RAM
    for col in ("branch_name", "category_name", "supplier_id", "branch_id", "category_id"):
        if col in sales_enriched.columns:
            sales_enriched[col] = sales_enriched[col].astype("category")

    # Enrich purchases
    purchases_enriched = purchases.merge(
        medicines[["medicine_id", "medicine_name", "category_id"]], on="medicine_id", how="left"
    ).merge(categories, on="category_id", how="left").merge(
        branches[["branch_id", "branch_name"]], on="branch_id", how="left"
    ).merge(suppliers[["supplier_id", "supplier_name"]], on="supplier_id", how="left")
    purchases_enriched["purchase_date"] = pd.to_datetime(purchases_enriched["purchase_date"]).dt.normalize()

    # Enrich batch inventory
    inv_enriched = batch_inventory.merge(
        medicines[["medicine_id", "medicine_name", "category_id", "dosage_form"]], on="medicine_id", how="left"
    ).merge(categories, on="category_id", how="left").merge(
        branches[["branch_id", "branch_name"]], on="branch_id", how="left"
    ).merge(suppliers[["supplier_id", "supplier_name"]], on="supplier_id", how="left")

    # Enrich write-offs
    wo_enriched = expired_write_offs.merge(
        medicines[["medicine_id", "medicine_name", "category_id"]], on="medicine_id", how="left"
    ).merge(categories, on="category_id", how="left").merge(
        branches[["branch_id", "branch_name"]], on="branch_id", how="left"
    ).merge(suppliers[["supplier_id", "supplier_name"]], on="supplier_id", how="left")

    min_date = sales_enriched["transaction_date"].min()
    max_date = sales_enriched["transaction_date"].max()

    return {
        "categories": categories,
        "branches": branches,
        "suppliers": suppliers,
        "medicines": medicines,
        "batches": batches,
        "purchases": purchases_enriched,
        "sales": sales_enriched,
        "batch_inventory": inv_enriched,
        "expired_write_offs": wo_enriched,
        "dq_report": dq_report,
        "min_date": min_date,
        "max_date": max_date,
        "has_timestamps": "transaction_timestamp" in sales.columns and sales["transaction_timestamp"].notna().any(),
        "has_order_delivery": (
            "order_date" in purchases.columns
            and "delivery_date" in purchases.columns
            and purchases["order_date"].notna().any()
        ),
    }


def apply_sales_filters(sales: pd.DataFrame, filters: FilterState) -> pd.DataFrame:
    """Filter enriched sales DataFrame according to active global FilterState."""
    mask = (sales["transaction_date"] >= filters.start_date) & (sales["transaction_date"] <= filters.end_date)
    if filters.branches:
        mask &= sales["branch_name"].isin(filters.branches)
    if filters.categories:
        mask &= sales["category_name"].isin(filters.categories)
    if filters.suppliers:
        mask &= sales["supplier_id"].isin(filters.suppliers)
    if filters.medicines:
        mask &= sales["medicine_name"].isin(filters.medicines)
    return sales.loc[mask]


def apply_purchase_filters(purchases: pd.DataFrame, filters: FilterState) -> pd.DataFrame:
    """Filter enriched purchases DataFrame according to active global FilterState."""
    mask = (purchases["purchase_date"] >= filters.start_date) & (purchases["purchase_date"] <= filters.end_date)
    if filters.branches:
        mask &= purchases["branch_name"].isin(filters.branches)
    if filters.categories:
        mask &= purchases["category_name"].isin(filters.categories)
    if filters.suppliers:
        mask &= purchases["supplier_id"].isin(filters.suppliers)
    if filters.medicines:
        mask &= purchases["medicine_name"].isin(filters.medicines)
    return purchases.loc[mask]


def get_previous_period_sales(sales: pd.DataFrame, filters: FilterState) -> pd.DataFrame | None:
    """Slice an equal-length immediately preceding period if sufficient history exists."""
    period_days = int((filters.end_date - filters.start_date).days) + 1
    prev_end = filters.start_date - pd.Timedelta(days=1)
    prev_start = prev_end - pd.Timedelta(days=period_days - 1)
    if prev_start < sales["transaction_date"].min():
        return None
    prev_filters = FilterState(
        start_date=prev_start,
        end_date=prev_end,
        branches=filters.branches,
        categories=filters.categories,
        suppliers=filters.suppliers,
        medicines=filters.medicines,
        inventory_statuses=filters.inventory_statuses,
        expiry_risks=filters.expiry_risks,
        analysis_date=filters.analysis_date,
    )
    df_prev = apply_sales_filters(sales, prev_filters)
    return df_prev if len(df_prev) > 0 else None
