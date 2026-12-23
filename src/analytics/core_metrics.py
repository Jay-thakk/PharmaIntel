"""Core business KPI, inventory health, expiry aging, and profitability metrics.

Pure Pandas/NumPy functions decoupled from Streamlit so every calculation
can be tested independently with pytest and reconciled to database outputs.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd


EXPIRY_BUCKET_ORDER = (
    "Already Expired",
    "0–30 days",
    "31–60 days",
    "61–90 days",
    "91–180 days",
    "Safe (>180 days)",
)


@dataclass(frozen=True)
class ThresholdConfig:
    """User-configurable inventory & expiry classification thresholds."""

    low_stock_days: int = 10
    overstock_days: int = 60
    dead_stock_no_sale_days: int = 90
    fast_mover_daily_units: float = 1.5
    slow_mover_daily_units: float = 0.2


def compute_sales_kpis(sales_df: pd.DataFrame) -> dict[str, Any]:
    """Compute core revenue, discount, COGS, gross profit, and transaction KPIs."""
    if len(sales_df) == 0:
        return {
            "gross_revenue": 0.0,
            "discounts": 0.0,
            "net_revenue": 0.0,
            "cogs": 0.0,
            "gross_profit": 0.0,
            "gross_margin_pct": 0.0,
            "transactions": 0,
            "sales_lines": 0,
            "units_sold": 0,
            "atv": 0.0,
            "discount_rate_pct": 0.0,
        }

    gross_rev = float(sales_df["gross_amount"].sum())
    discounts = float(sales_df["discount"].sum())
    net_rev = float(sales_df["total_amount"].sum())
    cogs = float(sales_df["cogs"].sum())
    gp = float(sales_df["gross_profit"].sum())
    txns = int(sales_df["transaction_id"].nunique())
    units = int(sales_df["quantity"].sum())

    return {
        "gross_revenue": round(gross_rev, 2),
        "discounts": round(discounts, 2),
        "net_revenue": round(net_rev, 2),
        "cogs": round(cogs, 2),
        "gross_profit": round(gp, 2),
        "gross_margin_pct": round((gp / net_rev * 100.0) if net_rev > 0 else 0.0, 2),
        "transactions": txns,
        "sales_lines": int(len(sales_df)),
        "units_sold": units,
        "atv": round((net_rev / txns) if txns > 0 else 0.0, 2),
        "discount_rate_pct": round((discounts / gross_rev * 100.0) if gross_rev > 0 else 0.0, 2),
    }


def classify_expiry_bucket(days_to_expiry: pd.Series) -> pd.Series:
    """Assign each batch to one of the 6 PharmaIntel expiry risk classes."""
    conds = [
        days_to_expiry <= 0,
        days_to_expiry <= 30,
        days_to_expiry <= 60,
        days_to_expiry <= 90,
        days_to_expiry <= 180,
    ]
    choices = list(EXPIRY_BUCKET_ORDER[:-1])
    result = np.select(conds, choices, default=EXPIRY_BUCKET_ORDER[-1])
    return pd.Categorical(result, categories=list(EXPIRY_BUCKET_ORDER), ordered=True)


def build_expiry_table(
    batch_inventory_df: pd.DataFrame,
    analysis_date: pd.Timestamp,
) -> pd.DataFrame:
    """Recompute expiry days remaining & risk bucket dynamically for any analysis_date."""
    df = batch_inventory_df.copy()
    if len(df) == 0:
        return df.assign(
            days_remaining=pd.Series(dtype="int64"),
            expiry_risk=pd.Categorical([], categories=list(EXPIRY_BUCKET_ORDER), ordered=True),
            value_at_risk_inr=pd.Series(dtype="float64"),
        )

    ref = pd.Timestamp(analysis_date).normalize()
    df["days_remaining"] = (pd.to_datetime(df["expiry_date"]).dt.normalize() - ref).dt.days
    df["expiry_risk"] = classify_expiry_bucket(df["days_remaining"])
    df["value_at_risk_inr"] = np.where(
        df["closing_stock"] > 0,
        (df["closing_stock"] * df["unit_purchase_price"]).round(2),
        0.0,
    )
    return df


def compute_product_inventory_health(
    medicines_df: pd.DataFrame,
    sales_df: pd.DataFrame,
    batch_inv_df: pd.DataFrame,
    analysis_date: pd.Timestamp,
    thresholds: ThresholdConfig = ThresholdConfig(),
    period_days: int | None = None,
) -> pd.DataFrame:
    """Build product-level inventory health table with stock status, turnover, and days of cover."""
    if period_days is None:
        if len(sales_df) > 0:
            dmin = pd.to_datetime(sales_df["transaction_date"]).min()
            dmax = pd.to_datetime(sales_df["transaction_date"]).max()
            period_days = max(int((dmax - dmin).days) + 1, 1)
        else:
            period_days = 1

    # Current live stock aggregated to medicine level
    live = batch_inv_df.loc[batch_inv_df["closing_stock"] > 0]
    stock_agg = live.groupby("medicine_id", as_index=False).agg(
        available_stock=("closing_stock", "sum"),
        inventory_value_inr=("closing_stock_value_inr", "sum"),
        active_batches=("batch_id", "nunique"),
        earliest_expiry=("expiry_date", "min"),
    )

    # Sales velocity & last sale date
    if len(sales_df) > 0:
        sal_agg = sales_df.groupby("medicine_id", as_index=False).agg(
            units_sold=("quantity", "sum"),
            net_revenue_inr=("total_amount", "sum"),
            cogs_inr=("cogs", "sum"),
            last_sale_date=("transaction_date", "max"),
        )
    else:
        sal_agg = pd.DataFrame(columns=["medicine_id", "units_sold", "net_revenue_inr", "cogs_inr", "last_sale_date"])

    base = medicines_df[["medicine_id", "medicine_name", "category_id", "dosage_form", "base_price"]].merge(
        stock_agg, on="medicine_id", how="left"
    ).merge(sal_agg, on="medicine_id", how="left")

    base["available_stock"] = pd.to_numeric(base["available_stock"], errors="coerce").fillna(0).astype("int64")
    base["inventory_value_inr"] = pd.to_numeric(base["inventory_value_inr"], errors="coerce").fillna(0.0).round(2)
    base["active_batches"] = pd.to_numeric(base["active_batches"], errors="coerce").fillna(0).astype("int64")
    base["units_sold"] = pd.to_numeric(base["units_sold"], errors="coerce").fillna(0).astype("int64")
    base["net_revenue_inr"] = pd.to_numeric(base["net_revenue_inr"], errors="coerce").fillna(0.0).round(2)
    base["cogs_inr"] = pd.to_numeric(base["cogs_inr"], errors="coerce").fillna(0.0).round(2)

    base["avg_daily_demand"] = (base["units_sold"] / period_days).round(4)
    base["days_of_inventory"] = np.where(
        base["avg_daily_demand"] > 0,
        (base["available_stock"] / base["avg_daily_demand"]).round(1),
        np.where(base["available_stock"] > 0, 999.0, 0.0),
    )

    # Annualized inventory turnover ratio = (COGS / period_days * 365) / inventory_value
    annualized_cogs = base["cogs_inr"] / period_days * 365.0
    base["turnover_ratio"] = np.where(
        base["inventory_value_inr"] > 0,
        (annualized_cogs / base["inventory_value_inr"]).round(2),
        0.0,
    )

    ref = pd.Timestamp(analysis_date).normalize()
    base["days_since_last_sale"] = np.where(
        base["last_sale_date"].notna(),
        (ref - pd.to_datetime(base["last_sale_date"]).dt.normalize()).dt.days,
        999,
    )

    # Inventory stock status classification
    conds = [
        base["available_stock"] == 0,
        (base["available_stock"] > 0) & (base["days_since_last_sale"] >= thresholds.dead_stock_no_sale_days),
        (base["available_stock"] > 0) & (base["days_of_inventory"] < thresholds.low_stock_days),
        (base["available_stock"] > 0) & (base["days_of_inventory"] > thresholds.overstock_days),
    ]
    choices = ["Out of Stock", "Dead Stock", "Low Stock", "Overstocked"]
    base["stock_status"] = np.select(conds, choices, default="Healthy")

    # Velocity classification (FSN preliminary; full ABC/FSN/XYZ in Phase 6)
    vel_conds = [
        base["units_sold"] == 0,
        base["days_since_last_sale"] >= thresholds.dead_stock_no_sale_days,
        base["avg_daily_demand"] >= thresholds.fast_mover_daily_units,
        base["avg_daily_demand"] >= thresholds.slow_mover_daily_units,
    ]
    vel_choices = ["Non-Moving", "Non-Moving", "Fast-Moving", "Slow-Moving"]
    base["movement_class"] = np.select(vel_conds, vel_choices, default="Slow-Moving")
    return base
