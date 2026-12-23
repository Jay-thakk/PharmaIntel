"""Page 3: Inventory Analytics."""

from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.express as px
import streamlit as st

from src.analytics.advanced_metrics import compute_abc_analysis
from src.analytics.core_metrics import ThresholdConfig, compute_product_inventory_health
from src.utils.data_loader import FilterState, apply_sales_filters
from src.utils.formatters import format_inr, format_int
from src.visualization.theme import COLORS, render_kpi_card, render_page_header, style_plotly_fig


def render(bundle: dict[str, Any], filters: FilterState, dark_mode: bool, thresholds: ThresholdConfig) -> None:
    render_page_header(
        "Inventory Analytics",
        f"Stock coverage, turnover, movement speed, branch availability & aging • Snapshot as of {filters.analysis_date.date()}",
    )

    sales_f = apply_sales_filters(bundle["sales"], filters)
    inv_df = bundle["batch_inventory"].copy()
    if filters.branches:
        inv_df = inv_df[inv_df["branch_name"].isin(filters.branches)]
    if filters.categories:
        inv_df = inv_df[inv_df["category_name"].isin(filters.categories)]
    if filters.suppliers:
        inv_df = inv_df[inv_df["supplier_id"].isin(filters.suppliers)]
    if filters.medicines:
        inv_df = inv_df[inv_df["medicine_name"].isin(filters.medicines)]

    meds_f = bundle["medicines"].copy()
    if filters.categories:
        cat_ids = bundle["categories"].loc[bundle["categories"]["category_name"].isin(filters.categories), "category_id"]
        meds_f = meds_f[meds_f["category_id"].isin(cat_ids)]
    if filters.medicines:
        meds_f = meds_f[meds_f["medicine_name"].isin(filters.medicines)]

    period_days = max(int((filters.end_date - filters.start_date).days) + 1, 1)
    health_df = compute_product_inventory_health(
        meds_f, sales_f, inv_df, filters.analysis_date, thresholds=thresholds, period_days=period_days
    )
    if filters.inventory_statuses:
        health_df = health_df[health_df["stock_status"].isin(filters.inventory_statuses)]

    total_units = int(health_df["available_stock"].sum())
    total_val = float(health_df["inventory_value_inr"].sum())
    low_cnt = int((health_df["stock_status"] == "Low Stock").sum())
    oos_cnt = int((health_df["stock_status"] == "Out of Stock").sum())
    over_cnt = int((health_df["stock_status"] == "Overstocked").sum())
    dead_cnt = int((health_df["stock_status"] == "Dead Stock").sum())
    fast_cnt = int((health_df["movement_class"] == "Fast-Moving").sum())
    slow_cnt = int((health_df["movement_class"] == "Slow-Moving").sum())
    non_cnt = int((health_df["movement_class"] == "Non-Moving").sum())
    avg_turnover = float(health_df.loc[health_df["turnover_ratio"] > 0, "turnover_ratio"].median()) if (health_df["turnover_ratio"] > 0).any() else 0.0

    c1, c2, c3, c4, c5 = st.columns(5)
    with c1:
        render_kpi_card("Available Stock", format_int(total_units) + " units", tone="neutral")
    with c2:
        render_kpi_card("Inventory Value (Cost)", format_inr(total_val, compact=True), tone="accent")
    with c3:
        render_kpi_card("Low / Out of Stock", f"{low_cnt} / {oos_cnt}", tone="danger" if oos_cnt > 0 else "warning")
    with c4:
        render_kpi_card("Overstocked / Dead", f"{over_cnt} / {dead_cnt}", tone="warning")
    with c5:
        render_kpi_card("Median Turnover Ratio", f"{avg_turnover:.1f}× / yr", help_text=f"Fast: {fast_cnt} | Slow: {slow_cnt} | Non: {non_cnt}", tone="success")

    col1, col2 = st.columns(2)
    with col1:
        live = inv_df.loc[inv_df["closing_stock"] > 0]
        br_stock = live.groupby("branch_name", as_index=False).agg(units=("closing_stock", "sum"), value_inr=("closing_stock_value_inr", "sum"))
        fig_br = px.bar(
            br_stock.sort_values("value_inr", ascending=False),
            x="branch_name",
            y="value_inr",
            title="Live Stock Value by Branch (INR at Cost)",
            color_discrete_sequence=[COLORS["primary"]],
        )
        fig_br.update_layout(xaxis_title="", yaxis_title="Value (₹)")
        st.plotly_chart(style_plotly_fig(fig_br, dark_mode, 330), width="stretch")

    with col2:
        mov_sum = health_df.groupby("movement_class", as_index=False)["medicine_id"].count().rename(columns={"medicine_id": "products"})
        fig_mov = px.pie(
            mov_sum,
            names="movement_class",
            values="products",
            hole=0.45,
            title="Product Movement Breakdown (Fast / Slow / Non-Moving)",
            color_discrete_sequence=[COLORS["success"], COLORS["warning"], COLORS["danger"]],
        )
        st.plotly_chart(style_plotly_fig(fig_mov, dark_mode, 330), width="stretch")

    # Stock Ageing (Days since batch receipt / purchase)
    live_age = inv_df.loc[inv_df["closing_stock"] > 0].copy()
    if len(live_age) > 0:
        live_age["age_days"] = (filters.analysis_date - pd.to_datetime(live_age["last_purchase_date"]).dt.normalize()).dt.days
        live_age["age_bucket"] = pd.cut(
            live_age["age_days"],
            bins=[-1, 30, 60, 90, 180, 10_000],
            labels=["0–30 days", "31–60 days", "61–90 days", "91–180 days", ">180 days"],
        )
        age_sum = live_age.groupby("age_bucket", observed=False, as_index=False)["closing_stock_value_inr"].sum()
        fig_age = px.bar(
            age_sum,
            x="age_bucket",
            y="closing_stock_value_inr",
            title="Inventory Ageing by Time Since Last Receipt (Value at Cost)",
            color_discrete_sequence=[COLORS["accent"]],
        )
        fig_age.update_layout(xaxis_title="Age Bucket", yaxis_title="Value (₹)")
        st.plotly_chart(style_plotly_fig(fig_age, dark_mode, 310), width="stretch")

    st.caption(
        f"Active thresholds (adjustable in **Settings**): Low Stock `< {thresholds.low_stock_days}d`, "
        f"Overstocked `> {thresholds.overstock_days}d`, Dead Stock `≥ {thresholds.dead_stock_no_sale_days}d` with no sales. "
        "See **Demand & Seasonal Analytics** for the full ABC-FSN-XYZ matrix."
    )

    abc_df = compute_abc_analysis(sales_f, meds_f, basis="cogs")
    st.subheader("Searchable Product Inventory Health Report (with ABC & Movement)")
    search = st.text_input("Search medicine name", "", key="inv_prod_search")
    show_df = health_df.merge(bundle["categories"], on="category_id", how="left").merge(
        abc_df[["medicine_id", "abc_class"]], on="medicine_id", how="left"
    )
    if search:
        show_df = show_df[show_df["medicine_name"].str.contains(search, case=False, na=False)]
    cols = [
        "medicine_id", "medicine_name", "category_name", "abc_class", "available_stock",
        "inventory_value_inr", "avg_daily_demand", "days_of_inventory",
        "turnover_ratio", "stock_status", "movement_class",
    ]
    st.dataframe(show_df[cols].sort_values("inventory_value_inr", ascending=False), width="stretch", hide_index=True)
