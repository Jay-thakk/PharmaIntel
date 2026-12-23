"""Phase 7 Inventory Optimization & Decision-Support Engine for PharmaIntel.

Implements classic Operations Research inventory formulas (explicitly documented):
- Safety Stock:   SS  = Z * sigma_d * sqrt(L)
- Reorder Point:  ROP = (avg_d * L) + SS
- Economic Order Quantity:
                  EOQ = sqrt(2 * D_annual * S / H)
  where S = ordering cost per order (INR), H = annual holding cost per unit (INR/unit/yr).
- Stockout risk, overstock risk, expiry-overlap flags, and interactive simulator.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import norm


@dataclass(frozen=True)
class OptimizationParams:
    """Configurable replenishment assumptions (documented transparently in UI)."""

    lead_time_days: float = 5.0
    service_level_pct: float = 95.0
    ordering_cost_inr: float = 250.0
    holding_cost_pct: float = 20.0  # % of unit purchase cost per year
    overstock_cover_days: int = 60
    target_cover_days: int = 30


def service_level_to_z(service_level_pct: float) -> float:
    """Convert cycle service level (e.g., 95.0%) to standard normal Z-score."""
    clamped = min(max(service_level_pct / 100.0, 0.50), 0.999)
    return float(norm.ppf(clamped))


def compute_eoq(annual_demand: float, ordering_cost_inr: float, holding_cost_per_unit_yr: float) -> float:
    """Compute textbook Economic Order Quantity (returns 0 if required inputs <= 0)."""
    if annual_demand <= 0 or ordering_cost_inr <= 0 or holding_cost_per_unit_yr <= 0:
        return 0.0
    return float(np.sqrt(2.0 * annual_demand * ordering_cost_inr / holding_cost_per_unit_yr))


def simulate_single_sku(
    avg_daily_demand: float,
    demand_std_daily: float,
    lead_time_days: float,
    service_level_pct: float,
    ordering_cost_inr: float,
    holding_cost_per_unit_yr: float,
    manual_safety_stock: float | None = None,
) -> dict[str, Any]:
    """Recalculate SS, ROP, EOQ, order frequency, and annual cost curve for simulator."""
    z = service_level_to_z(service_level_pct)
    calc_ss = z * max(demand_std_daily, 0.0) * np.sqrt(max(lead_time_days, 0.0))
    safety_stock = float(manual_safety_stock) if manual_safety_stock is not None else float(calc_ss)
    rop = avg_daily_demand * lead_time_days + safety_stock
    annual_demand = avg_daily_demand * 365.0
    eoq = compute_eoq(annual_demand, ordering_cost_inr, holding_cost_per_unit_yr)

    orders_per_year = (annual_demand / eoq) if eoq > 0 else 0.0
    cycle_days = (eoq / avg_daily_demand) if (eoq > 0 and avg_daily_demand > 0) else 0.0
    annual_order_cost = orders_per_year * ordering_cost_inr
    annual_hold_cost = (eoq / 2.0 + safety_stock) * holding_cost_per_unit_yr

    # Cost curve across candidate order quantities for visualization
    curve_df = pd.DataFrame()
    if eoq > 0:
        qs = np.linspace(max(1.0, eoq * 0.25), eoq * 2.5, 40)
        ord_c = (annual_demand / qs) * ordering_cost_inr
        hold_c = (qs / 2.0) * holding_cost_per_unit_yr
        curve_df = pd.DataFrame(
            {
                "order_qty": np.round(qs, 1),
                "ordering_cost_inr": np.round(ord_c, 2),
                "holding_cost_inr": np.round(hold_c, 2),
                "total_relevant_cost_inr": np.round(ord_c + hold_c, 2),
            }
        )

    return {
        "z_score": round(z, 3),
        "calculated_safety_stock": round(calc_ss, 1),
        "safety_stock_used": round(safety_stock, 1),
        "reorder_point": round(rop, 1),
        "eoq_units": round(eoq, 1),
        "annual_demand_units": round(annual_demand, 1),
        "orders_per_year": round(orders_per_year, 1),
        "cycle_length_days": round(cycle_days, 1),
        "annual_ordering_cost_inr": round(annual_order_cost, 2),
        "annual_holding_cost_inr": round(annual_hold_cost, 2),
        "total_annual_cost_inr": round(annual_order_cost + annual_hold_cost, 2),
        "cost_curve_df": curve_df,
    }


def compute_inventory_optimization_plan(
    medicines_df: pd.DataFrame,
    categories_df: pd.DataFrame,
    sales_df: pd.DataFrame,
    batch_inv_df: pd.DataFrame,
    analysis_date: pd.Timestamp,
    params: OptimizationParams = OptimizationParams(),
) -> pd.DataFrame:
    """Build per-medicine Safety Stock, ROP, EOQ, risk flags, and replenishment actions."""
    if len(sales_df) == 0:
        return pd.DataFrame()

    dmin = pd.to_datetime(sales_df["transaction_date"]).min()
    dmax = pd.to_datetime(sales_df["transaction_date"]).max()
    total_days = max(int((dmax - dmin).days) + 1, 1)

    # Exact daily mean & daily std per medicine (zero-demand days included via closed-form sum_sq!)
    daily_med = sales_df.groupby(["medicine_id", "transaction_date"], as_index=False)["quantity"].sum()
    stat_agg = daily_med.groupby("medicine_id", as_index=False).agg(
        total_units=("quantity", "sum"),
        sum_sq=("quantity", lambda s: float(np.square(s).sum())),
        net_revenue_inr=("quantity", "size"),  # overwritten cleanly below
    )
    rev_agg = sales_df.groupby("medicine_id", as_index=False).agg(
        avg_unit_cost=("purchase_price", "mean"),
        net_revenue_inr=("total_amount", "sum"),
    )
    stat_agg = stat_agg.drop(columns=["net_revenue_inr"]).merge(rev_agg, on="medicine_id", how="left")

    live = batch_inv_df.loc[batch_inv_df["closing_stock"] > 0].copy()
    ref = pd.Timestamp(analysis_date).normalize()
    live["days_rem"] = (pd.to_datetime(live["expiry_date"]).dt.normalize() - ref).dt.days
    stock_agg = live.groupby("medicine_id", as_index=False).agg(
        available_stock=("closing_stock", "sum"),
        inventory_value_inr=("closing_stock_value_inr", "sum"),
        near_expiry_90d_units=("closing_stock", lambda s: int(s.loc[live.loc[s.index, "days_rem"] <= 90].sum())),
    )

    df = (
        medicines_df[["medicine_id", "medicine_name", "category_id", "base_price"]]
        .merge(categories_df[["category_id", "category_name"]], on="category_id", how="left")
        .merge(stat_agg, on="medicine_id", how="left")
        .merge(stock_agg, on="medicine_id", how="left")
    )

    df["total_units"] = df["total_units"].fillna(0.0)
    df["sum_sq"] = df["sum_sq"].fillna(0.0)
    df["available_stock"] = df["available_stock"].fillna(0).astype("int64")
    df["inventory_value_inr"] = df["inventory_value_inr"].fillna(0.0).round(2)
    df["near_expiry_90d_units"] = df["near_expiry_90d_units"].fillna(0).astype("int64")
    df["avg_unit_cost"] = df["avg_unit_cost"].fillna(df["base_price"] * 0.75).round(2)
    df["net_revenue_inr"] = df["net_revenue_inr"].fillna(0.0).round(2)

    df["avg_daily_demand"] = df["total_units"] / total_days
    if total_days >= 2:
        raw_var = (df["sum_sq"] - total_days * np.square(df["avg_daily_demand"])) / (total_days - 1)
        df["std_daily_demand"] = np.sqrt(np.maximum(raw_var, 0.0))
    else:
        df["std_daily_demand"] = 0.0

    z = service_level_to_z(params.service_level_pct)
    df["safety_stock"] = np.ceil(z * df["std_daily_demand"] * np.sqrt(max(params.lead_time_days, 0.0))).astype("int64")
    df["reorder_point"] = np.ceil(df["avg_daily_demand"] * params.lead_time_days + df["safety_stock"]).astype("int64")

    annual_demand = df["avg_daily_demand"] * 365.0
    holding_cost_unit = df["avg_unit_cost"] * (params.holding_cost_pct / 100.0)
    df["eoq"] = np.where(
        (annual_demand > 0) & (holding_cost_unit > 0) & (params.ordering_cost_inr > 0),
        np.ceil(np.sqrt(2.0 * annual_demand * params.ordering_cost_inr / np.maximum(holding_cost_unit, 1e-6))),
        0,
    ).astype("int64")

    df["days_of_cover"] = np.where(
        df["avg_daily_demand"] > 0,
        (df["available_stock"] / df["avg_daily_demand"]).round(1),
        np.where(df["available_stock"] > 0, 999.0, 0.0),
    )

    target_stock = np.maximum(df["reorder_point"] + df["eoq"], np.ceil(df["avg_daily_demand"] * params.target_cover_days))
    df["suggested_order_qty"] = np.where(
        df["available_stock"] <= df["reorder_point"],
        np.maximum(0, np.ceil(target_stock - df["available_stock"])),
        0,
    ).astype("int64")

    # Flags & Action labels
    df["stockout_risk"] = df["available_stock"] <= df["reorder_point"]
    df["overstock_risk"] = (df["available_stock"] > 0) & (df["days_of_cover"] > params.overstock_cover_days)
    df["expiry_overlap_risk"] = (df["near_expiry_90d_units"] > 0) & (df["days_of_cover"] > 30)

    conds = [
        df["available_stock"] == 0,
        df["stockout_risk"] & (df["avg_daily_demand"] >= 1.0),
        df["stockout_risk"],
        df["expiry_overlap_risk"],
        df["overstock_risk"],
    ]
    actions = [
        "Immediate Replenishment (OOS)",
        "Urgent Reorder (High Demand, Low Stock)",
        "Reorder Soon (Below ROP)",
        "Reduce Purchasing (Expiry Risk)",
        "Pause/Reduce Orders (Overstocked)",
    ]
    df["recommended_action"] = np.select(conds, actions, default="Maintain Current Policy")

    df["avg_daily_demand"] = df["avg_daily_demand"].round(3)
    df["std_daily_demand"] = df["std_daily_demand"].round(3)
    return df.sort_values(["stockout_risk", "suggested_order_qty", "net_revenue_inr"], ascending=[False, False, False]).reset_index(drop=True)
