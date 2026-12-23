"""Page 2: Sales Analytics."""

from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from src.analytics.core_metrics import ThresholdConfig, compute_sales_kpis
from src.utils.data_loader import FilterState, apply_sales_filters
from src.utils.formatters import format_inr, format_int, format_pct
from src.visualization.theme import (
    CATEGORY_SEQUENCE,
    COLORS,
    render_kpi_card,
    render_page_header,
    style_plotly_fig,
)

DOW_ORDER = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def render(bundle: dict[str, Any], filters: FilterState, dark_mode: bool, _thresholds: ThresholdConfig) -> None:
    render_page_header(
        "Sales Analytics",
        "Revenue trends, periodicity, day-of-week patterns, category mix, branch comparison, and discount effectiveness",
    )

    sales_f = apply_sales_filters(bundle["sales"], filters)
    if len(sales_f) == 0:
        st.info("No sales match the current filters.")
        return

    kpis = compute_sales_kpis(sales_f)
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        render_kpi_card("Net Revenue", format_inr(kpis["net_revenue"], compact=True), tone="neutral")
    with c2:
        render_kpi_card("Units Sold", format_int(kpis["units_sold"]), tone="accent")
    with c3:
        render_kpi_card("Avg Transaction Value", format_inr(kpis["atv"]), tone="accent")
    with c4:
        render_kpi_card("Discount Rate", format_pct(kpis["discount_rate_pct"]), help_text=format_inr(kpis["discounts"], compact=True) + " total discounts", tone="warning")

    # Granularity switcher
    granularity = st.radio(
        "Time Granularity",
        options=["Daily", "Weekly", "Monthly", "Quarterly", "Yearly"],
        index=2,
        horizontal=True,
    )
    freq_map = {"Daily": "D", "Weekly": "W", "Monthly": "ME", "Quarterly": "QE", "Yearly": "YE"}
    ts = (
        sales_f.set_index("transaction_date")
        .resample(freq_map[granularity])
        .agg(
            net_revenue=("total_amount", "sum"),
            units=("quantity", "sum"),
            transactions=("transaction_id", "nunique"),
        )
        .reset_index()
    )
    ts["growth_pct"] = ts["net_revenue"].pct_change() * 100.0
    if len(ts) > 0:
        peak_row = ts.loc[ts["net_revenue"].idxmax()]
        st.caption(
            f"Peak {granularity.lower()} period: **{peak_row['transaction_date'].date()}** "
            f"({format_inr(peak_row['net_revenue'], compact=True)}, {format_int(peak_row['transactions'])} transactions)."
        )

    fig_ts = go.Figure()
    fig_ts.add_trace(go.Scatter(x=ts["transaction_date"], y=ts["net_revenue"], mode="lines+markers", name="Net Revenue", line=dict(color=COLORS["accent"], width=2.4)))
    fig_ts.update_layout(title=f"{granularity} Net Sales Revenue (INR)", yaxis_title="INR (₹)")
    st.plotly_chart(style_plotly_fig(fig_ts, dark_mode, 330), width="stretch")

    # YoY Comparison when both 2025 & 2026 exist
    years = sorted(sales_f["transaction_date"].dt.year.unique().tolist())
    col1, col2 = st.columns(2)
    with col1:
        if len(years) >= 2:
            yoy = (
                sales_f.assign(year=sales_f["transaction_date"].dt.year, month=sales_f["transaction_date"].dt.month)
                .groupby(["year", "month"], as_index=False)["total_amount"]
                .sum()
            )
            fig_yoy = px.line(
                yoy,
                x="month",
                y="total_amount",
                color="year",
                markers=True,
                title="Year-over-Year Monthly Revenue Comparison",
                color_discrete_sequence=[COLORS["secondary"], COLORS["accent"], COLORS["warning"]],
            )
            fig_yoy.update_layout(xaxis_title="Month (1–12)", yaxis_title="Net Revenue (₹)")
            st.plotly_chart(style_plotly_fig(fig_yoy, dark_mode, 320), width="stretch")
        else:
            st.info("Select a date range spanning multiple years to view Year-over-Year comparisons.")

    with col2:
        daily_dow = (
            sales_f.assign(dow=sales_f["transaction_date"].dt.day_name())
            .groupby(["transaction_date", "dow"], as_index=False)["total_amount"]
            .sum()
        )
        dow_avg = daily_dow.groupby("dow", as_index=False)["total_amount"].mean()
        dow_avg["dow"] = pd.Categorical(dow_avg["dow"], categories=DOW_ORDER, ordered=True)
        dow_avg = dow_avg.sort_values("dow")
        fig_dow = px.bar(
            dow_avg,
            x="dow",
            y="total_amount",
            title="Average Daily Revenue by Day of Week",
            color_discrete_sequence=[COLORS["primary"]],
        )
        fig_dow.update_layout(xaxis_title="", yaxis_title="Avg Daily Revenue (₹)")
        st.plotly_chart(style_plotly_fig(fig_dow, dark_mode, 320), width="stretch")

    # Treemap + Day-of-Week × Month Heatmap
    col3, col4 = st.columns(2)
    with col3:
        cat_med = sales_f.groupby(["category_name", "medicine_name"], observed=True, as_index=False)["total_amount"].sum()
        # Keep top 60 medicines for crisp treemap readability
        cat_med_top = cat_med.sort_values("total_amount", ascending=False).head(60)
        fig_tree = px.treemap(
            cat_med_top,
            path=["category_name", "medicine_name"],
            values="total_amount",
            title="Category & Top-60 Medicine Revenue Treemap",
            color_discrete_sequence=CATEGORY_SEQUENCE,
        )
        st.plotly_chart(style_plotly_fig(fig_tree, dark_mode, 360), width="stretch")

    with col4:
        hm_df = (
            sales_f.assign(
                dow=sales_f["transaction_date"].dt.day_name(),
                month=sales_f["transaction_date"].dt.month,
            )
            .groupby(["dow", "month"], as_index=False)["total_amount"]
            .sum()
        )
        pivot = hm_df.pivot(index="dow", columns="month", values="total_amount").reindex(DOW_ORDER)
        fig_hm = px.imshow(
            pivot,
            color_continuous_scale="Teal",
            title="Revenue Heatmap: Day of Week × Month",
            labels=dict(x="Month", y="", color="Revenue (₹)"),
        )
        st.plotly_chart(style_plotly_fig(fig_hm, dark_mode, 360), width="stretch")

    # Discount Effectiveness + Honest Data Notes
    st.subheader("Discount Effectiveness")
    disc_df = sales_f.assign(is_discounted=sales_f["discount"] > 0).groupby("is_discounted", as_index=False).agg(
        lines=("quantity", "size"),
        avg_qty=("quantity", "mean"),
        avg_net_line=("total_amount", "mean"),
        total_revenue=("total_amount", "sum"),
        total_discount=("discount", "sum"),
    )
    disc_df["segment"] = disc_df["is_discounted"].map({True: "Discounted Lines", False: "Full-Price Lines"})
    st.dataframe(
        disc_df[["segment", "lines", "avg_qty", "avg_net_line", "total_revenue", "total_discount"]].round(2),
        width="stretch",
        hide_index=True,
    )

    if not bundle["has_timestamps"]:
        st.caption("ℹ️ **Hourly Sales Analysis unavailable:** Raw `medstock` sales records contain dates only (no timestamps). Upload a dataset with `transaction_timestamp` to enable hourly patterns.")
    st.caption("ℹ️ **Sales Returns:** No sales return records are currently loaded in `returns_adjustments`.")

    # Searchable Product-wise Sales Table
    st.subheader("Product-wise Sales Table")
    search = st.text_input("Search medicine name", "", key="sales_prod_search")
    prod_tbl = (
        sales_f.groupby(["medicine_id", "medicine_name", "category_name"], observed=True, as_index=False)
        .agg(
            transactions=("transaction_id", "nunique"),
            units_sold=("quantity", "sum"),
            net_revenue=("total_amount", "sum"),
            discounts=("discount", "sum"),
            gross_profit=("gross_profit", "sum"),
        )
        .sort_values("net_revenue", ascending=False)
    )
    if search:
        prod_tbl = prod_tbl[prod_tbl["medicine_name"].str.contains(search, case=False, na=False)]
    prod_tbl["margin_pct"] = (prod_tbl["gross_profit"] / prod_tbl["net_revenue"] * 100.0).round(2)
    st.dataframe(prod_tbl.head(200).round(2), width="stretch", hide_index=True)
