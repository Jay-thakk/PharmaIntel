"""Page 5: Profitability Analytics (Batch-Level Costing)."""

from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from src.analytics.core_metrics import ThresholdConfig, build_expiry_table, compute_sales_kpis
from src.utils.data_loader import FilterState, apply_sales_filters
from src.utils.formatters import format_inr, format_pct
from src.visualization.theme import COLORS, render_kpi_card, render_page_header, style_plotly_fig


def render(bundle: dict[str, Any], filters: FilterState, dark_mode: bool, _thresholds: ThresholdConfig) -> None:
    render_page_header(
        "Profitability Analytics",
        "Batch-level COGS, gross profit, margin breakdown & expiry financial exposure • No Net Profit reported without OpEx/tax data",
    )

    sales_f = apply_sales_filters(bundle["sales"], filters)
    if len(sales_f) == 0:
        st.info("No sales match the selected filters.")
        return

    kpis = compute_sales_kpis(sales_f)

    # Holding value, actual expiry losses, estimated near-expiry exposure
    inv_df = bundle["batch_inventory"].copy()
    wo_df = bundle["expired_write_offs"].copy()
    wo_df["write_off_date"] = pd.to_datetime(wo_df["write_off_date"])
    wo_df = wo_df[(wo_df["write_off_date"] >= filters.start_date) & (wo_df["write_off_date"] <= filters.end_date)]
    if filters.branches:
        inv_df = inv_df[inv_df["branch_name"].isin(filters.branches)]
        wo_df = wo_df[wo_df["branch_name"].isin(filters.branches)]
    if filters.categories:
        inv_df = inv_df[inv_df["category_name"].isin(filters.categories)]
        wo_df = wo_df[wo_df["category_name"].isin(filters.categories)]
    if filters.suppliers:
        inv_df = inv_df[inv_df["supplier_id"].isin(filters.suppliers)]
        wo_df = wo_df[wo_df["supplier_id"].isin(filters.suppliers)]
    if filters.medicines:
        inv_df = inv_df[inv_df["medicine_name"].isin(filters.medicines)]
        wo_df = wo_df[wo_df["medicine_name"].isin(filters.medicines)]

    holding_val = float(inv_df.loc[inv_df["closing_stock"] > 0, "closing_stock_value_inr"].sum())
    exp_df = build_expiry_table(inv_df.loc[inv_df["closing_stock"] > 0], filters.analysis_date)
    est_exposure = float(exp_df.loc[exp_df["days_remaining"].between(1, 90), "value_at_risk_inr"].sum())
    recorded_loss = float(wo_df["expired_value_inr"].sum())

    c1, c2, c3, c4, c5 = st.columns(5)
    with c1:
        render_kpi_card("Gross Revenue", format_inr(kpis["gross_revenue"], compact=True), tone="neutral")
    with c2:
        render_kpi_card("Discounts", format_inr(kpis["discounts"], compact=True), help_text=format_pct(kpis["discount_rate_pct"]) + " of gross", tone="warning")
    with c3:
        render_kpi_card("Net Sales Revenue", format_inr(kpis["net_revenue"], compact=True), tone="neutral")
    with c4:
        render_kpi_card("COGS (Batch-Level)", format_inr(kpis["cogs"], compact=True), tone="warning")
    with c5:
        render_kpi_card("Gross Profit", format_inr(kpis["gross_profit"], compact=True), help_text="Margin: " + format_pct(kpis["gross_margin_pct"]), tone="success")

    c6, c7, c8 = st.columns(3)
    with c6:
        render_kpi_card("Inventory Holding Value", format_inr(holding_val, compact=True), tone="accent")
    with c7:
        render_kpi_card("Recorded Expiry Losses", format_inr(recorded_loss, compact=True), tone="danger")
    with c8:
        render_kpi_card("Est. Near-Expiry Exposure (≤90d)", format_inr(est_exposure, compact=True), tone="warning")

    # Revenue-to-Profit Waterfall
    fig_wf = go.Figure(
        go.Waterfall(
            orientation="v",
            measure=["absolute", "relative", "total", "relative", "total"],
            x=["Gross Revenue", "Discounts", "Net Revenue", "Batch COGS", "Gross Profit"],
            y=[kpis["gross_revenue"], -kpis["discounts"], 0, -kpis["cogs"], 0],
            decreasing=dict(marker=dict(color=COLORS["danger"])),
            increasing=dict(marker=dict(color=COLORS["accent"])),
            totals=dict(marker=dict(color=COLORS["primary"])),
        )
    )
    fig_wf.update_layout(title="Financial Bridge: Gross Revenue → Gross Profit (INR)", yaxis_title="INR (₹)")
    st.plotly_chart(style_plotly_fig(fig_wf, dark_mode, 330), width="stretch")

    col1, col2 = st.columns(2)
    with col1:
        cat_p = sales_f.groupby("category_name", observed=True, as_index=False).agg(
            net_revenue=("total_amount", "sum"), cogs=("cogs", "sum"), gross_profit=("gross_profit", "sum")
        )
        cat_p["margin_pct"] = (cat_p["gross_profit"] / cat_p["net_revenue"] * 100.0).round(2)
        fig_cp = px.bar(
            cat_p.sort_values("gross_profit", ascending=True),
            x="gross_profit",
            y="category_name",
            orientation="h",
            color="margin_pct",
            color_continuous_scale="Teal",
            title="Category Gross Profit (colored by Margin %)",
        )
        fig_cp.update_layout(xaxis_title="Gross Profit (₹)", yaxis_title="")
        st.plotly_chart(style_plotly_fig(fig_cp, dark_mode, 340), width="stretch")

    with col2:
        br_p = sales_f.groupby("branch_name", observed=True, as_index=False).agg(
            net_revenue=("total_amount", "sum"), gross_profit=("gross_profit", "sum")
        )
        br_p["margin_pct"] = (br_p["gross_profit"] / br_p["net_revenue"] * 100.0).round(2)
        fig_bp = px.bar(
            br_p.sort_values("gross_profit", ascending=False),
            x="branch_name",
            y="gross_profit",
            text=br_p.sort_values("gross_profit", ascending=False)["margin_pct"].map(lambda v: f"{v:.1f}%"),
            title="Branch Gross Profit & Margin %",
            color_discrete_sequence=[COLORS["accent"]],
        )
        fig_bp.update_layout(xaxis_title="", yaxis_title="Gross Profit (₹)")
        st.plotly_chart(style_plotly_fig(fig_bp, dark_mode, 340), width="stretch")

    with st.expander("Financial Metric Definitions & Methodology"):
        st.markdown(
            """
            - **Gross Revenue** = `Σ (quantity × unit_selling_price)`
            - **Discounts** = `Σ discount` (absolute INR line discounts)
            - **Net Sales Revenue** = `Gross Revenue − Discounts`
            - **COGS (Cost of Goods Sold)** = `Σ (quantity × batch purchase_price)` *(exact batch-level costing)*
            - **Gross Profit** = `Net Sales Revenue − COGS`
            - **Gross Profit Margin (%)** = `(Gross Profit / Net Sales Revenue) × 100`
            - **Net Profit** is intentionally **not reported** because operating expenses (rent, salaries, utilities, GST/taxes) are not present in the dataset.
            """
        )

    st.subheader("Product-Level Profitability Table")
    prod_p = sales_f.groupby(["medicine_id", "medicine_name", "category_name"], observed=True, as_index=False).agg(
        units=("quantity", "sum"),
        net_revenue=("total_amount", "sum"),
        cogs=("cogs", "sum"),
        gross_profit=("gross_profit", "sum"),
    )
    prod_p["margin_pct"] = (prod_p["gross_profit"] / prod_p["net_revenue"] * 100.0).round(2)
    st.dataframe(prod_p.sort_values("gross_profit", ascending=False).head(200).round(2), width="stretch", hide_index=True)
