"""Page 1: Executive Overview Dashboard."""

from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from src.analytics.core_metrics import (
    EXPIRY_BUCKET_ORDER,
    ThresholdConfig,
    build_expiry_table,
    compute_product_inventory_health,
    compute_sales_kpis,
)
from src.utils.data_loader import FilterState, apply_sales_filters, get_previous_period_sales
from src.utils.formatters import format_delta, format_inr, format_int, format_pct
from src.visualization.theme import (
    CATEGORY_SEQUENCE,
    COLORS,
    EXPIRY_BUCKET_COLORS,
    render_kpi_card,
    render_page_header,
    style_plotly_fig,
)


def render(bundle: dict[str, Any], filters: FilterState, dark_mode: bool, thresholds: ThresholdConfig) -> None:
    render_page_header(
        "Executive Overview Dashboard",
        f"Pharmacy-wide performance snapshot • {filters.start_date.date()} to {filters.end_date.date()} • Currency: INR",
        badge="Synthetic Data" if bundle["dq_report"].get("is_synthetic_data") else "Live Data",
    )

    sales_f = apply_sales_filters(bundle["sales"], filters)
    if len(sales_f) == 0:
        st.info("No sales transactions match the selected filters. Try widening the date range or clearing filters.")
        return

    kpis = compute_sales_kpis(sales_f)
    prev_df = get_previous_period_sales(bundle["sales"], filters)
    prev_kpis = compute_sales_kpis(prev_df) if prev_df is not None else None

    # Filter batch inventory & write-offs for branch/category/supplier/medicine selections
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
    expiry_df = build_expiry_table(inv_df.loc[inv_df["closing_stock"] > 0], filters.analysis_date)

    wo_df = bundle["expired_write_offs"].copy()
    wo_df["write_off_date"] = pd.to_datetime(wo_df["write_off_date"])
    wo_df = wo_df[(wo_df["write_off_date"] >= filters.start_date) & (wo_df["write_off_date"] <= filters.end_date)]
    if filters.branches:
        wo_df = wo_df[wo_df["branch_name"].isin(filters.branches)]
    if filters.categories:
        wo_df = wo_df[wo_df["category_name"].isin(filters.categories)]
    if filters.suppliers:
        wo_df = wo_df[wo_df["supplier_id"].isin(filters.suppliers)]
    if filters.medicines:
        wo_df = wo_df[wo_df["medicine_name"].isin(filters.medicines)]

    inv_value = float(inv_df.loc[inv_df["closing_stock"] > 0, "closing_stock_value_inr"].sum())
    near_exp_30_90 = float(expiry_df.loc[expiry_df["days_remaining"].between(1, 90), "value_at_risk_inr"].sum())
    dead_stock_val = float(health_df.loc[health_df["stock_status"] == "Dead Stock", "inventory_value_inr"].sum())
    actual_exp_loss = float(wo_df["expired_value_inr"].sum())
    low_cnt = int((health_df["stock_status"] == "Low Stock").sum())
    oos_cnt = int((health_df["stock_status"] == "Out of Stock").sum())

    rev_delta_txt, rev_pos = format_delta(kpis["net_revenue"], prev_kpis["net_revenue"] if prev_kpis else None)
    gp_delta_txt, gp_pos = format_delta(kpis["gross_profit"], prev_kpis["gross_profit"] if prev_kpis else None)
    txn_delta_txt, txn_pos = format_delta(kpis["transactions"], prev_kpis["transactions"] if prev_kpis else None)
    atv_delta_txt, atv_pos = format_delta(kpis["atv"], prev_kpis["atv"] if prev_kpis else None)
    growth_pct = (
        (kpis["net_revenue"] - prev_kpis["net_revenue"]) / prev_kpis["net_revenue"] * 100.0
        if prev_kpis and prev_kpis["net_revenue"] > 0
        else None
    )

    # Row 1: Financial KPIs
    c1, c2, c3, c4, c5 = st.columns(5)
    with c1:
        render_kpi_card("Total Net Revenue", format_inr(kpis["net_revenue"], compact=True), rev_delta_txt, rev_pos, "neutral")
    with c2:
        render_kpi_card("Gross Profit", format_inr(kpis["gross_profit"], compact=True), gp_delta_txt, gp_pos, "success")
    with c3:
        render_kpi_card("Gross Profit Margin", format_pct(kpis["gross_margin_pct"]), help_text="Batch-level COGS", tone="accent")
    with c4:
        render_kpi_card("Total Transactions", format_int(kpis["transactions"]), txn_delta_txt, txn_pos, "neutral")
    with c5:
        render_kpi_card("Avg Transaction Value", format_inr(kpis["atv"]), atv_delta_txt, atv_pos, "accent")

    # Row 2: Growth & Inventory KPIs
    c6, c7, c8, c9 = st.columns(4)
    with c6:
        render_kpi_card(
            "Revenue Growth",
            format_pct(growth_pct, signed=True) if growth_pct is not None else "N/A",
            help_text="vs immediately preceding period" if growth_pct is not None else "No full prior period in range",
            tone="success" if (growth_pct or 0) >= 0 else "danger",
        )
    with c7:
        render_kpi_card("Current Inventory Value", format_inr(inv_value, compact=True), help_text=f"At purchase cost ({filters.analysis_date.date()})", tone="neutral")
    with c8:
        render_kpi_card("Total Products", format_int(len(health_df)), help_text="Filtered medicine catalog", tone="accent")
    with c9:
        render_kpi_card("Low-Stock Products", format_int(low_cnt), help_text=f"< {thresholds.low_stock_days} days cover", tone="warning" if low_cnt > 0 else "success")

    # Row 3: Risk KPIs
    c10, c11, c12, c13 = st.columns(4)
    with c10:
        render_kpi_card("Out-of-Stock Products", format_int(oos_cnt), help_text="Zero live units across selection", tone="danger" if oos_cnt > 0 else "success")
    with c11:
        render_kpi_card("Near-Expiry Value (≤90d)", format_inr(near_exp_30_90, compact=True), help_text="Live stock expiring in 1–90 days", tone="warning")
    with c12:
        render_kpi_card("Dead Stock Value", format_inr(dead_stock_val, compact=True), help_text=f"No sales ≥ {thresholds.dead_stock_no_sale_days} days", tone="warning" if dead_stock_val > 0 else "success")
    with c13:
        render_kpi_card("Actual Expiry Losses", format_inr(actual_exp_loss, compact=True), help_text="Recorded write-offs in date range", tone="danger")

    st.markdown("<div style='height:0.5rem'></div>", unsafe_allow_html=True)

    # Chart Row 1: Monthly Revenue & Profit + Daily Sales Trend
    monthly = (
        sales_f.assign(year_month=sales_f["transaction_date"].dt.to_period("M").astype(str))
        .groupby("year_month", as_index=False)
        .agg(net_revenue=("total_amount", "sum"), gross_profit=("gross_profit", "sum"))
        .sort_values("year_month")
    )
    monthly["mom_growth_pct"] = monthly["net_revenue"].pct_change() * 100.0

    daily = (
        sales_f.groupby("transaction_date", as_index=False)["total_amount"]
        .sum()
        .sort_values("transaction_date")
    )
    daily["ma_7"] = daily["total_amount"].rolling(7, min_periods=1).mean()

    col1, col2 = st.columns(2)
    with col1:
        fig_m = go.Figure()
        fig_m.add_trace(go.Bar(x=monthly["year_month"], y=monthly["net_revenue"], name="Net Revenue", marker_color=COLORS["primary"]))
        fig_m.add_trace(go.Scatter(x=monthly["year_month"], y=monthly["gross_profit"], name="Gross Profit", mode="lines+markers", line=dict(color=COLORS["accent"], width=2.5)))
        fig_m.update_layout(title="Monthly Net Revenue & Gross Profit (INR)", yaxis_title="INR (₹)")
        st.plotly_chart(style_plotly_fig(fig_m, dark_mode, 340), width="stretch")

    with col2:
        fig_d = go.Figure()
        fig_d.add_trace(go.Scatter(x=daily["transaction_date"], y=daily["total_amount"], name="Daily Sales", line=dict(color="#94A3B8", width=1)))
        fig_d.add_trace(go.Scatter(x=daily["transaction_date"], y=daily["ma_7"], name="7-Day Avg", line=dict(color=COLORS["accent"], width=2.3)))
        fig_d.update_layout(title="Daily Sales Trend (with 7-Day Moving Average)", yaxis_title="INR (₹)")
        st.plotly_chart(style_plotly_fig(fig_d, dark_mode, 340), width="stretch")

    # Chart Row 2: Category Distribution + Top 10 Products
    cat_df = sales_f.groupby("category_name", observed=True, as_index=False)["total_amount"].sum().sort_values("total_amount", ascending=False)
    top10 = sales_f.groupby("medicine_name", as_index=False)["total_amount"].sum().sort_values("total_amount", ascending=False).head(10)

    col3, col4 = st.columns(2)
    with col3:
        fig_cat = px.pie(
            cat_df,
            names="category_name",
            values="total_amount",
            hole=0.48,
            color_discrete_sequence=CATEGORY_SEQUENCE,
            title="Category-wise Revenue Distribution",
        )
        fig_cat.update_traces(textposition="inside", textinfo="percent")
        st.plotly_chart(style_plotly_fig(fig_cat, dark_mode, 340), width="stretch")

    with col4:
        fig_top = px.bar(
            top10.sort_values("total_amount"),
            x="total_amount",
            y="medicine_name",
            orientation="h",
            title="Top 10 Performing Products (Net Revenue)",
            color_discrete_sequence=[COLORS["accent"]],
        )
        fig_top.update_layout(xaxis_title="Net Revenue (₹)", yaxis_title="")
        st.plotly_chart(style_plotly_fig(fig_top, dark_mode, 340), width="stretch")

    # Chart Row 3: Inventory Health + Expiry Risk
    inv_health_sum = health_df.groupby("stock_status", as_index=False)["medicine_id"].count().rename(columns={"medicine_id": "count"})
    status_colors = {
        "Healthy": COLORS["success"],
        "Overstocked": "#0284C7",
        "Low Stock": COLORS["warning"],
        "Out of Stock": COLORS["danger"],
        "Dead Stock": "#7C3AED",
    }
    exp_sum = (
        expiry_df.groupby("expiry_risk", observed=False, as_index=False)["value_at_risk_inr"]
        .sum()
    )
    exp_sum["expiry_risk"] = pd.Categorical(exp_sum["expiry_risk"], categories=list(EXPIRY_BUCKET_ORDER), ordered=True)
    exp_sum = exp_sum.sort_values("expiry_risk")

    col5, col6 = st.columns(2)
    with col5:
        fig_ih = px.bar(
            inv_health_sum,
            x="stock_status",
            y="medicine_id" if "medicine_id" in inv_health_sum else "count",
            color="stock_status",
            color_discrete_map=status_colors,
            title="Inventory Health Distribution (Products)",
        )
        fig_ih.update_layout(showlegend=False, xaxis_title="", yaxis_title="Products")
        st.plotly_chart(style_plotly_fig(fig_ih, dark_mode, 320), width="stretch")

    with col6:
        fig_er = px.bar(
            exp_sum,
            x="expiry_risk",
            y="value_at_risk_inr",
            color="expiry_risk",
            color_discrete_map=EXPIRY_BUCKET_COLORS,
            title=f"Expiry Risk Distribution (Live Value as of {filters.analysis_date.date()})",
        )
        fig_er.update_layout(showlegend=False, xaxis_title="", yaxis_title="Value at Cost (₹)")
        st.plotly_chart(style_plotly_fig(fig_er, dark_mode, 320), width="stretch")

    # Chart Row 4: Branch Performance + Monthly Growth Comparison
    br_df = (
        sales_f.groupby("branch_name", observed=True, as_index=False)
        .agg(net_revenue=("total_amount", "sum"), gross_profit=("gross_profit", "sum"))
        .sort_values("net_revenue", ascending=False)
    )
    col7, col8 = st.columns(2)
    with col7:
        fig_br = go.Figure()
        fig_br.add_trace(go.Bar(x=br_df["branch_name"], y=br_df["net_revenue"], name="Net Revenue", marker_color=COLORS["primary"]))
        fig_br.add_trace(go.Bar(x=br_df["branch_name"], y=br_df["gross_profit"], name="Gross Profit", marker_color=COLORS["accent"]))
        fig_br.update_layout(barmode="group", title="Branch-wise Revenue & Gross Profit", yaxis_title="INR (₹)")
        st.plotly_chart(style_plotly_fig(fig_br, dark_mode, 320), width="stretch")

    with col8:
        mg = monthly.dropna(subset=["mom_growth_pct"]).copy()
        bar_cols = [COLORS["success"] if v >= 0 else COLORS["danger"] for v in mg["mom_growth_pct"]]
        fig_g = go.Figure(go.Bar(x=mg["year_month"], y=mg["mom_growth_pct"], marker_color=bar_cols, name="MoM %"))
        fig_g.update_layout(title="Month-over-Month Revenue Growth (%)", yaxis_title="Growth (%)")
        st.plotly_chart(style_plotly_fig(fig_g, dark_mode, 320), width="stretch")
