"""Phase 6 Advanced Analytics Engine for PharmaIntel.

Pure Pandas/NumPy/SciPy functions for:
- ABC analysis (annual consumption value / revenue Pareto)
- FSN analysis (Fast / Slow / Non-moving velocity)
- XYZ analysis (demand variability via Coefficient of Variation)
- Combined ABC-FSN-XYZ classification
- Product performance, Pareto 80/20, and period-half growth/decline
- Supplier analytics, batch-attributed profitability, price variation, HHI concentration,
  and configurable weighted supplier scoring (using ONLY available reliable metrics)
- Category seasonality index, volatility, correlation, and statistical hypothesis tests
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats


@dataclass(frozen=True)
class ClassificationThresholds:
    """Configurable cutoffs for ABC, FSN, and XYZ inventory classifications."""

    abc_a_pct: float = 80.0
    abc_b_pct: float = 95.0
    fsn_fast_daily_units: float = 1.5
    fsn_slow_daily_units: float = 0.2
    dead_no_sale_days: int = 90
    xyz_x_cv: float = 0.50
    xyz_y_cv: float = 1.00


@dataclass(frozen=True)
class SupplierScoreWeights:
    """Configurable weights for transparent supplier scoring (auto-normalized)."""

    profitability: float = 35.0
    price_stability: float = 25.0
    expiry_quality: float = 25.0
    catalog_coverage: float = 15.0


def compute_abc_analysis(
    sales_df: pd.DataFrame,
    medicines_df: pd.DataFrame,
    categories_df: pd.DataFrame | None = None,
    basis: str = "cogs",
    a_cutoff_pct: float = 80.0,
    b_cutoff_pct: float = 95.0,
) -> pd.DataFrame:
    """Classify medicines into A / B / C based on cumulative consumption value (COGS or revenue)."""
    metric_col = "cogs" if basis == "cogs" else "total_amount"
    if len(sales_df) == 0:
        cols = ["medicine_id", "medicine_name", "value_inr", "value_share_pct", "cum_share_pct", "abc_class", "pareto_80"]
        return pd.DataFrame(columns=cols)

    agg = (
        sales_df.groupby("medicine_id", as_index=False)
        .agg(
            value_inr=(metric_col, "sum"),
            net_revenue_inr=("total_amount", "sum"),
            gross_profit_inr=("gross_profit", "sum"),
            units_sold=("quantity", "sum"),
        )
    )
    meta = medicines_df[["medicine_id", "medicine_name", "category_id"]].copy()
    if categories_df is not None:
        meta = meta.merge(categories_df[["category_id", "category_name"]], on="category_id", how="left")

    df = meta.merge(agg, on="medicine_id", how="left")
    for c in ("value_inr", "net_revenue_inr", "gross_profit_inr"):
        df[c] = df[c].fillna(0.0).round(2)
    df["units_sold"] = df["units_sold"].fillna(0).astype("int64")

    df = df.sort_values("value_inr", ascending=False).reset_index(drop=True)
    total_val = float(df["value_inr"].sum())
    if total_val > 0:
        df["value_share_pct"] = (df["value_inr"] / total_val * 100.0).round(4)
        df["cum_share_pct"] = (df["value_inr"].cumsum() / total_val * 100.0).round(2)
    else:
        df["value_share_pct"] = 0.0
        df["cum_share_pct"] = 0.0

    # Assign item to A if its *prior* cumulative share is < a_cutoff_pct (ensures threshold item is included)
    prior_cum = df["cum_share_pct"].shift(1, fill_value=0.0)
    df["abc_class"] = np.select(
        [prior_cum < a_cutoff_pct, prior_cum < b_cutoff_pct],
        ["A", "B"],
        default="C",
    )
    df["pareto_80"] = prior_cum < 80.0
    df["rev_rank"] = np.arange(1, len(df) + 1)
    return df


def compute_xyz_analysis(
    sales_df: pd.DataFrame,
    medicines_df: pd.DataFrame,
    x_cv_cutoff: float = 0.50,
    y_cv_cutoff: float = 1.00,
    freq: str = "ME",
) -> pd.DataFrame:
    """Classify medicines into X / Y / Z using Coefficient of Variation (CV = std / mean).

    Zero-demand periods within the active span are explicitly filled with 0 so
    intermittent demand properly reflects higher variability.
    """
    if len(sales_df) == 0:
        return pd.DataFrame(
            columns=["medicine_id", "medicine_name", "mean_period_qty", "std_period_qty", "cv", "xyz_class", "periods_observed"]
        )

    dmin = pd.to_datetime(sales_df["transaction_date"]).min()
    dmax = pd.to_datetime(sales_df["transaction_date"]).max()
    period_index = pd.date_range(dmin, dmax, freq=freq)
    # Use PeriodIndex ('M' or 'W') so edge months always appear cleanly
    p_freq = "M" if freq == "ME" else "W"
    all_periods = pd.period_range(dmin.to_period(p_freq), dmax.to_period(p_freq), freq=p_freq)
    n_periods = len(all_periods)

    tmp = sales_df[["medicine_id", "transaction_date", "quantity"]].copy()
    tmp["period"] = pd.to_datetime(tmp["transaction_date"]).dt.to_period(p_freq)
    grouped = tmp.groupby(["medicine_id", "period"], as_index=False)["quantity"].sum()

    # Build complete medicine x period stats directly with vectorized formulas
    # mean = sum_qty / n_periods
    # var  = (sum_qty_sq - n_periods * mean^2) / (n_periods - 1)   (with zeros included!)
    stat_agg = grouped.groupby("medicine_id", as_index=False).agg(
        sum_qty=("quantity", "sum"),
        sum_sq=("quantity", lambda s: float(np.square(s).sum())),
        active_periods=("period", "nunique"),
    )

    df = medicines_df[["medicine_id", "medicine_name"]].merge(stat_agg, on="medicine_id", how="left")
    df["sum_qty"] = df["sum_qty"].fillna(0.0)
    df["sum_sq"] = df["sum_sq"].fillna(0.0)
    df["active_periods"] = df["active_periods"].fillna(0).astype("int64")
    df["periods_observed"] = n_periods

    df["mean_period_qty"] = (df["sum_qty"] / max(n_periods, 1)).round(2)
    if n_periods >= 2:
        raw_var = (df["sum_sq"] - n_periods * np.square(df["sum_qty"] / n_periods)) / (n_periods - 1)
        df["std_period_qty"] = np.sqrt(np.maximum(raw_var, 0.0)).round(2)
    else:
        df["std_period_qty"] = 0.0

    df["cv"] = np.where(
        df["mean_period_qty"] > 0,
        (df["std_period_qty"] / df["mean_period_qty"]).round(3),
        np.nan,
    )
    df["xyz_class"] = np.select(
        [df["cv"].isna(), df["cv"] <= x_cv_cutoff, df["cv"] <= y_cv_cutoff],
        ["Z", "X", "Y"],
        default="Z",
    )
    df["demand_variability_label"] = df["xyz_class"].map(
        {"X": "Steady / Predictable", "Y": "Moderate Variability", "Z": "Erratic / Intermittent"}
    )
    _ = period_index
    return df[["medicine_id", "medicine_name", "mean_period_qty", "std_period_qty", "cv", "xyz_class", "demand_variability_label", "active_periods", "periods_observed"]]


def compute_abc_fsn_xyz_matrix(
    sales_df: pd.DataFrame,
    medicines_df: pd.DataFrame,
    categories_df: pd.DataFrame,
    batch_inv_df: pd.DataFrame,
    analysis_date: pd.Timestamp,
    thresholds: ClassificationThresholds = ClassificationThresholds(),
    abc_basis: str = "cogs",
) -> pd.DataFrame:
    """Combine ABC (value), FSN (velocity), and XYZ (variability) into one unified master table."""
    abc = compute_abc_analysis(
        sales_df, medicines_df, categories_df,
        basis=abc_basis, a_cutoff_pct=thresholds.abc_a_pct, b_cutoff_pct=thresholds.abc_b_pct,
    )
    xyz = compute_xyz_analysis(
        sales_df, medicines_df, x_cv_cutoff=thresholds.xyz_x_cv, y_cv_cutoff=thresholds.xyz_y_cv,
    )

    if len(sales_df) > 0:
        dmin = pd.to_datetime(sales_df["transaction_date"]).min()
        dmax = pd.to_datetime(sales_df["transaction_date"]).max()
        period_days = max(int((dmax - dmin).days) + 1, 1)
        last_sale = sales_df.groupby("medicine_id", as_index=False)["transaction_date"].max()
    else:
        period_days = 1
        last_sale = pd.DataFrame(columns=["medicine_id", "transaction_date"])

    live = batch_inv_df.loc[batch_inv_df["closing_stock"] > 0]
    stock = live.groupby("medicine_id", as_index=False).agg(
        available_stock=("closing_stock", "sum"),
        inventory_value_inr=("closing_stock_value_inr", "sum"),
    )

    out = (
        abc.merge(xyz.drop(columns=["medicine_name"]), on="medicine_id", how="left")
        .merge(last_sale, on="medicine_id", how="left")
        .merge(stock, on="medicine_id", how="left")
    )
    out["available_stock"] = out["available_stock"].fillna(0).astype("int64")
    out["inventory_value_inr"] = out["inventory_value_inr"].fillna(0.0).round(2)
    out["avg_daily_units"] = (out["units_sold"] / period_days).round(4)

    ref = pd.Timestamp(analysis_date).normalize()
    out["days_since_last_sale"] = np.where(
        out["transaction_date"].notna(),
        (ref - pd.to_datetime(out["transaction_date"]).dt.normalize()).dt.days,
        999,
    )
    out["fsn_class"] = np.select(
        [
            (out["units_sold"] == 0) | (out["days_since_last_sale"] >= thresholds.dead_no_sale_days),
            out["avg_daily_units"] >= thresholds.fsn_fast_daily_units,
            out["avg_daily_units"] >= thresholds.fsn_slow_daily_units,
        ],
        ["N", "F", "S"],
        default="S",
    )
    out["fsn_label"] = out["fsn_class"].map({"F": "Fast-Moving", "S": "Slow-Moving", "N": "Non-Moving"})
    out["abc_xyz"] = out["abc_class"].astype(str) + out["xyz_class"].astype(str)
    return out.drop(columns=["transaction_date"])


def compute_product_performance(
    sales_df: pd.DataFrame,
    medicines_df: pd.DataFrame,
    categories_df: pd.DataFrame,
    batch_inv_df: pd.DataFrame,
) -> pd.DataFrame:
    """Compute product revenue/profit contribution, avg monthly sales, stock, and demand growth %."""
    if len(sales_df) == 0:
        return pd.DataFrame()

    dmin = pd.to_datetime(sales_df["transaction_date"]).min()
    dmax = pd.to_datetime(sales_df["transaction_date"]).max()
    total_days = max(int((dmax - dmin).days) + 1, 1)
    months_span = max(total_days / 30.4375, 1.0)
    midpoint = dmin + timedelta(days=int(total_days // 2))

    overall = sales_df.groupby("medicine_id", as_index=False).agg(
        transactions=("transaction_id", "nunique"),
        units_sold=("quantity", "sum"),
        net_revenue_inr=("total_amount", "sum"),
        cogs_inr=("cogs", "sum"),
        gross_profit_inr=("gross_profit", "sum"),
        discounts_inr=("discount", "sum"),
    )

    # First-half vs Second-half unit demand growth (requires >= 14 days span)
    if total_days >= 14:
        first_half = sales_df.loc[sales_df["transaction_date"] < midpoint].groupby("medicine_id")["quantity"].sum()
        second_half = sales_df.loc[sales_df["transaction_date"] >= midpoint].groupby("medicine_id")["quantity"].sum()
        overall["h1_units"] = overall["medicine_id"].map(first_half).fillna(0).astype("int64")
        overall["h2_units"] = overall["medicine_id"].map(second_half).fillna(0).astype("int64")
        overall["demand_growth_pct"] = np.where(
            overall["h1_units"] > 0,
            ((overall["h2_units"] - overall["h1_units"]) / overall["h1_units"] * 100.0).round(2),
            np.nan,
        )
    else:
        overall["h1_units"] = 0
        overall["h2_units"] = 0
        overall["demand_growth_pct"] = np.nan

    live = batch_inv_df.loc[batch_inv_df["closing_stock"] > 0].groupby("medicine_id", as_index=False).agg(
        available_stock=("closing_stock", "sum"),
        inventory_value_inr=("closing_stock_value_inr", "sum"),
    )

    df = (
        medicines_df[["medicine_id", "medicine_name", "category_id", "dosage_form", "strength", "manufacturer", "base_price"]]
        .merge(categories_df[["category_id", "category_name"]], on="category_id", how="left")
        .merge(overall, on="medicine_id", how="left")
        .merge(live, on="medicine_id", how="left")
    )
    for col in ("transactions", "units_sold", "available_stock", "h1_units", "h2_units"):
        df[col] = df[col].fillna(0).astype("int64")
    for col in ("net_revenue_inr", "cogs_inr", "gross_profit_inr", "discounts_inr", "inventory_value_inr"):
        df[col] = df[col].fillna(0.0).round(2)

    tot_rev = float(df["net_revenue_inr"].sum())
    tot_gp = float(df["gross_profit_inr"].sum())
    df["rev_contribution_pct"] = (df["net_revenue_inr"] / tot_rev * 100.0).round(3) if tot_rev > 0 else 0.0
    df["profit_contribution_pct"] = (df["gross_profit_inr"] / tot_gp * 100.0).round(3) if tot_gp > 0 else 0.0
    df["gross_margin_pct"] = np.where(
        df["net_revenue_inr"] > 0, (df["gross_profit_inr"] / df["net_revenue_inr"] * 100.0).round(2), 0.0
    )
    df["avg_monthly_units"] = (df["units_sold"] / months_span).round(1)
    df["avg_monthly_revenue_inr"] = (df["net_revenue_inr"] / months_span).round(2)

    df = df.sort_values("net_revenue_inr", ascending=False).reset_index(drop=True)
    df["cum_rev_pct"] = (df["net_revenue_inr"].cumsum() / tot_rev * 100.0).round(2) if tot_rev > 0 else 0.0
    df["in_pareto_80"] = df["cum_rev_pct"].shift(1, fill_value=0.0) < 80.0
    return df


def _min_max_norm(series: pd.Series, invert: bool = False) -> pd.Series:
    """Scale values to [0, 100]; return neutral 50.0 when all values are equal."""
    s = pd.to_numeric(series, errors="coerce")
    mn, mx = float(s.min()), float(s.max())
    if pd.isna(mn) or pd.isna(mx) or mx == mn:
        return pd.Series(50.0, index=series.index)
    scaled = (s - mn) / (mx - mn) * 100.0
    return (100.0 - scaled) if invert else scaled


def compute_supplier_analytics(
    suppliers_df: pd.DataFrame,
    purchases_df: pd.DataFrame,
    sales_df: pd.DataFrame,
    write_offs_df: pd.DataFrame,
    batches_df: pd.DataFrame,
    weights: SupplierScoreWeights = SupplierScoreWeights(),
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Compute supplier spend, profitability, price variation, expiry loss rate, HHI & score."""
    pur_agg = (
        purchases_df.groupby("supplier_id", as_index=False)
        .agg(
            purchase_receipts=("purchase_id", "nunique"),
            batches_supplied=("batch_id", "nunique"),
            unique_medicines=("medicine_id", "nunique"),
            units_purchased=("quantity", "sum"),
            total_spend_inr=("total_cost", "sum"),
            avg_unit_cost_inr=("unit_purchase_price", "mean"),
        )
    )

    sal_agg = (
        sales_df.groupby("supplier_id", observed=True, as_index=False)
        .agg(
            units_sold=("quantity", "sum"),
            net_revenue_inr=("total_amount", "sum"),
            cogs_inr=("cogs", "sum"),
            gross_profit_inr=("gross_profit", "sum"),
        )
    )

    if len(write_offs_df) > 0:
        wo_agg = write_offs_df.groupby("supplier_id", as_index=False).agg(
            expired_units=("expired_qty", "sum"),
            expired_value_inr=("expired_value_inr", "sum"),
        )
    else:
        wo_agg = pd.DataFrame(columns=["supplier_id", "expired_units", "expired_value_inr"])

    # Purchase price variation (within-medicine batch price CV averaged per supplier)
    if len(batches_df) > 0:
        med_sup = batches_df.groupby(["supplier_id", "medicine_id"], as_index=False).agg(
            mean_p=("purchase_price", "mean"),
            std_p=("purchase_price", "std"),
            cnt=("purchase_price", "count"),
        )
        med_sup = med_sup[med_sup["cnt"] >= 2]
        med_sup["price_cv"] = np.where(med_sup["mean_p"] > 0, (med_sup["std_p"].fillna(0) / med_sup["mean_p"]) * 100.0, 0.0)
        pv_agg = med_sup.groupby("supplier_id", as_index=False)["price_cv"].mean().rename(columns={"price_cv": "avg_price_cv_pct"})
    else:
        pv_agg = pd.DataFrame(columns=["supplier_id", "avg_price_cv_pct"])

    df = (
        suppliers_df[["supplier_id", "supplier_name", "city"]]
        .merge(pur_agg, on="supplier_id", how="left")
        .merge(sal_agg, on="supplier_id", how="left")
        .merge(wo_agg, on="supplier_id", how="left")
        .merge(pv_agg, on="supplier_id", how="left")
    )
    for col in ("purchase_receipts", "batches_supplied", "unique_medicines", "units_purchased", "units_sold", "expired_units"):
        df[col] = df[col].fillna(0).astype("int64")
    for col in ("total_spend_inr", "avg_unit_cost_inr", "net_revenue_inr", "cogs_inr", "gross_profit_inr", "expired_value_inr", "avg_price_cv_pct"):
        df[col] = df[col].fillna(0.0).round(2)

    tot_spend = float(df["total_spend_inr"].sum())
    df["spend_share_pct"] = (df["total_spend_inr"] / tot_spend * 100.0).round(2) if tot_spend > 0 else 0.0
    df["gross_margin_pct"] = np.where(
        df["net_revenue_inr"] > 0, (df["gross_profit_inr"] / df["net_revenue_inr"] * 100.0).round(2), 0.0
    )
    df["expiry_loss_rate_pct"] = np.where(
        df["total_spend_inr"] > 0, (df["expired_value_inr"] / df["total_spend_inr"] * 100.0).round(3), 0.0
    )

    # Normalize configurable weights to sum to 1.0
    w_sum = weights.profitability + weights.price_stability + weights.expiry_quality + weights.catalog_coverage
    if w_sum <= 0:
        wp, ws, we, wc = 0.25, 0.25, 0.25, 0.25
    else:
        wp = weights.profitability / w_sum
        ws = weights.price_stability / w_sum
        we = weights.expiry_quality / w_sum
        wc = weights.catalog_coverage / w_sum

    df["score_profitability"] = _min_max_norm(df["gross_margin_pct"], invert=False)
    df["score_price_stability"] = _min_max_norm(df["avg_price_cv_pct"], invert=True)
    df["score_expiry_quality"] = _min_max_norm(df["expiry_loss_rate_pct"], invert=True)
    df["score_catalog_coverage"] = _min_max_norm(df["unique_medicines"], invert=False)

    df["composite_score"] = (
        wp * df["score_profitability"]
        + ws * df["score_price_stability"]
        + we * df["score_expiry_quality"]
        + wc * df["score_catalog_coverage"]
    ).round(1)

    df = df.sort_values("total_spend_inr", ascending=False).reset_index(drop=True)
    df["cum_spend_pct"] = df["spend_share_pct"].cumsum().round(2)
    df["rank_by_score"] = df["composite_score"].rank(ascending=False, method="min").astype("int64")

    # Concentration risk (HHI = sum of squared % shares; <1500 unconcentrated, 1500-2500 moderate, >2500 high)
    hhi = float(np.square(df["spend_share_pct"]).sum())
    conc_level = "Low (Diversified)" if hhi < 1500 else ("Moderate" if hhi < 2500 else "High Concentration")
    top5_share = float(df.head(5)["spend_share_pct"].sum())
    has_lead_time = (
        "order_date" in purchases_df.columns
        and "delivery_date" in purchases_df.columns
        and purchases_df["order_date"].notna().any()
        and purchases_df["delivery_date"].notna().any()
    )

    meta = {
        "total_suppliers": int((df["total_spend_inr"] > 0).sum()),
        "total_spend_inr": round(tot_spend, 2),
        "top5_share_pct": round(top5_share, 2),
        "hhi": round(hhi, 1),
        "concentration_level": conc_level,
        "has_delivery_dates": has_lead_time,
    }
    return df, meta


def compute_price_inflation_alerts(
    batches_df: pd.DataFrame,
    medicines_df: pd.DataFrame,
    min_batches: int = 3,
) -> pd.DataFrame:
    """Measure purchase-price change (%) from early batches to recent batches per medicine."""
    if len(batches_df) == 0:
        return pd.DataFrame()

    b = batches_df[["medicine_id", "manufacture_date", "purchase_price"]].copy()
    b["manufacture_date"] = pd.to_datetime(b["manufacture_date"])
    b = b.sort_values(["medicine_id", "manufacture_date"])
    b["rn"] = b.groupby("medicine_id").cumcount()
    b["cnt"] = b.groupby("medicine_id")["purchase_price"].transform("count")
    b = b[b["cnt"] >= min_batches]
    if len(b) == 0:
        return pd.DataFrame()

    b["is_early"] = b["rn"] < np.maximum(b["cnt"] // 4, 1)
    b["is_late"] = b["rn"] >= (b["cnt"] - np.maximum(b["cnt"] // 4, 1))

    early = b[b["is_early"]].groupby("medicine_id")["purchase_price"].mean().rename("early_avg_price")
    late = b[b["is_late"]].groupby("medicine_id")["purchase_price"].mean().rename("recent_avg_price")
    stats_m = b.groupby("medicine_id").agg(
        batch_count=("purchase_price", "count"),
        min_price=("purchase_price", "min"),
        max_price=("purchase_price", "max"),
    )

    out = stats_m.join([early, late]).reset_index()
    out["price_change_pct"] = ((out["recent_avg_price"] - out["early_avg_price"]) / out["early_avg_price"] * 100.0).round(2)
    out = out.merge(medicines_df[["medicine_id", "medicine_name"]], on="medicine_id", how="left")
    return out.sort_values("price_change_pct", ascending=False).reset_index(drop=True)


def compute_seasonality_index(sales_df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compute category × month seasonality index (1.00 = category monthly average) & summary."""
    if len(sales_df) == 0:
        return pd.DataFrame(), pd.DataFrame()

    tmp = sales_df.assign(month=pd.to_datetime(sales_df["transaction_date"]).dt.month)
    cm = tmp.groupby(["category_name", "month"], observed=True, as_index=False)["quantity"].sum()
    cat_avg = cm.groupby("category_name", observed=True)["quantity"].transform("mean")
    cm["seasonality_index"] = np.where(cat_avg > 0, (cm["quantity"] / cat_avg).round(3), 1.0)
    pivot = cm.pivot(index="category_name", columns="month", values="seasonality_index")

    month_names = {1: "Jan", 2: "Feb", 3: "Mar", 4: "Apr", 5: "May", 6: "Jun",
                   7: "Jul", 8: "Aug", 9: "Sep", 10: "Oct", 11: "Nov", 12: "Dec"}
    rows = []
    for cat in pivot.index:
        row = pivot.loc[cat].dropna()
        if len(row) == 0:
            continue
        pk_m, lo_m = int(row.idxmax()), int(row.idxmin())
        rows.append({
            "category_name": cat,
            "peak_month": month_names.get(pk_m, str(pk_m)),
            "peak_index": round(float(row.max()), 2),
            "lowest_month": month_names.get(lo_m, str(lo_m)),
            "lowest_index": round(float(row.min()), 2),
            "amplitude_pct": round((float(row.max()) - float(row.min())) * 100.0, 1),
        })
    summary = pd.DataFrame(rows).sort_values("amplitude_pct", ascending=False).reset_index(drop=True)
    return pivot, summary


def compute_statistical_diagnostics(sales_df: pd.DataFrame) -> dict[str, Any]:
    """Run descriptive stats, 95% CI, correlations, OLS trend, and hypothesis tests on filtered sales."""
    if len(sales_df) < 10:
        return {"sufficient_data": False}

    daily = (
        sales_df.groupby("transaction_date", as_index=False)
        .agg(
            revenue=("total_amount", "sum"),
            gross_profit=("gross_profit", "sum"),
            units=("quantity", "sum"),
            transactions=("transaction_id", "nunique"),
        )
        .sort_values("transaction_date")
    )
    daily["is_weekend"] = daily["transaction_date"].dt.dayofweek >= 5
    daily["day_idx"] = np.arange(len(daily))

    rev = daily["revenue"]
    n = len(rev)
    mean_r = float(rev.mean())
    std_r = float(rev.std(ddof=1)) if n > 1 else 0.0
    q1, med_r, q3 = rev.quantile([0.25, 0.50, 0.75])
    mode_series = rev.round(-2).mode()
    mode_r = float(mode_series.iloc[0]) if len(mode_series) > 0 else med_r
    se = std_r / np.sqrt(n) if n > 0 else 0.0
    ci_low, ci_high = stats.t.interval(0.95, df=max(n - 1, 1), loc=mean_r, scale=se) if n > 1 else (mean_r, mean_r)

    desc = {
        "days": n,
        "mean": round(mean_r, 2),
        "median": round(float(med_r), 2),
        "mode_rounded_100": round(mode_r, 2),
        "variance": round(float(rev.var(ddof=1)) if n > 1 else 0.0, 2),
        "std_dev": round(std_r, 2),
        "q1": round(float(q1), 2),
        "q3": round(float(q3), 2),
        "iqr": round(float(q3 - q1), 2),
        "p90": round(float(rev.quantile(0.90)), 2),
        "p95": round(float(rev.quantile(0.95)), 2),
        "skewness": round(float(rev.skew()) if n > 2 else 0.0, 3),
        "ci_95_low": round(float(ci_low), 2),
        "ci_95_high": round(float(ci_high), 2),
    }

    tests_list: list[dict[str, Any]] = []

    # H1: Weekend vs Weekday Daily Revenue
    wkend = daily.loc[daily["is_weekend"], "revenue"]
    wkday = daily.loc[~daily["is_weekend"], "revenue"]
    if len(wkend) >= 5 and len(wkday) >= 5:
        t_stat, t_p = stats.ttest_ind(wkend, wkday, equal_var=False)
        _, u_p = stats.mannwhitneyu(wkend, wkday, alternative="two-sided")
        tests_list.append({
            "question": "Do weekend daily sales differ from weekday daily sales?",
            "test": "Welch t-test / Mann-Whitney U",
            "statistic": f"t={t_stat:.2f}",
            "p_value": float(u_p),
            "significant": bool(u_p < 0.05),
            "summary": f"Weekday mean ₹{wkday.mean():,.0f} vs Weekend ₹{wkend.mean():,.0f}.",
            "plain_english": (
                "Statistically significant difference between weekend and weekday totals."
                if u_p < 0.05
                else "No significant difference when Sat + Sun are pooled — inspect individual days (e.g., Saturday peaks vs. Sunday dips)."
            ),
            "caveat": "Does not prove causality; assumes independent daily totals.",
        })

    # H2: Category Gross Margin % differences
    sample_s = sales_df.sample(n=min(50_000, len(sales_df)), random_state=42)
    sample_m = sample_s.assign(margin_pct=np.where(sample_s["total_amount"] > 0, sample_s["gross_profit"] / sample_s["total_amount"] * 100.0, 0.0))
    groups = [g["margin_pct"].values for _, g in sample_m.groupby("category_name", observed=True) if len(g) >= 10]
    if len(groups) >= 2:
        kw_h, kw_p = stats.kruskal(*groups)
        tests_list.append({
            "question": "Does gross profit margin % differ across therapeutic categories?",
            "test": "Kruskal-Wallis H test",
            "statistic": f"H={kw_h:.2f}",
            "p_value": float(kw_p),
            "significant": bool(kw_p < 0.05),
            "summary": f"Tested across {len(groups)} categories (sample n={len(sample_m):,}).",
            "plain_english": (
                "Profit margins genuinely vary across categories — prioritize high-margin lines in merchandising."
                if kw_p < 0.05
                else "No statistically significant margin difference across categories."
            ),
            "caveat": "Non-parametric rank test; detects distribution shifts, not exact rupee causes.",
        })

    # H3: Discounted vs Non-Discounted quantity per line
    disc_q = sales_df.loc[sales_df["discount"] > 0, "quantity"]
    nodisc_q = sales_df.loc[sales_df["discount"] == 0, "quantity"]
    if len(disc_q) >= 10 and len(nodisc_q) >= 10:
        _, p_d = stats.mannwhitneyu(disc_q, nodisc_q, alternative="two-sided")
        tests_list.append({
            "question": "Do discounted lines sell more units per line than full-price lines?",
            "test": "Mann-Whitney U test",
            "statistic": f"Δ={disc_q.mean() - nodisc_q.mean():+.4f}",
            "p_value": float(p_d),
            "significant": bool(p_d < 0.05),
            "summary": f"Discounted mean qty {disc_q.mean():.3f} vs Full-price {nodisc_q.mean():.3f}.",
            "plain_english": (
                "Discounted lines show significantly different unit quantities."
                if p_d < 0.05
                else "Discounts do not correlate with larger line quantities — review discount policy to protect margin."
            ),
            "caveat": "Observational correlation only — does not prove causal discount elasticity.",
        })

    # OLS linear trend
    ols = stats.linregress(daily["day_idx"], daily["revenue"]) if n >= 5 else None
    corr_pearson = daily[["revenue", "gross_profit", "units", "transactions"]].corr(method="pearson")
    corr_spearman = daily[["revenue", "gross_profit", "units", "transactions"]].corr(method="spearman")

    return {
        "sufficient_data": True,
        "daily": daily,
        "descriptive": desc,
        "tests": tests_list,
        "ols": {
            "slope_per_day": round(float(ols.slope), 2),
            "intercept": round(float(ols.intercept), 2),
            "r_squared": round(float(ols.rvalue ** 2), 5),
            "p_value": float(ols.pvalue),
        } if ols is not None else None,
        "corr_pearson": corr_pearson,
        "corr_spearman": corr_spearman,
    }
