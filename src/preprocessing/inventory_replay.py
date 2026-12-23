"""Vectorized batch-level inventory & expiry reconciliation engine.

Because the raw medstock dataset has no pre-built inventory table, PharmaIntel
derives stock positions chronologically from validated purchases (+) and sales (-)
per `(branch_id, batch_id)`. Any unsold quantity remaining on a batch's
`expiry_date` (when `expiry_date <= as_of_date`) is written off as expired stock.

Conservation invariant (holds for every branch x batch):
    total_purchased == total_sold + expired_write_off + closing_stock
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd


@dataclass
class ReconciliationResult:
    """Outputs and audit diagnostics from batch-level inventory replay."""

    as_of_date: pd.Timestamp
    batch_inventory_df: pd.DataFrame
    expired_write_offs_df: pd.DataFrame
    negative_stock_events: int
    orphan_sale_without_purchase: int
    post_expiry_sale_events: int
    batch_qty_mismatches: int
    conservation_diff: int
    summary: dict[str, Any]


def reconcile_inventory(
    batches_df: pd.DataFrame,
    purchases_df: pd.DataFrame,
    sales_df: pd.DataFrame,
    as_of_date: pd.Timestamp | str | None = None,
) -> ReconciliationResult:
    """Replay purchases, sales, and expiries per (branch_id, batch_id)."""
    # Resolve analysis reference date
    if as_of_date is None:
        date_candidates: list[pd.Timestamp] = []
        if len(purchases_df) > 0:
            date_candidates.append(pd.to_datetime(purchases_df["purchase_date"]).max())
        if len(sales_df) > 0:
            date_candidates.append(pd.to_datetime(sales_df["transaction_date"]).max())
        ref_date = max(date_candidates) if date_candidates else pd.Timestamp.today().normalize()
    else:
        ref_date = pd.Timestamp(as_of_date).normalize()

    # Filter transactions up to as_of_date (supports historical snapshots!)
    pur = purchases_df.loc[purchases_df["purchase_date"] <= ref_date].copy()
    sal = sales_df.loc[sales_df["transaction_date"] <= ref_date].copy()

    # 1. Verify batches.initial_quantity == sum(all purchases.quantity)
    all_pur_by_batch = purchases_df.groupby("batch_id", as_index=False)["quantity"].sum()
    batch_check = batches_df[["batch_id", "initial_quantity"]].merge(
        all_pur_by_batch, on="batch_id", how="left"
    )
    batch_check["quantity"] = batch_check["quantity"].fillna(0).astype("int64")
    batch_qty_mismatches = int(
        (batch_check["initial_quantity"].astype("int64") != batch_check["quantity"]).sum()
    )

    # 2. Chronological running-balance check (purchases BEFORE sales on same date)
    if len(pur) > 0 or len(sal) > 0:
        pur_events = pur[["branch_id", "batch_id", "purchase_date", "quantity"]].rename(
            columns={"purchase_date": "event_date", "quantity": "delta"}
        )
        pur_events["event_order"] = 0  # receipts precede sales on the same day

        sal_events = sal[["branch_id", "batch_id", "transaction_date", "quantity"]].rename(
            columns={"transaction_date": "event_date"}
        )
        sal_events["delta"] = -sal_events["quantity"]
        sal_events = sal_events.drop(columns=["quantity"])
        sal_events["event_order"] = 1

        events = pd.concat([pur_events, sal_events], ignore_index=True)
        events = events.sort_values(
            ["branch_id", "batch_id", "event_date", "event_order"], kind="mergesort"
        )
        events["running_qty"] = events.groupby(["branch_id", "batch_id"], sort=False)["delta"].cumsum()
        negative_stock_events = int((events["running_qty"] < 0).sum())
    else:
        negative_stock_events = 0

    # 3. Aggregate purchases and sales per (branch_id, batch_id)
    pur_agg = (
        pur.groupby(["branch_id", "batch_id", "medicine_id", "supplier_id"], as_index=False)
        .agg(
            purchased_qty=("quantity", "sum"),
            first_purchase_date=("purchase_date", "min"),
            last_purchase_date=("purchase_date", "max"),
            unit_purchase_price=("unit_purchase_price", "mean"),
        )
    )
    sal_agg = (
        sal.groupby(["branch_id", "batch_id"], as_index=False)
        .agg(
            sold_qty=("quantity", "sum"),
            first_sale_date=("transaction_date", "min"),
            last_sale_date=("transaction_date", "max"),
            sales_lines=("quantity", "size"),
        )
    )

    # Outer merge detects sales referencing a batch never received at that branch
    inv = pur_agg.merge(sal_agg, on=["branch_id", "batch_id"], how="outer", indicator=True)
    orphan_sale_without_purchase = int((inv["_merge"] == "right_only").sum())
    inv = inv.drop(columns=["_merge"])

    inv["purchased_qty"] = inv["purchased_qty"].fillna(0).astype("int64")
    inv["sold_qty"] = inv["sold_qty"].fillna(0).astype("int64")
    inv["sales_lines"] = inv["sales_lines"].fillna(0).astype("int64")

    # Join batch dates and authoritative batch purchase_price
    batch_meta = batches_df[
        ["batch_id", "medicine_id", "supplier_id", "manufacture_date", "expiry_date", "purchase_price"]
    ].rename(
        columns={
            "medicine_id": "_b_med",
            "supplier_id": "_b_sup",
            "purchase_price": "_b_price",
        }
    )
    inv = inv.merge(batch_meta, on="batch_id", how="left")
    inv["medicine_id"] = inv["medicine_id"].fillna(inv["_b_med"])
    inv["supplier_id"] = inv["supplier_id"].fillna(inv["_b_sup"])
    inv["unit_purchase_price"] = inv["_b_price"].fillna(inv["unit_purchase_price"]).round(2)
    inv = inv.drop(columns=["_b_med", "_b_sup", "_b_price"])

    # Check post-expiry sales
    if len(sal) > 0:
        sal_exp = sal[["transaction_date", "batch_id"]].merge(
            batches_df[["batch_id", "expiry_date"]], on="batch_id", how="left"
        )
        post_expiry_sale_events = int(
            (sal_exp["expiry_date"].notna() & (sal_exp["transaction_date"] >= sal_exp["expiry_date"])).sum()
        )
    else:
        post_expiry_sale_events = 0

    # 4. Separate expired write-offs from live closing stock as of `ref_date`
    remaining_before_expiry = inv["purchased_qty"] - inv["sold_qty"]
    is_expired = inv["expiry_date"].notna() & (inv["expiry_date"] <= ref_date)

    inv["expired_qty"] = np.where(
        is_expired & (remaining_before_expiry > 0), remaining_before_expiry, 0
    ).astype("int64")
    inv["closing_stock"] = np.where(
        is_expired, 0, remaining_before_expiry
    ).astype("int64")
    inv["days_to_expiry"] = (inv["expiry_date"] - ref_date).dt.days
    inv["closing_stock_value_inr"] = (inv["closing_stock"] * inv["unit_purchase_price"]).round(2)
    inv["expired_value_inr"] = (inv["expired_qty"] * inv["unit_purchase_price"]).round(2)
    inv["is_expired"] = is_expired

    # Conservation check: purchased == sold + expired + closing (for non-negative remaining rows)
    total_purchased = int(inv["purchased_qty"].sum())
    total_sold = int(inv["sold_qty"].sum())
    total_expired = int(inv["expired_qty"].sum())
    total_closing = int(inv["closing_stock"].sum())
    conservation_diff = total_purchased - (total_sold + total_expired + total_closing)

    # Extract explicit expired write-offs ledger table (positive expired quantities only)
    write_offs = inv.loc[inv["expired_qty"] > 0, [
        "branch_id",
        "batch_id",
        "medicine_id",
        "supplier_id",
        "expiry_date",
        "expired_qty",
        "unit_purchase_price",
        "expired_value_inr",
    ]].copy()
    write_offs = write_offs.rename(columns={"expiry_date": "write_off_date"})
    write_offs["reason"] = "EXPIRED"
    write_offs = write_offs.sort_values(["write_off_date", "branch_id", "batch_id"]).reset_index(drop=True)

    summary = {
        "as_of_date": ref_date.date().isoformat(),
        "branch_batch_records": int(len(inv)),
        "total_purchased_units": total_purchased,
        "total_sold_units": total_sold,
        "total_expired_write_off_units": total_expired,
        "total_closing_stock_units": total_closing,
        "total_closing_stock_value_inr": round(float(inv["closing_stock_value_inr"].sum()), 2),
        "total_expired_write_off_value_inr": round(float(inv["expired_value_inr"].sum()), 2),
        "expired_write_off_lot_branches": int(len(write_offs)),
        "live_positive_stock_lot_branches": int((inv["closing_stock"] > 0).sum()),
        "negative_stock_events": negative_stock_events,
        "orphan_sale_without_purchase": orphan_sale_without_purchase,
        "post_expiry_sale_events": post_expiry_sale_events,
        "batch_qty_mismatches": batch_qty_mismatches,
        "conservation_diff": conservation_diff,
        "reconciliation_passed": bool(
            negative_stock_events == 0
            and orphan_sale_without_purchase == 0
            and post_expiry_sale_events == 0
            and batch_qty_mismatches == 0
            and conservation_diff == 0
        ),
    }

    return ReconciliationResult(
        as_of_date=ref_date,
        batch_inventory_df=inv.sort_values(["branch_id", "batch_id"]).reset_index(drop=True),
        expired_write_offs_df=write_offs,
        negative_stock_events=negative_stock_events,
        orphan_sale_without_purchase=orphan_sale_without_purchase,
        post_expiry_sale_events=post_expiry_sale_events,
        batch_qty_mismatches=batch_qty_mismatches,
        conservation_diff=conservation_diff,
        summary=summary,
    )
